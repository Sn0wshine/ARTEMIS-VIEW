import React, { useEffect, useRef, useState } from 'react';
import {
  Activity,
  CandlestickChart,
  Code2,
  Database,
  FlaskConical,
  LineChart,
  PanelRight,
  RefreshCw,
  Save,
  Search,
  Sparkles,
  X,
} from 'lucide-react';
import { api } from '../api';
import type { ScriptMeta, SearchSymbolResult } from '../types';
import { ScriptPickerDrawer } from './ScriptPickerDrawer';

const QUICK_TFS = ['1m', '5m', '15m', '30m', '1h', '4h', '1d', '1w', '1M'];

interface TopBarProps {
  symbol: string;
  displayName: string;
  provider: string;
  timeframe: string;
  onSelectSymbol: (sym: string, provider: string, displayName?: string) => void;
  onSelectTimeframe: (tf: string) => void;
  chartStyle: 'candles' | 'line';
  onToggleChartStyle: () => void;
  availableIndicators: ScriptMeta[];
  onAddIndicator: (script: ScriptMeta) => void;
  backtestOpen: boolean;
  onToggleBacktest: () => void;
  editorOpen: boolean;
  onToggleEditor: () => void;
  onOpenHistory: () => void;
  watchlistOpen: boolean;
  onToggleWatchlist: () => void;
  onRefreshCandles: () => void;
  loadingCandles: boolean;
  hotReloadNotice: string | null;
  layoutDirty: boolean;
  lastSavedAt: string | null;
  onSaveLayout: () => void;
}

