import React, { useEffect, useMemo, useRef, useState } from 'react';
import { AreaSeries, ColorType, createChart, type Time } from 'lightweight-charts';
import {
  Activity,
  ArrowLeft,
  Bot,
  Crosshair,
  FlaskConical,
  GitCompare,
  Landmark,
  Play,
  Radar,
  Save,
  Settings,
  Sliders,
  Sparkles,
  Trash2,
  Zap,
} from 'lucide-react';
import { api } from '../api';
import type {
  BacktestMetrics,
  BacktestResult,
  LabRun,
  OptimizeResponse,
  ScriptMeta,
} from '../types';
import { IndicatorSettingsDialog } from './IndicatorSettingsDialog';
import { ScriptPickerDrawer } from './ScriptPickerDrawer';

type LabTab = 'wizard' | 'edge' | 'scanner' | 'backtest' | 'optimizer' | 'discover' | 'matrix' | 'comparator' | 'ai';

interface LabWorkspaceProps {
  theme: 'dark' | 'light';
  symbol: string;
  provider: string;
  timeframe: string;
  strategies: ScriptMeta[];
  lastResult: BacktestResult | null;
  onResultChange: (res: BacktestResult | null) => void;
  onStrategiesUpdated: (strategies: ScriptMeta[]) => void;
  onSelectSymbolFromLab?: (sym: string, prov: string, displayName: string) => void;
  onBackToChart: () => void;
}

