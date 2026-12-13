import React, { useEffect, useMemo, useRef, useState } from 'react';
import { AreaSeries, ColorType, createChart, type Time } from 'lightweight-charts';
import { Play, Settings, X } from 'lucide-react';
import type { BacktestResult, BacktestTrade, ScriptMeta } from '../types';
import { IndicatorSettingsDialog } from './IndicatorSettingsDialog';

interface BacktestPanelProps {
  theme: 'dark' | 'light';
  strategies: ScriptMeta[];
  symbol: string;
  timeframe: string;
  result: BacktestResult | null;
  running: boolean;
  error: string | null;
  onRun: (params: {
    strategy_id: string;
    inputs: Record<string, any>;
    initial_capital: number;
    position_size_mode: string;
    position_size_value: number;
    fee_pct: number;
    slippage_pct: number;
    fill_on: string;
    allow_short: boolean;
    stop_loss_pct: number | null;
    take_profit_pct: number | null;
    trailing_stop_pct: number | null;
  }) => void;
  onClose: () => void;
}

type SortKey = keyof Pick<
  BacktestTrade,
  'id' | 'side' | 'entry_time' | 'exit_time' | 'entry_price' | 'exit_price' | 'pnl' | 'pnl_pct' | 'bars_held' | 'exit_reason'
>;

