import React, { useEffect, useState } from 'react';
import { Code2, Save, X } from 'lucide-react';
import { api } from '../api';
import type { ScriptMeta } from '../types';

interface ScriptEditorDrawerProps {
  indicators: ScriptMeta[];
  strategies: ScriptMeta[];
  initialTarget: { kind: 'indicator' | 'strategy'; id: string } | null;
  onSaved: (kind: 'indicator' | 'strategy', id: string) => void;
  onClose: () => void;
}

export const ScriptEditorDrawer: React.FC<ScriptEditorDrawerProps> = ({
  indicators,
  strategies,
  initialTarget,
  onSaved,
  onClose,
}) => {
  const [kind, setKind] = useState<'indicator' | 'strategy'>(initialTarget?.kind || 'indicator');
  const [scriptId, setScriptId] = useState<string>(
    initialTarget?.id || indicators[0]?.id || 'artemis_momentum'
  );
  const [code, setCode] = useState('');
  const [fileName, setFileName] = useState('');
  const [loading, setLoading] = useState(false);
  const [saving, setSaving] = useState(false);
  const [status, setStatus] = useState<{ type: 'ok' | 'err'; text: string } | null>(null);

  useEffect(() => {
    if (initialTarget) {
      setKind(initialTarget.kind);
      setScriptId(initialTarget.id);
    }
  }, [initialTarget]);

  useEffect(() => {
    let cancelled = false;
    setLoading(true);
    setStatus(null);
    api
      .getScriptSource(kind, scriptId)
      .then((res) => {
        if (!cancelled) {
          setCode(res.code);
          setFileName(res.file);
        }
      })
      .catch((err) => {
        if (!cancelled) setStatus({ type: 'err', text: err?.message || 'Erreur chargement' });
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [kind, scriptId]);

  const handleSave = async () => {
    setSaving(true);
    setStatus(null);
    try {
      await api.saveScriptSource(kind, scriptId, code);
      setStatus({ type: 'ok', text: 'Sauvegardé et appliqué' });
      onSaved(kind, scriptId);
    } catch (err: any) {
      setStatus({ type: 'err', text: err?.message || 'Erreur de sauvegarde' });
    } finally {
      setSaving(false);
    }
  };

  const allOptions = [
    ...indicators.map((i) => ({ kind: 'indicator' as const, id: i.id, label: `[Indicateur] ${i.name}` })),
    ...strategies.map((s) => ({ kind: 'strategy' as const, id: s.id, label: `[Stratégie] ${s.name}` })),
  ];

  return (
    <section
      className="backtest-drawer"
      style={{ height: 320 }}
      aria-label="Éditeur de code Python"
    >
      <div className="bt-header">
        <span style={{ display: 'inline-flex', alignItems: 'center', gap: 6, fontWeight: 700, fontSize: 12 }}>
          <Code2 size={14} />
          ÉDITEUR PYTHON
        </span>

        <select
          className="tv-select"
          value={`${kind}:${scriptId}`}
          onChange={(e) => {
            const [k, id] = e.target.value.split(':') as ['indicator' | 'strategy', string];
            setKind(k);
            setScriptId(id);
          }}
        >
          {allOptions.map((o) => (
            <option key={`${o.kind}:${o.id}`} value={`${o.kind}:${o.id}`}>
              {o.label}
            </option>
          ))}
        </select>

        <span style={{ fontSize: 11, color: 'var(--text-muted)' }}>{fileName}</span>

        <button
          type="button"
          className="tb-btn primary"
          onClick={handleSave}
          disabled={saving || loading}
          title="Sauvegarder et appliquer (Ctrl+S)"
        >
          <Save size={13} />
          <span>{saving ? 'Sauvegarde...' : 'Sauvegarder & Appliquer'}</span>
        </button>

        {status && (
          <span
            style={{
              fontSize: 11,
              color: status.type === 'ok' ? 'var(--bull)' : 'var(--bear)',
              fontWeight: 600,
            }}
          >
            {status.text}
          </span>
        )}

        <div style={{ flex: 1 }} />

        <button type="button" className="tb-btn" onClick={onClose} aria-label="Fermer l'éditeur">
          <X size={15} />
        </button>
      </div>

      <div style={{ flex: 1, minHeight: 0, display: 'flex' }}>
        <textarea
          value={code}
          onChange={(e) => setCode(e.target.value)}
          onKeyDown={(e) => {
            if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 's') {
              e.preventDefault();
              handleSave();
            } else if (e.key === 'Tab') {
              e.preventDefault();
              const el = e.currentTarget;
              const start = el.selectionStart;
              const end = el.selectionEnd;
              const next = code.slice(0, start) + '    ' + code.slice(end);
              setCode(next);
              requestAnimationFrame(() => {
                el.selectionStart = el.selectionEnd = start + 4;
              });
            }
          }}
          spellCheck={false}
          style={{
            width: '100%',
            height: '100%',
            resize: 'none',
            border: 'none',
            outline: 'none',
            padding: '10px 14px',
            background: 'var(--bg-app)',
            color: 'var(--text-primary)',
            fontFamily: 'Consolas, "Cascadia Code", "Fira Code", monospace',
            fontSize: 12.5,
            lineHeight: 1.5,
            tabSize: 4,
          }}
        />
      </div>
    </section>
  );
};