export const TopBar: React.FC<TopBarProps> = ({
  symbol,
  displayName,
  provider,
  timeframe,
  onSelectSymbol,
  onSelectTimeframe,
  chartStyle,
  onToggleChartStyle,
  availableIndicators,
  onAddIndicator,
  backtestOpen,
  onToggleBacktest,
  editorOpen,
  onToggleEditor,
  onOpenHistory,
  watchlistOpen,
  onToggleWatchlist,
  onRefreshCandles,
  loadingCandles,
  hotReloadNotice,
  layoutDirty,
  lastSavedAt,
  onSaveLayout,
}) => {
  const searchDialogRef = useRef<HTMLDialogElement>(null);
  const [indDrawerOpen, setIndDrawerOpen] = useState(false);
  const [query, setQuery] = useState('');
  const [results, setResults] = useState<SearchSymbolResult[]>([]);
  const [searching, setSearching] = useState(false);

  // Fallback click-outside dismiss for browsers without native closedby="any"
  useEffect(() => {
    if ('closedBy' in HTMLDialogElement.prototype) return;
    const dialogs = [searchDialogRef.current].filter(Boolean) as HTMLDialogElement[];
    const handlers: Array<() => void> = [];
    const outside = (e: PointerEvent, d: HTMLDialogElement) => {
      const r = d.getBoundingClientRect();
      return e.clientX < r.left || e.clientX > r.right || e.clientY < r.top || e.clientY > r.bottom;
    };
    for (const d of dialogs) {
      let downOut = false;
      const onDown = (e: PointerEvent) => {
        downOut = outside(e, d);
      };
      const onUp = (e: PointerEvent) => {
        if (downOut && outside(e, d)) d.close();
      };
      d.addEventListener('pointerdown', onDown);
      d.addEventListener('pointerup', onUp);
      handlers.push(() => {
        d.removeEventListener('pointerdown', onDown);
        d.removeEventListener('pointerup', onUp);
      });
    }
    return () => handlers.forEach((h) => h());
  }, []);

  useEffect(() => {
    if (!query.trim()) {
      setResults([]);
      return;
    }
    const timer = setTimeout(async () => {
      setSearching(true);
      try {
        const res = await api.searchSymbols(query.trim());
        setResults(res.results);
      } catch {
        setResults([]);
      } finally {
        setSearching(false);
      }
    }, 220);
    return () => clearTimeout(timer);
  }, [query]);

  return (
    <header className="topbar">
      <div style={{ display: 'flex', alignItems: 'center', gap: 6, fontWeight: 700, color: '#7ea6ff', marginRight: 4 }}>
        <Sparkles size={16} />
        <span>ArtemisView</span>
      </div>

      <div className="topbar-divider" />

      {/* Symbol selector */}
      <button
        type="button"
        className="tb-btn"
        style={{ fontWeight: 700, fontSize: 13 }}
        onClick={() => {
          setQuery('');
          searchDialogRef.current?.showModal();
        }}
        title="Changer d'actif (Binance / Yahoo Finance)"
      >
        <Search size={14} />
        <span>{displayName || symbol}</span>
        <span
          style={{
            fontSize: 10,
            padding: '1px 5px',
            borderRadius: 3,
            background: provider === 'binance' ? 'rgba(243,186,47,0.18)' : 'rgba(126,166,255,0.18)',
            color: provider === 'binance' ? '#f3ba2f' : '#7ea6ff',
            textTransform: 'uppercase',
          }}
        >
          {provider}
        </span>
      </button>

      <div className="topbar-divider" />

      {/* Timeframes */}
      <div className="tf-group" role="group" aria-label="Timeframe">
        {QUICK_TFS.map((tf) => (
          <button
            key={tf}
            type="button"
            className={`tf-btn ${timeframe === tf ? 'active' : ''}`}
            onClick={() => onSelectTimeframe(tf)}
          >
            {tf}
          </button>
        ))}
      </div>

      <div className="topbar-divider" />

      {/* Chart Style toggle (Candles / Close Line) */}
      <button
        type="button"
        className={`tb-btn ${chartStyle === 'line' ? 'active' : ''}`}
        onClick={onToggleChartStyle}
        title={chartStyle === 'candles' ? 'Passer en courbe (Close uniquement)' : 'Passer en bougies (OHLC)'}
        aria-label="Basculer bougies / courbe"
      >
        {chartStyle === 'candles' ? <LineChart size={15} /> : <CandlestickChart size={15} />}
      </button>

      <div className="topbar-divider" />

      {/* Indicators button */}
      <button
        type="button"
        className="tb-btn"
        title="Ajouter un indicateur Python sur le graphique ou en sous-panneau"
        onClick={() => setIndDrawerOpen(true)}
      >
        <Activity size={15} />
        <span>Indicateurs</span>
      </button>

      {/* Labo toggle (replaces Backtest) */}
      <button
        type="button"
        className={`tb-btn ${backtestOpen ? 'active' : ''}`}
        onClick={onToggleBacktest}
        title="Ouvrir le Laboratoire (Backtest IS/OOS, Optimiseur, Comparateur, IA)"
      >
        <FlaskConical size={15} />
        <span>Labo</span>
      </button>

      {/* Code Editor toggle */}
      <button
        type="button"
        className={`tb-btn ${editorOpen ? 'active' : ''}`}
        title="Ouvrir l’éditeur de code Python intégré (hot-reload)"
        onClick={onToggleEditor}
      >
        <Code2 size={15} />
        <span>Éditeur</span>
      </button>

      {/* Deep History / Stitching / Indices */}
      <button
        type="button"
        className="tb-btn"
        onClick={onOpenHistory}
        title="Historique profond, stitching multi-exchanges, CSV et indices synthétiques"
      >
        <Database size={14} />
        <span>Historique</span>
      </button>

      {/* Save Layout (manual + 3-min autosave) */}
      <button
        type="button"
        className="tb-btn"
        onClick={onSaveLayout}
        title={
          lastSavedAt
            ? `Sauvegarder le layout (Ctrl+S) · Dernière sauvegarde : ${lastSavedAt} · Autosauvegarde toutes les 3 min`
            : 'Sauvegarder le layout (Ctrl+S) · Autosauvegarde toutes les 3 min'
        }
        style={{
          color: layoutDirty ? 'var(--accent)' : 'var(--text-muted)',
          fontWeight: layoutDirty ? 600 : 400,
        }}
      >
        <Save size={14} />
        <span>{layoutDirty ? 'Sauver •' : 'Sauvé'}</span>
      </button>

      {/* Refresh candles */}
      <button
        type="button"
        className="tb-btn"
        onClick={onRefreshCandles}
        title="Rafraîchir les bougies depuis le feed"
      >
        <RefreshCw size={14} style={{ animation: loadingCandles ? 'spin 1s linear infinite' : undefined }} />
      </button>

      {hotReloadNotice && (
        <span
          style={{
            fontSize: 11,
            color: '#26a69a',
            background: 'rgba(38,166,154,0.14)',
            padding: '3px 8px',
            borderRadius: 4,
          }}
        >
          {hotReloadNotice}
        </span>
      )}

      <div style={{ flex: 1 }} />

      {/* Toggle Watchlist */}
      <button
        type="button"
        className={`tb-btn ${watchlistOpen ? 'active' : ''}`}
        onClick={onToggleWatchlist}
        title="Afficher / Masquer la Watchlist"
      >
        <PanelRight size={15} />
      </button>

      {/* Native Symbol Search Modal */}
      <dialog
        ref={searchDialogRef}
        className="tv-dialog"
        aria-labelledby="sym-search-title"
        {...({ closedby: 'any' } as any)}
      >
        <div
          style={{
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'space-between',
            padding: '12px 16px',
            borderBottom: '1px solid var(--border)',
          }}
        >
          <h1 id="sym-search-title" style={{ margin: 0, fontSize: 15 }}>
            Rechercher un symbole (Binance / Yahoo Finance)
          </h1>
          <button type="button" onClick={() => searchDialogRef.current?.close()} aria-label="Fermer">
            <X size={16} />
          </button>
        </div>
        <div style={{ padding: 14 }}>
          <input
            type="search"
            autoFocus
            className="tv-input"
            style={{ width: '100%', padding: '8px 10px', fontSize: 13 }}
            placeholder="Ex: BTC, SOL, AAPL, SCWX.DE, VVSM.DE, EURUSD=X..."
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === 'Enter' && results.length > 0) {
                const r = results[0];
                onSelectSymbol(r.symbol, r.provider, r.display_name);
                searchDialogRef.current?.close();
              }
            }}
          />
          <div style={{ marginTop: 10, maxHeight: 320, overflowY: 'auto' }}>
            {searching && <div style={{ padding: 10, color: 'var(--text-muted)' }}>Recherche...</div>}
            {!searching && results.length === 0 && query.trim() && (
              <div style={{ padding: 10, color: 'var(--text-muted)' }}>Aucun résultat.</div>
            )}
            {results.map((r) => (
              <div
                key={`${r.provider}-${r.symbol}`}
                onClick={() => {
                  onSelectSymbol(r.symbol, r.provider, r.display_name);
                  searchDialogRef.current?.close();
                }}
                style={{
                  display: 'flex',
                  alignItems: 'center',
                  justifyContent: 'space-between',
                  padding: '8px 10px',
                  borderRadius: 4,
                  cursor: 'pointer',
                }}
                className="wl-row"
              >
                <div>
                  <div style={{ fontWeight: 600 }}>{r.symbol}</div>
                  <div style={{ fontSize: 11, color: 'var(--text-muted)' }}>{r.display_name}</div>
                </div>
                <span
                  style={{
                    fontSize: 10,
                    padding: '2px 6px',
                    borderRadius: 3,
                    background: 'var(--bg-elevated)',
                    textTransform: 'uppercase',
                  }}
                >
                  {r.provider} · {r.asset_class}
                </span>
              </div>
            ))}
          </div>
        </div>
      </dialog>

      {/* Wide Bottom Drawer for Indicators */}
      <ScriptPickerDrawer
        open={indDrawerOpen}
        title="Bibliothèque d'Indicateurs Python"
        items={availableIndicators}
        onSelect={(ind) => onAddIndicator(ind)}
        onClose={() => setIndDrawerOpen(false)}
      />
    </header>
  );
};
