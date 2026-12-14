import json
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .config import DB_PATH, DEFAULT_WATCHLIST


def _connect(db_path: Path = DB_PATH) -> sqlite3.Connection:
    conn = sqlite3.connect(str(db_path), timeout=30.0, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL;")
    conn.execute("PRAGMA synchronous=NORMAL;")
    return conn


@contextmanager
def get_db(db_path: Path = DB_PATH):
    conn = _connect(db_path)
    try:
        yield conn
        conn.commit()
    finally:
        conn.close()


def init_db(db_path: Path = DB_PATH) -> None:
    with get_db(db_path) as conn:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS candles (
                symbol TEXT NOT NULL,
                provider TEXT NOT NULL,
                timeframe TEXT NOT NULL,
                time INTEGER NOT NULL,
                open REAL NOT NULL,
                high REAL NOT NULL,
                low REAL NOT NULL,
                close REAL NOT NULL,
                volume REAL NOT NULL DEFAULT 0,
                PRIMARY KEY (symbol, provider, timeframe, time)
            );
            CREATE INDEX IF NOT EXISTS idx_candles_lookup
                ON candles (symbol, provider, timeframe, time);

            CREATE TABLE IF NOT EXISTS watchlist (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                symbol TEXT NOT NULL UNIQUE,
                display_name TEXT NOT NULL,
                provider TEXT NOT NULL,
                asset_class TEXT NOT NULL DEFAULT 'stock',
                section TEXT NOT NULL DEFAULT 'WATCHLIST',
                flag TEXT,
                sort_order INTEGER NOT NULL DEFAULT 100,
                last_price REAL,
                change_pct REAL,
                updated_at TEXT
            );

            CREATE TABLE IF NOT EXISTS drawings (
                id TEXT PRIMARY KEY,
                symbol TEXT NOT NULL,
                timeframe TEXT NOT NULL,
                tool TEXT NOT NULL,
                points_json TEXT NOT NULL,
                style_json TEXT NOT NULL,
                created_at TEXT NOT NULL
            );
            CREATE INDEX IF NOT EXISTS idx_drawings_symbol
                ON drawings (symbol);

            CREATE TABLE IF NOT EXISTS backtest_runs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                strategy_id TEXT NOT NULL,
                symbol TEXT NOT NULL,
                timeframe TEXT NOT NULL,
                params_json TEXT NOT NULL,
                metrics_json TEXT NOT NULL,
                created_at TEXT NOT NULL
            );
            CREATE UNIQUE INDEX IF NOT EXISTS idx_backtest_migration_key
                ON backtest_runs (json_extract(params_json, '$._migration_key'))
                WHERE json_valid(params_json) AND json_extract(params_json, '$._migration_key') IS NOT NULL;
            """
        )

        # Seed default watchlist if empty
        count = conn.execute("SELECT COUNT(*) FROM watchlist").fetchone()[0]
        if count == 0:
            for item in DEFAULT_WATCHLIST:
                conn.execute(
                    """
                    INSERT OR IGNORE INTO watchlist
                        (symbol, display_name, provider, asset_class, section, flag, sort_order)
                    VALUES (?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        item["symbol"],
                        item["display_name"],
                        item["provider"],
                        item["asset_class"],
                        item["section"],
                        item["flag"],
                        item["sort_order"],
                    ),
                )


def upsert_candles(
    symbol: str,
    provider: str,
    timeframe: str,
    rows: list[dict[str, Any]],
    db_path: Path = DB_PATH,
) -> int:
    if not rows:
        return 0
    with get_db(db_path) as conn:
        conn.executemany(
            """
            INSERT INTO candles (symbol, provider, timeframe, time, open, high, low, close, volume)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(symbol, provider, timeframe, time) DO UPDATE SET
                open=excluded.open,
                high=excluded.high,
                low=excluded.low,
                close=excluded.close,
                volume=excluded.volume
            """,
            [
                (
                    symbol,
                    provider,
                    timeframe,
                    int(r["time"]),
                    float(r["open"]),
                    float(r["high"]),
                    float(r["low"]),
                    float(r["close"]),
                    float(r.get("volume", 0.0) or 0.0),
                )
                for r in rows
            ],
        )
    return len(rows)


def load_candles(
    symbol: str,
    provider: str,
    timeframe: str,
    limit: int = 2000,
    before: int | None = None,
    db_path: Path = DB_PATH,
) -> list[dict[str, Any]]:
    with get_db(db_path) as conn:
        if before is not None:
            cur = conn.execute(
                """
                SELECT time, open, high, low, close, volume
                FROM (
                    SELECT time, open, high, low, close, volume
                    FROM candles
                    WHERE symbol = ? AND provider = ? AND timeframe = ? AND time < ?
                    ORDER BY time DESC
                    LIMIT ?
                )
                ORDER BY time ASC
                """,
                (symbol, provider, timeframe, int(before), limit),
            )
        else:
            cur = conn.execute(
                """
                SELECT time, open, high, low, close, volume
                FROM (
                    SELECT time, open, high, low, close, volume
                    FROM candles
                    WHERE symbol = ? AND provider = ? AND timeframe = ?
                    ORDER BY time DESC
                    LIMIT ?
                )
                ORDER BY time ASC
                """,
                (symbol, provider, timeframe, limit),
            )
        return [dict(row) for row in cur.fetchall()]


