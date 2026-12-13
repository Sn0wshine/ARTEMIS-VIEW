import React, { useEffect, useRef, useState } from 'react';
import { X } from 'lucide-react';
import type { ScriptInputSchema } from '../types';

interface IndicatorSettingsDialogProps {
  open: boolean;
  title: string;
  schema: ScriptInputSchema[];
  values: Record<string, any>;
  plots?: { id: string; title: string; color: string }[];
  onApply: (nextValues: Record<string, any>) => void;
  onClose: () => void;
}

export const IndicatorSettingsDialog: React.FC<IndicatorSettingsDialogProps> = ({
  open,
  title,
  schema,
  values,
  plots,
  onApply,
  onClose,
}) => {
  const dialogRef = useRef<HTMLDialogElement>(null);
  const [draft, setDraft] = useState<Record<string, any>>(values);

  useEffect(() => {
    setDraft(values);
  }, [values, open]);

  useEffect(() => {
    const el = dialogRef.current;
    if (!el) return;
    if (open && !el.open) {
      el.showModal();
    } else if (!open && el.open) {
      el.close();
    }
  }, [open]);

  // Group inputs by group name
  const groups = Array.from(
    schema.reduce((acc, inp) => {
      const g = inp.group || 'General';
      if (!acc.has(g)) acc.set(g, []);
      acc.get(g)!.push(inp);
      return acc;
    }, new Map<string, ScriptInputSchema[]>())
  );

  return (
    <dialog
      ref={dialogRef}
      className="tv-dialog"
      aria-labelledby="ind-settings-title"
      onClose={onClose}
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
        <h1 id="ind-settings-title" style={{ margin: 0, fontSize: 15 }}>
          Paramètres — {title}
        </h1>
        <button type="button" onClick={() => dialogRef.current?.close()} aria-label="Fermer">
          <X size={16} />
        </button>
      </div>

      <form
        method="dialog"
        onSubmit={(e) => {
          e.preventDefault();
          onApply(draft);
          dialogRef.current?.close();
        }}
        style={{ display: 'flex', flexDirection: 'column', minHeight: 0, flex: 1 }}
      >
        <div style={{ padding: 16, overflowY: 'auto', display: 'flex', flexDirection: 'column', gap: 14 }}>
          {groups.map(([groupName, fields]) => (
            <div key={groupName}>
              <div
                style={{
                  fontSize: 11,
                  fontWeight: 700,
                  textTransform: 'uppercase',
                  color: 'var(--text-muted)',
                  marginBottom: 8,
                  letterSpacing: '0.04em',
                }}
              >
                {groupName}
              </div>
              <div style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
                {fields.map((f) => {
                  const val = draft[f.key] ?? f.default;
                  return (
                    <label
                      key={f.key}
                      style={{
                        display: 'flex',
                        alignItems: 'center',
                        justifyContent: 'space-between',
                        gap: 12,
                      }}
                    >
                      <span>{f.label}</span>
                      {f.type === 'bool' ? (
                        <input
                          type="checkbox"
                          checked={Boolean(val)}
                          onChange={(e) => setDraft((p) => ({ ...p, [f.key]: e.target.checked }))}
                        />
                      ) : f.type === 'select' ? (
                        <select
                          className="tv-select"
                          value={String(val)}
                          onChange={(e) => setDraft((p) => ({ ...p, [f.key]: e.target.value }))}
                        >
                          {(f.options || []).map((opt) => (
                            <option key={opt} value={opt}>
                              {opt}
                            </option>
                          ))}
                        </select>
                      ) : f.type === 'color' ? (
                        <input
                          type="color"
                          value={String(val)}
                          onChange={(e) => setDraft((p) => ({ ...p, [f.key]: e.target.value }))}
                        />
                      ) : (
                        <input
                          type="number"
                          className="tv-input"
                          style={{ width: 100, textAlign: 'right' }}
                          value={val}
                          min={f.min ?? undefined}
                          max={f.max ?? undefined}
                          step={f.step ?? (f.type === 'float' ? 0.1 : 1)}
                          onChange={(e) =>
                            setDraft((p) => ({
                              ...p,
                              [f.key]: f.type === 'int' ? parseInt(e.target.value, 10) || 0 : parseFloat(e.target.value) || 0,
                            }))
                          }
                        />
                      )}
                    </label>
                  );
                })}
              </div>
            </div>
          ))}

          {plots && plots.length > 0 && (
            <div>
              <div
                style={{
                  fontSize: 11,
                  fontWeight: 700,
                  textTransform: 'uppercase',
                  color: 'var(--text-muted)',
                  marginBottom: 8,
                  letterSpacing: '0.04em',
                }}
              >
                Style / Lignes affichées
              </div>
              <div style={{ display: 'flex', flexDirection: 'column', gap: 7 }}>
                {plots.map((pl) => {
                  const hiddenList: string[] = Array.isArray(draft.__hiddenPlots) ? draft.__hiddenPlots : [];
                  const isVisible = !hiddenList.includes(pl.id) && !hiddenList.includes(pl.title);
                  return (
                    <label
                      key={pl.id}
                      style={{
                        display: 'flex',
                        alignItems: 'center',
                        justifyContent: 'space-between',
                        gap: 10,
                        fontSize: 12.5,
                        cursor: 'pointer',
                      }}
                    >
                      <span style={{ display: 'inline-flex', alignItems: 'center', gap: 8 }}>
                        <span
                          style={{
                            width: 10,
                            height: 10,
                            borderRadius: 2,
                            background: pl.color,
                            display: 'inline-block',
                          }}
                        />
                        <span>{pl.title}</span>
                      </span>
                      <input
                        type="checkbox"
                        checked={isVisible}
                        onChange={(e) => {
                          const nextHidden = e.target.checked
                            ? hiddenList.filter((x) => x !== pl.id && x !== pl.title)
                            : [...hiddenList, pl.id];
                          setDraft((p) => ({ ...p, __hiddenPlots: nextHidden }));
                        }}
                      />
                    </label>
                  );
                })}
              </div>
            </div>
          )}
        </div>

        <div
          style={{
            display: 'flex',
            justifyContent: 'space-between',
            alignItems: 'center',
            gap: 8,
            padding: '10px 16px',
            borderTop: '1px solid var(--border)',
          }}
        >
          <button
            type="button"
            className="tb-btn"
            style={{ color: 'var(--text-muted)' }}
            onClick={() => {
              const defaults: Record<string, any> = {};
              for (const f of schema) defaults[f.key] = f.default;
              setDraft(defaults);
            }}
          >
            Réinitialiser
          </button>
          <div style={{ display: 'flex', gap: 8 }}>
            <button type="button" className="tb-btn" onClick={() => dialogRef.current?.close()}>
              Annuler
            </button>
            <button type="submit" className="tb-btn primary">
              Appliquer
            </button>
          </div>
        </div>
      </form>
    </dialog>
  );
};
