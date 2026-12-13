import React, { useEffect, useRef, useState } from 'react';
import {
  Brush,
  Crosshair,
  Eye,
  EyeOff,
  Home,
  Lock,
  Magnet,
  Minus,
  Moon,
  MoveRight,
  Ruler,
  Settings,
  Square,
  Sun,
  Trash2,
  TrendingUp,
  Type,
  Unlock,
} from 'lucide-react';
import type { DrawingTool } from '../types';

interface LeftToolbarProps {
  activeTool: DrawingTool;
  onSelectTool: (tool: DrawingTool) => void;
  magnet: boolean;
  onToggleMagnet: () => void;
  drawingsLocked: boolean;
  onToggleLock: () => void;
  drawingsHidden: boolean;
  onToggleHide: () => void;
  onClearDrawings: () => void;
  drawingsCount: number;
  theme: 'dark' | 'light';
  onToggleTheme: () => void;
  onOpenOptions: () => void;
}

interface ToolItem {
  id: DrawingTool;
  label: string;
  icon: React.ReactNode;
}

interface ToolGroup {
  key: string;
  title: string;
  items: ToolItem[];
}

const TOOL_GROUPS: ToolGroup[] = [
  {
    key: 'lines',
    title: 'Lignes & Canaux',
    items: [
      { id: 'trendline', label: 'Ligne de tendance', icon: <TrendingUp size={18} /> },
      { id: 'hline', label: 'Ligne horizontale', icon: <Minus size={18} /> },
      { id: 'ray', label: 'Rayon (Ray → droite)', icon: <MoveRight size={18} /> },
    ],
  },
  {
    key: 'fib',
    title: 'Fibonacci & Gann',
    items: [
      { id: 'fib', label: 'Retracement de Fibonacci', icon: <Home size={18} /> },
    ],
  },
  {
    key: 'shapes',
    title: 'Formes, Pinceau & Texte',
    items: [
      { id: 'rect', label: 'Rectangle / Zone', icon: <Square size={17} /> },
      { id: 'brush', label: 'Pinceau (dessin libre)', icon: <Brush size={17} /> },
      { id: 'text', label: 'Texte / Annotation', icon: <Type size={17} /> },
    ],
  },
];

