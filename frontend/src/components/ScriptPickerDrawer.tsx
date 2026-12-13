import React, { useEffect, useMemo, useState } from 'react';
import { Activity, Landmark, Search, X, Zap } from 'lucide-react';
import type { ScriptMeta } from '../types';

const PROFILE_META: Record<string, { label: string; color: string; icon: React.ReactNode }> = {
  investisseur: { label: 'Investisseur', color: '#38bdf8', icon: <Landmark size={11} /> },
  swing: { label: 'Swing', color: '#a78bfa', icon: <Activity size={11} /> },
  actif: { label: 'Actif', color: '#fb923c', icon: <Zap size={11} /> },
};

interface ScriptPickerDrawerProps {
  open: boolean;
  title: string;
  items: ScriptMeta[];
  selectedId?: string;
  onSelect: (item: ScriptMeta) => void;
  onClose: () => void;
}

export const ScriptPickerDrawer: React.FC<ScriptPickerDrawerProps> = ({
  open,
  title,
  items,
  selectedId,
  onSelect,
  onClose,
}) => {
  const [query, setQuery] = useState('');
  const [filter, setFilter] = useState<string>('all');

  useEffect(() => {
    if (!open) return;
    setQuery('');
    setFilter('all');
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') onClose();
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [open, onClose]);

  const filtered = useMemo(() => {
    const q = query.trim().toLowerCase();
    return items.filter((it) => {
      if (filter === 'overlay' && !it.overlay) return false;
      if (filter === 'osc' && it.overlay) return false;
      if (filter === 'auto' && !it.id.startsWith('auto_')) return false;
      if (filter === 'bench' && !it.id.startsWith('bench_')) return false;
      if (filter === 'investisseur' && it.profile !== 'investisseur') return false;
      if (!q) return true;
      return (
        it.name.toLowerCase().includes(q) ||
        it.id.toLowerCase().includes(q) ||
        (it.description || '').toLowerCase().includes(q)
      );
    });
  }, [items, query, filter]);

  if (!open) return null;

  const isIndicator = items[0]?.kind === 'indicator';

  return (
    <div
      onClick={onClose}
      style={{
        position: 'fixed',
        inset: 0,
        background: 'rgba(0, 0, 0, 0.45)',
        zIndex: 80,
        display: 'flex',
        alignItems: 'center',
        justifyContent: 'center',
        padding: 16,
      }}
    >
      <section
        onClick={(e) => e.stopPropagation()}
        aria-label={title}
        style={{
          width: 'min(1160px, 95vw)',
          height: '78vh',
          maxHeight: 780,
          background: 'var(--bg-panel)',
          border: '1px solid var(--border)',
          borderRadius: 10,
          boxShadow: '0 24px 64px rgba(0, 0, 0, 0.6)',
          display: 'flex',
          flexDirection: 'column',
          overflow: 'hidden',
        }}
      >
        {/* Header */}
        <div
          style={{
            display: 'flex',
            alignItems: 'center',
            gap: 10,
            padding: '10px 14px',
            borderBottom: '1px solid var(--border)',
            flexWrap: 'wrap',
          }}
        >
          <strong style={{ fontSize: 14 }}>{title} ({filtered.length})</strong>

          <div style={{ position: 'relative', display: 'flex', alignItems: 'center', flex: 1, minWidth: 180 }}>
            <Search size={14} style={{ position: 'absolute', left: 9, color: 'var(--text-muted)' }} />
            <input
              type="search"
              autoFocus
              className="tv-input"
              placeholder="Rechercher..."
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              style={{ paddingLeft: 28, width: '100%' }}
            />
          </div>

          <div style={{ display: 'flex', gap: 4 }}>
            {(isIndicator
              ? [
                  ['all', 'Tous'],
                  ['overlay', 'Overlay'],
                  ['osc', 'Oscillateurs'],
                ]
              : [
                  ['all', 'Toutes'],
                  ['auto', 'Auto'],
                  ['bench', 'Bench'],
                  ['investisseur', 'Investisseur'],
                ]
            ).map(([k, lbl]) => (
              <button
                key={k}
                type="button"
                className={`bt-tab ${filter === k ? 'active' : ''}`}
                onClick={() => setFilter(k)}
              >
                {lbl}
              </button>
            ))}
          </div>

          <button type="button" className="tb-btn" onClick={onClose} aria-label="Fermer">
            <X size={16} />
          </button>
        </div>

        {/* Single-column compact single-line list */}
        <div
          style={{
            flex: 1,
            overflowY: 'auto',
            padding: '6px 8px',
            display: 'flex',
            flexDirection: 'column',
            gap: 2,
          }}
        >
          {filtered.map((item) => {
            const isSel = item.id === selectedId;
            const badgeText = isIndicator
              ? item.overlay
                ? 'Overlay'
                : 'Oscillateur'
              : item.id.startsWith('auto_')
                ? 'Auto'
                : item.id.startsWith('bench_')
                  ? 'Bench'
                  : 'Perso';
            const badgeColor =
              badgeText === 'Overlay' || badgeText === 'Auto' ? '#26a69a' : '#7ea6ff';

            const paramsSummary =
              item.inputs && item.inputs.length > 0
                ? item.inputs
                    .map((inp) => {
                      const val =
                        item.best_params && item.best_params[inp.key] !== undefined
                          ? item.best_params[inp.key]
                          : inp.default;
                      return `${inp.key} = ${val}`;
                    })
                    .join('\n')
                : 'Aucun paramètre configurable';
            const hoverTooltip = item.best_context
              ? `Paramètres chargés (${item.best_context}) :\n${paramsSummary}`
              : `Paramètres par défaut :\n${paramsSummary}`;

            return (
              <button
                key={item.id}
                type="button"
                title={hoverTooltip}
                onClick={() => {
                  onSelect(item);
                  onClose();
                }}
                className="wl-row"
                style={{
                  display: 'grid',
                  gridTemplateColumns: 'auto 1fr auto auto',
                  alignItems: 'center',
                  gap: 10,
                  width: '100%',
                  minHeight: 32,
                  padding: '5px 10px',
                  borderRadius: 5,
                  textAlign: 'left',
                  background: isSel ? 'rgba(41, 98, 255, 0.16)' : 'transparent',
                  borderLeft: `2px solid ${isSel ? 'var(--accent)' : 'transparent'}`,
                }}
              >
                <span style={{ fontWeight: 600, fontSize: 12.5, whiteSpace: 'nowrap' }}>
                  {item.name}
                </span>
                <span
                  style={{
                    fontSize: 11.5,
                    color: 'var(--text-muted)',
                    overflow: 'hidden',
                    textOverflow: 'ellipsis',
                    whiteSpace: 'nowrap',
                  }}
                >
                  {item.description || item.file}
                </span>
                {!isIndicator && (item.profile || item.best_score != null) ? (
                  <span style={{ display: 'inline-flex', alignItems: 'center', gap: 5, whiteSpace: 'nowrap' }}>
                    {item.profile && PROFILE_META[item.profile] && (
                      <span
                        title={`Profil : ${PROFILE_META[item.profile].label}`}
                        style={{
                          display: 'inline-flex',
                          alignItems: 'center',
                          gap: 3,
                          fontSize: 10,
                          fontWeight: 600,
                          padding: '1px 6px',
                          borderRadius: 4,
                          background: `${PROFILE_META[item.profile].color}22`,
                          color: PROFILE_META[item.profile].color,
                          whiteSpace: 'nowrap',
                        }}
                      >
                        {PROFILE_META[item.profile].icon}
                        <span>{PROFILE_META[item.profile].label}</span>
                      </span>
                    )}
                    {item.best_score != null && (
                      <span
                        title={`Meilleur score enregistré (${item.best_context || 'SQLite'})`}
                        style={{
                          fontSize: 10.5,
                          fontWeight: 700,
                          padding: '1px 6px',
                          borderRadius: 4,
                          background:
                            item.best_score >= 65
                              ? 'rgba(38,166,154,0.18)'
                              : item.best_score >= 45
                                ? 'rgba(255,152,0,0.18)'
                                : 'rgba(239,83,80,0.18)',
                          color:
                            item.best_score >= 65
                              ? 'var(--bull)'
                              : item.best_score >= 45
                                ? 'var(--warn)'
                                : 'var(--bear)',
                          whiteSpace: 'nowrap',
                        }}
                      >
                        {item.best_score}/100
                      </span>
                    )}
                  </span>
                ) : (
                  <span />
                )}
                <span
                  style={{
                    fontSize: 10,
                    padding: '1px 6px',
                    borderRadius: 4,
                    background: `${badgeColor}22`,
                    color: badgeColor,
                    whiteSpace: 'nowrap',
                  }}
                >
                  {badgeText}
                </span>
              </button>
            );
          })}
        </div>
      </section>
    </div>
  );
};