export const LabWorkspace: React.FC<LabWorkspaceProps> = ({
  theme,
  symbol,
  provider,
  timeframe,
  strategies,
  lastResult,
  onResultChange,
  onStrategiesUpdated,
  onSelectSymbolFromLab,
  onBackToChart,
}) => {
  const [tab, setTab] = useState<LabTab>('wizard');
  const [wizardRunning, setWizardRunning] = useState(false);
  const [wizardJobId, setWizardJobId] = useState<string | null>(null);
  const [wizardProgress, setWizardProgress] = useState<{ pct: number; done: number; total: number; message: string } | null>(null);
  const [wizardMode, setWizardMode] = useState<'long_only' | 'short_only' | 'both'>('long_only');
  const [wizardProfile, setWizardProfile] = useState<'auto' | 'investisseur' | 'swing' | 'actif'>('auto');
  const [wizardCrossAssets, setWizardCrossAssets] = useState(true);

  const applyWizardProfile = (p: 'auto' | 'investisseur' | 'swing' | 'actif') => {
    setWizardProfile(p);
    if (p === 'investisseur') {
      setWizardMode('long_only');
      setDiscMinTrades(15);
      setDiscMaxDd(55);
    } else if (p === 'swing') {
      setDiscMinTrades(30);
      setDiscMaxDd(65);
    } else if (p === 'actif') {
      setDiscMinTrades(50);
      setDiscMaxDd(75);
    } else {
      setDiscMinTrades(50);
      setDiscMaxDd(75);
    }
  };
  const [lockedEntry, setLockedEntry] = useState<string>('auto');
  const [lockedFilter, setLockedFilter] = useState<string>('auto');
  const [lockedExit, setLockedExit] = useState<string>('auto');
  const [lockedRisk, setLockedRisk] = useState<string>('auto');
  const [wizardHtfTf, setWizardHtfTf] = useState<string>('auto');
  const [lockedHtfFilter, setLockedHtfFilter] = useState<string>('auto');
  const [reserve,setReserve] = useState(20);
  const [training,setTraining] = useState(60);
  const [wizardRes, setWizardRes] = useState<any | null>(null);
  const [wizardMsg, setWizardMsg] = useState<string | null>(null);

  const wizardOverrideCount =
    (lockedEntry !== 'auto' ? 1 : 0) +
    (lockedFilter !== 'auto' ? 1 : 0) +
    (lockedExit !== 'auto' ? 1 : 0) +
    (lockedRisk !== 'auto' ? 1 : 0) +
    (wizardHtfTf !== 'auto' ? 1 : 0) +
    (lockedHtfFilter !== 'auto' ? 1 : 0);
  const isWizardSemiAuto = wizardOverrideCount > 0;

  const resetWizardFullAuto = () => {
    setLockedEntry('auto');
    setLockedFilter('auto');
    setLockedExit('auto');
    setLockedRisk('auto');
    setWizardHtfTf('auto');
    setLockedHtfFilter('auto');
  };
  const [strategyId, setStrategyId] = useState<string>(strategies[0]?.id || 'artemis_strategy');
  const [strategyInputs, setStrategyInputs] = useState<Record<string, any>>({});
  const [settingsOpen, setSettingsOpen] = useState(false);
  const [strategyDrawerOpen, setStrategyDrawerOpen] = useState(false);

  // Backtest config
  const [capital, setCapital] = useState(10000);
  const [feePct, setFeePct] = useState(0.1);
  const [slippagePct, setSlippagePct] = useState(0.05);
  const [fillOn, setFillOn] = useState<'next_open' | 'close'>('close');
  const [allowShort, setAllowShort] = useState(true);
  const [slPct, setSlPct] = useState('');
  const [tpPct, setTpPct] = useState('');
  const [trailingPct, setTrailingPct] = useState('');
  const [atrSlMult, setAtrSlMult] = useState('');
  const [atrTpMult, setAtrTpMult] = useState('');
  const [riskPct, setRiskPct] = useState('');
  const [manualHtfTf, setManualHtfTf] = useState<string>('auto');
  const [manualHtfFilter, setManualHtfFilter] = useState<string>('none');
  const [trainPct, setTrainPct] = useState(70);

  const manualRiskOverrides =
    (slPct ? 1 : 0) +
    (tpPct ? 1 : 0) +
    (trailingPct ? 1 : 0) +
    (atrSlMult ? 1 : 0) +
    (atrTpMult ? 1 : 0) +
    (riskPct ? 1 : 0) +
    (manualHtfFilter !== 'none' ? 1 : 0);
  const resetManualRiskAuto = () => {
    setSlPct('');
    setTpPct('');
    setTrailingPct('');
    setAtrSlMult('');
    setAtrTpMult('');
    setRiskPct('');
    setManualHtfTf('auto');
    setManualHtfFilter('none');
  };

  // Scanner state
  const [scanMode, setScanMode] = useState('artemis');
  const [scanTf, setScanTf] = useState(timeframe);
  const [scanRunning, setScanRunning] = useState(false);
  const [scanRes, setScanRes] = useState<any | null>(null);

  // Edge Profiler state
  const [edgeHtfTf, setEdgeHtfTf] = useState('auto');
  const [edgeHtfFilter, setEdgeHtfFilter] = useState('htf_alf');
  const [edgeArchFilter, setEdgeArchFilter] = useState<string>('all');
  const [edgeSigOnly, setEdgeSigOnly] = useState(false);
  const [edgeRunning, setEdgeRunning] = useState(false);
  const [edgeRes, setEdgeRes] = useState<any | null>(null);
  const [running, setRunning] = useState(false);
  const [error, setError] = useState<string | null>(null);

  // Optimizer state
  const [optRanges, setOptRanges] = useState<Record<string, { enabled: boolean; min: number; max: number; step: number }>>({});
  const [rankBy, setRankBy] = useState<'sharpe_ratio' | 'profit_factor' | 'net_profit_pct' | 'win_rate_pct'>('sharpe_ratio');
  const [optRunning, setOptRunning] = useState(false);
  const [optResult, setOptResult] = useState<OptimizeResponse | null>(null);

  // Comparator state
  const [runs, setRuns] = useState<LabRun[]>([]);

  // Auto-Discovery state
  const [discMinTrades, setDiscMinTrades] = useState(50);
  const [discMinSharpe, setDiscMinSharpe] = useState(0.2);
  const [discMinPf, setDiscMinPf] = useState(1.2);
  const [discMaxDd, setDiscMaxDd] = useState(75);
  const [discRunning, setDiscRunning] = useState(false);
  const [discResult, setDiscResult] = useState<any | null>(null);
  const [discMsg, setDiscMsg] = useState<string | null>(null);

  // Multi-TF, Walk-Forward, Monte Carlo, Multi-Asset Matrix
  const [multiTfRes, setMultiTfRes] = useState<any[] | null>(null);
  const [wfRes, setWfRes] = useState<{ folds: any[]; avg_oos_sharpe: number; avg_oos_profit_pct: number } | null>(null);
  const [mcRes, setMcRes] = useState<any | null>(null);
  const [matrixRes, setMatrixRes] = useState<any[] | null>(null);
  const [extraLoading, setExtraLoading] = useState(false);
  const [optMsg, setOptMsg] = useState<string | null>(null);

  // AI state (Ollama local)
  const [aiStatus, setAiStatus] = useState<{ online: boolean; url: string; models: string[] } | null>(null);
  const [aiModel, setAiModel] = useState('');
  const [aiPrompt, setAiPrompt] = useState('');
  const [aiReply, setAiReply] = useState('');
  const [aiCode, setAiCode] = useState('');
  const [aiFilename, setAiFilename] = useState('ai_strategy');
  const [aiLoading, setAiLoading] = useState(false);
  const [aiMsg, setAiMsg] = useState<string | null>(null);

  const equityRef = useRef<HTMLDivElement>(null);

  const currentStrategy = useMemo(
    () => strategies.find((s) => s.id === strategyId),
    [strategies, strategyId]
  );

  // Sync numeric parameter defaults for Optimizer whenever strategy changes
  useEffect(() => {
    if (!currentStrategy) return;
    const next: Record<string, { enabled: boolean; min: number; max: number; step: number }> = {};
    for (const inp of currentStrategy.inputs) {
      if (inp.type === 'int' || inp.type === 'float') {
        const def = Number(inp.default) || 10;
        const step = inp.type === 'int' ? Math.max(1, Math.round(def * 0.25)) : Number((inp.step || 0.5).toFixed(2));
        next[inp.key] = {
          enabled: false,
          min: Math.max(Number(inp.min ?? 1), def - step * 2),
          max: Math.min(Number(inp.max ?? 500), def + step * 2),
          step,
        };
      }
    }
    setOptRanges(next);
  }, [currentStrategy]);

  // Load saved runs when switching to Comparator
  useEffect(() => {
    if (tab === 'comparator') {
      api.listLabRuns(100).then((r) => setRuns(r.runs)).catch(() => setRuns([]));
    } else if (tab === 'ai') {
      api.getAiStatus().then((st) => {
        setAiStatus(st);
        if (st.models.length > 0 && !aiModel) setAiModel(st.models[0]);
      }).catch(() => setAiStatus({ online: false, url: 'http://127.0.0.1:11434', models: [] }));
    }
  }, [tab, aiModel]);

  // Equity curve chart
  useEffect(() => {
    if (tab !== 'backtest' || !lastResult || !equityRef.current) return;
    const chart = createChart(equityRef.current, {
      layout: {
        background: { type: ColorType.Solid, color: theme === 'dark' ? '#131722' : '#ffffff' },
        textColor: theme === 'dark' ? '#9598a1' : '#4a4e5a',
        fontSize: 11,
        attributionLogo: false,
      },
      grid: {
        vertLines: { color: theme === 'dark' ? 'rgba(42,46,57,0.35)' : 'rgba(224,227,235,0.7)' },
        horzLines: { color: theme === 'dark' ? 'rgba(42,46,57,0.35)' : 'rgba(224,227,235,0.7)' },
      },
      rightPriceScale: { borderColor: theme === 'dark' ? '#2a2e39' : '#e0e3eb' },
      timeScale: { borderColor: theme === 'dark' ? '#2a2e39' : '#e0e3eb', timeVisible: true },
      autoSize: true,
    });
    const isPos = lastResult.metrics.net_profit >= 0;
    const area = chart.addSeries(AreaSeries, {
      lineColor: isPos ? '#26a69a' : '#ef5350',
      topColor: isPos ? 'rgba(38,166,154,0.30)' : 'rgba(239,83,80,0.30)',
      bottomColor: 'rgba(19,23,34,0.02)',
      lineWidth: 2,
    });
    area.setData(lastResult.equity_curve.map((e) => ({ time: e.time as Time, value: e.equity })));
    chart.timeScale().fitContent();
    return () => chart.remove();
  }, [lastResult, tab, theme]);

  const runBacktest = async () => {
    setRunning(true);
    setError(null);
    try {
      const res = await api.runBacktest({
        strategy_id: strategyId,
        symbol,
        provider,
        timeframe,
        limit: 0,
        inputs: strategyInputs,
        initial_capital: capital,
        position_size_mode: 'percent',
        position_size_value: 100,
        fee_pct: feePct,
        slippage_pct: slippagePct,
        fill_on: fillOn,
        allow_short: allowShort,
        stop_loss_pct: slPct ? parseFloat(slPct) : null,
        take_profit_pct: tpPct ? parseFloat(tpPct) : null,
        trailing_stop_pct: trailingPct ? parseFloat(trailingPct) : null,
        atr_sl_mult: atrSlMult ? parseFloat(atrSlMult) : null,
        atr_tp_mult: atrTpMult ? parseFloat(atrTpMult) : null,
        risk_per_trade_pct: riskPct ? parseFloat(riskPct) : null,
        htf_tf: manualHtfFilter !== 'none' ? manualHtfTf : null,
        htf_filter: manualHtfFilter !== 'none' ? manualHtfFilter : null,
        train_pct: trainPct,
        save_run: true,
      });
      onResultChange(res);
    } catch (err: any) {
      setError(err?.message || 'Erreur backtest');
    } finally {
      setRunning(false);
    }
  };

  const runOptimize = async () => {
    const activeRanges: Record<string, { min: number; max: number; step: number }> = {};
    for (const [k, v] of Object.entries(optRanges)) {
      if (v.enabled) activeRanges[k] = { min: v.min, max: v.max, step: v.step };
    }
    // Full Auto fallback: if nothing manually checked, automatically sweep the first 2 numeric inputs
    if (Object.keys(activeRanges).length === 0) {
      const entries = Object.entries(optRanges).slice(0, 2);
      for (const [k, v] of entries) {
        activeRanges[k] = { min: v.min, max: v.max, step: v.step };
      }
    }
    if (Object.keys(activeRanges).length === 0) {
      setError('Cette stratégie ne possède aucun paramètre numérique optimisable.');
      return;
    }
    setOptRunning(true);
    setError(null);
    try {
      const res = await api.optimizeStrategy({
        strategy_id: strategyId,
        symbol,
        provider,
        timeframe,
        limit: 0,
        base_inputs: strategyInputs,
        param_ranges: activeRanges,
        initial_capital: capital,
        fee_pct: feePct,
        slippage_pct: slippagePct,
        fill_on: fillOn,
        allow_short: allowShort,
        stop_loss_pct: slPct ? parseFloat(slPct) : null,
        take_profit_pct: tpPct ? parseFloat(tpPct) : null,
        trailing_stop_pct: trailingPct ? parseFloat(trailingPct) : null,
        atr_sl_mult: atrSlMult ? parseFloat(atrSlMult) : null,
        atr_tp_mult: atrTpMult ? parseFloat(atrTpMult) : null,
        risk_per_trade_pct: riskPct ? parseFloat(riskPct) : null,
        train_pct: trainPct,
        rank_by: rankBy,
        max_combos: 60,
      });
      setOptResult(res);
    } catch (err: any) {
      setError(err?.message || 'Erreur optimisation');
    } finally {
      setOptRunning(false);
    }
  };

  return (
    <div
      style={{
        flex: 1,
        display: 'flex',
        flexDirection: 'column',
        minHeight: 0,
        background: 'var(--bg-app)',
        overflow: 'hidden',
      }}
    >
      {/* Lab Header */}
      <div
        style={{
          display: 'flex',
          alignItems: 'center',
          gap: 10,
          padding: '10px 16px',
          background: 'var(--bg-panel)',
          borderBottom: '1px solid var(--border)',
          flexWrap: 'wrap',
        }}
      >
        <button type="button" className="tb-btn" onClick={onBackToChart}>
          <ArrowLeft size={15} />
          <span>Retour au graphique</span>
        </button>

        <div className="topbar-divider" />

        <strong style={{ fontSize: 14, display: 'inline-flex', alignItems: 'center', gap: 6 }}>
          <FlaskConical size={16} color="#7ea6ff" />
          LABO · {symbol} ({timeframe})
        </strong>

        <div style={{ display: 'flex', gap: 4, marginLeft: 12 }}>
          {(
            [
              ['wizard', 'Wizard Auto', <Sparkles size={14} key="wiz" />, 'Pipeline automatique 1-clic : teste toutes les permutations (IS/OOS), valide le Top 3 en Multi-Timeframe (1d/4h/1h) et lance un Monte Carlo (500x) sur le champion.'],
              ['edge', 'Edge Profiler', <Crosshair size={14} key="edge" />, 'Mesure en 2 secondes l’edge statistique pur (+3/+5/+10/+20 barres, t-stat) de 30+ signaux (Pullback, Breakout, Divergences précoces, Artemis, Fisher, Murrey) séparés en HTF Bull vs HTF Bear, et classe les meilleurs détecteurs de tendance HTF.'],
              ['scanner', 'Scanner', <Radar size={14} key="scan" />, 'Scanne toute ta watchlist sur Artemis Momentum ou sur n’importe quelle stratégie pour repérer immédiatement les signaux actifs.'],
              ['backtest', 'Labo Manuel', <FlaskConical size={14} key="man" />, 'Accès complet à tous les outils manuels : Backtest (IS/OOS), Optimiseur, Explorateur Auto et Matrice Multi-Actifs.'],
              ['comparator', 'Comparateur', <GitCompare size={14} key="cmp" />, 'Compare côte à côte tous tes backtests sauvegardés en base SQLite (Profit, Winrate, Profit Factor, MaxDD, Sharpe).'],
              ['ai', 'IA (Ollama)', <Bot size={14} key="ai" />, 'Connecte un LLM local via Ollama pour concevoir, analyser ou générer de nouvelles stratégies Python (en attente pour plus tard).'],
            ] as [LabTab, string, React.ReactNode, string][]
          ).map(([id, label, icon, tip]) => {
            const isManualActive =
              id === 'backtest' && ['backtest', 'optimizer', 'discover', 'matrix'].includes(tab);
            const active = tab === id || isManualActive;
            return (
              <button
                key={id}
                type="button"
                title={tip}
                className={`tb-btn ${active ? 'active' : ''}`}
                onClick={() => {
                  setTab(id);
                  setError(null);
                }}
              >
                {icon}
                <span>{label}</span>
              </button>
            );
          })}
        </div>
      </div>

      {/* Sub-tabs inside Labo Manuel */}
      {['backtest', 'optimizer', 'discover', 'matrix'].includes(tab) && (
        <div
          style={{
            display: 'flex',
            alignItems: 'center',
            gap: 6,
            padding: '6px 16px',
            background: 'var(--bg-panel)',
            borderBottom: '1px solid var(--border)',
          }}
        >
          {(
            [
              ['backtest', 'Backtest (IS/OOS)', <FlaskConical size={13} key="bt" />],
              ['optimizer', 'Optimiseur', <Sliders size={13} key="opt" />],
              ['discover', 'Explorateur Auto', <Sparkles size={13} key="disc" />],
              ['matrix', 'Matrice Multi-Actifs', <GitCompare size={13} key="mtx" />],
            ] as [LabTab, string, React.ReactNode][]
          ).map(([id, label, icon]) => (
            <button
              key={id}
              type="button"
              className={`bt-tab ${tab === id ? 'active' : ''}`}
              style={{ display: 'inline-flex', alignItems: 'center', gap: 5 }}
              onClick={() => {
                setTab(id);
                setError(null);
              }}
            >
              {icon}
              <span>{label}</span>
            </button>
          ))}
        </div>
      )}

      {/* Common Strategy Bar (for Backtest, Optimizer & Matrix) */}
      {(tab === 'backtest' || tab === 'optimizer' || tab === 'matrix') && (
        <div
          style={{
            display: 'flex',
            alignItems: 'center',
            gap: 10,
            padding: '8px 16px',
            background: 'var(--bg-elevated)',
            borderBottom: '1px solid var(--border)',
            flexWrap: 'wrap',
            fontSize: 12,
          }}
        >
          <button
            type="button"
            className="tb-btn"
            style={{
              background: 'rgba(41, 98, 255, 0.14)',
              border: '1px solid rgba(41, 98, 255, 0.45)',
              color: '#7ea6ff',
              fontWeight: 600,
              padding: '5px 12px',
              borderRadius: 6,
            }}
            title="Ouvrir la bibliothèque de stratégies"
            onClick={() => setStrategyDrawerOpen(true)}
          >
            <span>{currentStrategy?.name || strategyId}</span>
            <span style={{ opacity: 0.75, fontSize: 10 }}>▼</span>
          </button>

          <button type="button" className="tb-btn" onClick={() => setSettingsOpen(true)}>
            <Settings size={14} />
            <span>Inputs</span>
          </button>

          {currentStrategy && currentStrategy.inputs.length > 0 && (
            <span
              title="Paramètres actifs actuellement chargés pour cette stratégie"
              style={{
                fontSize: 11,
                color: 'var(--text-muted)',
                background: 'var(--bg-panel)',
                border: '1px solid var(--border)',
                borderRadius: 4,
                padding: '2px 7px',
                maxWidth: 260,
                overflow: 'hidden',
                textOverflow: 'ellipsis',
                whiteSpace: 'nowrap',
              }}
            >
              {currentStrategy.inputs
                .slice(0, 4)
                .map((inp) => `${inp.key}=${strategyInputs[inp.key] ?? inp.default}`)
                .join(' · ')}
            </span>
          )}

          <label style={{ display: 'inline-flex', alignItems: 'center', gap: 5 }}>
            Capital
            <input type="number" className="tv-input" style={{ width: 80 }} value={capital} onChange={(e) => setCapital(Number(e.target.value) || 10000)} />
          </label>

          <label style={{ display: 'inline-flex', alignItems: 'center', gap: 5 }}>
            Fill
            <select className="tv-select" value={fillOn} onChange={(e) => setFillOn(e.target.value as any)}>
              <option value="next_open">t+1 Open</option>
              <option value="close">t Close</option>
            </select>
          </label>

          <label style={{ display: 'inline-flex', alignItems: 'center', gap: 5 }}>
            Frais%
            <input type="number" className="tv-input" style={{ width: 54 }} step="0.02" value={feePct} onChange={(e) => setFeePct(Number(e.target.value) || 0)} />
          </label>

          <label style={{ display: 'inline-flex', alignItems: 'center', gap: 5 }}>
            Slip%
            <input type="number" className="tv-input" style={{ width: 50 }} step="0.01" value={slippagePct} onChange={(e) => setSlippagePct(Number(e.target.value) || 0)} />
          </label>

          <label style={{ display: 'inline-flex', alignItems: 'center', gap: 5 }} title="Stop-Loss en pourcentage fixe">
            SL%
            <input type="number" className="tv-input" style={{ width: 52 }} placeholder="off" value={slPct} onChange={(e) => setSlPct(e.target.value)} />
          </label>

          <label style={{ display: 'inline-flex', alignItems: 'center', gap: 5 }} title="Take-Profit en pourcentage fixe">
            TP%
            <input type="number" className="tv-input" style={{ width: 52 }} placeholder="off" value={tpPct} onChange={(e) => setTpPct(e.target.value)} />
          </label>

          <label style={{ display: 'inline-flex', alignItems: 'center', gap: 5 }} title="Stop suiveur en pourcentage">
            Trail%
            <input type="number" className="tv-input" style={{ width: 52 }} placeholder="off" value={trailingPct} onChange={(e) => setTrailingPct(e.target.value)} />
          </label>

          <label style={{ display: 'inline-flex', alignItems: 'center', gap: 5 }} title="Stop-Loss adaptatif basé sur l’ATR(14) (ex: 2 = 2×ATR)">
            SL(ATR)
            <input type="number" className="tv-input" style={{ width: 50 }} step="0.5" placeholder="off" value={atrSlMult} onChange={(e) => setAtrSlMult(e.target.value)} />
          </label>

          <label style={{ display: 'inline-flex', alignItems: 'center', gap: 5 }} title="Take-Profit adaptatif basé sur l’ATR(14) (ex: 4 = 4×ATR)">
            TP(ATR)
            <input type="number" className="tv-input" style={{ width: 50 }} step="0.5" placeholder="off" value={atrTpMult} onChange={(e) => setAtrTpMult(e.target.value)} />
          </label>

          <label style={{ display: 'inline-flex', alignItems: 'center', gap: 5 }} title="Sizing dynamique : % du capital risqué par trade calibré sur le SL (ex: 1.5%)">
            Risk%
            <input type="number" className="tv-input" style={{ width: 50 }} step="0.5" placeholder="off" value={riskPct} onChange={(e) => setRiskPct(e.target.value)} />
          </label>

          <label style={{ display: 'inline-flex', alignItems: 'center', gap: 5 }} title="Filtre tendance Multi-Timeframe (zéro lookahead, entrées uniquement)">
            Filtre HTF
            <select className="tv-select" value={manualHtfFilter} onChange={(e) => setManualHtfFilter(e.target.value)}>
              <option value="none">Off</option>
              <option value="htf_ema50">HTF &gt; EMA50</option>
              <option value="htf_ema200">HTF &gt; EMA200</option>
              <option value="htf_ema20_50">HTF EMA20&gt;50</option>
              <option value="htf_supertrend">HTF Supertrend</option>
              <option value="htf_adx20">HTF ADX&gt;20</option>
              <option value="htf_artemis">HTF Artemis Sine</option>
              <option value="htf_alf">HTF ALF (Laguerre)</option>
              <option value="htf_pkama">HTF P-KAMA</option>
              <option value="htf_kama_cloud">HTF KAMA Cloud</option>
              <option value="htf_dyn_channel">HTF Artemis Channel</option>
              <option value="htf_channel_step">HTF Channel Escalier (Overlap&lt;62%)</option>
            </select>
          </label>

          {manualHtfFilter !== 'none' && (
            <label style={{ display: 'inline-flex', alignItems: 'center', gap: 4 }} title="Timeframe supérieur utilisé pour filtrer la tendance">
              HTF
              <select className="tv-select" value={manualHtfTf} onChange={(e) => setManualHtfTf(e.target.value)}>
                <option value="auto">Auto</option>
                <option value="1h">1h</option>
                <option value="4h">4h</option>
                <option value="1d">1d</option>
                <option value="1w">1w</option>
                <option value="1M">1M</option>
              </select>
            </label>
          )}

          <button
            type="button"
            className="tb-btn"
            style={{
              padding: '2px 7px',
              fontSize: 11,
              visibility: manualRiskOverrides > 0 ? 'visible' : 'hidden',
            }}
            onClick={resetManualRiskAuto}
            tabIndex={manualRiskOverrides > 0 ? 0 : -1}
          >
            Reset Auto
          </button>
          <span
            title={manualRiskOverrides > 0 ? `${manualRiskOverrides} override(s) manuel(s) actif(s)` : 'Mode Full Auto (aucun override manuel)'}
            style={{
              fontSize: 10.5,
              fontWeight: 700,
              padding: '2px 7px',
              borderRadius: 4,
              minWidth: 96,
              textAlign: 'center',
              background: manualRiskOverrides > 0 ? 'rgba(255,152,0,0.18)' : 'rgba(38,166,154,0.18)',
              color: manualRiskOverrides > 0 ? 'var(--warn)' : 'var(--bull)',
            }}
          >
            {manualRiskOverrides > 0 ? `Semi-Auto (${manualRiskOverrides})` : 'Full Auto'}
          </span>

          <label style={{ display: 'inline-flex', alignItems: 'center', gap: 5 }}>
            <input type="checkbox" checked={allowShort} onChange={(e) => setAllowShort(e.target.checked)} />
            Short
          </label>

          <label
            style={{ display: 'inline-flex', alignItems: 'center', gap: 6 }}
            title="Pourcentage de l’historique utilisé pour l’entraînement (In-Sample). Le reste sert à valider sur des données jamais vues (Out-of-Sample)."
          >
            Split Train/Test : <b>{trainPct}/{100 - trainPct}</b>
            <input type="range" min={50} max={100} step={5} value={trainPct} onChange={(e) => setTrainPct(Number(e.target.value))} style={{ width: 85 }} />
          </label>
        </div>
      )}

      {/* Body */}
      <div style={{ flex: 1, overflowY: 'auto', padding: 16 }}>
        {error && (
          <div style={{ color: 'var(--bear)', background: 'rgba(239,83,80,0.1)', padding: '8px 12px', borderRadius: 6, marginBottom: 12 }}>
            {error}
          </div>
        )}

        {/* TAB 0: WIZARD AUTO (1-CLICK END-TO-END PIPELINE) */}
        {tab === 'wizard' && (
          <div style={{ display: 'flex', flexDirection: 'column', gap: 16, maxWidth: 1100 }}>
            <div style={{ background: 'var(--bg-panel)', border: '1px solid var(--border)', borderRadius: 8, padding: 16 }}>
              <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', flexWrap: 'wrap', gap: 8, marginBottom: 6 }}>
                <div style={{ fontSize: 15, fontWeight: 700 }}>
                  Wizard Auto — Pipeline de Découverte ({symbol} · {timeframe})
                </div>
                <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
                  <button
                    type="button"
                    className="tb-btn"
                    style={{
                      border: '1px solid var(--border)',
                      fontSize: 11,
                      padding: '3px 9px',
                      visibility: isWizardSemiAuto ? 'visible' : 'hidden',
                    }}
                    onClick={resetWizardFullAuto}
                    tabIndex={isWizardSemiAuto ? 0 : -1}
                  >
                    Reset Full Auto
                  </button>
                  <span
                    style={{
                      fontSize: 11,
                      fontWeight: 700,
                      padding: '3px 9px',
                      borderRadius: 5,
                      minWidth: 132,
                      textAlign: 'center',
                      background: isWizardSemiAuto ? 'rgba(255,152,0,0.2)' : 'rgba(38,166,154,0.2)',
                      color: isWizardSemiAuto ? 'var(--warn)' : 'var(--bull)',
                    }}
                  >
                    {isWizardSemiAuto ? `SEMI-AUTO (${wizardOverrideCount})` : 'FULL AUTO'}
                  </span>
                </div>
              </div>
              <div style={{ fontSize: 12, color: 'var(--text-muted)', marginBottom: 12 }}>
                En <b>Full Auto</b>, le Wizard choisit tout automatiquement (Entrée, 2 Filtres, Sortie, Risque ATR/Trailing). Modifie n'importe quel sélecteur ci-dessous pour basculer en <b>Semi-Auto</b> (tes choix manuels écrasent l'auto).
              </div>

              {/* Semi-Auto Override Controls */}
              <div style={{ display: 'flex', flexWrap: 'wrap', gap: 10, alignItems: 'center', fontSize: 12, marginBottom: 12, padding: 10, background: 'var(--bg-elevated)', borderRadius: 6, border: '1px solid var(--border)' }}>
                <label style={{ display: 'inline-flex', alignItems: 'center', gap: 5 }}>
                  Entrée
                  <select className="tv-select" value={lockedEntry} onChange={(e) => setLockedEntry(e.target.value)}>
                    <option value="auto">Auto (Toutes)</option>
                    <option value="ema_9_21">EMA 9/21 Cross</option>
                    <option value="ema_12_26">EMA 12/26 Cross</option>
                    <option value="ema_20_50">EMA 20/50 Cross</option>
                    <option value="ema_50_200">Golden Cross EMA 50/200</option>
                    <option value="kc_up">Keltner Upper Break</option>
                    <option value="don_20">Donchian 20</option>
                    <option value="don_55">Donchian 55</option>
                    <option value="supertrend">Supertrend Bull</option>
                    <option value="ichi_tk">Ichimoku Tenkan/Kijun</option>
                    <option value="macd">MACD Cross</option>
                    <option value="rsi_35">RSI &lt; 35</option>
                    <option value="rsi2_connors">RSI(2) Connors &lt; 10</option>
                    <option value="stoch_os">Stochastic &lt; 20</option>
                    <option value="bb_low">BB Lower</option>
                    <option value="cci_os">CCI &lt; -100</option>
                    <option value="wr_os">Williams %R &lt; -80</option>
                    <option value="vol_break">Volume Spike Breakout</option>
                    <option value="obv_break">OBV Trend Breakout</option>
                    <option value="art_bull">Artemis BULL</option>
                  </select>
                </label>
                <label style={{ display: 'inline-flex', alignItems: 'center', gap: 5 }}>
                  Filtre
                  <select className="tv-select" value={lockedFilter} onChange={(e) => setLockedFilter(e.target.value)}>
                    <option value="auto">Auto (Tous)</option>
                    <option value="none">Aucun filtre</option>
                    <option value="sma200">Close &gt; SMA(200)</option>
                    <option value="weekly_up">Weekly &gt; SMA(250)</option>
                    <option value="ema100">Close &gt; EMA(100)</option>
                    <option value="adx20">ADX &gt; 20</option>
                    <option value="adx25">ADX &gt; 25</option>
                    <option value="chop52">CHOP &lt; 52</option>
                    <option value="er25">ER &gt; 0.25</option>
                    <option value="mfi50">MFI &gt; 50</option>
                    <option value="vol_confirm">Volume &gt; SMA(20)</option>
                    <option value="low_vol">Low Vol (ATR &lt; 5%)</option>
                  </select>
                </label>
                <label style={{ display: 'inline-flex', alignItems: 'center', gap: 5 }}>
                  Sortie
                  <select className="tv-select" value={lockedExit} onChange={(e) => setLockedExit(e.target.value)}>
                    <option value="auto">Auto (Toutes)</option>
                    <option value="ema_9_21_x">EMA 9/21 Crossunder</option>
                    <option value="ema_20_50_x">EMA 20/50 Crossunder</option>
                    <option value="ema_50_200_x">Death Cross EMA 50/200</option>
                    <option value="don_10_lo">Donchian 10 Low</option>
                    <option value="don_20_lo">Donchian 20 Low</option>
                    <option value="supertrend_x">Supertrend Bear</option>
                    <option value="ichi_tk_x">Ichimoku TK Bear</option>
                    <option value="rsi_70">RSI &gt; 70</option>
                    <option value="stoch_ob">Stochastic &gt; 80</option>
                    <option value="bb_mid">BB Basis</option>
                    <option value="trail_12">Trailing 12%</option>
                  </select>
                </label>
                <label style={{ display: 'inline-flex', alignItems: 'center', gap: 5 }}>
                  Risque
                  <select className="tv-select" value={lockedRisk} onChange={(e) => setLockedRisk(e.target.value)}>
                    <option value="auto">Auto (Évolution ATR/Trail)</option>
                    <option value="none">Sortie pure</option>
                    <option value="atr_2_4">SL 2×ATR / TP 4×ATR</option>
                    <option value="atr_2.5_6">SL 2.5×ATR / TP 6×ATR</option>
                    <option value="trail_10">Trailing 10%</option>
                    <option value="trail_15">Trailing 15%</option>
                  </select>
                </label>
                <label
                  style={{ display: 'inline-flex', alignItems: 'center', gap: 5 }}
                  title="Timeframe supérieur (HTF) utilisé pour filtrer la tendance (Auto teste les paires naturelles : 15m→4h/1d, 1h→1d/4h, 4h→1d/1w, 1d→1w/1M)"
                >
                  HTF
                  <select className="tv-select" value={wizardHtfTf} onChange={(e) => setWizardHtfTf(e.target.value)}>
                    <option value="auto">Auto (Paire naturelle)</option>
                    <option value="off">Off (Mono-TF)</option>
                    <option value="1h">1h</option>
                    <option value="4h">4h</option>
                    <option value="1d">1d</option>
                    <option value="1w">1w</option>
                    <option value="1M">1M</option>
                  </select>
                </label>
                <label
                  style={{ display: 'inline-flex', alignItems: 'center', gap: 5 }}
                  title="Détecteur de tendance sur le timeframe supérieur (filtre uniquement les entrées, zéro lookahead)"
                >
                  Filtre HTF
                  <select className="tv-select" value={lockedHtfFilter} onChange={(e) => setLockedHtfFilter(e.target.value)}>
                    <option value="auto">Auto (Évolution MTF)</option>
                    <option value="htf_none">Aucun filtre HTF</option>
                    <option value="htf_ema50">HTF Close &gt; EMA(50)</option>
                    <option value="htf_ema200">HTF Close &gt; EMA(200)</option>
                    <option value="htf_ema20_50">HTF EMA(20) &gt; EMA(50)</option>
                    <option value="htf_supertrend">HTF Supertrend</option>
                    <option value="htf_adx20">HTF ADX(14)&gt;20</option>
                    <option value="htf_artemis">HTF Artemis Sine</option>
                    <option value="htf_alf">HTF ALF (Laguerre)</option>
                    <option value="htf_pkama">HTF P-KAMA</option>
                    <option value="htf_kama_cloud">HTF KAMA Cloud</option>
                    <option value="htf_dyn_channel">HTF Artemis Channel</option>
              <option value="htf_channel_step">HTF Channel Escalier (Overlap&lt;62%)</option>
                  </select>
                </label>
              </div>
              <div style={{ display: 'flex', flexWrap: 'wrap', gap: 12, alignItems: 'center', fontSize: 12 }}>
                <label
                  style={{ display: 'inline-flex', alignItems: 'center', gap: 6 }}
                  title="Profil de trading : Investisseur (Long only, min 15 trades, horizons longs), Swing (min 30 trades), Actif (min 50 trades)"
                >
                  Entraînement %
                  <input style={{width:50}} type="number" min="10" max={95-reserve} value={training} onChange={e=>setTraining(Math.max(10,Math.min(95-reserve,+e.target.value)))}/>
                  Validation {100-reserve-training}% · Test %
                  <input style={{width:50}} type="number" min="5" max={95-training} value={reserve} onChange={e=>setReserve(Math.max(5,Math.min(95-training,+e.target.value)))}/>
                  Profil
                  <select className="tv-select" value={wizardProfile} onChange={(e) => applyWizardProfile(e.target.value as any)}>
                    <option value="auto">Standard</option>
                    <option value="investisseur">Investisseur (Long)</option>
                    <option value="swing">Swing</option>
                    <option value="actif">Actif</option>
                  </select>
                </label>
                <label
                  style={{ display: 'inline-flex', alignItems: 'center', gap: 6 }}
                  title={wizardProfile === 'investisseur' ? 'Le profil Investisseur verrouille le mode en Long only' : 'Direction des positions'}
                >
                  Mode
                  <select
                    className="tv-select"
                    value={wizardMode}
                    disabled={wizardProfile === 'investisseur'}
                    onChange={(e) => setWizardMode(e.target.value as any)}
                  >
                    <option value="long_only">Long only</option>
                    <option value="short_only">Short only</option>
                    <option value="both">Long + Short</option>
                  </select>
                </label>
                <label style={{ display: 'inline-flex', alignItems: 'center', gap: 6 }}>
                  Min Trades
                  <input type="number" className="tv-input" style={{ width: 58 }} value={discMinTrades} onChange={(e) => setDiscMinTrades(Number(e.target.value) || 10)} />
                </label>
                <label style={{ display: 'inline-flex', alignItems: 'center', gap: 6 }}>
                  Min OOS Sharpe
                  <input type="number" className="tv-input" style={{ width: 60 }} step="0.1" value={discMinSharpe} onChange={(e) => setDiscMinSharpe(Number(e.target.value) || 0)} />
                </label>
                <label style={{ display: 'inline-flex', alignItems: 'center', gap: 6 }}>
                  Min OOS PF
                  <input type="number" className="tv-input" style={{ width: 60 }} step="0.1" value={discMinPf} onChange={(e) => setDiscMinPf(Number(e.target.value) || 1)} />
                </label>
                <label style={{ display: 'inline-flex', alignItems: 'center', gap: 6 }}>
                  Max DD %
                  <input type="number" className="tv-input" style={{ width: 60 }} value={discMaxDd} onChange={(e) => setDiscMaxDd(Number(e.target.value) || 80)} />
                </label>
                <label style={{ display: 'inline-flex', alignItems: 'center', gap: 6 }}>
                  <input type="checkbox" checked={wizardCrossAssets} onChange={(e) => setWizardCrossAssets(e.target.checked)} />
                  Valider Cross-Actifs (BTC/ETH/SPX)
                </label>
                <button
                  type="button"
                  className="tb-btn primary"
                  style={{ padding: '7px 14px' }}
                  disabled={wizardRunning}
                  onClick={async () => {
                    setWizardRunning(true);
                    setError(null);
                    setWizardMsg(null);
                    setWizardProgress({ pct: 0, done: 0, total: 1404, message: 'Démarrage...' });
                    try {
                      const job = await api.startWizard({
                        symbol, provider, timeframe,
                        initial_capital: capital, fee_pct: feePct, slippage_pct: slippagePct,
                        fill_on: fillOn, train_pct: Math.round(training*100/(100-reserve)), final_pct: reserve,
                        min_trades: discMinTrades, min_oos_sharpe: discMinSharpe,
                        min_oos_pf: discMinPf, max_dd_pct: discMaxDd,
                        mode: wizardMode,
                        check_cross_assets: wizardCrossAssets,
                        locked_entry: lockedEntry,
                        locked_filter: lockedFilter,
                        locked_exit: lockedExit,
                        locked_risk: lockedRisk,
                        htf_tf: wizardHtfTf,
                        locked_htf_filter: lockedHtfFilter,
                      });
                      setWizardJobId(job.job_id);
                      const poll = setInterval(async () => {
                        try {
                          const st = await api.getWizardStatus(job.job_id);
                          setWizardProgress({ pct: st.pct, done: st.done, total: st.total, message: st.message });
                          if (st.status !== 'running') {
                            clearInterval(poll);
                            setWizardRunning(false);
                            setWizardJobId(null);
                            if (st.result) setWizardRes(st.result);
                            if (st.error) setError(st.error);
                          }
                        } catch {
                          clearInterval(poll);
                          setWizardRunning(false);
                          setWizardJobId(null);
                        }
                      }, 500);
                    } catch (err: any) {
                      setError(err?.message || 'Erreur Wizard');
                      setWizardRunning(false);
                    }
                  }}
                >
                  <Sparkles size={14} />
                  <span>{wizardRunning ? 'Pipeline en cours...' : 'Lancer le Pipeline Auto'}</span>
                </button>
                {wizardRunning && wizardJobId && (
                  <button
                    type="button"
                    className="tb-btn"
                    style={{ border: '1px solid var(--bear)', color: 'var(--bear)', padding: '6px 12px' }}
                    onClick={() => api.cancelWizard(wizardJobId)}
                  >
                    Arrêter
                  </button>
                )}
              </div>

              {wizardRunning && wizardProgress && (
                <div style={{ marginTop: 12 }}>
                  <div style={{ display: 'flex', justifyContent: 'space-between', fontSize: 11, color: 'var(--text-muted)', marginBottom: 4 }}>
                    <span>{wizardProgress.message}</span>
                    <b>{wizardProgress.pct}% ({wizardProgress.done}/{wizardProgress.total})</b>
                  </div>
                  <div style={{ width: '100%', height: 6, borderRadius: 3, background: 'var(--bg-elevated)', overflow: 'hidden' }}>
                    <div style={{ width: `${wizardProgress.pct}%`, height: '100%', background: 'var(--accent)', transition: 'width 0.2s ease' }} />
                  </div>
                </div>
              )}
            </div>

            {wizardMsg && (
              <div style={{ display: 'flex', alignItems: 'center', gap: 10, fontSize: 12, color: 'var(--bull)', fontWeight: 600 }}>
                <span>{wizardMsg}</span>
                <button
                  type="button"
                  className="tb-btn"
                  style={{ padding: '3px 9px', border: '1px solid var(--border)', fontSize: 11 }}
                  onClick={() => setTab('backtest')}
                >
                  Ouvrir dans Backtest
                </button>
              </div>
            )}

            {wizardRes?.final_test && <section role="status" style={{padding:14,color:'#efb857'}}>
              <strong>Test final · {wizardRes.final_test.status}</strong>
              <p>{wizardRes.final_test.start} → {wizardRes.final_test.end} · Rendement {wizardRes.final_test.metrics.net_profit_pct}% · Drawdown {wizardRes.final_test.metrics.max_drawdown_pct}% · {wizardRes.final_test.metrics.total_trades} transactions</p>
            </section>}
            {wizardRes && (
              <>
                <div style={{ fontSize: 12, color: 'var(--text-muted)' }}>
                  <b>{wizardRes.tested_combos}</b> permutations évaluées sur <b>{wizardRes.bars}</b> barres → <b>{wizardRes.matched_count}</b> ont passé tes filtres qualité.
                </div>

                {wizardRes.monte_carlo && (
                  <div style={{ background: 'var(--bg-panel)', border: '1px solid #2962ff55', borderRadius: 6, padding: 12 }}>
                    <strong style={{ fontSize: 11, color: '#7ea6ff' }}>MONTE CARLO DU CHAMPION #1 ({wizardRes.monte_carlo.simulations} SIMULATIONS)</strong>
                    <div className="metrics-grid" style={{ marginTop: 8, marginBottom: 0 }}>
                      <MiniStat label="Retour Médian" value={`${wizardRes.monte_carlo.median_return_pct >= 0 ? '+' : ''}${wizardRes.monte_carlo.median_return_pct}%`} color="var(--bull)" />
                      <MiniStat label="Pire 5%" value={`${wizardRes.monte_carlo.p5_return_pct}%`} color="var(--bear)" />
                      <MiniStat label="MaxDD 95e %ile" value={`-${wizardRes.monte_carlo.p95_max_dd_pct}%`} color="var(--bear)" />
                      <MiniStat label="Fréquence positive simulée" value={`${wizardRes.monte_carlo.prob_profit_pct}%`} />
                    </div>
                  </div>
                )}

                <div style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
                  {wizardRes.podium.length === 0 && (
                    <div style={{ color: 'var(--text-muted)', padding: 12 }}>Aucune stratégie n’a passé tes seuils — assouplis légèrement les filtres.</div>
                  )}
                  {wizardRes.podium.map((c: any, idx: number) => (
                    <div key={idx} style={{ background: 'var(--bg-panel)', border: '1px solid var(--border)', borderRadius: 8, padding: 12 }}>
                      <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', flexWrap: 'wrap', gap: 8 }}>
                        <div style={{ fontSize: 13, display: 'flex', alignItems: 'center', gap: 8, flexWrap: 'wrap' }}>
                          <b style={{ color: '#7ea6ff' }}>#{idx + 1}</b>
                          <span
                            style={{
                              fontSize: 11,
                              fontWeight: 700,
                              padding: '2px 7px',
                              borderRadius: 4,
                              background: c.robustness_score >= 65 ? 'rgba(38,166,154,0.2)' : c.robustness_score >= 45 ? 'rgba(255,152,0,0.2)' : 'rgba(239,83,80,0.2)',
                              color: c.robustness_score >= 65 ? 'var(--bull)' : c.robustness_score >= 45 ? 'var(--warn)' : 'var(--bear)',
                            }}
                          >
                            Score {c.robustness_score}/100
                          </span>
                          {wizardProfile !== 'auto' && (
                            <span
                              style={{
                                display: 'inline-flex',
                                alignItems: 'center',
                                gap: 4,
                                fontSize: 10.5,
                                fontWeight: 600,
                                padding: '2px 7px',
                                borderRadius: 4,
                                background:
                                  wizardProfile === 'investisseur'
                                    ? 'rgba(56,189,248,0.18)'
                                    : wizardProfile === 'swing'
                                      ? 'rgba(167,139,250,0.18)'
                                      : 'rgba(251,146,60,0.18)',
                                color:
                                  wizardProfile === 'investisseur'
                                    ? '#38bdf8'
                                    : wizardProfile === 'swing'
                                      ? '#a78bfa'
                                      : '#fb923c',
                              }}
                            >
                              {wizardProfile === 'investisseur' ? (
                                <Landmark size={11} />
                              ) : wizardProfile === 'swing' ? (
                                <Activity size={11} />
                              ) : (
                                <Zap size={11} />
                              )}
                              <span>
                                {wizardProfile === 'investisseur'
                                  ? 'Investisseur'
                                  : wizardProfile === 'swing'
                                    ? 'Swing'
                                    : 'Actif'}
                              </span>
                            </span>
                          )}
                          <span>
                            <b>{c.entry_label}</b> + {c.filter_label}
                            {c.filter2_id && c.filter2_id !== 'none' ? ` + ${c.filter2_label}` : ''} → <b>{c.exit_label}</b>
                          </span>
                          {c.htf_tf && c.htf_filter_id && c.htf_filter_id !== 'htf_none' && (
                            <span
                              title={`Filtre Multi-Timeframe zéro-lookahead (${c.htf_filter_label})`}
                              style={{
                                fontSize: 10.5,
                                padding: '2px 7px',
                                borderRadius: 4,
                                background: 'rgba(16, 185, 129, 0.18)',
                                color: '#34d399',
                                fontWeight: 600,
                              }}
                            >
                              MTF {c.htf_filter_label}
                            </span>
                          )}
                          {c.risk_label && c.risk_label !== 'Sortie pure' && (
                            <span
                              style={{
                                fontSize: 10.5,
                                padding: '2px 6px',
                                borderRadius: 4,
                                background: 'rgba(41, 98, 255, 0.16)',
                                color: '#7ea6ff',
                                fontWeight: 600,
                              }}
                            >
                              {c.risk_label}
                            </span>
                          )}
                        </div>
                        <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap' }}>
                          <button
                            type="button"
                            className="tb-btn"
                            style={{ padding: '4px 9px', fontSize: 11, border: '1px solid var(--border)' }}
                            onClick={async () => {
                              const exp = await api.exportDiscoveredStrategy({
                                entry_id: c.entry_id, filter_id: c.filter_id, exit_id: c.exit_id,
                                profile: wizardProfile !== 'auto' ? wizardProfile : null,
                                filter2_id: c.filter2_id, mode: wizardMode,
                                risk: {atr_sl_mult: c.atr_sl_mult ?? null, atr_tp_mult: c.atr_tp_mult ?? null, trailing_stop_pct: c.trailing_stop_pct ?? null},
                                htf_tf: c.htf_tf ?? null,
                                htf_filter_id: c.htf_filter_id && c.htf_filter_id !== 'htf_none' ? c.htf_filter_id : null,
                              });
                              onStrategiesUpdated(exp.strategies);
                              const bt = await api.runBacktest({
                                strategy_id: exp.strategy_id, symbol, provider, timeframe, limit: 0,
                                inputs: {}, initial_capital: capital, position_size_mode: 'percent',
                                position_size_value: 100, fee_pct: feePct, slippage_pct: slippagePct,
                                fill_on: fillOn, allow_short: wizardMode !== 'long_only',
                                stop_loss_pct: null, take_profit_pct: null,
                                trailing_stop_pct: c.trailing_stop_pct ?? null,
                                atr_sl_mult: c.atr_sl_mult ?? null, atr_tp_mult: c.atr_tp_mult ?? null,
                                train_pct: trainPct, save_run: true,
                              });
                              onResultChange(bt);
                              onBackToChart();
                            }}
                          >
                            Afficher sur le graphique
                          </button>
                          <button
                            type="button"
                            className="tb-btn"
                            style={{ padding: '4px 9px', fontSize: 11, border: '1px solid var(--border)' }}
                            onClick={async () => {
                              const exp = await api.exportDiscoveredStrategy({
                                entry_id: c.entry_id, filter_id: c.filter_id, exit_id: c.exit_id,
                                profile: wizardProfile !== 'auto' ? wizardProfile : null,
                                filter2_id: c.filter2_id, mode: wizardMode,
                                risk: {atr_sl_mult: c.atr_sl_mult ?? null, atr_tp_mult: c.atr_tp_mult ?? null, trailing_stop_pct: c.trailing_stop_pct ?? null},
                                htf_tf: c.htf_tf ?? null,
                                htf_filter_id: c.htf_filter_id && c.htf_filter_id !== 'htf_none' ? c.htf_filter_id : null,
                              });
                              onStrategiesUpdated(exp.strategies);
                              setStrategyId(exp.strategy_id);
                              setAllowShort(wizardMode !== 'long_only');
                              setSlPct('');
                              setTpPct('');
                              setRiskPct('');
                              setManualHtfFilter('none');
                              setAtrSlMult(c.atr_sl_mult == null ? '' : String(c.atr_sl_mult));
                              setAtrTpMult(c.atr_tp_mult == null ? '' : String(c.atr_tp_mult));
                              setTrailingPct(c.trailing_stop_pct == null ? '' : String(c.trailing_stop_pct));
                              setStrategyInputs({});
                              setTab('optimizer');
                            }}
                          >
                            Optimiseur
                          </button>
                          <button
                            type="button"
                            className="tb-btn primary"
                            style={{ padding: '4px 10px', fontSize: 11 }}
                            onClick={async () => {
                              const r = await api.exportDiscoveredStrategy({
                                entry_id: c.entry_id, filter_id: c.filter_id, exit_id: c.exit_id,
                                profile: wizardProfile !== 'auto' ? wizardProfile : null,
                                filter2_id: c.filter2_id, mode: wizardMode,
                                risk: {atr_sl_mult: c.atr_sl_mult ?? null, atr_tp_mult: c.atr_tp_mult ?? null, trailing_stop_pct: c.trailing_stop_pct ?? null},
                                htf_tf: c.htf_tf ?? null,
                                htf_filter_id: c.htf_filter_id && c.htf_filter_id !== 'htf_none' ? c.htf_filter_id : null,
                              });
                              onStrategiesUpdated(r.strategies);
                              setWizardMsg(`Champion #${idx + 1} sauvegardé : scripts/strategies/${r.file}`);
                            }}
                          >
                            <Save size={12} />
                            <span>Sauver .py</span>
                          </button>
                        </div>
                      </div>
                      <div style={{ display: 'grid', gridTemplateColumns: 'repeat(3, 1fr)', gap: 8, marginTop: 10 }}>
                        {(['1d', '4h', '1h'] as const).map((tf) => {
                          const s = c.mtf?.[tf];
                          return (
                            <div key={tf} className="metric-card">
                              <div className="metric-label">Validation {tf} {s ? `(${s.bars} barres)` : ''}</div>
                              {s ? (
                                <div style={{ fontSize: 12 }}>
                                  <b style={{ color: s.profit_pct >= 0 ? 'var(--bull)' : 'var(--bear)' }}>
                                    {s.profit_pct >= 0 ? '+' : ''}{s.profit_pct.toFixed(1)}%
                                  </b> · Sharpe {s.sharpe.toFixed(2)} · PF {s.pf.toFixed(2)} · {s.trades} tr
                                </div>
                              ) : (
                                <span style={{ color: 'var(--text-muted)', fontSize: 11 }}>Indisponible</span>
                              )}
                            </div>
                          );
                        })}
                      </div>
                      {c.cross_assets && Object.keys(c.cross_assets).length > 0 && (
                        <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap', marginTop: 8, fontSize: 11 }}>
                          <span style={{ color: 'var(--text-muted)' }}>Cross-actifs :</span>
                          {Object.entries(c.cross_assets).map(([sym, cs]: [string, any]) => (
                            <span key={sym} style={{ padding: '2px 7px', borderRadius: 4, background: 'var(--bg-elevated)', border: '1px solid var(--border)' }}>
                              <b>{sym}</b> : <span style={{ color: cs.profit_pct >= 0 ? 'var(--bull)' : 'var(--bear)' }}>{cs.profit_pct >= 0 ? '+' : ''}{cs.profit_pct.toFixed(1)}%</span> · Sharpe {cs.sharpe.toFixed(2)}
                            </span>
                          ))}
                        </div>
                      )}
                    </div>
                  ))}
                </div>
              </>
            )}
          </div>
        )}

        {/* TAB EDGE PROFILER: FORWARD RETURN & HTF REGIME BENCHMARK */}
        {tab === 'edge' && (
          <div style={{ display: 'flex', flexDirection: 'column', gap: 14, maxWidth: 1220 }}>
            <div style={{ background: 'var(--bg-panel)', border: '1px solid var(--border)', borderRadius: 8, padding: 14 }}>
              <div style={{ fontSize: 15, fontWeight: 700, marginBottom: 4 }}>
                Signal Edge Profiler — Mesure d'Edge Pur & Régimes HTF ({symbol} · {timeframe})
              </div>
              <div style={{ fontSize: 12, color: 'var(--text-muted)', marginBottom: 12 }}>
                Mesure le rendement futur moyen (<b>+3 / +5 / +10 / +20 barres</b>) et la significativité statistique (<b>t-stat</b>) de 30+ signaux élémentaires (Pullbacks, Breakouts/Thrusts, Divergences classiques précoces, Artemis, SineWave, Fisher, Murrey, ALF, P-KAMA) — séparés entre <b>HTF Bull</b> et <b>HTF Bear</b>.
              </div>
              <div style={{ display: 'flex', flexWrap: 'wrap', gap: 12, alignItems: 'center', fontSize: 12 }}>
                <label style={{ display: 'inline-flex', alignItems: 'center', gap: 6 }}>
                  Timeframe HTF
                  <select className="tv-select" value={edgeHtfTf} onChange={(e) => setEdgeHtfTf(e.target.value)}>
                    <option value="auto">Auto (Paire naturelle)</option>
                    <option value="1h">1h</option>
                    <option value="4h">4h</option>
                    <option value="1d">1d</option>
                    <option value="1w">1w</option>
                    <option value="1M">1M</option>
                  </select>
                </label>
                <label style={{ display: 'inline-flex', alignItems: 'center', gap: 6 }}>
                  Détecteur HTF
                  <select className="tv-select" value={edgeHtfFilter} onChange={(e) => setEdgeHtfFilter(e.target.value)}>
                    <option value="htf_alf">HTF ALF (Laguerre)</option>
                    <option value="htf_pkama">HTF P-KAMA</option>
                    <option value="htf_kama_cloud">HTF KAMA Cloud</option>
                    <option value="htf_dyn_channel">HTF Artemis Channel</option>
              <option value="htf_channel_step">HTF Channel Escalier (Overlap&lt;62%)</option>
                    <option value="htf_supertrend">HTF Supertrend</option>
                    <option value="htf_ema50">HTF Close &gt; EMA(50)</option>
                    <option value="htf_ema200">HTF Close &gt; EMA(200)</option>
                    <option value="htf_ema20_50">HTF EMA(20) &gt; EMA(50)</option>
                    <option value="htf_adx20">HTF ADX(14)&gt;20</option>
                    <option value="htf_artemis">HTF Artemis Sine</option>
                  </select>
                </label>
                <button
                  type="button"
                  className="tb-btn primary"
                  style={{ padding: '6px 14px' }}
                  disabled={edgeRunning}
                  onClick={async () => {
                    setEdgeRunning(true);
                    setError(null);
                    try {
                      const r = await api.runEdgeProfiler({
                        symbol,
                        provider,
                        timeframe,
                        htf_tf: edgeHtfTf,
                        htf_filter_id: edgeHtfFilter,
                      });
                      setEdgeRes(r);
                    } catch (err: any) {
                      setError(err?.message || 'Erreur Edge Profiler');
                    } finally {
                      setEdgeRunning(false);
                    }
                  }}
                >
                  <Crosshair size={14} />
                  <span>{edgeRunning ? 'Analyse en cours...' : "Analyser l'Edge"}</span>
                </button>
              </div>
            </div>

            {edgeRes && (
              <>
                {/* HTF Trend Detector Benchmark */}
                {edgeRes.htf_benchmark && edgeRes.htf_benchmark.length > 0 && (
                  <div style={{ background: 'var(--bg-panel)', border: '1px solid var(--border)', borderRadius: 8, padding: 12 }}>
                    <div style={{ fontSize: 12, fontWeight: 700, marginBottom: 8, display: 'flex', justifyContent: 'space-between', flexWrap: 'wrap', gap: 6 }}>
                      <span>BANC D'ESSAI DES DÉTECTEURS DE TENDANCE HTF ({edgeRes.htf_tf}) — Écart de rendement Bull vs Bear (+10 barres)</span>
                      <span style={{ fontSize: 11, color: 'var(--text-muted)', fontWeight: 400 }}>Clique sur un détecteur pour filtrer le tableau ci-dessous</span>
                    </div>
                    <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(215px, 1fr))', gap: 8 }}>
                      {edgeRes.htf_benchmark.map((b: any, i: number) => {
                        const isActive = b.id === edgeRes.htf_filter_id;
                        return (
                          <button
                            key={b.id}
                            type="button"
                            onClick={async () => {
                              setEdgeHtfFilter(b.id);
                              setEdgeRunning(true);
                              try {
                                const r = await api.runEdgeProfiler({
                                  symbol,
                                  provider,
                                  timeframe,
                                  htf_tf: edgeHtfTf,
                                  htf_filter_id: b.id,
                                });
                                setEdgeRes(r);
                              } finally {
                                setEdgeRunning(false);
                              }
                            }}
                            style={{
                              textAlign: 'left',
                              padding: '8px 10px',
                              borderRadius: 6,
                              background: isActive ? 'rgba(41, 98, 255, 0.16)' : 'var(--bg-elevated)',
                              border: `1px solid ${isActive ? 'var(--accent)' : 'var(--border)'}`,
                              cursor: 'pointer',
                              color: 'var(--text)',
                            }}
                          >
                            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', fontSize: 11.5, fontWeight: 700, marginBottom: 3 }}>
                              <span>#{i + 1} {b.label}</span>
                              <span style={{ color: b.spread_10 > 0 ? 'var(--bull)' : 'var(--bear)' }}>
                                {b.spread_10 >= 0 ? '+' : ''}{b.spread_10}%
                              </span>
                            </div>
                            <div style={{ fontSize: 10.5, color: 'var(--text-muted)' }}>
                              Bull: <b style={{ color: b.bull_ret_10 >= 0 ? 'var(--bull)' : 'var(--bear)' }}>{b.bull_ret_10 >= 0 ? '+' : ''}{b.bull_ret_10}%</b> · Bear: <b style={{ color: b.bear_ret_10 >= 0 ? 'var(--bull)' : 'var(--bear)' }}>{b.bear_ret_10 >= 0 ? '+' : ''}{b.bear_ret_10}%</b> ({b.bull_bars_pct}% Bull)
                            </div>
                          </button>
                        );
                      })}
                    </div>
                  </div>
                )}

                {/* Filter bar + Signals Table */}
                <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', flexWrap: 'wrap', gap: 8 }}>
                  <div style={{ display: 'flex', gap: 4, flexWrap: 'wrap' }}>
                    {([
                      ['all', 'Tous'],
                      ['Pullback', 'Pullback / Survendu'],
                      ['Breakout', 'Breakout / Thrust'],
                      ['Divergence', 'Divergences & Patterns'],
                      ['Short', 'Short / Tops'],
                    ] as const).map(([k, lbl]) => (
                      <button
                        key={k}
                        type="button"
                        className={`bt-tab ${edgeArchFilter === k ? 'active' : ''}`}
                        onClick={() => setEdgeArchFilter(k)}
                      >
                        {lbl}
                      </button>
                    ))}
                  </div>
                  <label style={{ display: 'inline-flex', alignItems: 'center', gap: 6, fontSize: 12 }}>
                    <input type="checkbox" checked={edgeSigOnly} onChange={(e) => setEdgeSigOnly(e.target.checked)} />
                    Significatif uniquement (t-stat ≥ 2.0)
                  </label>
                </div>

                <div style={{ background: 'var(--bg-panel)', border: '1px solid var(--border)', borderRadius: 8, overflowX: 'auto' }}>
                  <table className="tv-table" style={{ width: '100%', fontSize: 12 }}>
                    <thead>
                      <tr>
                        <th>Edge</th>
                        <th>Signal</th>
                        <th>Type</th>
                        <th>N</th>
                        <th>+3b</th>
                        <th>+5b</th>
                        <th>+10b</th>
                        <th>+20b</th>
                        <th>Win% (+10b)</th>
                        <th>t-stat</th>
                        <th>En HTF Bull (+10b)</th>
                        <th>En HTF Bear (+10b)</th>
                        <th>Action</th>
                      </tr>
                    </thead>
                    <tbody>
                      {edgeRes.signals
                        .filter((s: any) => edgeArchFilter === 'all' || s.archetype === edgeArchFilter)
                        .filter((s: any) => !edgeSigOnly || Math.max(s.t_stat_10, s.bull_t_10, s.bear_t_10) >= 2.0)
                        .map((s: any) => (
                          <tr key={s.id}>
                            <td>
                              <span
                                style={{
                                  fontSize: 10.5,
                                  fontWeight: 700,
                                  padding: '1px 6px',
                                  borderRadius: 4,
                                  background: s.edge_score >= 65 ? 'rgba(38,166,154,0.2)' : s.edge_score >= 45 ? 'rgba(255,152,0,0.2)' : 'rgba(239,83,80,0.18)',
                                  color: s.edge_score >= 65 ? 'var(--bull)' : s.edge_score >= 45 ? 'var(--warn)' : 'var(--bear)',
                                }}
                              >
                                {s.edge_score}/100
                              </span>
                            </td>
                            <td style={{ fontWeight: 600 }}>
                              <span
                                style={{
                                  fontSize: 9.5,
                                  fontWeight: 700,
                                  padding: '1px 4px',
                                  borderRadius: 3,
                                  marginRight: 6,
                                  background: s.side === 'LONG' ? 'rgba(38,166,154,0.18)' : 'rgba(239,83,80,0.18)',
                                  color: s.side === 'LONG' ? 'var(--bull)' : 'var(--bear)',
                                }}
                              >
                                {s.side}
                              </span>
                              {s.label}
                            </td>
                            <td style={{ color: 'var(--text-muted)', fontSize: 11 }}>{s.archetype}</td>
                            <td>{s.n_total}</td>
                            <td style={{ color: s.ret_3 >= 0 ? 'var(--bull)' : 'var(--bear)' }}>{s.ret_3 >= 0 ? '+' : ''}{s.ret_3}%</td>
                            <td style={{ color: s.ret_5 >= 0 ? 'var(--bull)' : 'var(--bear)' }}>{s.ret_5 >= 0 ? '+' : ''}{s.ret_5}%</td>
                            <td style={{ fontWeight: 700, color: s.ret_10 >= 0 ? 'var(--bull)' : 'var(--bear)' }}>{s.ret_10 >= 0 ? '+' : ''}{s.ret_10}%</td>
                            <td style={{ color: s.ret_20 >= 0 ? 'var(--bull)' : 'var(--bear)' }}>{s.ret_20 >= 0 ? '+' : ''}{s.ret_20}%</td>
                            <td>{s.win_10}%</td>
                            <td style={{ fontWeight: 700, color: s.t_stat_10 >= 2 ? 'var(--bull)' : s.t_stat_10 <= -2 ? 'var(--bear)' : 'var(--text-muted)' }}>
                              {s.t_stat_10 >= 0 ? '+' : ''}{s.t_stat_10}
                            </td>
                            <td>
                              {s.bull_n > 0 ? (
                                <span style={{ color: s.bull_ret_10 >= 0 ? 'var(--bull)' : 'var(--bear)', fontWeight: s.bull_t_10 >= 2 ? 700 : 400 }}>
                                  {s.bull_ret_10 >= 0 ? '+' : ''}{s.bull_ret_10}% <span style={{ opacity: 0.7, fontSize: 10 }}>({s.bull_n})</span>
                                </span>
                              ) : (
                                <span style={{ color: 'var(--text-muted)' }}>—</span>
                              )}
                            </td>
                            <td>
                              {s.bear_n > 0 ? (
                                <span style={{ color: s.bear_ret_10 >= 0 ? 'var(--bull)' : 'var(--bear)', fontWeight: s.bear_t_10 >= 2 ? 700 : 400 }}>
                                  {s.bear_ret_10 >= 0 ? '+' : ''}{s.bear_ret_10}% <span style={{ opacity: 0.7, fontSize: 10 }}>({s.bear_n})</span>
                                </span>
                              ) : (
                                <span style={{ color: 'var(--text-muted)' }}>—</span>
                              )}
                            </td>
                            <td>
                              <button
                                type="button"
                                className="tb-btn"
                                style={{ padding: '2px 7px', fontSize: 10.5, border: '1px solid var(--border)' }}
                                title="Envoyer ce filtre HTF (et cette entrée si disponible) dans le Wizard Auto"
                                onClick={() => {
                                  if (edgeRes.htf_tf) setWizardHtfTf(edgeRes.htf_tf);
                                  setLockedHtfFilter(edgeRes.htf_filter_id);
                                  if (s.wizard_entry_id) setLockedEntry(s.wizard_entry_id);
                                  setTab('wizard');
                                }}
                              >
                                → Wizard
                              </button>
                            </td>
                          </tr>
                        ))}
                    </tbody>
                  </table>
                </div>
              </>
            )}
          </div>
        )}

        {/* TAB SCANNER: WATCHLIST SIGNALS */}
        {tab === 'scanner' && (
          <div style={{ display: 'flex', flexDirection: 'column', gap: 14, maxWidth: 1050 }}>
            <div style={{ background: 'var(--bg-panel)', border: '1px solid var(--border)', borderRadius: 8, padding: 12, display: 'flex', gap: 10, alignItems: 'center', flexWrap: 'wrap', fontSize: 12 }}>
              <label style={{ display: 'inline-flex', alignItems: 'center', gap: 6 }}>
                Source de signaux
                <select className="tv-select" value={scanMode} onChange={(e) => setScanMode(e.target.value)}>
                  <option value="artemis">Artemis Momentum (BULL / BEAR / DIV / TP / EXIT)</option>
                  {strategies.map((s) => (
                    <option key={s.id} value={s.id}>[Stratégie] {s.name}</option>
                  ))}
                </select>
              </label>
              <label style={{ display: 'inline-flex', alignItems: 'center', gap: 6 }}>
                Timeframe
                <select className="tv-select" value={scanTf} onChange={(e) => setScanTf(e.target.value)}>
                  {['15m', '1h', '4h', '1d', '1w'].map((tf) => <option key={tf} value={tf}>{tf}</option>)}
                </select>
              </label>
              <button
                type="button"
                className="tb-btn primary"
                disabled={scanRunning}
                onClick={async () => {
                  setScanRunning(true);
                  setError(null);
                  try {
                    const res = await api.runScanner({ mode: scanMode, timeframe: scanTf, lookback_bars: 3 });
                    setScanRes(res);
                  } catch (err: any) {
                    setError(err?.message || 'Erreur scanner');
                  } finally {
                    setScanRunning(false);
                  }
                }}
              >
                <Radar size={14} />
                <span>{scanRunning ? 'Scan en cours...' : 'Scanner toute la Watchlist'}</span>
              </button>
            </div>

            {scanRes && (
              <div className="table-scroll-region">
                <table className="tv-table">
                  <caption>Résultats Scanner Watchlist ({scanRes.timeframe})</caption>
                  <thead>
                    <tr><th>Actif</th><th>Prix</th><th>Signaux détectés (3 dernières barres)</th><th></th></tr>
                  </thead>
                  <tbody>
                    {scanRes.items.map((item: any) => (
                      <tr key={item.symbol}>
                        <td><b>{item.display_name}</b> <span style={{ color: 'var(--text-muted)', fontSize: 11 }}>({item.symbol})</span></td>
                        <td>{item.last_price}</td>
                        <td>
                          {item.signals.length === 0 ? (
                            <span style={{ color: 'var(--text-muted)', fontSize: 11 }}>Aucun signal récent</span>
                          ) : (
                            <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap' }}>
                              {item.signals.map((s: any, idx: number) => (
                                <span
                                  key={idx}
                                  style={{
                                    fontSize: 11,
                                    fontWeight: 700,
                                    padding: '2px 7px',
                                    borderRadius: 4,
                                    background: s.side === 'bull' ? 'rgba(38,166,154,0.2)' : s.side === 'bear' ? 'rgba(239,83,80,0.2)' : 'rgba(255,152,0,0.2)',
                                    color: s.side === 'bull' ? 'var(--bull)' : s.side === 'bear' ? 'var(--bear)' : 'var(--warn)',
                                  }}
                                >
                                  {s.signal} {s.bars_ago === 0 ? '(en cours)' : `(-${s.bars_ago}b)`}
                                </span>
                              ))}
                            </div>
                          )}
                        </td>
                        <td>
                          <button
                            type="button"
                            className="tb-btn"
                            style={{ padding: '2px 8px', border: '1px solid var(--border)', fontSize: 11 }}
                            onClick={() => {
                              onSelectSymbolFromLab?.(item.symbol, item.provider, item.display_name);
                              onBackToChart();
                            }}
                          >
                            Ouvrir
                          </button>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </div>
        )}

        {/* TAB 1: BACKTEST */}
        {tab === 'backtest' && (
          <div style={{ display: 'flex', flexDirection: 'column', gap: 14 }}>
            <div style={{ display: 'flex', gap: 10, alignItems: 'center', flexWrap: 'wrap' }}>
              <button type="button" className="tb-btn primary" onClick={runBacktest} disabled={running}>
                <Play size={14} />
                <span>{running ? 'Backtest en cours...' : `Lancer sur ${symbol} (${timeframe})`}</span>
              </button>
              <button
                type="button"
                className="tb-btn"
                style={{ border: '1px solid var(--border)' }}
                disabled={extraLoading}
                title="Teste la stratégie sur 1d, 4h et 1h en une seule passe"
                onClick={async () => {
                  setExtraLoading(true);
                  try {
                    const r = await api.runMultiTf({
                      strategy_id: strategyId, symbol, provider, inputs: strategyInputs,
                      initial_capital: capital, fee_pct: feePct, slippage_pct: slippagePct, fill_on: fillOn, allow_short: allowShort,
                    });
                    setMultiTfRes(r.results);
                  } finally { setExtraLoading(false); }
                }}
              >
                Test 1d / 4h / 1h
              </button>
              <button
                type="button"
                className="tb-btn"
                style={{ border: '1px solid var(--border)' }}
                disabled={extraLoading}
                title="Validation glissante Walk-Forward sur 5 fenêtres séquentielles"
                onClick={async () => {
                  setExtraLoading(true);
                  try {
                    const r = await api.runWalkForward({
                      strategy_id: strategyId, symbol, provider, timeframe, inputs: strategyInputs,
                      initial_capital: capital, fee_pct: feePct, slippage_pct: slippagePct, fill_on: fillOn, allow_short: allowShort, folds: 5,
                    });
                    setWfRes(r);
                  } finally { setExtraLoading(false); }
                }}
              >
                Walk-Forward (5x)
              </button>
              {lastResult && (
                <>
                  <button
                    type="button"
                    className="tb-btn"
                    style={{ border: '1px solid var(--border)' }}
                    disabled={extraLoading}
                    title="500 simulations Monte Carlo sur l'ordre des trades"
                    onClick={async () => {
                      setExtraLoading(true);
                      try {
                        const r = await api.runMonteCarlo({ trades: lastResult.trades, initial_capital: capital, simulations: 500 });
                        setMcRes(r);
                      } finally { setExtraLoading(false); }
                    }}
                  >
                    Monte Carlo (500x)
                  </button>
                  <button type="button" className="tb-btn" style={{ border: '1px solid var(--border)' }} onClick={onBackToChart}>
                    Voir les flèches sur le graphique
                  </button>
                </>
              )}
            </div>

            {multiTfRes && (
              <div style={{ background: 'var(--bg-panel)', border: '1px solid var(--border)', borderRadius: 6, padding: 10 }}>
                <strong style={{ fontSize: 11, color: 'var(--text-muted)' }}>ROBUSTESSE MULTI-TIMEFRAMES (1d / 4h / 1h)</strong>
                <div style={{ display: 'grid', gridTemplateColumns: 'repeat(3, 1fr)', gap: 8, marginTop: 8 }}>
                  {multiTfRes.map((r) => (
                    <div key={r.timeframe} className="metric-card">
                      <div className="metric-label">{r.timeframe} ({r.bars} barres)</div>
                      {r.metrics ? (
                        <div style={{ fontSize: 12 }}>
                          <b style={{ color: r.metrics.net_profit_pct >= 0 ? 'var(--bull)' : 'var(--bear)' }}>
                            {r.metrics.net_profit_pct >= 0 ? '+' : ''}{r.metrics.net_profit_pct.toFixed(1)}%
                          </b> · Sharpe {r.metrics.sharpe_ratio.toFixed(2)} · PF {r.metrics.profit_factor.toFixed(2)} · {r.metrics.total_trades} tr
                        </div>
                      ) : <span style={{ color: 'var(--text-muted)' }}>Données insuffisantes</span>}
                    </div>
                  ))}
                </div>
              </div>
            )}

            {mcRes && (
              <div style={{ background: 'var(--bg-panel)', border: '1px solid var(--border)', borderRadius: 6, padding: 10 }}>
                <strong style={{ fontSize: 11, color: 'var(--text-muted)' }}>MONTE CARLO ({mcRes.simulations} SIMULATIONS · {mcRes.trades_count} TRADES)</strong>
                <div className="metrics-grid" style={{ marginTop: 8, marginBottom: 0 }}>
                  <MiniStat label="Retour Médian" value={`${mcRes.median_return_pct >= 0 ? '+' : ''}${mcRes.median_return_pct}%`} color="var(--bull)" />
                  <MiniStat label="Pire 5% (Queue)" value={`${mcRes.p5_return_pct}%`} color="var(--bear)" />
                  <MiniStat label="MaxDD Médian" value={`-${mcRes.median_max_dd_pct}%`} color="var(--bear)" />
                  <MiniStat label="MaxDD 95e %ile" value={`-${mcRes.p95_max_dd_pct}%`} color="var(--bear)" />
                  <MiniStat label="Fréquence positive simulée" value={`${mcRes.prob_profit_pct}%`} />
                </div>
              </div>
            )}

            {wfRes && wfRes.folds.length > 0 && (
              <div className="table-scroll-region">
                <table className="tv-table">
                  <caption>Walk-Forward (OOS Sharpe moy: {wfRes.avg_oos_sharpe})</caption>
                  <thead>
                    <tr><th>Fold</th><th>IS Début</th><th>OOS Période</th><th>IS Profit%</th><th>IS Sharpe</th><th>OOS Profit%</th><th>OOS Sharpe</th><th>OOS PF</th><th>OOS MaxDD</th><th>Trades</th></tr>
                  </thead>
                  <tbody>
                    {wfRes.folds.map((f) => (
                      <tr key={f.fold}>
                        <td>#{f.fold}</td><td>{f.is_start}</td><td>{f.oos_start} → {f.oos_end}</td>
                        <td>{f.is_profit_pct.toFixed(1)}%</td><td>{f.is_sharpe.toFixed(2)}</td>
                        <td style={{ color: f.oos_profit_pct >= 0 ? 'var(--bull)' : 'var(--bear)', fontWeight: 600 }}>{f.oos_profit_pct.toFixed(1)}%</td>
                        <td style={{ fontWeight: 700, color: '#7ea6ff' }}>{f.oos_sharpe.toFixed(2)}</td>
                        <td>{f.oos_pf.toFixed(2)}</td><td style={{ color: 'var(--bear)' }}>-{f.oos_max_dd.toFixed(1)}%</td><td>{f.oos_trades}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}

            {lastResult && (
              <>
                <MetricsRow title="Global" m={lastResult.metrics} />
                {lastResult.split && (
                  <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 12 }}>
                    <MetricsRow title={`In-Sample (${lastResult.split.train_pct}% · ${lastResult.split.is_bars} barres)`} m={lastResult.split.in_sample} />
                    <MetricsRow title={`Out-of-Sample (${100 - lastResult.split.train_pct}% · ${lastResult.split.oos_bars} barres)`} m={lastResult.split.out_of_sample} highlightOos />
                  </div>
                )}

                <div
                  ref={equityRef}
                  style={{ height: 220, border: '1px solid var(--border)', borderRadius: 6, overflow: 'hidden' }}
                />

                <div className="table-scroll-region">
                  <table className="tv-table">
                    <caption>Trades</caption>
                    <thead>
                      <tr>
                        <th>#</th><th>Sens</th><th>Entrée</th><th>Sortie</th><th>Prix Entrée</th><th>Prix Sortie</th><th>PnL Net</th><th>PnL %</th><th>Barres</th><th>Raison</th>
                      </tr>
                    </thead>
                    <tbody>
                      {lastResult.trades.slice(0, 120).map((t) => (
                        <tr key={t.id}>
                          <td>{t.id}</td>
                          <td style={{ color: t.side === 'LONG' ? 'var(--bull)' : 'var(--warn)', fontWeight: 600 }}>{t.side}</td>
                          <td>{new Date(t.entry_time * 1000).toLocaleDateString('fr-FR')}</td>
                          <td>{new Date(t.exit_time * 1000).toLocaleDateString('fr-FR')}</td>
                          <td>{t.entry_price.toFixed(2)}</td>
                          <td>{t.exit_price.toFixed(2)}</td>
                          <td style={{ color: t.pnl >= 0 ? 'var(--bull)' : 'var(--bear)', fontWeight: 600 }}>{t.pnl >= 0 ? '+' : ''}{t.pnl.toFixed(2)}</td>
                          <td style={{ color: t.pnl_pct >= 0 ? 'var(--bull)' : 'var(--bear)' }}>{t.pnl_pct >= 0 ? '+' : ''}{t.pnl_pct.toFixed(2)}%</td>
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
        )}

        {/* TAB 2: OPTIMIZER */}
        {tab === 'optimizer' && (
          <div style={{ display: 'flex', flexDirection: 'column', gap: 14 }}>
            <div style={{ background: 'var(--bg-panel)', border: '1px solid var(--border)', borderRadius: 6, padding: 12 }}>
              <strong style={{ fontSize: 12 }}>Paramètres à balayer (Grid Search, max 60 combinaisons)</strong>
              <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(290px, 1fr))', gap: 10, marginTop: 10 }}>
                {Object.entries(optRanges).map(([key, cfg]) => (
                  <div key={key} style={{ display: 'flex', alignItems: 'center', gap: 6, background: 'var(--bg-elevated)', padding: 8, borderRadius: 6, fontSize: 12 }}>
                    <input
                      type="checkbox"
                      checked={cfg.enabled}
                      onChange={(e) => setOptRanges((p) => ({ ...p, [key]: { ...cfg, enabled: e.target.checked } }))}
                    />
                    <span style={{ minWidth: 80, fontWeight: 600 }}>{key}</span>
                    <input type="number" className="tv-input" style={{ width: 56 }} value={cfg.min} onChange={(e) => setOptRanges((p) => ({ ...p, [key]: { ...cfg, min: Number(e.target.value) } }))} />
                    <span>→</span>
                    <input type="number" className="tv-input" style={{ width: 56 }} value={cfg.max} onChange={(e) => setOptRanges((p) => ({ ...p, [key]: { ...cfg, max: Number(e.target.value) } }))} />
                    <span>pas</span>
                    <input type="number" className="tv-input" style={{ width: 50 }} value={cfg.step} onChange={(e) => setOptRanges((p) => ({ ...p, [key]: { ...cfg, step: Number(e.target.value) } }))} />
                  </div>
                ))}
              </div>
              <div style={{ display: 'flex', alignItems: 'center', gap: 10, marginTop: 12 }}>
                <label style={{ fontSize: 12, display: 'inline-flex', alignItems: 'center', gap: 6 }}>
                  Trier par :
                  <select className="tv-select" value={rankBy} onChange={(e) => setRankBy(e.target.value as any)}>
                    <option value="sharpe_ratio">Sharpe Ratio</option>
                    <option value="profit_factor">Profit Factor</option>
                    <option value="net_profit_pct">Profit Net %</option>
                    <option value="win_rate_pct">Win Rate %</option>
                  </select>
                </label>
                <button type="button" className="tb-btn primary" onClick={runOptimize} disabled={optRunning}>
                  <Play size={14} />
                  <span>{optRunning ? 'Optimisation...' : "Lancer l'optimisation"}</span>
                </button>
              </div>
            </div>

            {optMsg && <div style={{ fontSize: 12, color: 'var(--bull)', fontWeight: 600 }}>{optMsg}</div>}

            {optResult && (
              <div className="table-scroll-region">
                <table className="tv-table">
                  <caption>Résultats optimisation ({optResult.tested_combos} combos)</caption>
                  <thead>
                    <tr>
                      <th>Paramètres</th><th>IS Profit %</th><th>IS Sharpe</th><th>IS PF</th><th>IS MaxDD</th><th>OOS Profit %</th><th>OOS Sharpe</th><th>OOS PF</th><th>Actions</th>
                    </tr>
                  </thead>
                  <tbody>
                    {optResult.results.map((r, i) => (
                      <tr key={i}>
                        <td><code>{JSON.stringify(r.params)}</code></td>
                        <td style={{ color: r.in_sample.net_profit_pct >= 0 ? 'var(--bull)' : 'var(--bear)', fontWeight: 600 }}>{r.in_sample.net_profit_pct.toFixed(2)}%</td>
                        <td>{r.in_sample.sharpe_ratio.toFixed(2)}</td>
                        <td>{r.in_sample.profit_factor.toFixed(2)}</td>
                        <td style={{ color: 'var(--bear)' }}>-{r.in_sample.max_drawdown_pct.toFixed(1)}%</td>
                        <td style={{ color: (r.out_of_sample?.net_profit_pct ?? 0) >= 0 ? 'var(--bull)' : 'var(--bear)', fontWeight: 600 }}>
                          {r.out_of_sample ? `${r.out_of_sample.net_profit_pct.toFixed(2)}%` : '—'}
                        </td>
                        <td>{r.out_of_sample ? r.out_of_sample.sharpe_ratio.toFixed(2) : '—'}</td>
                        <td>{r.out_of_sample ? r.out_of_sample.profit_factor.toFixed(2) : '—'}</td>
                        <td style={{ display: 'flex', gap: 4 }}>
                          <button
                            type="button"
                            className="tb-btn"
                            style={{ padding: '2px 7px', border: '1px solid var(--border)', fontSize: 11 }}
                            title="Appliquer ces paramètres au Backtest"
                            onClick={() => {
                              setStrategyInputs((prev) => ({ ...prev, ...r.params }));
                              setTab('backtest');
                            }}
                          >
                            Appliquer
                          </button>
                          <button
                            type="button"
                            className="tb-btn primary"
                            style={{ padding: '2px 7px', fontSize: 11 }}
                            title="Créer une nouvelle stratégie .py avec ces paramètres optimisés"
                            onClick={async () => {
                              const vName = window.prompt('Nom de la nouvelle variante :', `${strategyId}_opt_${i + 1}`);
                              if (!vName) return;
                              const res = await api.createVariant({
                                strategy_id: strategyId,
                                variant_name: vName,
                                overrides: { ...strategyInputs, ...r.params },
                              });
                              onStrategiesUpdated(res.strategies);
                              setOptMsg(`Variante créée : scripts/strategies/${res.file}`);
                            }}
                          >
                            Créer variante
                          </button>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </div>
        )}

        {/* TAB 3: AUTO DISCOVERY (PERMUTATIONS) */}
        {tab === 'discover' && (
          <div style={{ display: 'flex', flexDirection: 'column', gap: 14 }}>
            <div style={{ background: 'var(--bg-panel)', border: '1px solid var(--border)', borderRadius: 6, padding: 12, display: 'flex', flexWrap: 'wrap', gap: 12, alignItems: 'center', fontSize: 12 }}>
              <label
                style={{ display: 'inline-flex', alignItems: 'center', gap: 6 }}
                title="Nombre minimum de trades sur la période pour qu’une stratégie soit jugée statistiquement significative."
              >
                Min Trades
                <input type="number" className="tv-input" style={{ width: 58 }} value={discMinTrades} onChange={(e) => setDiscMinTrades(Number(e.target.value) || 10)} />
              </label>
              <label
                style={{ display: 'inline-flex', alignItems: 'center', gap: 6 }}
                title="Ratio de Sharpe minimum exigé sur la partie Out-of-Sample (données de validation)."
              >
                Min OOS Sharpe
                <input type="number" className="tv-input" style={{ width: 60 }} step="0.1" value={discMinSharpe} onChange={(e) => setDiscMinSharpe(Number(e.target.value) || 0)} />
              </label>
              <label
                style={{ display: 'inline-flex', alignItems: 'center', gap: 6 }}
                title="Profit Factor minimum (Gains bruts / Pertes brutes) exigé sur la partie Out-of-Sample."
              >
                Min OOS PF
                <input type="number" className="tv-input" style={{ width: 60 }} step="0.1" value={discMinPf} onChange={(e) => setDiscMinPf(Number(e.target.value) || 1)} />
              </label>
              <label
                style={{ display: 'inline-flex', alignItems: 'center', gap: 6 }}
                title="Drawdown maximum toléré sur l’ensemble de la période."
              >
                Max DD %
                <input type="number" className="tv-input" style={{ width: 60 }} value={discMaxDd} onChange={(e) => setDiscMaxDd(Number(e.target.value) || 80)} />
              </label>
              <button
                type="button"
                className="tb-btn primary"
                disabled={discRunning}
                onClick={async () => {
                  setDiscRunning(true);
                  setError(null);
                  setDiscMsg(null);
                  try {
                    const res = await api.discoverStrategies({
                      symbol,
                      provider,
                      timeframe,
                      initial_capital: capital,
                      fee_pct: feePct,
                      slippage_pct: slippagePct,
                      fill_on: fillOn,
                      train_pct: trainPct,
                      min_trades: discMinTrades,
                      min_oos_sharpe: discMinSharpe,
                      min_oos_pf: discMinPf,
                      max_dd_pct: discMaxDd,
                    });
                    setDiscResult(res);
                  } catch (err: any) {
                    setError(err?.message || 'Erreur exploration');
                  } finally {
                    setDiscRunning(false);
                  }
                }}
              >
                <Sparkles size={14} />
                <span>{discRunning ? 'Exploration des permutations...' : `Explorer toutes les permutations (${symbol} ${timeframe})`}</span>
              </button>
            </div>

            {discMsg && <div style={{ fontSize: 12, color: 'var(--bull)', fontWeight: 600 }}>{discMsg}</div>}

            {discResult && (
              <>
                <div style={{ fontSize: 12, color: 'var(--text-muted)' }}>
                  <b>{discResult.tested_combos}</b> permutations testées sur <b>{discResult.bars}</b> barres → <b>{discResult.matched_count}</b> stratégies passent tes filtres (classées par <b>OOS Sharpe</b>).
                </div>
                <div className="table-scroll-region">
                  <table className="tv-table">
                    <caption>Stratégies découvertes</caption>
                    <thead>
                      <tr>
                        <th>Entrée</th><th>Filtre Régime</th><th>Sortie</th><th>Trades</th><th>MaxDD</th><th>IS Sharpe</th><th>OOS Profit%</th><th>OOS Sharpe</th><th>OOS PF</th><th></th>
                      </tr>
                    </thead>
                    <tbody>
                      {discResult.results.length === 0 && (
                        <tr><td colSpan={10} style={{ color: 'var(--text-muted)', padding: 14 }}>Aucune permutation ne passe tes filtres — assouplis légèrement les seuils.</td></tr>
                      )}
                      {discResult.results.map((r: any, idx: number) => (
                        <tr key={idx}>
                          <td><b>{r.entry_label}</b></td>
                          <td>{r.filter_label}</td>
                          <td>{r.exit_label}</td>
                          <td>{r.metrics.total_trades}</td>
                          <td style={{ color: 'var(--bear)' }}>-{r.metrics.max_drawdown_pct.toFixed(1)}%</td>
                          <td>{r.in_sample.sharpe_ratio.toFixed(2)}</td>
                          <td style={{ color: r.out_of_sample.net_profit_pct >= 0 ? 'var(--bull)' : 'var(--bear)', fontWeight: 600 }}>
                            {r.out_of_sample.net_profit_pct >= 0 ? '+' : ''}{r.out_of_sample.net_profit_pct.toFixed(1)}%
                          </td>
                          <td style={{ fontWeight: 700, color: '#7ea6ff' }}>{r.out_of_sample.sharpe_ratio.toFixed(2)}</td>
                          <td>{r.out_of_sample.profit_factor.toFixed(2)}</td>
                          <td>
                            <button
                              type="button"
                              className="tb-btn"
                              style={{ padding: '2px 8px', border: '1px solid var(--border)', fontSize: 11 }}
                              onClick={async () => {
                                const res = await api.exportDiscoveredStrategy({
                                  entry_id: r.entry_id,
                                  filter_id: r.filter_id,
                                  exit_id: r.exit_id,
                                });
                                onStrategiesUpdated(res.strategies);
                                setDiscMsg(`Stratégie exportée : scripts/strategies/${res.file}`);
                              }}
                            >
                              <Save size={12} />
                              <span>Sauver .py</span>
                            </button>
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </>
            )}
          </div>
        )}

        {/* TAB 4: MULTI-ASSET MATRIX */}
        {tab === 'matrix' && (
          <div style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
            <button
              type="button"
              className="tb-btn primary"
              style={{ width: 'fit-content' }}
              disabled={extraLoading}
              onClick={async () => {
                setExtraLoading(true);
                try {
                  const r = await api.runMultiAsset({
                    strategy_id: strategyId, timeframe, inputs: strategyInputs,
                    initial_capital: capital, fee_pct: feePct, slippage_pct: slippagePct, fill_on: fillOn, allow_short: allowShort,
                  });
                  setMatrixRes(r.results);
                } finally { setExtraLoading(false); }
              }}
            >
              <Play size={14} />
              <span>{extraLoading ? 'Calcul sur toute la watchlist...' : `Tester ${strategyId} (${timeframe}) sur toute la Watchlist`}</span>
            </button>

            {matrixRes && (
              <div className="table-scroll-region">
                <table className="tv-table">
                  <caption>Matrice Multi-Actifs ({timeframe})</caption>
                  <thead>
                    <tr><th>Actif</th><th>Barres</th><th>Score</th><th>Profit %</th><th>Win %</th><th>Profit Factor</th><th>MaxDD</th><th>Sharpe</th><th>Trades</th></tr>
                  </thead>
                  <tbody>
                    {matrixRes.map((r) => (
                      <tr key={r.symbol}>
                        <td><b>{r.display_name}</b> <span style={{ color: 'var(--text-muted)', fontSize: 11 }}>({r.symbol})</span></td>
                        <td>{r.bars}</td>
                        <td><ScoreBadge score={r.metrics.algo_score} /></td>
                        <td style={{ color: r.metrics.net_profit_pct >= 0 ? 'var(--bull)' : 'var(--bear)', fontWeight: 600 }}>
                          {r.metrics.net_profit_pct >= 0 ? '+' : ''}{r.metrics.net_profit_pct.toFixed(1)}%
                        </td>
                        <td>{r.metrics.win_rate_pct.toFixed(1)}%</td>
                        <td>{r.metrics.profit_factor.toFixed(2)}</td>
                        <td style={{ color: 'var(--bear)' }}>-{r.metrics.max_drawdown_pct.toFixed(1)}%</td>
                        <td style={{ fontWeight: 700, color: '#7ea6ff' }}>{r.metrics.sharpe_ratio.toFixed(2)}</td>
                        <td>{r.metrics.total_trades}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </div>
        )}

        {/* TAB 5: COMPARATOR */}
        {tab === 'comparator' && (
          <div className="table-scroll-region">
            <table className="tv-table">
              <caption>Historique des backtests sauvegardés</caption>
              <thead>
                <tr>
                  <th>#</th><th>Date</th><th>Stratégie</th><th>Actif</th><th>TF</th><th>Score</th><th>Profit %</th><th>Win%</th><th>PF</th><th>MaxDD</th><th>Sharpe</th><th>Trades</th><th></th>
                </tr>
              </thead>
              <tbody>
                {runs.length === 0 && (
                  <tr><td colSpan={13} style={{ color: 'var(--text-muted)', padding: 14 }}>Aucun backtest sauvegardé pour l'instant.</td></tr>
                )}
                {runs.map((r) => (
                  <tr key={r.id}>
                    <td>{r.id}</td>
                    <td>{new Date(r.created_at).toLocaleString('fr-FR', { month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit' })}</td>
                    <td><b>{r.strategy_id}</b></td>
                    <td>{r.symbol}</td>
                    <td>{r.timeframe}</td>
                    <td><ScoreBadge score={r.metrics.algo_score} /></td>
                    <td style={{ color: r.metrics.net_profit_pct >= 0 ? 'var(--bull)' : 'var(--bear)', fontWeight: 600 }}>
                      {r.metrics.net_profit_pct >= 0 ? '+' : ''}{r.metrics.net_profit_pct.toFixed(2)}%
                    </td>
                    <td>{r.metrics.win_rate_pct.toFixed(1)}%</td>
                    <td>{r.metrics.profit_factor.toFixed(2)}</td>
                    <td style={{ color: 'var(--bear)' }}>-{r.metrics.max_drawdown_pct.toFixed(1)}%</td>
                    <td>{r.metrics.sharpe_ratio.toFixed(2)}</td>
                    <td>{r.metrics.total_trades}</td>
                    <td>
                      <button
                        type="button"
                        onClick={async () => {
                          await api.deleteLabRun(r.id);
                          setRuns((prev) => prev.filter((x) => x.id !== r.id));
                        }}
                        title="Supprimer"
                      >
                        <Trash2 size={13} />
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}

        {/* TAB 4: LOCAL AI (OLLAMA) */}
        {tab === 'ai' && (
          <div style={{ display: 'flex', flexDirection: 'column', gap: 12, maxWidth: 960 }}>
            <div style={{ display: 'flex', alignItems: 'center', gap: 10, padding: 10, background: 'var(--bg-panel)', border: '1px solid var(--border)', borderRadius: 6 }}>
              <span style={{ width: 10, height: 10, borderRadius: '50%', background: aiStatus?.online ? 'var(--bull)' : 'var(--bear)' }} />
              <span style={{ fontSize: 12 }}>
                Ollama local ({aiStatus?.url || '127.0.0.1:11434'}) :{' '}
                <b>{aiStatus?.online ? `Connecté (${aiStatus.models.length} modèle(s))` : 'Hors ligne'}</b>
              </span>
              {aiStatus?.online && aiStatus.models.length > 0 && (
                <select className="tv-select" value={aiModel} onChange={(e) => setAiModel(e.target.value)}>
                  {aiStatus.models.map((m) => (
                    <option key={m} value={m}>{m}</option>
                  ))}
                </select>
              )}
              {!aiStatus?.online && (
                <span style={{ fontSize: 11, color: 'var(--text-muted)' }}>
                  Lance Ollama avec par ex. <code>ollama run qwen2.5-coder:7b</code> pour activer la génération locale.
                </span>
              )}
            </div>

            <textarea
              className="tv-input"
              rows={4}
              placeholder="Décris la stratégie que tu veux créer (ex: Long quand RSI < 30 et close > EMA 200, sortie quand RSI > 70 ou croisement baissier EMA)..."
              value={aiPrompt}
              onChange={(e) => setAiPrompt(e.target.value)}
            />

            <div style={{ display: 'flex', gap: 8 }}>
              <button
                type="button"
                className="tb-btn primary"
                disabled={!aiStatus?.online || !aiModel || !aiPrompt.trim() || aiLoading}
                onClick={async () => {
                  setAiLoading(true);
                  setAiMsg(null);
                  try {
                    const ctx = lastResult
                      ? `Stratégie: ${lastResult.strategy_id} sur ${lastResult.symbol} (${lastResult.timeframe}), Profit=${lastResult.metrics.net_profit_pct}%, Sharpe=${lastResult.metrics.sharpe_ratio}, MaxDD=${lastResult.metrics.max_drawdown_pct}%`
                      : '';
                    const res = await api.generateAiStrategy({ model: aiModel, prompt: aiPrompt, context_summary: ctx });
                    setAiReply(res.reply);
                    if (res.code) setAiCode(res.code);
                  } catch (err: any) {
                    setAiMsg(err?.message || 'Erreur Ollama');
                  } finally {
                    setAiLoading(false);
                  }
                }}
              >
                <Bot size={14} />
                <span>{aiLoading ? 'Génération...' : 'Générer la stratégie'}</span>
              </button>
            </div>

            {aiReply && (
              <div style={{ background: 'var(--bg-panel)', border: '1px solid var(--border)', borderRadius: 6, padding: 12, whiteSpace: 'pre-wrap', fontSize: 12 }}>
                {aiReply}
              </div>
            )}

            {aiCode && (
              <div style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
                <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
                  <input className="tv-input" value={aiFilename} onChange={(e) => setAiFilename(e.target.value)} placeholder="Nom du fichier (ex: ma_strat)" />
                  <button
                    type="button"
                    className="tb-btn primary"
                    onClick={async () => {
                      try {
                        const res = await api.saveAiStrategy({ filename: aiFilename, code: aiCode });
                        onStrategiesUpdated(res.strategies);
                        setAiMsg(`Stratégie sauvegardée : scripts/strategies/${res.file}`);
                      } catch (err: any) {
                        setAiMsg(`Erreur : ${err?.message || err}`);
                      }
                    }}
                  >
                    <Save size={14} />
                    <span>Sauvegarder dans scripts/strategies/</span>
                  </button>
                </div>
                <textarea
                  className="tv-input"
                  rows={12}
                  value={aiCode}
                  onChange={(e) => setAiCode(e.target.value)}
                  style={{ fontFamily: 'Consolas, monospace', fontSize: 12 }}
                />
              </div>
            )}
            {aiMsg && <div style={{ fontSize: 12, color: 'var(--bull)' }}>{aiMsg}</div>}
          </div>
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

      <ScriptPickerDrawer
        open={strategyDrawerOpen}
        title="Bibliothèque de Stratégies Python"
        items={strategies}
        selectedId={strategyId}
        onSelect={(s) => {
          setStrategyId(s.id);
          if (s.backtest_mode) setAllowShort(s.backtest_mode !== 'long_only');
          if (s.backtest_defaults && Object.keys(s.backtest_defaults).length) {
            const risk = s.backtest_defaults;
            setSlPct('');
            setTpPct('');
            setRiskPct('');
            setManualHtfFilter('none');
            setAtrSlMult(risk.atr_sl_mult == null ? '' : String(risk.atr_sl_mult));
            setAtrTpMult(risk.atr_tp_mult == null ? '' : String(risk.atr_tp_mult));
            setTrailingPct(risk.trailing_stop_pct == null ? '' : String(risk.trailing_stop_pct));
          }
          // Initialize with .py defaults, then overlay optimized params from best SQLite run if available
          const nextInputs: Record<string, any> = {};
          for (const inp of s.inputs) nextInputs[inp.key] = inp.default;
          if (s.best_params && s.inputs.length > 0) {
            const validKeys = new Set(s.inputs.map((inp) => inp.key));
            for (const [k, v] of Object.entries(s.best_params)) {
              if (validKeys.has(k)) nextInputs[k] = v;
            }
          }
          setStrategyInputs(nextInputs);
        }}
        onClose={() => setStrategyDrawerOpen(false)}
      />
    </div>
  );
};

const MetricsRow: React.FC<{ title: string; m: BacktestMetrics; highlightOos?: boolean }> = ({
  title,
  m,
  highlightOos,
}) => (
  <div
    style={{
      background: 'var(--bg-panel)',
      border: `1px solid ${highlightOos ? '#2962ff66' : 'var(--border)'}`,
      borderRadius: 6,
      padding: 10,
    }}
  >
    <div style={{ fontSize: 11, fontWeight: 700, color: highlightOos ? '#7ea6ff' : 'var(--text-muted)', marginBottom: 8, textTransform: 'uppercase', display: 'flex', alignItems: 'center', gap: 8 }}>
      <span>{title}</span>
      {m.algo_score !== undefined && <ScoreBadge score={m.algo_score} />}
      {m.total_trades < 30 && (
        <span style={{ color: 'var(--warn)', fontWeight: 600, textTransform: 'none' }}>
          ⚠ Échantillon faible ({m.total_trades} trades &lt; 30)
        </span>
      )}
    </div>
    <div className="metrics-grid" style={{ marginBottom: 0 }}>
      <MiniStat label="Profit Net" value={`${m.net_profit_pct >= 0 ? '+' : ''}${m.net_profit_pct.toFixed(2)}%`} color={m.net_profit_pct >= 0 ? 'var(--bull)' : 'var(--bear)'} />
      <MiniStat label="Win Rate" value={`${m.win_rate_pct.toFixed(1)}% (${m.winning_trades}/${m.total_trades})`} />
      <MiniStat label="Profit Factor" value={m.profit_factor.toFixed(2)} />
      <MiniStat label="Max DD" value={`-${m.max_drawdown_pct.toFixed(2)}%`} color="var(--bear)" />
      <MiniStat label="Sharpe" value={m.sharpe_ratio.toFixed(2)} />
      <MiniStat label="Buy & Hold" value={`${m.buy_and_hold_pct >= 0 ? '+' : ''}${m.buy_and_hold_pct.toFixed(2)}%`} />
    </div>
  </div>
);

const ScoreBadge: React.FC<{ score?: number }> = ({ score }) => {
  if (score === undefined || score === null) return <span style={{ color: 'var(--text-muted)' }}>—</span>;
  const color = score >= 65 ? 'var(--bull)' : score >= 45 ? 'var(--warn)' : 'var(--bear)';
  const bg = score >= 65 ? 'rgba(38,166,154,0.18)' : score >= 45 ? 'rgba(255,152,0,0.18)' : 'rgba(239,83,80,0.18)';
  return (
    <span
      title="Score global (0–100) : Sharpe (30) + Profit Factor (25) + Contrôle Drawdown (25) + Nombre de trades (20)"
      style={{
        fontSize: 11,
        fontWeight: 700,
        padding: '2px 7px',
        borderRadius: 4,
        background: bg,
        color,
        whiteSpace: 'nowrap',
      }}
    >
      {score}/100
    </span>
  );
};

const MiniStat: React.FC<{ label: string; value: string; color?: string }> = ({ label, value, color }) => (
  <div className="metric-card">
    <div className="metric-label">{label}</div>
    <div className="metric-value" style={{ fontSize: 14, color }}>{value}</div>
  </div>
);