def get_history_stats(
    symbol: str,
    provider: str,
    timeframe: str,
    db_path: Path = DB_PATH,
) -> dict[str, Any]:
    with get_db(db_path) as conn:
        row = conn.execute(
            """
            SELECT COUNT(*) AS count, MIN(time) AS oldest, MAX(time) AS newest
            FROM candles
            WHERE symbol = ? AND provider = ? AND timeframe = ?
            """,
            (symbol, provider, timeframe),
        ).fetchone()
        return {
            "symbol": symbol,
            "provider": provider,
            "timeframe": timeframe,
            "count": int(row["count"] or 0),
            "oldest": int(row["oldest"]) if row["oldest"] is not None else None,
            "newest": int(row["newest"]) if row["newest"] is not None else None,
        }


def get_watchlist(db_path: Path = DB_PATH) -> list[dict[str, Any]]:
    with get_db(db_path) as conn:
        cur = conn.execute(
            """
            SELECT id, symbol, display_name, provider, asset_class, section, flag,
                   sort_order, last_price, change_pct, updated_at
            FROM watchlist
            ORDER BY sort_order ASC, id ASC
            """
        )
        return [dict(row) for row in cur.fetchall()]


def add_watchlist_item(item: dict[str, Any], db_path: Path = DB_PATH) -> dict[str, Any]:
    with get_db(db_path) as conn:
        conn.execute(
            """
            INSERT INTO watchlist (symbol, display_name, provider, asset_class, section, flag, sort_order)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(symbol) DO UPDATE SET
                display_name=excluded.display_name,
                provider=excluded.provider,
                asset_class=excluded.asset_class,
                section=excluded.section,
                flag=excluded.flag
            """,
            (
                item["symbol"],
                item.get("display_name") or item["symbol"],
                item["provider"],
                item.get("asset_class", "stock"),
                item.get("section", "WATCHLIST"),
                item.get("flag"),
                item.get("sort_order", 100),
            ),
        )
        row = conn.execute(
            "SELECT * FROM watchlist WHERE symbol = ?", (item["symbol"],)
        ).fetchone()
        return dict(row)


def update_watchlist_quote(
    symbol: str, last_price: float, change_pct: float, db_path: Path = DB_PATH
) -> None:
    now = datetime.now(timezone.utc).isoformat()
    with get_db(db_path) as conn:
        conn.execute(
            """
            UPDATE watchlist
            SET last_price = ?, change_pct = ?, updated_at = ?
            WHERE symbol = ?
            """,
            (last_price, change_pct, now, symbol),
        )


def update_watchlist_flag(symbol: str, flag: str | None, db_path: Path = DB_PATH) -> None:
    with get_db(db_path) as conn:
        conn.execute("UPDATE watchlist SET flag = ? WHERE symbol = ?", (flag, symbol))


def delete_watchlist_item(symbol: str, db_path: Path = DB_PATH) -> None:
    with get_db(db_path) as conn:
        conn.execute("DELETE FROM watchlist WHERE symbol = ?", (symbol,))


def list_drawings(symbol: str, db_path: Path = DB_PATH) -> list[dict[str, Any]]:
    with get_db(db_path) as conn:
        cur = conn.execute(
            """
            SELECT id, symbol, timeframe, tool, points_json, style_json, created_at
            FROM drawings
            WHERE symbol = ?
            ORDER BY created_at ASC
            """,
            (symbol,),
        )
        result = []
        for r in cur.fetchall():
            result.append(
                {
                    "id": r["id"],
                    "symbol": r["symbol"],
                    "timeframe": r["timeframe"],
                    "tool": r["tool"],
                    "points": json.loads(r["points_json"]),
                    "style": json.loads(r["style_json"]),
                    "created_at": r["created_at"],
                }
            )
        return result


def save_drawing(drawing: dict[str, Any], db_path: Path = DB_PATH) -> dict[str, Any]:
    now = drawing.get("created_at") or datetime.now(timezone.utc).isoformat()
    with get_db(db_path) as conn:
        conn.execute(
            """
            INSERT INTO drawings (id, symbol, timeframe, tool, points_json, style_json, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(id) DO UPDATE SET
                points_json=excluded.points_json,
                style_json=excluded.style_json
            """,
            (
                drawing["id"],
                drawing["symbol"],
                drawing.get("timeframe", "1d"),
                drawing["tool"],
                json.dumps(drawing["points"]),
                json.dumps(drawing.get("style", {})),
                now,
            ),
        )
    return {**drawing, "created_at": now}


def delete_drawing(drawing_id: str, db_path: Path = DB_PATH) -> None:
    with get_db(db_path) as conn:
        conn.execute("DELETE FROM drawings WHERE id = ?", (drawing_id,))