export const LeftToolbar: React.FC<LeftToolbarProps> = ({
  activeTool,
  onSelectTool,
  magnet,
  onToggleMagnet,
  drawingsLocked,
  onToggleLock,
  drawingsHidden,
  onToggleHide,
  onClearDrawings,
  drawingsCount,
  theme,
  onToggleTheme,
  onOpenOptions,
}) => {
  const [openGroup, setOpenGroup] = useState<{ key: string; top: number } | null>(null);
  const [lastSelected, setLastSelected] = useState<Record<string, DrawingTool>>({
    lines: 'trendline',
    fib: 'fib',
    shapes: 'brush',
  });
  const asideRef = useRef<HTMLElement>(null);

  // Close flyout on outside click or Escape
  useEffect(() => {
    if (!openGroup) return;
    const onDown = (e: MouseEvent) => {
      if (asideRef.current && !asideRef.current.contains(e.target as Node)) {
        setOpenGroup(null);
      }
    };
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') setOpenGroup(null);
    };
    window.addEventListener('mousedown', onDown);
    window.addEventListener('keydown', onKey);
    return () => {
      window.removeEventListener('mousedown', onDown);
      window.removeEventListener('keydown', onKey);
    };
  }, [openGroup]);

  const activeFlyoutGroup = openGroup ? TOOL_GROUPS.find((g) => g.key === openGroup.key) : null;

  return (
    <aside
      ref={asideRef}
      className="left-toolbar"
      aria-label="Outils de dessin"
    >
      {/* Cursor / Crosshair */}
      <button
        type="button"
        className={`tool-btn ${activeTool === 'select' ? 'active' : ''}`}
        onClick={() => {
          onSelectTool('select');
          setOpenGroup(null);
        }}
        title="Curseur / Réticule (Échap)"
        aria-label="Curseur / Réticule"
      >
        <Crosshair size={20} />
      </button>

      {/* Grouped Drawing Drawers */}
      {TOOL_GROUPS.map((group) => {
        const activeInGroup = group.items.find((it) => it.id === activeTool);
        const displayItem =
          activeInGroup ||
          group.items.find((it) => it.id === lastSelected[group.key]) ||
          group.items[0];
        const hasSubmenu = group.items.length > 1;
        const isGroupActive = Boolean(activeInGroup);

        return (
          <div key={group.key} className="tool-group-wrap">
            <button
              type="button"
              className={`tool-btn ${isGroupActive ? 'active' : ''}`}
              title={hasSubmenu ? `${group.title} (clic pour ouvrir le tiroir)` : displayItem.label}
              aria-label={group.title}
              aria-expanded={openGroup?.key === group.key}
              onClick={(e) => {
                if (hasSubmenu) {
                  const rect = e.currentTarget.getBoundingClientRect();
                  setOpenGroup((prev) =>
                    prev?.key === group.key ? null : { key: group.key, top: Math.max(48, rect.top) }
                  );
                } else {
                  onSelectTool(displayItem.id);
                  setOpenGroup(null);
                }
              }}
            >
              {displayItem.icon}
              {hasSubmenu && <span className="tool-drawer-caret" aria-hidden="true" />}
            </button>
          </div>
        );
      })}

      <div style={{ width: 28, height: 1, background: 'var(--border)', margin: '4px 0' }} />

      {/* Ruler */}
      <button
        type="button"
        className={`tool-btn ${activeTool === 'ruler' ? 'active' : ''}`}
        onClick={() => {
          onSelectTool('ruler');
          setOpenGroup(null);
        }}
        title="Règle de mesure (% / barres)"
        aria-label="Règle de mesure"
      >
        <Ruler size={20} />
      </button>

      <div style={{ width: 28, height: 1, background: 'var(--border)', margin: '4px 0' }} />

      {/* Magnet */}
      <button
        type="button"
        className={`tool-btn ${magnet ? 'active' : ''}`}
        onClick={onToggleMagnet}
        title="Mode Aimant OHLC (snap sur bougies)"
        aria-label="Mode Aimant OHLC"
      >
        <Magnet size={20} />
      </button>

      {/* Lock all drawings */}
      <button
        type="button"
        className={`tool-btn ${drawingsLocked ? 'active' : ''}`}
        onClick={onToggleLock}
        title={drawingsLocked ? 'Déverrouiller les dessins' : 'Verrouiller tous les dessins'}
        aria-label="Verrouiller les dessins"
      >
        {drawingsLocked ? <Lock size={19} /> : <Unlock size={19} />}
      </button>

      {/* Hide / Show all drawings */}
      <button
        type="button"
        className={`tool-btn ${drawingsHidden ? 'active' : ''}`}
        onClick={onToggleHide}
        title={drawingsHidden ? 'Afficher les dessins' : 'Masquer tous les dessins'}
        aria-label="Masquer les dessins"
      >
        {drawingsHidden ? <EyeOff size={19} /> : <Eye size={19} />}
      </button>

      <div style={{ width: 28, height: 1, background: 'var(--border)', margin: '4px 0' }} />

      {/* Trash */}
      <button
        type="button"
        className="tool-btn"
        onClick={onClearDrawings}
        disabled={drawingsCount === 0 || drawingsLocked}
        style={{ opacity: drawingsCount === 0 || drawingsLocked ? 0.35 : 1 }}
        title={`Effacer tous les dessins (${drawingsCount})`}
        aria-label="Effacer les dessins"
      >
        <Trash2 size={19} />
      </button>

      <div style={{ flex: 1 }} />

      {/* Bottom Stack: Theme Switch above Options Gear */}
      <button
        type="button"
        className="tool-btn"
        onClick={onToggleTheme}
        title={theme === 'dark' ? 'Passer en mode clair' : 'Passer en mode sombre'}
        aria-label={theme === 'dark' ? 'Passer en mode clair' : 'Passer en mode sombre'}
      >
        {theme === 'dark' ? <Sun size={20} /> : <Moon size={20} />}
      </button>

      <button
        type="button"
        className="tool-btn"
        onClick={onOpenOptions}
        title="Options du graphique"
        aria-label="Options du graphique"
      >
        <Settings size={20} />
      </button>

      {/* Floating Flyout Drawer */}
      {activeFlyoutGroup && openGroup && (
        <div
          className="tool-flyout"
          style={{ top: openGroup.top }}
          role="menu"
          aria-label={activeFlyoutGroup.title}
        >
          <div className="tool-flyout-title">{activeFlyoutGroup.title}</div>
          {activeFlyoutGroup.items.map((item) => (
            <button
              key={item.id}
              type="button"
              role="menuitem"
              className={`tool-flyout-item ${activeTool === item.id ? 'active' : ''}`}
              onClick={() => {
                setLastSelected((prev) => ({ ...prev, [activeFlyoutGroup.key]: item.id }));
                onSelectTool(item.id);
                setOpenGroup(null);
              }}
            >
              {item.icon}
              <span>{item.label}</span>
            </button>
          ))}
        </div>
      )}
    </aside>
  );
};
