"""Bar-by-bar backtesting engine with realistic fees, slippage, SL/TP/trailing and t+1 open fills."""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any

import numpy as np
import pandas as pd

from . import pine_ta as ta


@dataclass
class BacktestConfig:
    initial_capital: float = 10000.0
    position_size_mode: str = "percent"  # "percent" | "fixed"
    position_size_value: float = 100.0   # % of equity or fixed amount
    fee_pct: float = 0.1                 # 0.1% per side
    slippage_pct: float = 0.05           # 0.05% slippage
    fill_on: str = "close"               # "close" (t close) | "next_open" (t+1 open)
    allow_short: bool = True
    stop_loss_pct: float | None = None
    take_profit_pct: float | None = None
    trailing_stop_pct: float | None = None
    atr_sl_mult: float | None = None
    atr_tp_mult: float | None = None
    risk_per_trade_pct: float | None = None


def run_backtest(
    df: pd.DataFrame,
    signals: dict[str, pd.Series],
    config: BacktestConfig | None = None,
    *, liquidate: bool = True,
) -> dict[str, Any]:
    cfg = config or BacktestConfig()
    n = len(df)
    if n == 0:
        return {"metrics": {}, "equity_curve": [], "trades": [], "markers": []}

    times = df["time"].to_numpy(dtype="int64")
    opens = df["open"].to_numpy(dtype="float64")
    highs = df["high"].to_numpy(dtype="float64")
    lows = df["low"].to_numpy(dtype="float64")
    closes = df["close"].to_numpy(dtype="float64")

    if not math.isfinite(cfg.initial_capital) or cfg.initial_capital <= 0:
        raise ValueError("Le capital initial doit être positif et fini")
    if cfg.fill_on not in ("close", "next_open"):
        raise ValueError("Mode d'exécution inconnu")
    if cfg.position_size_mode not in ("percent", "fixed") or not math.isfinite(cfg.position_size_value) or cfg.position_size_value <= 0:
        raise ValueError("La taille de position doit être positive et finie")
    if any(not math.isfinite(x) or x < 0 or x >= 100 for x in (cfg.fee_pct, cfg.slippage_pct)):
        raise ValueError("Les frais et le glissement doivent être compris entre 0 et 100 % exclus")
    if np.any(np.diff(times) <= 0):
        raise ValueError("Les bougies doivent être strictement ordonnées sans doublon")
    if (not all(np.isfinite(v).all() for v in (opens, highs, lows, closes))
            or np.any(lows <= 0) or np.any(highs < np.maximum(opens, closes))
            or np.any(lows > np.minimum(opens, closes))):
        raise ValueError("Bougies OHLC invalides")

    def _bool_arr(key: str) -> np.ndarray:
        s = signals.get(key)
        if s is None:
            return np.zeros(n, dtype=bool)
        if len(s) != n:
            raise ValueError(f"Le signal {key} doit avoir une valeur par bougie")
        return pd.Series(np.asarray(s)).fillna(False).to_numpy(dtype=bool)

    long_entry = _bool_arr("long_entry")
    short_entry = _bool_arr("short_entry")
    long_exit = _bool_arr("long_exit")
    short_exit = _bool_arr("short_exit")

    fee_rate = cfg.fee_pct / 100.0
    slip_rate = cfg.slippage_pct / 100.0
    sl_pct = (cfg.stop_loss_pct / 100.0) if (cfg.stop_loss_pct and cfg.stop_loss_pct > 0) else None
    tp_pct = (cfg.take_profit_pct / 100.0) if (cfg.take_profit_pct and cfg.take_profit_pct > 0) else None
    trail_pct = (cfg.trailing_stop_pct / 100.0) if (cfg.trailing_stop_pct and cfg.trailing_stop_pct > 0) else None
    atr_sl_m = float(cfg.atr_sl_mult) if (cfg.atr_sl_mult and cfg.atr_sl_mult > 0) else None
    atr_tp_m = float(cfg.atr_tp_mult) if (cfg.atr_tp_mult and cfg.atr_tp_mult > 0) else None
    risk_pct = (cfg.risk_per_trade_pct / 100.0) if (cfg.risk_per_trade_pct and cfg.risk_per_trade_pct > 0) else None
    atr_arr = (
        ta.atr(df["high"], df["low"], df["close"], 14).to_numpy(dtype="float64")
        if (atr_sl_m or atr_tp_m or risk_pct)
        else None
    )

    cash = float(cfg.initial_capital)
    pos_side = 0  # 1 = long, -1 = short, 0 = flat
    pos_qty = 0.0
    entry_price = 0.0
    entry_time = 0
    entry_bar = 0
    entry_fee = 0.0
    entry_atr = 0.0
    peak_price = 0.0
    trough_price = 0.0

    pending_action: str | None = None  # "LONG" | "SHORT" | "CLOSE_LONG" | "CLOSE_SHORT"

    trades: list[dict[str, Any]] = []
    markers: list[dict[str, Any]] = []
    equity_curve: list[dict[str, Any]] = []
    peak_equity = cash
    max_dd_pct = 0.0
    max_dd_abs = 0.0
    total_fees = 0.0

    def _close_position(bar_idx: int, raw_price: float, reason: str) -> None:
        nonlocal cash, pos_side, pos_qty, total_fees
        if pos_side == 0 or pos_qty <= 0:
            return
        exec_price = raw_price * (1.0 - slip_rate) if pos_side == 1 else raw_price * (1.0 + slip_rate)
        exit_fee = abs(exec_price * pos_qty) * fee_rate
        if pos_side == 1:
            gross_pnl = (exec_price - entry_price) * pos_qty
        else:
            gross_pnl = (entry_price - exec_price) * pos_qty
        net_pnl = gross_pnl - entry_fee - exit_fee
        notional = entry_price * pos_qty
        pnl_pct = (net_pnl / notional * 100.0) if notional > 0 else 0.0

        cash += notional + gross_pnl - exit_fee
        total_fees += exit_fee

        side_str = "LONG" if pos_side == 1 else "SHORT"
        trades.append(
            {
                "id": len(trades) + 1,
                "side": side_str,
                "entry_time": int(entry_time),
                "exit_time": int(times[bar_idx]),
                "entry_price": round(entry_price, 6),
                "exit_price": round(exec_price, 6),
                "qty": round(pos_qty, 6),
                "pnl": round(net_pnl, 2),
                "pnl_pct": round(pnl_pct, 2),
                "account_return_pct": 100 * net_pnl / max(1e-9, cash - net_pnl),
                "fees": round(entry_fee + exit_fee, 2),
                "exit_reason": reason,
                "bars_held": int(bar_idx - entry_bar),
            }
        )
        markers.append(
            {
                "time": int(times[bar_idx]),
                "position": "aboveBar" if pos_side == 1 else "belowBar",
                "color": "#26A69A" if net_pnl >= 0 else "#EF5350",
                "shape": "circle",
                "text": f"{reason} ({pnl_pct:+.1f}%)",
            }
        )
        pos_side = 0
        pos_qty = 0.0

    def _open_position(bar_idx: int, side: int, raw_price: float) -> None:
        nonlocal cash, pos_side, pos_qty, entry_price, entry_time, entry_bar, entry_fee, entry_atr, peak_price, trough_price, total_fees
        if side == -1 and not cfg.allow_short:
            return
        if pos_side == side:
            return
        if pos_side != 0:
            _close_position(bar_idx, raw_price, "REV")

        exec_price = raw_price * (1.0 + slip_rate) if side == 1 else raw_price * (1.0 - slip_rate)
        if exec_price <= 0 or cash <= 0:
            return

        known = bar_idx - int(cfg.fill_on == "next_open")
        cur_atr = float(atr_arr[known]) if atr_arr is not None and known >= 0 and np.isfinite(atr_arr[known]) else 0.0

        # Volatility-based Risk-per-Trade sizing if configured
        if risk_pct:
            sl_dist = (cur_atr * atr_sl_m) if (atr_sl_m and cur_atr > 0) else (exec_price * sl_pct if sl_pct else (cur_atr * 2.0 if cur_atr > 0 else exec_price * 0.02))
            if sl_dist > 0:
                risk_dollars = cash * risk_pct
                desired_qty = risk_dollars / sl_dist
                alloc = min(cash, desired_qty * exec_price * (1.0 + fee_rate))
            else:
                alloc = cash
        elif cfg.position_size_mode == "fixed":
            alloc = min(cash, float(cfg.position_size_value))
        else:
            alloc = cash * min(1.0, max(0.01, float(cfg.position_size_value) / 100.0))

        # Reserve fee from allocation
        qty = alloc / (exec_price * (1.0 + fee_rate))
        fee = exec_price * qty * fee_rate
        notional = exec_price * qty
        cash -= notional + fee
        total_fees += fee

        pos_side = side
        pos_qty = qty
        entry_price = exec_price
        entry_time = int(times[bar_idx])
        entry_bar = bar_idx
        entry_fee = fee
        entry_atr = cur_atr
        peak_price = raw_price
        trough_price = raw_price

        markers.append(
            {
                "time": int(times[bar_idx]),
                "position": "belowBar" if side == 1 else "aboveBar",
                "color": "#2962FF" if side == 1 else "#FF6D00",
                "shape": "arrowUp" if side == 1 else "arrowDown",
                "text": "LONG" if side == 1 else "SHORT",
            }
        )

    for i in range(n):
        # 1. Execute pending next_open orders at bar i open
        if pending_action is not None:
            act = pending_action
            pending_action = None
            if act == "CLOSE_LONG" and pos_side == 1:
                _close_position(i, opens[i], "EXIT")
            elif act == "CLOSE_SHORT" and pos_side == -1:
                _close_position(i, opens[i], "EXIT")
            elif act == "LONG":
                _open_position(i, 1, opens[i])
            elif act == "SHORT":
                _open_position(i, -1, opens[i])

        # 2. Check intrabar Stop-Loss / Trailing Stop / Take-Profit (fixed % or ATR)
        if pos_side == 1:

            sl_level = entry_price * (1.0 - sl_pct) if sl_pct else None
            if atr_sl_m and entry_atr > 0:
                atr_sl = entry_price - entry_atr * atr_sl_m
                sl_level = max(sl_level, atr_sl) if sl_level is not None else atr_sl
            if trail_pct:
                tr_level = peak_price * (1.0 - trail_pct)
                sl_level = max(sl_level, tr_level) if sl_level is not None else tr_level
            tp_level = entry_price * (1.0 + tp_pct) if tp_pct else None
            if atr_tp_m and entry_atr > 0:
                atr_tp = entry_price + entry_atr * atr_tp_m
                tp_level = min(tp_level, atr_tp) if tp_level is not None else atr_tp

            if tp_level is not None and opens[i] >= tp_level:
                _close_position(i, opens[i], "TP")
            elif sl_level is not None and lows[i] <= sl_level:
                _close_position(i, min(opens[i], sl_level), "SL")
            elif tp_level is not None and highs[i] >= tp_level:
                _close_position(i, max(opens[i], tp_level), "TP")

        elif pos_side == -1:

            sl_level = entry_price * (1.0 + sl_pct) if sl_pct else None
            if atr_sl_m and entry_atr > 0:
                atr_sl = entry_price + entry_atr * atr_sl_m
                sl_level = min(sl_level, atr_sl) if sl_level is not None else atr_sl
            if trail_pct:
                tr_level = trough_price * (1.0 + trail_pct)
                sl_level = min(sl_level, tr_level) if sl_level is not None else tr_level
            tp_level = entry_price * (1.0 - tp_pct) if tp_pct else None
            if atr_tp_m and entry_atr > 0:
                atr_tp = entry_price - entry_atr * atr_tp_m
                tp_level = max(tp_level, atr_tp) if tp_level is not None else atr_tp

            if tp_level is not None and opens[i] <= tp_level:
                _close_position(i, opens[i], "TP")
            elif sl_level is not None and highs[i] >= sl_level:
                _close_position(i, max(opens[i], sl_level), "SL")
            elif tp_level is not None and lows[i] <= tp_level:
                _close_position(i, min(opens[i], tp_level), "TP")

        # A new extreme can tighten the stop only on the following bar.
        if pos_side == 1:
            peak_price = max(peak_price, highs[i])
        elif pos_side == -1:
            trough_price = min(trough_price, lows[i])

        # 3. Evaluate strategy signals on bar i
        desired: str | None = None
        if pos_side == 1 and long_exit[i]:
            desired = "CLOSE_LONG"
        elif pos_side == -1 and short_exit[i]:
            desired = "CLOSE_SHORT"

        if long_entry[i] and pos_side != 1:
            desired = "LONG"
        elif short_entry[i] and cfg.allow_short and pos_side != -1:
            desired = "SHORT"

        if desired is not None:
            if cfg.fill_on == "close":
                if desired == "CLOSE_LONG":
                    _close_position(i, closes[i], "EXIT")
                elif desired == "CLOSE_SHORT":
                    _close_position(i, closes[i], "EXIT")
                elif desired == "LONG":
                    _open_position(i, 1, closes[i])
                elif desired == "SHORT":
                    _open_position(i, -1, closes[i])
            else:
                pending_action = desired

        # 4. Mark-to-market equity
        if pos_side == 1:
            mtm = cash + pos_qty * closes[i]
        elif pos_side == -1:
            mtm = cash + pos_qty * entry_price + (entry_price - closes[i]) * pos_qty
        else:
            mtm = cash

        if mtm > peak_equity:
            peak_equity = mtm
        dd_abs = peak_equity - mtm
        dd_pct = (dd_abs / peak_equity * 100.0) if peak_equity > 0 else 0.0
        if dd_pct > max_dd_pct:
            max_dd_pct = dd_pct
        if dd_abs > max_dd_abs:
            max_dd_abs = dd_abs

        equity_curve.append(
            {
                "time": int(times[i]),
                "equity": round(mtm, 2),
                "drawdown_pct": round(-dd_pct, 2),
            }
        )

    # Close any open position at last close for final accounting
    if pos_side != 0 and liquidate:
        _close_position(n - 1, closes[-1], "EOD")
        equity_curve[-1]["equity"] = round(cash, 2)

    if not liquidate:
        cash = mtm
    if equity_curve:
        max_dd_abs = max(max_dd_abs, peak_equity - cash)
        max_dd_pct = max(max_dd_pct, 100 * (peak_equity - cash) / peak_equity)
        equity_curve[-1]["drawdown_pct"] = round(-100 * (peak_equity - cash) / peak_equity, 2)
    final_equity = cash
    net_profit = final_equity - cfg.initial_capital
    net_profit_pct = (net_profit / cfg.initial_capital * 100.0) if cfg.initial_capital > 0 else 0.0

    total_trades = len(trades)
    wins = [t for t in trades if t["pnl"] > 0]
    losses = [t for t in trades if t["pnl"] <= 0]
    win_rate = (len(wins) / total_trades * 100.0) if total_trades > 0 else 0.0
    gross_profit = sum(t["pnl"] for t in wins)
    gross_loss = abs(sum(t["pnl"] for t in losses))
    profit_factor = (gross_profit / gross_loss) if gross_loss > 0 else (99.99 if gross_profit > 0 else 0.0)

    avg_trade_pct = float(np.mean([t["pnl_pct"] for t in trades])) if trades else 0.0
    avg_win_pct = float(np.mean([t["pnl_pct"] for t in wins])) if wins else 0.0
    avg_loss_pct = float(np.mean([t["pnl_pct"] for t in losses])) if losses else 0.0

    # Annualized Sharpe approximation from bar-by-bar equity returns
    eq_arr = np.array([e["equity"] for e in equity_curve], dtype="float64")
    if len(eq_arr) > 2:
        rets = np.diff(eq_arr) / np.where(eq_arr[:-1] == 0, 1.0, eq_arr[:-1])
        std = float(np.std(rets))
        sharpe = (float(np.mean(rets)) / std) * math.sqrt((len(eq_arr)-1) * 365.2425 * 86400 / max(1, int(times[-1]-times[0]))) if std > 1e-12 else 0.0
    else:
        sharpe = 0.0

    bnh_pct = ((closes[-1] - opens[0]) / opens[0] * 100.0) if opens[0] > 0 else 0.0

    # Unified Algo Score (0..100): Sharpe (30) + Profit Factor (25) + Drawdown (25) + Sample Size (20)
    s_pts = max(0.0, min(1.0, sharpe / 2.0)) * 30.0
    pf_capped = min(profit_factor, 5.0)
    pf_pts = max(0.0, min(1.0, (pf_capped - 0.8) / 2.2)) * 25.0
    dd_pts = max(0.0, min(1.0, 1.0 - max_dd_pct / 100.0)) * 25.0
    n_pts = max(0.0, min(1.0, total_trades / 50.0)) * 20.0
    algo_score = int(round(s_pts + pf_pts + dd_pts + n_pts))

    return {
        "open_quantity": float(pos_qty * pos_side),
        "metrics": {
            "algo_score": algo_score,
            "initial_capital": round(cfg.initial_capital, 2),
            "final_equity": round(final_equity, 2),
            "net_profit": round(net_profit, 2),
            "net_profit_pct": round(net_profit_pct, 2),
            "buy_and_hold_pct": round(bnh_pct, 2),
            "total_trades": total_trades,
            "winning_trades": len(wins),
            "losing_trades": len(losses),
            "win_rate_pct": round(win_rate, 2),
            "profit_factor": round(profit_factor, 2),
            "max_drawdown_pct": round(max_dd_pct, 2),
            "max_drawdown_abs": round(max_dd_abs, 2),
            "sharpe_ratio": round(sharpe, 2),
            "avg_trade_pct": round(avg_trade_pct, 2),
            "avg_win_pct": round(avg_win_pct, 2),
            "avg_loss_pct": round(avg_loss_pct, 2),
            "total_fees": round(total_fees, 2),
        },
        "equity_curve": equity_curve,
        "trades": trades,
        "markers": markers,
    }