def clear_drawings(symbol: str, db_path: Path = DB_PATH) -> None:
    with get_db(db_path) as conn:
        conn.execute("DELETE FROM drawings WHERE symbol = ?", (symbol,))


def save_backtest_run(
    strategy_id: str,
    symbol: str,
    timeframe: str,
    params: dict[str, Any],
    metrics: dict[str, Any],
    db_path: Path = DB_PATH,
) -> int:
    now = datetime.now(timezone.utc).isoformat()
    with get_db(db_path) as conn:
        try:
            cur = conn.execute(
                """
                INSERT INTO backtest_runs (strategy_id, symbol, timeframe, params_json, metrics_json, created_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (strategy_id, symbol, timeframe, json.dumps(params), json.dumps(metrics), now),
            )
        except sqlite3.IntegrityError:
            key = params.get("_migration_key")
            if not key:
                raise
            existing = conn.execute(
                "SELECT id FROM backtest_runs WHERE json_valid(params_json) AND json_extract(params_json, '$._migration_key') = ?",
                (key,),
            ).fetchone()
            if existing is None:
                raise
            return int(existing["id"])
        return int(cur.lastrowid)


def list_backtest_runs(limit: int = 100, db_path: Path = DB_PATH, *, before_id: int | None = None) -> list[dict[str, Any]]:
    with get_db(db_path) as conn:
        cur = conn.execute(
            """
            SELECT id, strategy_id, symbol, timeframe, params_json, metrics_json, created_at
            FROM backtest_runs
            WHERE (? IS NULL OR id < ?)
            ORDER BY id DESC
            LIMIT ?
            """,
            (before_id, before_id, limit),
        )
        return [
            {
                "id": int(r["id"]),
                "strategy_id": r["strategy_id"],
                "symbol": r["symbol"],
                "timeframe": r["timeframe"],
                "params": json.loads(r["params_json"]),
                "metrics": json.loads(r["metrics_json"]),
                "created_at": r["created_at"],
            }
            for r in cur.fetchall()
        ]


def delete_backtest_run(run_id: int, db_path: Path = DB_PATH) -> None:
    with get_db(db_path) as conn:
        conn.execute("DELETE FROM backtest_runs WHERE id = ?", (int(run_id),))


def get_backtest_run(run_id: int, db_path: Path = DB_PATH) -> dict[str, Any] | None:
    with get_db(db_path) as conn:
        row = conn.execute("SELECT * FROM backtest_runs WHERE id = ?", (int(run_id),)).fetchone()
    if row is None:
        return None
    return {"id": int(row["id"]), "strategy_id": row["strategy_id"], "symbol": row["symbol"],
            "timeframe": row["timeframe"], "params": json.loads(row["params_json"]),
            "metrics": json.loads(row["metrics_json"]), "created_at": row["created_at"]}


def get_best_runs_by_strategy(db_path: Path = DB_PATH, *, components: dict[str, str] | None = None,
                              scripts: dict[str, str] | None = None,
                              environment: dict[str, Any] | None = None,
                              script_tree: dict[str, str] | None = None) -> dict[str, dict[str, Any]]:
    """Return best recorded algo_score and params per strategy_id from SQLite."""
    best: dict[str, dict[str, Any]] = {}
    with get_db(db_path) as conn:
        cur = conn.execute(
            "SELECT strategy_id, symbol, timeframe, params_json, metrics_json FROM backtest_runs ORDER BY id DESC"
        )
        for r in cur.fetchall():
            sid = r["strategy_id"]
            try:
                metrics = json.loads(r["metrics_json"])
                params = json.loads(r["params_json"])
            except Exception:
                continue
            provenance = params.get("_v2")
            if not isinstance(provenance, dict) or components is None or scripts is None or environment is None or script_tree is None:
                continue
            if (provenance.get("components") != components or provenance.get("script") != scripts.get(sid)
                    or provenance.get("environment") != environment):
                continue
            if provenance.get("script_tree") != script_tree:
                continue
            params.pop("_v2")
            params.pop("_original", None)
            params.pop("_migration_key", None)
            score = metrics.get("algo_score")
            if score is None:
                # Fallback computation for older runs
                sh = max(0.0, min(1.0, float(metrics.get("sharpe_ratio", 0.0)) / 2.0)) * 30.0
                pf = max(0.0, min(1.0, (min(float(metrics.get("profit_factor", 0.0)), 5.0) - 0.8) / 2.2)) * 25.0
                dd = max(0.0, min(1.0, 1.0 - float(metrics.get("max_drawdown_pct", 100.0)) / 100.0)) * 25.0
                nt = max(0.0, min(1.0, float(metrics.get("total_trades", 0)) / 50.0)) * 20.0
                score = int(round(sh + pf + dd + nt))
            else:
                score = int(score)

            if sid not in best or score > best[sid]["best_score"]:
                best[sid] = {
                    "best_score": score,
                    "best_params": params,
                    "best_context": f"{r['symbol']} {r['timeframe']}",
                }
    return best
