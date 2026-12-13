import React, { useMemo, useState } from 'react';
import { ChevronDown, ChevronRight, Flag, Plus, RefreshCw, Trash2 } from 'lucide-react';
import type { WatchlistItem } from '../types';

const FLAG_CYCLE: (string | null)[] = [null, 'orange', 'blue', 'green', 'red'];
const FLAG_COLORS: Record<string, string> = {
  orange: '#ff9800',
  blue: '#2962ff',
  green: '#26a69a',
  red: '#ef5350',
};

interface WatchlistProps {
  items: WatchlistItem[];
  activeSymbol: string;
  onSelect: (item: WatchlistItem) => void;
  onToggleFlag: (symbol: string, nextFlag: string | null) => void;
  onDelete: (symbol: string) => void;
  onAdd: (symbol: string, section: string) => Promise<void>;
  onRefreshAll: () => Promise<void>;
  refreshing: boolean;
}

export const Watchlist: React.FC<WatchlistProps> = ({
  items,
  activeSymbol,
  onSelect,
  onToggleFlag,
  onDelete,
  onAdd,
  onRefreshAll,
  refreshing,
}) => {
  const [collapsed, setCollapsed] = useState<Record<string, boolean>>({});
  const [adding, setAdding] = useState(false);
  const [newSym, setNewSym] = useState('');
  const [newSection, setNewSection] = useState('EN COURS');

  const sections = useMemo(() => {
    const map = new Map<string, WatchlistItem[]>();
    for (const item of items) {
      const sec = item.section || 'WATCHLIST';
      if (!map.has(sec)) map.set(sec, []);
      map.get(sec)!.push(item);
    }
    return Array.from(map.entries());
  }, [items]);

  const formatPrice = (p: number | null) => {
    if (p == null) return '—';
    if (p >= 1000) return p.toLocaleString('fr-FR', { maximumFractionDigits: 2 });
    if (p >= 1) return p.toLocaleString('fr-FR', { maximumFractionDigits: 3 });
    return p.toLocaleString('fr-FR', { maximumFractionDigits: 5 });
  };

  return (
    <aside className="watchlist-panel" aria-label="Watchlist">
      <div className="watchlist-header">
        <span>WATCHLIST</span>
        <div style={{ display: 'flex', gap: 4 }}>
          <button
            type="button"
            className="tb-btn"
            style={{ padding: 4 }}
            onClick={() => setAdding((v) => !v)}
            title="Ajouter un ticker"
          >
            <Plus size={14} />
          </button>
          <button
            type="button"
            className="tb-btn"
            style={{ padding: 4 }}
            onClick={onRefreshAll}
            disabled={refreshing}
            title="Tout rafraîchir et mettre en cache SQLite"
          >
            <RefreshCw size={13} />
          </button>
        </div>
      </div>

      {adding && (
        <form
          onSubmit={async (e) => {
            e.preventDefault();
            if (!newSym.trim()) return;
            await onAdd(newSym.trim().toUpperCase(), newSection.trim() || 'WATCHLIST');
            setNewSym('');
            setAdding(false);
          }}
          style={{
            padding: 8,
            borderBottom: '1px solid var(--border)',
            display: 'flex',
            flexDirection: 'column',
            gap: 6,
            background: 'var(--bg-elevated)',
          }}
        >
          <input
            className="tv-input"
            placeholder="Ticker (ex: BTC/USDT, AAPL, CW8.PA)"
            value={newSym}
            onChange={(e) => setNewSym(e.target.value)}
            autoFocus
          />
          <div style={{ display: 'flex', gap: 6 }}>
            <input
              className="tv-input"
              style={{ flex: 1 }}
              placeholder="Section"
              value={newSection}
              onChange={(e) => setNewSection(e.target.value)}
            />
            <button type="submit" className="tb-btn primary" style={{ padding: '4px 10px' }}>
              OK
            </button>
          </div>
        </form>
      )}

      <div className="watchlist-scroll">
        {sections.map(([sectionName, rows]) => {
          const isCollapsed = !!collapsed[sectionName];
          return (
            <div key={sectionName}>
              <button
                type="button"
                className="wl-section-header"
                onClick={() => setCollapsed((prev) => ({ ...prev, [sectionName]: !prev[sectionName] }))}
              >
                {isCollapsed ? <ChevronRight size={12} /> : <ChevronDown size={12} />}
                <span>{sectionName}</span>
                <span style={{ marginLeft: 'auto', opacity: 0.6 }}>{rows.length}</span>
              </button>

              {!isCollapsed &&
                rows.map((item) => {
                  const isActive = item.symbol === activeSymbol;
                  const chg = item.change_pct;
                  const flagColor = item.flag ? FLAG_COLORS[item.flag] : undefined;
                  return (
                    <div
                      key={item.symbol}
                      className={`wl-row ${isActive ? 'active' : ''}`}
                      onClick={() => onSelect(item)}
                    >
                      <button
                        type="button"
                        onClick={(e) => {
                          e.stopPropagation();
                          const idx = FLAG_CYCLE.indexOf(item.flag);
                          const next = FLAG_CYCLE[(idx + 1) % FLAG_CYCLE.length];
                          onToggleFlag(item.symbol, next);
                        }}
                        title="Changer le drapeau"
                        style={{ padding: 0, display: 'flex', alignItems: 'center' }}
                      >
                        <Flag
                          size={11}
                          color={flagColor || '#3a3e4b'}
                          fill={flagColor || 'transparent'}
                        />
                      </button>

                      <div className="wl-sym" title={`${item.display_name} (${item.symbol})`}>
                        {item.display_name}
                      </div>

                      <div className="wl-price">{formatPrice(item.last_price)}</div>

                      <div className={`wl-chg ${chg != null && chg >= 0 ? 'pos' : 'neg'}`}>
                        {chg != null ? `${chg >= 0 ? '+' : ''}${chg.toFixed(2)}%` : '—'}
                      </div>

                      <button
                        type="button"
                        onClick={(e) => {
                          e.stopPropagation();
                          onDelete(item.symbol);
                        }}
                        title="Retirer de la watchlist"
                        style={{ opacity: 0.4, padding: 0, display: 'flex', alignItems: 'center' }}
                      >
                        <Trash2 size={11} />
                      </button>
                    </div>
                  );
                })}
            </div>
          );
        })}
      </div>
    </aside>
  );
};