export const BacktestPanel: React.FC<BacktestPanelProps> = ({
  theme,
  strategies,
  symbol,
  timeframe,
  result,
  running,
  error,
  onRun,
  onClose,
}) => {
  const [selectedId, setSelectedId] = useState<string>(strategies[0]?.id || 'artemis_strategy');
  const [strategyInputs, setStrategyInputs] = useState<Record<string, any>>({});
  const [settingsOpen, setSettingsOpen] = useState(false);

  const [capital, setCapital] = useState(10000);
  const [sizeMode, setSizeMode] = useState<'percent' | 'fixed'>('percent');
  const [sizeValue, setSizeValue] = useState(100);
  const [feePct, setFeePct] = useState(0.1);
  const [slippagePct, setSlippagePct] = useState(0.05);
  const [fillOn, setFillOn] = useState<'next_open' | 'close'>('next_open');
  const [allowShort, setAllowShort] = useState(true);
  const [slPct, setSlPct] = useState<string>('');
  const [tpPct, setTpPct] = useState<string>('');
  const [trailPct, setTrailPct] = useState<string>('');

  const [tab, setTab] = useState<'overview' | 'trades'>('overview');
  const [sortCol, setSortCol] = useState<SortKey>('id');
  const [sortDir, setSortDir] = useState<'ascending' | 'descending'>('descending');
  const [sortAnnouncement, setSortAnnouncement] = useState('');

  const equityContainerRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (strategies.length > 0 && !strategies.some((s) => s.id === selectedId)) {
      setSelectedId(strategies[0].id);
    }
  }, [strategies, selectedId]);

  const currentStrategy = useMemo(
    () => strategies.find((s) => s.id === selectedId),
    [strategies, selectedId]
  );

  // Render mini equity curve chart
  useEffect(() => {
    if (tab !== 'overview' || !result || !equityContainerRef.current) return;
    const container = equityContainerRef.current;
    const chart = createChart(container, {
      layout: {
        background: { type: ColorType.Solid, color: theme === 'dark' ? '#181c27' : '#f8f9fd' },
        textColor: theme === 'dark' ? '#9598a1' : '#4a4e5a',
        fontSize: 10,
        attributionLogo: false,
      },
      grid: {
        vertLines: { color: theme === 'dark' ? 'rgba(42, 46, 57, 0.35)' : 'rgba(224, 227, 235, 0.7)' },
        horzLines: { color: theme === 'dark' ? 'rgba(42, 46, 57, 0.35)' : 'rgba(224, 227, 235, 0.7)' },
      },
      rightPriceScale: { borderColor: theme === 'dark' ? '#2a2e39' : '#e0e3eb' },
      timeScale: { borderColor: theme === 'dark' ? '#2a2e39' : '#e0e3eb', timeVisible: true },
      autoSize: true,
    });

    const isPositive = result.metrics.net_profit >= 0;
    const area = chart.addSeries(AreaSeries, {
      lineColor: isPositive ? '#26a69a' : '#ef5350',
      topColor: isPositive ? 'rgba(38,166,154,0.32)' : 'rgba(239,83,80,0.32)',
      bottomColor: 'rgba(19,23,34,0.02)',
      lineWidth: 2,
    });
    area.setData(
      result.equity_curve.map((pt) => ({
        time: pt.time as Time,
        value: pt.equity,
      }))
    );
    chart.timeScale().fitContent();
    return () => chart.remove();
  }, [result, tab, theme]);

  const handleSort = (col: SortKey, label: string) => {
    const nextDir = sortCol === col && sortDir === 'ascending' ? 'descending' : 'ascending';
    setSortCol(col);
    setSortDir(nextDir);
    setSortAnnouncement(`Trié par ${label}, ${nextDir === 'ascending' ? 'croissant' : 'décroissant'}`);
  };

  const sortedTrades = useMemo(() => {
    if (!result) return [];
    const copy = [...result.trades];
    const factor = sortDir === 'ascending' ? 1 : -1;
    const collator = new Intl.Collator(undefined, { numeric: true, sensitivity: 'base' });
    copy.sort((a, b) => {
      const va = a[sortCol];
      const vb = b[sortCol];
      if (typeof va === 'number' && typeof vb === 'number') return factor * (va - vb);
      return factor * collator.compare(String(va), String(vb));
    });
    return copy;
  }, [result, sortCol, sortDir]);

  const triggerRun = () => {
    onRun({
      strategy_id: selectedId,
      inputs: strategyInputs,
      initial_capital: capital,
      position_size_mode: sizeMode,
      position_size_value: sizeValue,
      fee_pct: feePct,
      slippage_pct: slippagePct,
      fill_on: fillOn,
      allow_short: allowShort,
      stop_loss_pct: slPct ? parseFloat(slPct) : null,
      take_profit_pct: tpPct ? parseFloat(tpPct) : null,
      trailing_stop_pct: trailPct ? parseFloat(trailPct) : null,
    });
  };

  const fmtDate = (ts: number) =>
    new Date(ts * 1000).toLocaleString('fr-FR', {
      month: '2-digit',
      day: '2-digit',
      hour: '2-digit',
      minute: '2-digit',
    });

  return (
    <section className="backtest-drawer" aria-label="Testeur de stratégie">
      <div className="bt-header">
        <strong style={{ fontSize: 12 }}>BACKTESTER</strong>
        <select
          className="tv-select"
          value={selectedId}
          onChange={(e) => {
            setSelectedId(e.target.value);
            setStrategyInputs({});
          }}
        >
          {strategies.map((s) => (
            <option key={s.id} value={s.id}>
              {s.name}
            </option>
          ))}
        </select>

        <button type="button" className="tb-btn" onClick={() => setSettingsOpen(true)} title="Paramètres de la stratégie">
          <Settings size={14} />
          <span>Inputs</span>
        </button>

        <label style={{ display: 'inline-flex', alignItems: 'center', gap: 4, fontSize: 11 }}>
          Capital
          <input
            type="number"
            className="tv-input"
            style={{ width: 74 }}
            value={capital}
            onChange={(e) => setCapital(Number(e.target.value) || 1000)}
          />
        </label>

        <label style={{ display: 'inline-flex', alignItems: 'center', gap: 4, fontSize: 11 }}>
          Fill
          <select className="tv-select" value={fillOn} onChange={(e) => setFillOn(e.target.value as any)}>
            <option value="next_open">t+1 Open</option>
            <option value="close">t Close</option>
          </select>
        </label>

        <label style={{ display: 'inline-flex', alignItems: 'center', gap: 4, fontSize: 11 }}>
          SL%
          <input
            type="number"
            className="tv-input"
            style={{ width: 52 }}
            placeholder="off"
            step="0.5"
            value={slPct}
            onChange={(e) => setSlPct(e.target.value)}
          />
        </label>

        <label style={{ display: 'inline-flex', alignItems: 'center', gap: 4, fontSize: 11 }}>
          TP%
          <input
            type="number"
            className="tv-input"
            style={{ width: 52 }}
            placeholder="off"
            step="0.5"
            value={tpPct}
            onChange={(e) => setTpPct(e.target.value)}
          />
        </label>

        <label style={{ display: 'inline-flex', alignItems: 'center', gap: 4, fontSize: 11 }}>
          Frais%
          <input
            type="number"
            className="tv-input"
            style={{ width: 52 }}
            step="0.02"
            value={feePct}
            onChange={(e) => setFeePct(Number(e.target.value) || 0)}
          />
        </label>

        <label style={{ display: 'inline-flex', alignItems: 'center', gap: 4, fontSize: 11 }}>
          <input type="checkbox" checked={allowShort} onChange={(e) => setAllowShort(e.target.checked)} />
          Short
        </label>

        <button type="button" className="tb-btn primary" onClick={triggerRun} disabled={running}>
          <Play size={13} />
          <span>{running ? 'Calcul...' : `Lancer (${symbol} ${timeframe})`}</span>
        </button>

        <div style={{ flex: 1 }} />

        <div className="bt-tabs">
          <button
            type="button"
            className={`bt-tab ${tab === 'overview' ? 'active' : ''}`}
            onClick={() => setTab('overview')}
          >
            Résumé & Courbe
          </button>
          <button
            type="button"
            className={`bt-tab ${tab === 'trades' ? 'active' : ''}`}
            onClick={() => setTab('trades')}
          >
            Trades ({result?.trades.length ?? 0})
          </button>
        </div>

        <button type="button" className="tb-btn" onClick={onClose} aria-label="Fermer le backtester">
          <X size={15} />
        </button>
      </div>

      <div className="bt-body">
        {error && <div style={{ color: 'var(--bear)', padding: 8 }}>{error}</div>}
        {!result && !running && !error && (
          <div style={{ color: 'var(--text-muted)', padding: 12 }}>
            Clique sur <b>Lancer</b> pour exécuter le backtest bar-by-bar sur <b>{symbol} ({timeframe})</b> et afficher les entrées/sorties sur le graphique.
            <div style={{ marginTop: 8, display: 'flex', gap: 14, flexWrap: 'wrap', fontSize: 11 }}>
              <label>
                Taille :{' '}
                <select className="tv-select" value={sizeMode} onChange={(e) => setSizeMode(e.target.value as any)}>
                  <option value="percent">% du capital</option>
                  <option value="fixed">Montant fixe</option>
                </select>{' '}
                <input
                  type="number"
                  className="tv-input"
                  style={{ width: 65 }}
                  value={sizeValue}
                  onChange={(e) => setSizeValue(Number(e.target.value) || 100)}
                />
              </label>
              <label>
                Slippage % :{' '}
                <input
                  type="number"
                  className="tv-input"
                  style={{ width: 55 }}
                  step="0.01"
                  value={slippagePct}
                  onChange={(e) => setSlippagePct(Number(e.target.value) || 0)}
                />
              </label>
              <label>
                Trailing SL % :{' '}
                <input
                  type="number"
                  className="tv-input"
                  style={{ width: 55 }}
                  placeholder="off"
                  step="0.5"
                  value={trailPct}
                  onChange={(e) => setTrailPct(e.target.value)}
                />
              </label>
            </div>
          </div>
        )}

        {result && tab === 'overview' && (
          <>
            <div className="metrics-grid">
              <MetricCard
                label="Profit Net"
                value={`${result.metrics.net_profit >= 0 ? '+' : ''}${result.metrics.net_profit.toFixed(2)} (${result.metrics.net_profit_pct >= 0 ? '+' : ''}${result.metrics.net_profit_pct.toFixed(2)}%)`}
                color={result.metrics.net_profit >= 0 ? 'var(--bull)' : 'var(--bear)'}
              />
              <MetricCard
                label="Win Rate"
                value={`${result.metrics.win_rate_pct.toFixed(1)}% (${result.metrics.winning_trades}/${result.metrics.total_trades})`}
              />
              <MetricCard label="Profit Factor" value={result.metrics.profit_factor.toFixed(2)} />
              <MetricCard
                label="Max Drawdown"
                value={`-${result.metrics.max_drawdown_pct.toFixed(2)}%`}
                color="var(--bear)"
              />
              <MetricCard label="Sharpe Ratio" value={result.metrics.sharpe_ratio.toFixed(2)} />
              <MetricCard
                label="Buy & Hold"
                value={`${result.metrics.buy_and_hold_pct >= 0 ? '+' : ''}${result.metrics.buy_and_hold_pct.toFixed(2)}%`}
              />
              <MetricCard label="Frais totaux" value={result.metrics.total_fees.toFixed(2)} />
            </div>

            <div
              ref={equityContainerRef}
              style={{
                width: '100%',
                height: 140,
                border: '1px solid var(--border)',
                borderRadius: 6,
                overflow: 'hidden',
              }}
            />
          </>
        )}

        {result && tab === 'trades' && (
          <>
            <div role="status" className="sr-only">
              {sortAnnouncement}
            </div>
            <div
              className="table-scroll-region"
              role="region"
              aria-labelledby="trades-table-caption"
              tabIndex={0}
            >
              <table className="tv-table">
                <caption id="trades-table-caption">Historique des trades du backtest</caption>
                <thead>
                  <tr>
                    {(
                      [
                        ['id', '#'],
                        ['side', 'Sens'],
                        ['entry_time', 'Entrée'],
                        ['exit_time', 'Sortie'],
                        ['entry_price', 'Prix Entrée'],
                        ['exit_price', 'Prix Sortie'],
                        ['pnl', 'PnL Net'],
                        ['pnl_pct', 'PnL %'],
                        ['bars_held', 'Barres'],
                        ['exit_reason', 'Raison'],
                      ] as [SortKey, string][]
                    ).map(([key, label]) => (
                      <th
                        key={key}
                        scope="col"
                        aria-sort={sortCol === key ? sortDir : undefined}
                      >
                        <button
                          type="button"
                          aria-description="Sortable"
                          onClick={() => handleSort(key, label)}
                        >
                          <span>{label}</span>
                          <span className="sort-arrow" aria-hidden="true" />
                        </button>
                      </th>
                    ))}
                  </tr>
                </thead>
                <tbody>
                  {sortedTrades.map((t) => (
                    <tr key={t.id}>
                      <td>{t.id}</td>
                      <td style={{ color: t.side === 'LONG' ? 'var(--bull)' : 'var(--warn)', fontWeight: 600 }}>
                        {t.side}
                      </td>
                      <td>{fmtDate(t.entry_time)}</td>
                      <td>{fmtDate(t.exit_time)}</td>
                      <td>{t.entry_price.toFixed(2)}</td>
                      <td>{t.exit_price.toFixed(2)}</td>
                      <td style={{ color: t.pnl >= 0 ? 'var(--bull)' : 'var(--bear)', fontWeight: 600 }}>
                        {t.pnl >= 0 ? '+' : ''}
                        {t.pnl.toFixed(2)}
                      </td>
                      <td style={{ color: t.pnl_pct >= 0 ? 'var(--bull)' : 'var(--bear)' }}>
                        {t.pnl_pct >= 0 ? '+' : ''}
                        {t.pnl_pct.toFixed(2)}%
                      </td>
                      <td>{t.bars_held}</td>
                      <td>{t.exit_reason}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </>
        )}
      </div>

      {currentStrategy && (
        <IndicatorSettingsDialog
          open={settingsOpen}
          title={currentStrategy.name}
          schema={currentStrategy.inputs}
          values={strategyInputs}
          onApply={(next) => setStrategyInputs(next)}
          onClose={() => setSettingsOpen(false)}
        />
      )}
    </section>
  );
};

const MetricCard: React.FC<{ label: string; value: string; color?: string }> = ({ label, value, color }) => (
  <div className="metric-card">
    <div className="metric-label">{label}</div>
    <div className="metric-value" style={{ color }}>
      {value}
    </div>
  </div>
);
