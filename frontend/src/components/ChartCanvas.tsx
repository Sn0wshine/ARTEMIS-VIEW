import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import {
  CandlestickSeries,
  ColorType,
  CrosshairMode,
  HistogramSeries,
  LineSeries,
  LineStyle,
  createChart,
  createSeriesMarkers,
  type IChartApi,
  type ISeriesApi,
  type ISeriesMarkersPluginApi,
  type Logical,
  type LogicalRange,
  type Time,
} from 'lightweight-charts';
import { ChevronsRight, Code2, Eye, EyeOff, Settings, Trash2, X } from 'lucide-react';
import type {
  ActiveIndicator,
  BacktestMarker,
  Candle,
  Drawing,
  DrawingPoint,
  DrawingTool,
  IndicatorPlot,
} from '../types';

const FIB_LEVELS = [
  { lvl: 0, color: '#787b86' },
  { lvl: 0.236, color: '#ef5350' },
  { lvl: 0.382, color: '#ff9800' },
  { lvl: 0.5, color: '#26a69a' },
  { lvl: 0.618, color: '#2962ff' },
  { lvl: 0.786, color: '#7e57c2' },
  { lvl: 1, color: '#787b86' },
];

const CHART_THEMES = {
  dark: {
    bg: '#131722',
    text: '#9598a1',
    grid: 'rgba(42, 46, 57, 0.45)',
    subGrid: 'rgba(42, 46, 57, 0.35)',
    border: '#2a2e39',
    labelBg: '#2a2e39',
    legendBg: 'rgba(19, 23, 34, 0.82)',
  },
  light: {
    bg: '#ffffff',
    text: '#4a4e5a',
    grid: 'rgba(224, 227, 235, 0.75)',
    subGrid: 'rgba(224, 227, 235, 0.65)',
    border: '#e0e3eb',
    labelBg: '#4a4e5a',
    legendBg: 'rgba(255, 255, 255, 0.88)',
  },
} as const;

function attachPriceAxisWheelZoom(container: HTMLElement, chart: IChartApi) {
  const onWheel = (e: WheelEvent) => {
    const rect = container.getBoundingClientRect();
    const x = e.clientX - rect.left;
    const priceScale = chart.priceScale('right');
    const axisWidth = Math.max(55, priceScale.width());
    if (x < rect.width - axisWidth) return;

    // Mouse is over the right price scale: zoom vertically instead of horizontally
    e.preventDefault();
    e.stopPropagation();

    const range = priceScale.getVisibleRange();
    if (range) {
      const center = (range.from + range.to) / 2;
      const halfSpan = (range.to - range.from) / 2;
      const factor = e.deltaY > 0 ? 1.12 : 0.89;
      const nextHalf = Math.max(halfSpan * factor, 1e-8);
      priceScale.setVisibleRange({ from: center - nextHalf, to: center + nextHalf });
    }
  };

  const onDblClick = (e: MouseEvent) => {
    const rect = container.getBoundingClientRect();
    const x = e.clientX - rect.left;
    const priceScale = chart.priceScale('right');
    const axisWidth = Math.max(55, priceScale.width());
    if (x >= rect.width - axisWidth) {
      priceScale.setAutoScale(true);
    }
  };

  container.addEventListener('wheel', onWheel, { capture: true, passive: false });
  container.addEventListener('dblclick', onDblClick, { capture: true });
  return () => {
    container.removeEventListener('wheel', onWheel, { capture: true });
    container.removeEventListener('dblclick', onDblClick, { capture: true });
  };
}

interface ChartCanvasProps {
  theme: 'dark' | 'light';
  chartStyle: 'candles' | 'line';
  showMainGrid: boolean;
  showSubGrid: boolean;
  showVolume: boolean;
  symbol: string;
  timeframe: string;
  candles: Candle[];
  activeIndicators: ActiveIndicator[];
  onToggleIndicator: (instanceId: string) => void;
  onRemoveIndicator: (instanceId: string) => void;
  onOpenSettings: (instanceId: string) => void;
  onOpenCode: (scriptId: string) => void;
  backtestMarkers: BacktestMarker[];
  backtestStrategyName?: string | null;
  backtestMarkersVisible: boolean;
  onToggleBacktestMarkers: () => void;
  onClearBacktestMarkers: () => void;
  activeTool: DrawingTool;
  onToolDone: () => void;
  magnet: boolean;
  drawingsLocked: boolean;
  drawingsHidden: boolean;
  drawings: Drawing[];
  onCreateDrawing: (drawing: Drawing) => void;
  onUpdateDrawing: (drawing: Drawing) => void;
  onDeleteDrawing: (id: string) => void;
  onLoadMoreHistory?: () => void;
}

export const ChartCanvas: React.FC<ChartCanvasProps> = ({
  theme,
  chartStyle,
  showMainGrid,
  showSubGrid,
  showVolume,
  symbol,
  timeframe,
  candles,
  activeIndicators,
  onToggleIndicator,
  onRemoveIndicator,
  onOpenSettings,
  onOpenCode,
  backtestMarkers,
  backtestStrategyName,
  backtestMarkersVisible,
  onToggleBacktestMarkers,
  onClearBacktestMarkers,
  activeTool,
  onToolDone,
  magnet,
  drawingsLocked,
  drawingsHidden,
  drawings,
  onCreateDrawing,
  onUpdateDrawing,
  onDeleteDrawing,
  onLoadMoreHistory,
}) => {
  const mainContainerRef = useRef<HTMLDivElement>(null);
  const drawCanvasRef = useRef<HTMLCanvasElement>(null);
  const chartRef = useRef<IChartApi | null>(null);
  const candleSeriesRef = useRef<ISeriesApi<'Candlestick'> | null>(null);
  const closeLineSeriesRef = useRef<ISeriesApi<'Line'> | null>(null);
  const volumeSeriesRef = useRef<ISeriesApi<'Histogram'> | null>(null);
  const overlaySeriesRef = useRef(new Map<string, { series: ISeriesApi<'Line'>; plot: IndicatorPlot }>());
  const markersApiRef = useRef<ISeriesMarkersPluginApi<Time> | null>(null);

  // Synced sub-pane charts registry (chart + primary series for crosshair sync)
  const subChartsRef = useRef<Map<string, { chart: IChartApi; series: ISeriesApi<any> | null }>>(new Map());
  const syncingRangeRef = useRef(false);
  const syncingCrosshairRef = useRef(false);

  // Hover OHLC legend & scroll-to-realtime button
  const legendORef = useRef<HTMLElement>(null);
  const legendHRef = useRef<HTMLElement>(null);
  const legendLRef = useRef<HTMLElement>(null);
  const legendCRef = useRef<HTMLElement>(null);
  const prevCandlesMetaRef = useRef<{ len: number; firstTime: number }>({ len: 0, firstTime: 0 });
  const rafDrawRef = useRef<number | null>(null);
  const updateLegendDom = useCallback((bar: Candle) => {
    const col = bar.close >= bar.open ? '#26a69a' : '#ef5350';
    if (legendORef.current) {
      legendORef.current.textContent = bar.open.toFixed(2);
      legendORef.current.style.color = col;
    }
    if (legendHRef.current) legendHRef.current.textContent = bar.high.toFixed(2);
    if (legendLRef.current) legendLRef.current.textContent = bar.low.toFixed(2);
    if (legendCRef.current) {
      legendCRef.current.textContent = bar.close.toFixed(2);
      legendCRef.current.style.color = col;
    }
  }, []);
  const [isScrolledAway, setIsScrolledAway] = useState(false);
  const [isScrollingFast, setIsScrollingFast] = useState(false);
  const [paneHeights, setPaneHeights] = useState<Record<string, number>>({});

  // Drawing interaction state
  const [draftPoints, setDraftPoints] = useState<DrawingPoint[]>([]);
  const [hoverPoint, setHoverPoint] = useState<DrawingPoint | null>(null);
  const [hoveredDrawingId, setHoveredDrawingId] = useState<string | null>(null);
  const [selectedDrawingId, setSelectedDrawingId] = useState<string | null>(null);
  const [toolbarPos, setToolbarPos] = useState<{ x: number; y: number } | null>(null);

  // Keep latest refs for canvas redraws
  const candlesRef = useRef(candles);
  candlesRef.current = candles;
  const candleByTimeMap = useMemo(() => {
    const m = new Map<number, Candle>();
    for (const c of candles) m.set(c.time, c);
    return m;
  }, [candles]);
  const candleByTimeRef = useRef(candleByTimeMap);
  candleByTimeRef.current = candleByTimeMap;
  const drawingsRef = useRef(drawings);
  drawingsRef.current = drawings;
  const draftRef = useRef(draftPoints);
  draftRef.current = draftPoints;
  const hoverRef = useRef(hoverPoint);
  hoverRef.current = hoverPoint;
  const toolRef = useRef(activeTool);
  toolRef.current = activeTool;
  const hiddenRef = useRef(drawingsHidden);
  hiddenRef.current = drawingsHidden;
  const hoveredIdRef = useRef(hoveredDrawingId);
  hoveredIdRef.current = hoveredDrawingId;
  const selectedIdRef = useRef(selectedDrawingId);
  selectedIdRef.current = selectedDrawingId;
  const lockedRef = useRef(drawingsLocked);
  lockedRef.current = drawingsLocked;
  const loadMoreRef = useRef(onLoadMoreHistory);
  loadMoreRef.current = onLoadMoreHistory;
  const lastLoadMoreAtRef = useRef(0);
  const themeRef = useRef(theme);
  themeRef.current = theme;
  const isBrushingRef = useRef(false);
  const brushPointsRef = useRef<DrawingPoint[]>([]);

  const overlayIndicators = activeIndicators.filter((i) => i.overlay);
  const oscillatorIndicators = activeIndicators.filter((i) => !i.overlay);
  const overlayIndicatorsRef = useRef(overlayIndicators);
  overlayIndicatorsRef.current = overlayIndicators;

  // Sync logical range from main chart -> all sub-panes
  const broadcastRange = useCallback((range: LogicalRange | null, sourceId?: string) => {
    if (!range || syncingRangeRef.current) return;
    syncingRangeRef.current = true;
    try {
      if (sourceId && chartRef.current) {
        chartRef.current.timeScale().setVisibleLogicalRange(range);
      }
      subChartsRef.current.forEach((entry, id) => {
        if (id !== sourceId) {
          try {
            entry.chart.timeScale().setVisibleLogicalRange(range);
          } catch {
            // ignore transient empty chart
          }
        }
      });
    } finally {
      syncingRangeRef.current = false;
    }
  }, []);

  const broadcastCrosshair = useCallback((time: Time | undefined, sourceId?: string) => {
    if (syncingCrosshairRef.current) return;
    syncingCrosshairRef.current = true;
    try {
      if (sourceId && chartRef.current && candleSeriesRef.current) {
        if (time !== undefined) {
          chartRef.current.setCrosshairPosition(0, time, candleSeriesRef.current);
        } else {
          chartRef.current.clearCrosshairPosition();
        }
      }
      subChartsRef.current.forEach((entry, id) => {
        if (id !== sourceId && entry.series) {
          try {
            if (time !== undefined) {
              entry.chart.setCrosshairPosition(0, time, entry.series);
            } else {
              entry.chart.clearCrosshairPosition();
            }
          } catch {
            // ignore
          }
        }
      });
    } finally {
      syncingCrosshairRef.current = false;
    }
  }, []);

  // Redraw interactive drawings on main overlay canvas
  const redrawDrawings = useCallback(() => {
    const canvas = drawCanvasRef.current;
    const chart = chartRef.current;
    const series = candleSeriesRef.current;
    if (!canvas || !chart || !series) return;

    const dpr = window.devicePixelRatio || 1;
    const w = canvas.clientWidth;
    const h = canvas.clientHeight;
    if (canvas.width !== Math.round(w * dpr) || canvas.height !== Math.round(h * dpr)) {
      canvas.width = Math.round(w * dpr);
      canvas.height = Math.round(h * dpr);
    }

    const ctx = canvas.getContext('2d');
    if (!ctx) return;
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    ctx.clearRect(0, 0, w, h);

    const ts = chart.timeScale();
    const lastIdx = candlesRef.current.length - 1;
    const lastTime = lastIdx >= 0 ? candlesRef.current[lastIdx].time : 0;
    const tfSec =
      lastIdx >= 1
        ? Math.max(60, candlesRef.current[lastIdx].time - candlesRef.current[lastIdx - 1].time)
        : 3600;

    // 0. Draw overlay indicator fills (channels, clouds, bands) & markers on main chart (visible window only -> <0.5ms/frame)
    const plotRightEdge = Math.max(0, w - 68);
    const activeOverlays = overlayIndicatorsRef.current;
    if (activeOverlays.length > 0 && plotRightEdge > 0) {
      const visRange = ts.getVisibleRange();
      const visFrom = visRange ? Number(visRange.from) - tfSec * 4 : -Infinity;
      const visTo = visRange ? Number(visRange.to) + tfSec * 4 : Infinity;

      const lowerBound = <T extends { time: number }>(arr: T[], target: number): number => {
        let lo = 0;
        let hi = arr.length;
        while (lo < hi) {
          const mid = (lo + hi) >>> 1;
          if (arr[mid].time < target) lo = mid + 1;
          else hi = mid;
        }
        return lo;
      };

      ctx.save();
      ctx.beginPath();
      ctx.rect(0, 0, plotRightEdge, h);
      ctx.clip();

      const candleByTime = candleByTimeRef.current;

      for (const ind of activeOverlays) {
        if (!ind.visible || !ind.result) continue;

        // 0a. Fills (binary-searched to visible time window only)
        for (const fill of ind.result.fills) {
          const data = fill.data;
          if (data.length < 2) continue;
          const startIdx = Math.max(0, lowerBound(data, visFrom) - 1);
          ctx.fillStyle = fill.color;
          let run: { x: number; yu: number; yl: number }[] = [];
          const flushRun = () => {
            if (run.length < 2) {
              run = [];
              return;
            }
            ctx.beginPath();
            ctx.moveTo(run[0].x, run[0].yu);
            for (let i = 1; i < run.length; i++) ctx.lineTo(run[i].x, run[i].yu);
            for (let i = run.length - 1; i >= 0; i--) ctx.lineTo(run[i].x, run[i].yl);
            ctx.closePath();
            ctx.fill();
            run = [];
          };

          let prevT: number | null = null;
          for (let i = startIdx; i < data.length; i++) {
            const pt = data[i];
            if (pt.time > visTo) break;
            const x = ts.timeToCoordinate(pt.time as Time);
            const yu = series.priceToCoordinate(pt.upper);
            const yl = series.priceToCoordinate(pt.lower);
            if (x === null || yu === null || yl === null) {
              prevT = pt.time;
              continue;
            }
            if (prevT !== null && pt.time - prevT > tfSec * 4) {
              flushRun();
            }
            run.push({ x, yu, yl });
            prevT = pt.time;
          }
          flushRun();
        }

        // 0b. Overlay Markers (visible time window only)
        ctx.textAlign = 'center';
        ctx.textBaseline = 'middle';
        for (const m of ind.result.markers) {
          if (m.time < visFrom || m.time > visTo) continue;
          const x = ts.timeToCoordinate(m.time as Time);
          if (x === null || x < -20 || x > plotRightEdge + 20) continue;
          const bar = candleByTime.get(m.time);
          const priceVal =
            m.value !== null
              ? m.value
              : bar
                ? m.shape === 'labeldown'
                  ? bar.high
                  : bar.low
                : null;
          if (priceVal === null) continue;
          const yBase = series.priceToCoordinate(priceVal);
          if (yBase === null) continue;

          if (m.text === '■') {
            const sz = 9;
            const yOff = m.shape === 'labeldown' ? yBase - 11 : yBase + 11;
            ctx.fillStyle = m.color || m.textColor;
            ctx.fillRect(x - sz / 2, yOff - sz / 2, sz, sz);
          } else if (m.text === '▲' || m.text === '▼') {
            const r = 4;
            const yOff = m.shape === 'labeldown' ? yBase - 8 : yBase + 8;
            ctx.fillStyle = m.color || m.textColor;
            ctx.beginPath();
            if (m.text === '▲') {
              ctx.moveTo(x, yOff - r);
              ctx.lineTo(x - r, yOff + r);
              ctx.lineTo(x + r, yOff + r);
            } else {
              ctx.moveTo(x, yOff + r);
              ctx.lineTo(x - r, yOff - r);
              ctx.lineTo(x + r, yOff - r);
            }
            ctx.closePath();
            ctx.fill();
          } else {
            ctx.font = 'bold 9.5px sans-serif';
            const tw = ctx.measureText(m.text).width + 8;
            const th = 14;
            const yOff = m.shape === 'labeldown' ? yBase - 12 : yBase + 12;
            if (m.color && m.color !== 'transparent') {
              ctx.fillStyle = m.color;
              ctx.beginPath();
              ctx.roundRect(x - tw / 2, yOff - th / 2, tw, th, 3);
              ctx.fill();
            }
            ctx.fillStyle = m.textColor;
            ctx.fillText(m.text, x, yOff + 0.5);
          }
        }
      }
      ctx.restore();
    }

    const toXY = (pt: DrawingPoint): { x: number; y: number } | null => {
      let x = ts.timeToCoordinate(pt.time as Time);
      if (x === null && lastIdx >= 0 && pt.time > lastTime) {
        const logical = lastIdx + (pt.time - lastTime) / tfSec;
        x = ts.logicalToCoordinate(logical as Logical);
      }
      const y = series.priceToCoordinate(pt.price);
      if (x === null || y === null) return null;
      return { x, y };
    };

    const drawOne = (d: Pick<Drawing, 'id' | 'tool' | 'points' | 'style'>, isDraft = false) => {
      const color = d.style?.color || (d.tool === 'brush' ? (themeRef.current === 'light' ? '#131722' : '#e2e6f0') : '#2962ff');
      const isHovered = !isDraft && d.id === hoveredIdRef.current;
      const isSelected = !isDraft && d.id === selectedIdRef.current;
      const baseWidth = d.style?.lineWidth || 1.6;
      ctx.save();
      ctx.strokeStyle = color;
      ctx.lineWidth = isSelected ? baseWidth + 1.2 : isHovered ? baseWidth + 0.6 : baseWidth;
      if (isSelected) {
        ctx.shadowColor = color;
        ctx.shadowBlur = 7;
      } else if (isHovered) {
        ctx.shadowColor = color;
        ctx.shadowBlur = 4;
      }
      if (isDraft) ctx.setLineDash([5, 4]);

      if (d.tool === 'hline' && d.points.length >= 1) {
        const y = series.priceToCoordinate(d.points[0].price);
        if (y !== null) {
          ctx.beginPath();
          ctx.moveTo(0, y);
          ctx.lineTo(w, y);
          ctx.stroke();
          // Price badge
          ctx.fillStyle = isHovered ? '#ff9800' : color;
          ctx.fillRect(w - 72, y - 9, 70, 18);
          ctx.fillStyle = '#fff';
          ctx.font = '11px monospace';
          ctx.fillText(d.points[0].price.toFixed(2), w - 68, y + 4);
        }
      } else if (d.tool === 'trendline' && d.points.length >= 2) {
        const p1 = toXY(d.points[0]);
        const p2 = toXY(d.points[1]);
        if (p1 && p2) {
          ctx.beginPath();
          ctx.moveTo(p1.x, p1.y);
          ctx.lineTo(p2.x, p2.y);
          ctx.stroke();
          for (const p of [p1, p2]) {
            ctx.fillStyle = '#fff';
            ctx.beginPath();
            ctx.arc(p.x, p.y, 3.5, 0, Math.PI * 2);
            ctx.fill();
            ctx.stroke();
          }
        }
      } else if (d.tool === 'ray' && d.points.length >= 2) {
        const p1 = toXY(d.points[0]);
        const p2 = toXY(d.points[1]);
        if (p1 && p2) {
          const dx = p2.x - p1.x;
          const dy = p2.y - p1.y;
          let endX = p2.x;
          let endY = p2.y;
          if (Math.abs(dx) > 0.001) {
            const targetX = dx > 0 ? w : 0;
            const scale = (targetX - p1.x) / dx;
            endX = targetX;
            endY = p1.y + dy * scale;
          } else {
            endY = dy >= 0 ? h : 0;
          }
          ctx.beginPath();
          ctx.moveTo(p1.x, p1.y);
          ctx.lineTo(endX, endY);
          ctx.stroke();
          for (const p of [p1, p2]) {
            ctx.fillStyle = '#fff';
            ctx.beginPath();
            ctx.arc(p.x, p.y, 3.5, 0, Math.PI * 2);
            ctx.fill();
            ctx.stroke();
          }
        }
      } else if (d.tool === 'rect' && d.points.length >= 2) {
        const p1 = toXY(d.points[0]);
        const p2 = toXY(d.points[1]);
        if (p1 && p2) {
          const rx = Math.min(p1.x, p2.x);
          const ry = Math.min(p1.y, p2.y);
          const rw = Math.abs(p2.x - p1.x);
          const rh = Math.abs(p2.y - p1.y);
          ctx.fillStyle = isHovered ? 'rgba(255,152,0,0.16)' : 'rgba(41,98,255,0.14)';
          ctx.fillRect(rx, ry, rw, rh);
          ctx.strokeRect(rx, ry, rw, rh);
        }
      } else if (d.tool === 'fib' && d.points.length >= 2) {
        const p1 = toXY(d.points[0]);
        const p2 = toXY(d.points[1]);
        if (p1 && p2) {
          const xLeft = Math.min(p1.x, p2.x);
          const xRight = Math.max(p1.x, p2.x);
          const pr1 = d.points[0].price;
          const pr2 = d.points[1].price;
          const diff = pr2 - pr1;
          ctx.font = '11px monospace';
          for (const f of FIB_LEVELS) {
            const lvlPrice = pr2 - diff * f.lvl;
            const y = series.priceToCoordinate(lvlPrice);
            if (y === null) continue;
            ctx.strokeStyle = f.color;
            ctx.lineWidth = 1.2;
            ctx.beginPath();
            ctx.moveTo(xLeft, y);
            ctx.lineTo(xRight, y);
            ctx.stroke();
            ctx.fillStyle = f.color;
            ctx.fillText(`${(f.lvl * 100).toFixed(1)}% (${lvlPrice.toFixed(2)})`, xLeft + 4, y - 3);
          }
        }
      } else if (d.tool === 'ruler' && d.points.length >= 2) {
        const p1 = toXY(d.points[0]);
        const p2 = toXY(d.points[1]);
        if (p1 && p2) {
          const pr1 = d.points[0].price;
          const pr2 = d.points[1].price;
          const delta = pr2 - pr1;
          const pct = pr1 ? (delta / pr1) * 100 : 0;
          const isUp = delta >= 0;
          const rx = Math.min(p1.x, p2.x);
          const ry = Math.min(p1.y, p2.y);
          const rw = Math.abs(p2.x - p1.x);
          const rh = Math.abs(p2.y - p1.y);
          ctx.fillStyle = isUp ? 'rgba(38,166,154,0.18)' : 'rgba(239,83,80,0.18)';
          ctx.strokeStyle = isUp ? '#26a69a' : '#ef5350';
          ctx.fillRect(rx, ry, rw, rh);
          ctx.strokeRect(rx, ry, rw, rh);

          // Count bars between t1 and t2
          const tMin = Math.min(d.points[0].time, d.points[1].time);
          const tMax = Math.max(d.points[0].time, d.points[1].time);
          const barsCount = candlesRef.current.filter((c) => c.time >= tMin && c.time <= tMax).length;

          const label = `${delta >= 0 ? '+' : ''}${delta.toFixed(2)} (${pct >= 0 ? '+' : ''}${pct.toFixed(2)}%) · ${barsCount} barres`;
          const boxW = Math.max(170, label.length * 6.8);
          const lx = rx + rw / 2 - boxW / 2;
          const ly = isUp ? ry - 26 : ry + rh + 6;
          ctx.fillStyle = isUp ? '#26a69a' : '#ef5350';
          ctx.fillRect(lx, ly, boxW, 20);
          ctx.fillStyle = '#fff';
          ctx.font = 'bold 11px monospace';
          ctx.fillText(label, lx + 8, ly + 14);
        }
      } else if (d.tool === 'brush' && d.points.length >= 2) {
        ctx.beginPath();
        let started = false;
        for (const pt of d.points) {
          const p = toXY(pt);
          if (!p) continue;
          if (!started) {
            ctx.moveTo(p.x, p.y);
            started = true;
          } else {
            ctx.lineTo(p.x, p.y);
          }
        }
        ctx.stroke();
      } else if (d.tool === 'text' && d.points.length >= 1) {
        const p = toXY(d.points[0]);
        const txt = d.style?.text || 'Note';
        if (p) {
          ctx.font = '600 12px sans-serif';
          const tw = ctx.measureText(txt).width + 12;
          ctx.fillStyle = isHovered ? 'rgba(255,152,0,0.22)' : 'rgba(41,98,255,0.18)';
          ctx.strokeStyle = isHovered ? '#ff9800' : color;
          ctx.beginPath();
          ctx.roundRect(p.x, p.y - 12, tw, 22, 4);
          ctx.fill();
          ctx.stroke();
          ctx.fillStyle = themeRef.current === 'light' ? '#131722' : '#e2e6f0';
          ctx.fillText(txt, p.x + 6, p.y + 3);
        }
      }
      ctx.restore();
    };

    for (const d of drawingsRef.current) {
      drawOne(d, false);
    }
    if (toolRef.current !== 'select' && draftRef.current.length > 0) {
      const draftPts =
        toolRef.current === 'brush'
          ? draftRef.current
          : hoverRef.current
            ? [...draftRef.current, hoverRef.current]
            : [];
      if (draftPts.length >= 2) {
        drawOne(
          {
            id: 'draft',
            tool: toolRef.current,
            points: draftPts,
            style: {
              color:
                toolRef.current === 'brush'
                  ? themeRef.current === 'light'
                    ? '#131722'
                    : '#e2e6f0'
                  : '#2962ff',
              lineWidth: toolRef.current === 'brush' ? 2 : 1.6,
            },
          },
          toolRef.current !== 'brush'
        );
      }
    }
  }, []);

  // Initialize main chart once
  useEffect(() => {
    const container = mainContainerRef.current;
    if (!container) return;

    const chart = createChart(container, {
      layout: {
        background: { type: ColorType.Solid, color: '#131722' },
        textColor: '#9598a1',
        fontSize: 11,
        attributionLogo: false,
      },
      grid: {
        vertLines: { color: 'rgba(42, 46, 57, 0.45)' },
        horzLines: { color: 'rgba(42, 46, 57, 0.45)' },
      },
      crosshair: {
        mode: CrosshairMode.Normal,
        vertLine: { color: 'rgba(149, 152, 161, 0.4)', labelBackgroundColor: '#2a2e39' },
        horzLine: { color: 'rgba(149, 152, 161, 0.4)', labelBackgroundColor: '#2a2e39' },
      },
      rightPriceScale: {
        borderColor: '#2a2e39',
        scaleMargins: { top: 0.08, bottom: 0.2 },
      },
      timeScale: {
        borderColor: '#2a2e39',
        timeVisible: true,
        secondsVisible: false,
        rightOffset: 18,
      },
      autoSize: true,
    });

    const candleSeries = chart.addSeries(CandlestickSeries, {
      upColor: '#26a69a',
      downColor: '#ef5350',
      borderVisible: false,
      wickUpColor: '#26a69a',
      wickDownColor: '#ef5350',
    });

    const closeLineSeries = chart.addSeries(LineSeries, {
      color: '#2962ff',
      lineWidth: 2,
      priceLineVisible: true,
      lastValueVisible: true,
      visible: false,
    });

    const volumeSeries = chart.addSeries(HistogramSeries, {
      priceFormat: { type: 'volume' },
      priceScaleId: 'volume',
    });
    chart.priceScale('volume').applyOptions({
      scaleMargins: { top: 0.84, bottom: 0 },
    });

    chartRef.current = chart;
    candleSeriesRef.current = candleSeries;
    closeLineSeriesRef.current = closeLineSeries;
    volumeSeriesRef.current = volumeSeries;
    markersApiRef.current = createSeriesMarkers(candleSeries, []);

    const scheduleRedraw = () => {
      if (rafDrawRef.current !== null) return;
      rafDrawRef.current = requestAnimationFrame(() => {
        rafDrawRef.current = null;
        redrawDrawings();
      });
    };

    const syncComparison = (event: Event) => {
      const next = (event as CustomEvent<LogicalRange>).detail;
      const current = chart.timeScale().getVisibleLogicalRange();
      if (!next || !Number.isFinite(next.from) || !Number.isFinite(next.to) || next.from >= next.to) return;
      if (current && Math.abs(current.from - next.from) < 1e-6 && Math.abs(current.to - next.to) < 1e-6) return;
      chart.timeScale().setVisibleLogicalRange(next);
    };
    const comparisonReady = () => {
      const range = chart.timeScale().getVisibleLogicalRange();
      if (range) window.dispatchEvent(new CustomEvent('artemis-range', {detail: range}));
    };
    window.addEventListener('artemis-comparison-range', syncComparison);
    window.addEventListener('artemis-comparison-ready', comparisonReady);

    chart.timeScale().subscribeVisibleLogicalRangeChange((range) => {
      if(range) window.dispatchEvent(new CustomEvent("artemis-range",{detail:range}));
      broadcastRange(range);
      if (range && candlesRef.current.length > 0) {
        const nextAway = range.to < candlesRef.current.length - 2;
        setIsScrolledAway((prev) => (prev === nextAway ? prev : nextAway));
        if (range.from < 20 && Date.now() - lastLoadMoreAtRef.current > 1200) {
          lastLoadMoreAtRef.current = Date.now();
          loadMoreRef.current?.();
        }
      } else {
        setIsScrolledAway((prev) => (prev ? false : prev));
      }
      scheduleRedraw();
    });

    chart.subscribeCrosshairMove((param) => {
      broadcastCrosshair(param.time);
      if (param.time) {
        const found = candleByTimeRef.current.get(Number(param.time));
        if (found) updateLegendDom(found);
      }
    });

    chart.subscribeClick((param) => {
      if (toolRef.current !== 'select' || lockedRef.current || !param.point) return;
      const hit = hitTestDrawingRef.current(param.point.x, param.point.y);
      if (hit) {
        setSelectedDrawingId(hit);
        setToolbarPos(placeToolbarAway(param.point.x, param.point.y));
      } else {
        setSelectedDrawingId(null);
        setToolbarPos(null);
      }
    });

    const ro = new ResizeObserver(() => requestAnimationFrame(redrawDrawings));
    ro.observe(container);
    const detachAxisWheel = attachPriceAxisWheelZoom(container, chart);

    return () => {
      if (rafDrawRef.current !== null) {
        cancelAnimationFrame(rafDrawRef.current);
        rafDrawRef.current = null;
      }
      detachAxisWheel();
      window.removeEventListener('artemis-comparison-range', syncComparison);
      window.removeEventListener('artemis-comparison-ready', comparisonReady);
      ro.disconnect();
      overlaySeriesRef.current.clear();
      chart.remove();
      chartRef.current = null;
      candleSeriesRef.current = null;
      closeLineSeriesRef.current = null;
      volumeSeriesRef.current = null;
    };
  }, [broadcastRange, redrawDrawings]);

  // Apply light/dark theme & grid/volume options dynamically to main chart
  useEffect(() => {
    const chart = chartRef.current;
    if (!chart) return;
    const t = CHART_THEMES[theme];
    chart.applyOptions({
      layout: { background: { type: ColorType.Solid, color: t.bg }, textColor: t.text },
      grid: {
        vertLines: { visible: showMainGrid, color: t.grid },
        horzLines: { visible: showMainGrid, color: t.grid },
      },
      crosshair: {
        vertLine: { labelBackgroundColor: t.labelBg },
        horzLine: { labelBackgroundColor: t.labelBg },
      },
      rightPriceScale: { borderColor: t.border },
      timeScale: { borderColor: t.border },
    });
    if (volumeSeriesRef.current) {
      volumeSeriesRef.current.applyOptions({ visible: showVolume });
    }
    if (candleSeriesRef.current && closeLineSeriesRef.current) {
      candleSeriesRef.current.applyOptions({ visible: chartStyle === 'candles' });
      closeLineSeriesRef.current.applyOptions({
        visible: chartStyle === 'line',
        color: theme === 'light' ? '#1e53e5' : '#4a85ff',
      });
    }
  }, [theme, showMainGrid, showVolume, chartStyle]);

  // Update candles & volume data (O(1) series.update on live ticks, full setData only on symbol/TF/history change)
  useEffect(() => {
    const cs = candleSeriesRef.current;
    const ls = closeLineSeriesRef.current;
    const vs = volumeSeriesRef.current;
    if (!cs || !ls || !vs) return;

    const len = candles.length;
    const firstTime = len > 0 ? candles[0].time : 0;
    const prev = prevCandlesMetaRef.current;
    const timeScale = chartRef.current?.timeScale();
    const priorRange = timeScale?.getVisibleLogicalRange();
    const receivedInitialHistory = prev.len > 0 && prev.len <= 4 && len > 4
      && firstTime < prev.firstTime && (!priorRange || priorRange.to >= prev.len - 2);
    const isLiveTick =
      len > 0 &&
      prev.len > 0 &&
      firstTime === prev.firstTime &&
      (len === prev.len || len === prev.len + 1);

    if (isLiveTick) {
      const bar = candles[len - 1];
      cs.update({
        time: bar.time as Time,
        open: bar.open,
        high: bar.high,
        low: bar.low,
        close: bar.close,
      });
      ls.update({
        time: bar.time as Time,
        value: bar.close,
      });
      vs.update({
        time: bar.time as Time,
        value: bar.volume,
        color: bar.close >= bar.open ? 'rgba(38, 166, 154, 0.28)' : 'rgba(239, 83, 80, 0.28)',
      });
    } else {
      cs.setData(
        candles.map((c) => ({
          time: c.time as Time,
          open: c.open,
          high: c.high,
          low: c.low,
          close: c.close,
        }))
      );
      ls.setData(
        candles.map((c) => ({
          time: c.time as Time,
          value: c.close,
        }))
      );
      vs.setData(
        candles.map((c) => ({
          time: c.time as Time,
          value: c.volume,
          color: c.close >= c.open ? 'rgba(38, 166, 154, 0.28)' : 'rgba(239, 83, 80, 0.28)',
        }))
      );
      if (receivedInitialHistory) {
        timeScale?.scrollToRealTime();
      }
      requestAnimationFrame(redrawDrawings);
    }

    prevCandlesMetaRef.current = { len, firstTime };
    if (len > 0) {
      updateLegendDom(candles[len - 1]);
    }
  }, [candles, redrawDrawings, updateLegendDom]);

  // Update overlay indicator series
  useEffect(() => {
    const chart = chartRef.current;
    if (!chart) return;

    const seriesByPlot = overlaySeriesRef.current;
    const visibleKeys = new Set<string>();
    for (const ind of overlayIndicators) {
      if (!ind.visible || !ind.result) continue;
      const hiddenPlots: string[] = Array.isArray(ind.inputs?.__hiddenPlots) ? ind.inputs.__hiddenPlots : [];
      for (const [index, plot] of ind.result.plots.entries()) {
        if (hiddenPlots.includes(plot.id) || hiddenPlots.includes(plot.title)) continue;
        const key = JSON.stringify([ind.instanceId, plot.id, index]);
        visibleKeys.add(key);
        const existing = seriesByPlot.get(key);
        if (existing?.plot === plot) continue;

        const options = {
          color: plot.color,
          lineWidth: Math.max(1, Math.min(4, Math.round(plot.linewidth))) as 1 | 2 | 3 | 4,
          priceLineVisible: false,
          lastValueVisible: false,
        };
        const series = existing?.series ?? chart.addSeries(LineSeries, options);
        if (existing && (existing.plot.color !== plot.color || existing.plot.linewidth !== plot.linewidth)) {
          series.applyOptions(options);
        }
        series.setData(
          plot.data.map((pt) => ({
            time: pt.time as Time,
            value: pt.value,
            ...(pt.color ? { color: pt.color } : {}),
          }))
        );
        seriesByPlot.set(key, { series, plot });
      }
    }
    for (const [key, { series }] of seriesByPlot) {
      if (visibleKeys.has(key)) continue;
      chart.removeSeries(series);
      seriesByPlot.delete(key);
    }
    requestAnimationFrame(redrawDrawings);
  }, [overlayIndicators, redrawDrawings]);

  // Update backtest markers on main chart
  useEffect(() => {
    if (!markersApiRef.current) return;
    if (!backtestMarkersVisible || backtestMarkers.length === 0) {
      markersApiRef.current.setMarkers([]);
      return;
    }
    const sorted = [...backtestMarkers]
      .sort((a, b) => a.time - b.time)
      .map((m) => ({
        time: m.time as Time,
        position: m.position,
        color: m.color,
        shape: m.shape,
        text: m.text,
      }));
    markersApiRef.current.setMarkers(sorted);
  }, [backtestMarkers, backtestMarkersVisible]);

  // Redraw when drawings or draft state changes
  useEffect(() => {
    requestAnimationFrame(redrawDrawings);
  }, [drawings, draftPoints, hoverPoint, hoveredDrawingId, selectedDrawingId, drawingsHidden, redrawDrawings]);

  // Delete selected drawing with Delete / Backspace key
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (!selectedDrawingId || drawingsLocked) return;
      const tag = (e.target as HTMLElement)?.tagName;
      if (tag === 'INPUT' || tag === 'TEXTAREA' || tag === 'SELECT') return;
      if (e.key === 'Delete' || e.key === 'Backspace') {
        e.preventDefault();
        onDeleteDrawing(selectedDrawingId);
        setSelectedDrawingId(null);
        setToolbarPos(null);
      } else if (e.key === 'Escape') {
        setSelectedDrawingId(null);
        setToolbarPos(null);
      }
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [selectedDrawingId, drawingsLocked, onDeleteDrawing]);

  // Convert mouse event on overlay canvas to (time, price) with optional OHLC magnet
  const eventToPoint = (e: React.MouseEvent<HTMLCanvasElement>): DrawingPoint | null => {
    const canvas = drawCanvasRef.current;
    const chart = chartRef.current;
    const series = candleSeriesRef.current;
    if (!canvas || !chart || !series) return null;

    const rect = canvas.getBoundingClientRect();
    const x = e.clientX - rect.left;
    const y = e.clientY - rect.top;

    const ts = chart.timeScale();
    let t = ts.coordinateToTime(x);
    let tNum: number;

    if (t !== null) {
      tNum = Number(t);
    } else {
      // Extrapolate future (or past) timestamp using logical coordinate so drawings work anywhere on screen
      const logical = ts.coordinateToLogical(x);
      const lastIdx = candlesRef.current.length - 1;
      if (logical === null || lastIdx < 0) return null;
      const lastTime = candlesRef.current[lastIdx].time;
      const tfSec =
        lastIdx >= 1
          ? Math.max(60, candlesRef.current[lastIdx].time - candlesRef.current[lastIdx - 1].time)
          : 3600;
      tNum = Math.round(lastTime + (Number(logical) - lastIdx) * tfSec);
    }

    let price: number | null = series.coordinateToPrice(y);
    if (price === null) return null;

    // Brush & Text are always freehand (never snapped by magnet)
    const useMagnet = magnet && activeTool !== 'brush' && activeTool !== 'text';
    if (useMagnet) {
      const bar = candlesRef.current.find((c) => c.time === tNum);
      if (bar) {
        const candidates = [bar.open, bar.high, bar.low, bar.close];
        const target = price;
        price = candidates.reduce(
          (best, cur) => (Math.abs(cur - target) < Math.abs(best - target) ? cur : best),
          candidates[0]
        );
      }
    }
    return { time: tNum, price: Number(price) };
  };

  // Hit-test existing drawing near pointer (generous hitbox + future-space support)
  const hitTestDrawing = (x: number, y: number): string | null => {
    const chart = chartRef.current;
    const series = candleSeriesRef.current;
    if (!chart || !series) return null;
    const ts = chart.timeScale();
    const lastIdx = candlesRef.current.length - 1;
    const lastTime = lastIdx >= 0 ? candlesRef.current[lastIdx].time : 0;
    const tfSec =
      lastIdx >= 1
        ? Math.max(60, candlesRef.current[lastIdx].time - candlesRef.current[lastIdx - 1].time)
        : 3600;

    const toCoord = (pt: DrawingPoint): { x: number; y: number } | null => {
      let cx = ts.timeToCoordinate(pt.time as Time);
      if (cx === null && lastIdx >= 0 && pt.time > lastTime) {
        const logical = lastIdx + (pt.time - lastTime) / tfSec;
        cx = ts.logicalToCoordinate(logical as Logical);
      }
      const cy = series.priceToCoordinate(pt.price);
      if (cx === null || cy === null) return null;
      return { x: cx, y: cy };
    };

    const HIT_RADIUS = 11;

    for (let i = drawings.length - 1; i >= 0; i--) {
      const d = drawings[i];
      if (d.tool === 'hline' && d.points[0]) {
        const py = series.priceToCoordinate(d.points[0].price);
        if (py !== null && Math.abs(py - y) < HIT_RADIUS) return d.id;
      } else if (d.tool === 'text' && d.points[0]) {
        const p = toCoord(d.points[0]);
        if (p && x >= p.x - 10 && x <= p.x + 140 && y >= p.y - 22 && y <= p.y + 18) {
          return d.id;
        }
      } else if (d.tool === 'brush' && d.points.length >= 2) {
        for (let k = 0; k < d.points.length - 1; k++) {
          const p1 = toCoord(d.points[k]);
          const p2 = toCoord(d.points[k + 1]);
          if (!p1 || !p2) continue;
          const dx = p2.x - p1.x;
          const dy = p2.y - p1.y;
          const lenSq = dx * dx + dy * dy || 1;
          const proj = Math.max(0, Math.min(1, ((x - p1.x) * dx + (y - p1.y) * dy) / lenSq));
          const px = p1.x + proj * dx;
          const py = p1.y + proj * dy;
          if (Math.hypot(x - px, y - py) < HIT_RADIUS) return d.id;
        }
      } else if (d.points.length >= 2) {
        const p1 = toCoord(d.points[0]);
        const p2 = toCoord(d.points[1]);
        if (!p1 || !p2) continue;
        if (d.tool === 'rect' || d.tool === 'fib' || d.tool === 'ruler') {
          if (
            x >= Math.min(p1.x, p2.x) - 6 &&
            x <= Math.max(p1.x, p2.x) + 6 &&
            y >= Math.min(p1.y, p2.y) - 6 &&
            y <= Math.max(p1.y, p2.y) + 6
          ) {
            return d.id;
          }
        } else if (d.tool === 'ray') {
          const dx = p2.x - p1.x;
          const dy = p2.y - p1.y;
          const lenSq = dx * dx + dy * dy || 1;
          const proj = Math.max(0, ((x - p1.x) * dx + (y - p1.y) * dy) / lenSq);
          const px = p1.x + proj * dx;
          const py = p1.y + proj * dy;
          if (Math.hypot(x - px, y - py) < HIT_RADIUS) return d.id;
        } else {
          const dx = p2.x - p1.x;
          const dy = p2.y - p1.y;
          const lenSq = dx * dx + dy * dy || 1;
          const proj = Math.max(0, Math.min(1, ((x - p1.x) * dx + (y - p1.y) * dy) / lenSq));
          const px = p1.x + proj * dx;
          const py = p1.y + proj * dy;
          if (Math.hypot(x - px, y - py) < HIT_RADIUS) return d.id;
        }
      }
    }
    return null;
  };

  const placeToolbarAway = (anchorX: number, anchorY: number) => {
    const cw = mainContainerRef.current?.clientWidth || 800;
    const ch = mainContainerRef.current?.clientHeight || 500;
    const toolbarW = 240;
    const x =
      anchorX < cw * 0.6
        ? Math.min(cw - toolbarW - 12, anchorX + 36)
        : Math.max(12, anchorX - toolbarW - 24);
    const y =
      anchorY > 95
        ? Math.max(12, anchorY - 78)
        : Math.min(ch - 48, anchorY + 42);
    return { x, y };
  };

  const hitTestDrawingRef = useRef(hitTestDrawing);
  hitTestDrawingRef.current = hitTestDrawing;

  const handleCanvasClick = (e: React.MouseEvent<HTMLCanvasElement>) => {
    if (activeTool === 'select') {
      if (drawingsLocked) return;
      const rect = e.currentTarget.getBoundingClientRect();
      const hit = hitTestDrawing(e.clientX - rect.left, e.clientY - rect.top);
      if (hit && e.shiftKey) {
        onDeleteDrawing(hit);
      }
      return;
    }

    const pt = eventToPoint(e);
    if (!pt) return;

    if (activeTool === 'hline') {
      const id = `drw_${Date.now()}_${Math.random().toString(36).slice(2, 6)}`;
      onCreateDrawing({
        id,
        symbol,
        timeframe,
        tool: 'hline',
        points: [pt],
        style: { color: '#2962ff', lineWidth: 1.5 },
      });
      const rect = e.currentTarget.getBoundingClientRect();
      setSelectedDrawingId(id);
      setToolbarPos(placeToolbarAway(e.clientX - rect.left, e.clientY - rect.top));
      setDraftPoints([]);
      onToolDone();
      return;
    }

    if (activeTool === 'text') {
      const label = window.prompt('Texte de l\'annotation :');
      if (label && label.trim()) {
        const id = `drw_${Date.now()}_${Math.random().toString(36).slice(2, 6)}`;
        onCreateDrawing({
          id,
          symbol,
          timeframe,
          tool: 'text',
          points: [pt],
          style: { color: '#2962ff', text: label.trim() },
        });
        const rect = e.currentTarget.getBoundingClientRect();
        setSelectedDrawingId(id);
        setToolbarPos(placeToolbarAway(e.clientX - rect.left, e.clientY - rect.top));
      }
      setDraftPoints([]);
      onToolDone();
      return;
    }

    if (activeTool === 'brush') {
      return; // Handled smoothly by pointer down/move/up drag
    }

    if (draftPoints.length === 0) {
      setDraftPoints([pt]);
    } else {
      const pts = [draftPoints[0], pt];
      if (activeTool !== 'ruler') {
        const id = `drw_${Date.now()}_${Math.random().toString(36).slice(2, 6)}`;
        onCreateDrawing({
          id,
          symbol,
          timeframe,
          tool: activeTool,
          points: pts,
          style: { color: '#2962ff', lineWidth: 1.6 },
        });
        const rect = e.currentTarget.getBoundingClientRect();
        setSelectedDrawingId(id);
        setToolbarPos(placeToolbarAway(e.clientX - rect.left, e.clientY - rect.top));
      }
      setDraftPoints([]);
      setHoverPoint(null);
      onToolDone();
    }
  };

  const handleCanvasMouseDown = (e: React.MouseEvent<HTMLCanvasElement>) => {
    if (activeTool !== 'brush') return;
    const pt = eventToPoint(e);
    if (!pt) return;
    isBrushingRef.current = true;
    brushPointsRef.current = [pt];
    setDraftPoints([pt]);
  };

  const handleCanvasMouseUp = (e: React.MouseEvent<HTMLCanvasElement>) => {
    if (!isBrushingRef.current) return;
    isBrushingRef.current = false;
    const pts = brushPointsRef.current;
    brushPointsRef.current = [];
    setDraftPoints([]);
    setHoverPoint(null);
    if (pts.length >= 2) {
      const id = `drw_${Date.now()}_${Math.random().toString(36).slice(2, 6)}`;
      onCreateDrawing({
        id,
        symbol,
        timeframe,
        tool: 'brush',
        points: pts,
        style: {
          color: theme === 'light' ? '#131722' : '#e2e6f0',
          lineWidth: 2,
        },
      });
      const rect = e.currentTarget.getBoundingClientRect();
      setSelectedDrawingId(id);
      setToolbarPos(placeToolbarAway(e.clientX - rect.left, e.clientY - rect.top));
    }
    onToolDone();
  };

  const handleCanvasMouseMove = (e: React.MouseEvent<HTMLCanvasElement>) => {
    if (activeTool === 'select') {
      const rect = e.currentTarget.getBoundingClientRect();
      setHoveredDrawingId(hitTestDrawing(e.clientX - rect.left, e.clientY - rect.top));
      return;
    }
    const pt = eventToPoint(e);
    if (pt && chartRef.current && candleSeriesRef.current) {
      chartRef.current.setCrosshairPosition(pt.price, pt.time as Time, candleSeriesRef.current);
      broadcastCrosshair(pt.time as Time);
    }
    if (activeTool === 'brush') {
      if (isBrushingRef.current && pt) {
        brushPointsRef.current = [...brushPointsRef.current, pt];
        setDraftPoints(brushPointsRef.current);
      }
      return;
    }
    setHoverPoint(pt);
  };

  const animateScrollToRealTime = useCallback(() => {
    const chart = chartRef.current;
    if (!chart) return;
    const ts = chart.timeScale();
    const startRange = ts.getVisibleLogicalRange();
    const totalBars = candlesRef.current.length;
    if (!startRange || totalBars === 0) {
      ts.scrollToPosition(0, false);
      setIsScrolledAway(false);
      return;
    }

    const span = startRange.to - startRange.from;
    const rightPad = Math.max(10, Math.round(span * 0.18));
    const targetTo = totalBars - 1 + rightPad;
    const targetFrom = targetTo - span;
    const duration = 500;
    const startTime = performance.now();

    setIsScrollingFast(true);

    const step = (now: number) => {
      const elapsed = now - startTime;
      const progress = Math.min(1, elapsed / duration);
      // Cubic ease-out
      const eased = 1 - Math.pow(1 - progress, 3);

      const curFrom = startRange.from + (targetFrom - startRange.from) * eased;
      const curTo = startRange.to + (targetTo - startRange.to) * eased;
      ts.setVisibleLogicalRange({ from: curFrom, to: curTo });

      if (progress >= 0.72) {
        setIsScrollingFast(false);
      }

      if (progress < 1) {
        requestAnimationFrame(step);
      } else {
        ts.setVisibleLogicalRange({ from: targetFrom, to: targetTo });
        setIsScrolledAway(false);
        setIsScrollingFast(false);
      }
    };

    requestAnimationFrame(step);
  }, []);

  return (
    <div
      className="chart-stage"
      onContextMenu={(e) => {
        e.preventDefault();
        if (activeTool !== 'select') {
          isBrushingRef.current = false;
          brushPointsRef.current = [];
          setDraftPoints([]);
          setHoverPoint(null);
          onToolDone();
        }
      }}
      style={{
        filter: isScrollingFast ? 'blur(1.5px)' : 'none',
        transition: 'filter 0.08s ease-out',
      }}
    >
      {/* Main Price Chart */}
      <div style={{ flex: 1, minHeight: 120, position: 'relative', overflow: 'hidden' }}>
        <div ref={mainContainerRef} style={{ width: '100%', height: '100%' }} />

        {/* Interactive Drawing Overlay Canvas */}
        <canvas
          ref={drawCanvasRef}
          onClick={handleCanvasClick}
          onMouseDown={handleCanvasMouseDown}
          onMouseMove={handleCanvasMouseMove}
          onMouseUp={handleCanvasMouseUp}
          onMouseLeave={handleCanvasMouseUp}
          onContextMenu={(e) => {
            e.preventDefault();
            if (activeTool !== 'select') {
              isBrushingRef.current = false;
              brushPointsRef.current = [];
              setDraftPoints([]);
              setHoverPoint(null);
              onToolDone();
              return;
            }
            if (hoveredDrawingId && !drawingsLocked) {
              onDeleteDrawing(hoveredDrawingId);
              setHoveredDrawingId(null);
            }
          }}
          style={{
            position: 'absolute',
            inset: 0,
            width: '100%',
            height: '100%',
            pointerEvents: activeTool === 'select' ? 'none' : 'auto',
            cursor: activeTool === 'select' ? 'default' : 'crosshair',
            zIndex: 5,
          }}
        />

        {/* Top-left OHLC & Overlay Indicators Legend */}
        <div
          style={{
            position: 'absolute',
            top: 8,
            left: 10,
            zIndex: 10,
            pointerEvents: 'none',
            display: 'flex',
            flexDirection: 'column',
            gap: 4,
          }}
        >
          <div style={{ display: 'flex', alignItems: 'center', gap: 10, fontSize: 12 }}>
            <span style={{ fontWeight: 700, fontSize: 13 }}>{symbol}</span>
            <span style={{ color: 'var(--text-muted)' }}>{timeframe}</span>
            <span style={{ display: 'flex', gap: 8, fontVariantNumeric: 'tabular-nums', fontSize: 11 }}>
              <span>
                O <b ref={legendORef}>—</b>
              </span>
              <span>
                H <b ref={legendHRef} style={{ color: '#26a69a' }}>—</b>
              </span>
              <span>
                L <b ref={legendLRef} style={{ color: '#ef5350' }}>—</b>
              </span>
              <span>
                C <b ref={legendCRef}>—</b>
              </span>
            </span>
          </div>

          {backtestStrategyName && backtestMarkers.length > 0 && (
            <div
              style={{
                pointerEvents: 'auto',
                display: 'inline-flex',
                alignItems: 'center',
                gap: 6,
                background: CHART_THEMES[theme].legendBg,
                border: '1px solid var(--border)',
                padding: '2px 6px',
                borderRadius: 4,
                fontSize: 11,
                width: 'fit-content',
              }}
            >
              <span style={{ opacity: backtestMarkersVisible ? 1 : 0.45, color: '#7ea6ff', fontWeight: 600 }}>
                {backtestStrategyName} ({backtestMarkers.length})
              </span>
              <button type="button" onClick={onToggleBacktestMarkers} title="Afficher/Masquer les flèches">
                {backtestMarkersVisible ? <Eye size={12} /> : <EyeOff size={12} />}
              </button>
              <button type="button" onClick={onClearBacktestMarkers} title="Retirer les flèches du graphique">
                <X size={12} />
              </button>
            </div>
          )}

          {overlayIndicators.map((ind) => (
            <div
              key={ind.instanceId}
              style={{
                pointerEvents: 'auto',
                display: 'inline-flex',
                alignItems: 'center',
                gap: 6,
                background: CHART_THEMES[theme].legendBg,
                padding: '2px 6px',
                borderRadius: 4,
                fontSize: 11,
                width: 'fit-content',
              }}
            >
              <span style={{ opacity: ind.visible ? 1 : 0.45 }}>{ind.name}</span>
              <button type="button" onClick={() => onToggleIndicator(ind.instanceId)} title="Afficher/Masquer">
                {ind.visible ? <Eye size={12} /> : <EyeOff size={12} />}
              </button>
              <button type="button" onClick={() => onOpenSettings(ind.instanceId)} title="Paramètres">
                <Settings size={12} />
              </button>
              <button type="button" onClick={() => onOpenCode(ind.scriptId)} title="Ouvrir le code Python">
                <Code2 size={12} />
              </button>
              <button type="button" onClick={() => onRemoveIndicator(ind.instanceId)} title="Supprimer">
                <X size={12} />
              </button>
            </div>
          ))}
        </div>

        {selectedDrawingId && toolbarPos && !drawingsLocked && (() => {
          const sel = drawings.find((d) => d.id === selectedDrawingId);
          if (!sel) return null;
          const colors = ['#2962ff', '#26a69a', '#ef5350', '#ff9800', '#ab47bc', '#ffffff'];
          const curColor = sel.style?.color || '#2962ff';
          const curWidth = sel.style?.lineWidth || 1.6;
          return (
            <div
              style={{
                position: 'absolute',
                left: toolbarPos.x,
                top: toolbarPos.y,
                zIndex: 20,
                display: 'flex',
                alignItems: 'center',
                gap: 6,
                padding: '5px 8px',
                borderRadius: 6,
                background: 'var(--bg-elevated)',
                border: '1px solid var(--border)',
                boxShadow: '0 8px 24px rgba(0,0,0,0.45)',
              }}
            >
              {colors.map((c) => (
                <button
                  key={c}
                  type="button"
                  onClick={() =>
                    onUpdateDrawing({
                      ...sel,
                      style: { ...sel.style, color: c },
                    })
                  }
                  title={`Couleur ${c}`}
                  style={{
                    width: 14,
                    height: 14,
                    borderRadius: '50%',
                    background: c,
                    border: curColor === c ? '2px solid var(--text-primary)' : '1px solid rgba(255,255,255,0.2)',
                    padding: 0,
                  }}
                />
              ))}

              <div style={{ width: 1, height: 16, background: 'var(--border)', margin: '0 2px' }} />

              {[1, 2, 3].map((lw) => (
                <button
                  key={lw}
                  type="button"
                  onClick={() =>
                    onUpdateDrawing({
                      ...sel,
                      style: { ...sel.style, lineWidth: lw },
                    })
                  }
                  title={`Épaisseur ${lw}px`}
                  style={{
                    fontSize: 10,
                    padding: '2px 5px',
                    borderRadius: 3,
                    background: Math.round(curWidth) === lw ? 'var(--accent)' : 'transparent',
                    color: Math.round(curWidth) === lw ? '#fff' : 'var(--text-muted)',
                  }}
                >
                  {lw}px
                </button>
              ))}

              <div style={{ width: 1, height: 16, background: 'var(--border)', margin: '0 2px' }} />

              <button
                type="button"
                onClick={() => {
                  onDeleteDrawing(sel.id);
                  setSelectedDrawingId(null);
                  setToolbarPos(null);
                }}
                title="Supprimer (Suppr)"
                style={{ color: 'var(--bear)', display: 'flex', alignItems: 'center', padding: 2 }}
              >
                <Trash2 size={14} />
              </button>
            </div>
          );
        })()}

        {isScrolledAway && (
          <button
            type="button"
            onClick={animateScrollToRealTime}
            title="Revenir en temps réel (dernière bougie)"
            aria-label="Revenir en temps réel"
            style={{
              position: 'absolute',
              right: 76,
              bottom: 36,
              zIndex: 12,
              width: 44,
              height: 44,
              borderRadius: 6,
              display: 'flex',
              alignItems: 'center',
              justifyContent: 'center',
              background: 'var(--bg-elevated)',
              border: '1px solid var(--border)',
              color: 'var(--text-primary)',
              boxShadow: '0 4px 12px rgba(0, 0, 0, 0.35)',
            }}
          >
            <ChevronsRight size={22} />
          </button>
        )}
      </div>

      {/* Synchronized Oscillator Sub-Panes (Artemis Momentum, RSI, MACD...) */}
      {oscillatorIndicators.map((ind) => (
        <OscillatorPane
          key={ind.instanceId}
          theme={theme}
          showGrid={showSubGrid}
          indicator={ind}
          candles={candles}
          height={paneHeights[ind.instanceId] ?? 200}
          onResizeHeight={(h) =>
            setPaneHeights((prev) => ({ ...prev, [ind.instanceId]: h }))
          }
          onRegisterChart={(id, chart, series) => {
            if (chart) {
              subChartsRef.current.set(id, { chart, series });
              const mainRange = chartRef.current?.timeScale().getVisibleLogicalRange();
              if (mainRange) {
                try {
                  chart.timeScale().setVisibleLogicalRange(mainRange);
                } catch {
                  // ignore
                }
              }
            } else {
              subChartsRef.current.delete(id);
            }
          }}
          onRangeChange={(range) => broadcastRange(range, ind.instanceId)}
          onCrosshairMove={(time) => broadcastCrosshair(time, ind.instanceId)}
          onToggle={() => onToggleIndicator(ind.instanceId)}
          onSettings={() => onOpenSettings(ind.instanceId)}
          onCode={() => onOpenCode(ind.scriptId)}
          onRemove={() => onRemoveIndicator(ind.instanceId)}
        />
      ))}
    </div>
  );
};

interface OscillatorPaneProps {
  theme: 'dark' | 'light';
  showGrid: boolean;
  indicator: ActiveIndicator;
  candles: Candle[];
  height: number;
  onResizeHeight: (nextHeight: number) => void;
  onRegisterChart: (id: string, chart: IChartApi | null, series: ISeriesApi<any> | null) => void;
  onRangeChange: (range: LogicalRange | null) => void;
  onCrosshairMove: (time: Time | undefined) => void;
  onToggle: () => void;
  onSettings: () => void;
  onCode: () => void;
  onRemove: () => void;
}

const OscillatorPane: React.FC<OscillatorPaneProps> = ({
  theme,
  showGrid,
  indicator,
  candles,
  height,
  onResizeHeight,
  onRegisterChart,
  onRangeChange,
  onCrosshairMove,
  onToggle,
  onSettings,
  onCode,
  onRemove,
}) => {
  const containerRef = useRef<HTMLDivElement>(null);
  const overlayCanvasRef = useRef<HTMLCanvasElement>(null);
  const chartRef = useRef<IChartApi | null>(null);
  const seriesRef = useRef<ISeriesApi<any>[]>([]);
  const primarySeriesRef = useRef<ISeriesApi<any> | null>(null);
  const indRef = useRef(indicator);
  indRef.current = indicator;
  const [isResizing, setIsResizing] = useState(false);

  const startResize = (e: React.MouseEvent) => {
    e.preventDefault();
    setIsResizing(true);
    const startY = e.clientY;
    const startH = height;

    const onMove = (ev: MouseEvent) => {
      const delta = startY - ev.clientY;
      const next = Math.max(32, Math.min(620, startH + delta));
      onResizeHeight(next);
    };
    const onUp = () => {
      setIsResizing(false);
      window.removeEventListener('mousemove', onMove);
      window.removeEventListener('mouseup', onUp);
    };
    window.addEventListener('mousemove', onMove);
    window.addEventListener('mouseup', onUp);
  };

  // Custom Canvas renderer for bgcolors, squeeze fills, circle trail lines, and exact Y markers
  const redrawExtras = useCallback(() => {
    const canvas = overlayCanvasRef.current;
    const chart = chartRef.current;
    const primary = primarySeriesRef.current;
    const res = indRef.current.result;
    if (!canvas || !chart || !primary || !res || !indRef.current.visible) {
      if (canvas) {
        const ctx = canvas.getContext('2d');
        ctx?.clearRect(0, 0, canvas.width, canvas.height);
      }
      return;
    }

    const dpr = window.devicePixelRatio || 1;
    const w = canvas.clientWidth;
    const h = canvas.clientHeight;
    if (canvas.width !== Math.round(w * dpr) || canvas.height !== Math.round(h * dpr)) {
      canvas.width = Math.round(w * dpr);
      canvas.height = Math.round(h * dpr);
    }

    const ctx = canvas.getContext('2d');
    if (!ctx) return;
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    ctx.clearRect(0, 0, w, h);

    const ts = chart.timeScale();
    const barSpacing = ts.options().barSpacing || 6;
    const visRange = ts.getVisibleRange();
    const visFrom = visRange ? Number(visRange.from) - 86400 * 31 : -Infinity;
    const visTo = visRange ? Number(visRange.to) + 86400 * 31 : Infinity;

    const lowerBound = <T extends { time: number }>(arr: T[], target: number): number => {
      let lo = 0;
      let hi = arr.length;
      while (lo < hi) {
        const mid = (lo + hi) >>> 1;
        if (arr[mid].time < target) lo = mid + 1;
        else hi = mid;
      }
      return lo;
    };

    // 1. Background highlights (OS/OB) — visible window only
    for (const bg of res.bgcolors) {
      const data = bg.data;
      if (data.length === 0) continue;
      const start = Math.max(0, lowerBound(data, visFrom) - 1);
      for (let i = start; i < data.length; i++) {
        const entry = data[i];
        if (entry.time > visTo) break;
        const x = ts.timeToCoordinate(entry.time as Time);
        if (x === null || x < -barSpacing || x > w + barSpacing) continue;
        ctx.fillStyle = entry.color;
        ctx.fillRect(x - barSpacing * 0.5, 0, barSpacing, h);
      }
    }

    // 2. Fills (Zero fill & Artemis Squeeze) — batched contiguous polygons, visible window only
    for (const fill of res.fills) {
      const data = fill.data;
      if (data.length < 2) continue;
      const start = Math.max(0, lowerBound(data, visFrom) - 1);
      ctx.fillStyle = fill.color;
      let run: { x: number; yu: number; yl: number }[] = [];
      let prevX: number | null = null;
      const flushRun = () => {
        if (run.length < 2) {
          run = [];
          return;
        }
        ctx.beginPath();
        ctx.moveTo(run[0].x, run[0].yu);
        for (let k = 1; k < run.length; k++) ctx.lineTo(run[k].x, run[k].yu);
        for (let k = run.length - 1; k >= 0; k--) ctx.lineTo(run[k].x, run[k].yl);
        ctx.closePath();
        ctx.fill();
        run = [];
      };

      for (let i = start; i < data.length; i++) {
        const pt = data[i];
        if (pt.time > visTo) break;
        const x = ts.timeToCoordinate(pt.time as Time);
        const yu = primary.priceToCoordinate(pt.upper);
        const yl = primary.priceToCoordinate(pt.lower);
        if (x === null || yu === null || yl === null) {
          flushRun();
          prevX = null;
          continue;
        }
        if (prevX !== null && Math.abs(x - prevX) > barSpacing * 3.5) {
          flushRun();
        }
        run.push({ x, yu, yl });
        prevX = x;
      }
      flushRun();
    }

    // 3. Circle plots (Artemis Trail Lines) — visible window only
    for (const plot of res.plots) {
      if (plot.style !== 'circles') continue;
      const data = plot.data;
      if (data.length === 0) continue;
      const start = Math.max(0, lowerBound(data, visFrom) - 1);
      const radius = Math.max(1.5, plot.linewidth);
      for (let i = start; i < data.length; i++) {
        const pt = data[i];
        if (pt.time > visTo) break;
        const x = ts.timeToCoordinate(pt.time as Time);
        if (x === null || x < -radius || x > w + radius) continue;
        const y = primary.priceToCoordinate(pt.value);
        if (y === null) continue;
        ctx.fillStyle = pt.color || plot.color;
        ctx.beginPath();
        ctx.arc(x, y, radius, 0, Math.PI * 2);
        ctx.fill();
      }
    }

    // 4. Exact Y-positioned markers (BULL, BEAR, TP, EXIT, DIV, Trendy dots) — visible window only
    ctx.textAlign = 'center';
    ctx.textBaseline = 'middle';
    for (const m of res.markers) {
      if (m.time < visFrom || m.time > visTo || m.value === null) continue;
      const x = ts.timeToCoordinate(m.time as Time);
      if (x === null || x < -30 || x > w + 30) continue;
      const y = primary.priceToCoordinate(m.value);
      if (y === null) continue;

      if (m.shape === 'dot') {
        ctx.fillStyle = m.textColor;
        ctx.beginPath();
        ctx.arc(x, y, 2.5, 0, Math.PI * 2);
        ctx.fill();
      } else {
        const isExit = m.text === 'EXIT';
        ctx.font = isExit ? 'bold 11px sans-serif' : 'bold 9.5px sans-serif';
        const tw = ctx.measureText(m.text).width + (isExit ? 10 : 8);
        const th = isExit ? 17 : 14;
        // Match TradingView labelup (body sits slightly below anchor) / labeldown (body sits slightly above anchor)
        const rawCy = m.shape === 'labelup' ? y + th * 0.45 : m.shape === 'labeldown' ? y - th * 0.45 : y;
        const cy = Math.max(th / 2 + 2, Math.min(h - th / 2 - 2, rawCy));
        if (m.color && m.color !== 'transparent') {
          ctx.fillStyle = m.color;
          ctx.beginPath();
          ctx.roundRect(x - tw / 2, cy - th / 2, tw, th, 3);
          ctx.fill();
        }
        ctx.fillStyle = m.textColor;
        ctx.fillText(m.text, x, cy + 0.5);
      }
    }
  }, []);

  useEffect(() => {
    const container = containerRef.current;
    if (!container) return;

    const t = CHART_THEMES[theme];
    const chart = createChart(container, {
      layout: {
        background: { type: ColorType.Solid, color: t.bg },
        textColor: t.text,
        fontSize: 10,
        attributionLogo: false,
      },
      grid: {
        vertLines: { visible: false },
        horzLines: { visible: false },
      },
      crosshair: {
        mode: CrosshairMode.Normal,
      },
      rightPriceScale: {
        borderColor: t.border,
        scaleMargins: { top: 0.12, bottom: 0.12 },
      },
      timeScale: {
        borderColor: t.border,
        timeVisible: true,
        secondsVisible: false,
        rightOffset: 18,
      },
      autoSize: true,
    });

    chartRef.current = chart;
    onRegisterChart(indicator.instanceId, chart, primarySeriesRef.current);

    chart.timeScale().subscribeVisibleLogicalRangeChange((range) => {
      onRangeChange(range);
      requestAnimationFrame(redrawExtras);
    });

    chart.subscribeCrosshairMove((param) => {
      onCrosshairMove(param.time);
    });

    const ro = new ResizeObserver(() => requestAnimationFrame(redrawExtras));
    ro.observe(container);
    const detachAxisWheel = attachPriceAxisWheelZoom(container, chart);

    return () => {
      detachAxisWheel();
      ro.disconnect();
      onRegisterChart(indicator.instanceId, null, null);
      chart.remove();
      chartRef.current = null;
    };
  }, [indicator.instanceId]);

  // Apply light/dark theme & grid option dynamically to sub-pane chart
  useEffect(() => {
    const chart = chartRef.current;
    if (!chart) return;
    const t = CHART_THEMES[theme];
    chart.applyOptions({
      layout: { background: { type: ColorType.Solid, color: t.bg }, textColor: t.text },
      grid: {
        vertLines: { visible: showGrid, color: t.subGrid },
        horzLines: { visible: showGrid, color: t.subGrid },
      },
      rightPriceScale: { borderColor: t.border },
      timeScale: { borderColor: t.border },
    });
    requestAnimationFrame(redrawExtras);
  }, [theme, showGrid, redrawExtras]);

  // Populate plots & hlines
  useEffect(() => {
    const chart = chartRef.current;
    if (!chart) return;

    for (const s of seriesRef.current) {
      try {
        chart.removeSeries(s);
      } catch {
        // ignore
      }
    }
    seriesRef.current = [];
    primarySeriesRef.current = null;

    if (!indicator.visible || !indicator.result) {
      requestAnimationFrame(redrawExtras);
      return;
    }

    // Add invisible anchor series spanning all candle timestamps so timeScale aligns 1:1 with main chart
    const anchor = chart.addSeries(LineSeries, {
      color: 'transparent',
      lineWidth: 1,
      priceLineVisible: false,
      lastValueVisible: false,
      crosshairMarkerVisible: false,
    });
    if (candles.length > 0) {
      const refVal = indicator.result.plots[0]?.data[0]?.value ?? 0;
      anchor.setData(candles.map((c) => ({ time: c.time as Time, value: refVal })));
    }
    seriesRef.current.push(anchor);

    for (const plot of indicator.result.plots) {
      if (plot.style === 'circles') continue; // Rendered on overlay canvas for crisp Pine circle style
      if (plot.style === 'histogram') {
        const hs = chart.addSeries(HistogramSeries, {
          color: plot.color,
          priceLineVisible: false,
          lastValueVisible: false,
        });
        hs.setData(
          plot.data.map((pt) => ({
            time: pt.time as Time,
            value: pt.value,
            color: pt.color || plot.color,
          }))
        );
        seriesRef.current.push(hs);
        if (!primarySeriesRef.current) primarySeriesRef.current = hs;
      } else {
        const ls = chart.addSeries(LineSeries, {
          color: plot.color,
          lineWidth: Math.max(1, Math.min(4, Math.round(plot.linewidth))) as 1 | 2 | 3 | 4,
          priceLineVisible: false,
          lastValueVisible: true,
        });
        ls.setData(
          plot.data.map((pt) => ({
            time: pt.time as Time,
            value: pt.value,
            ...(pt.color ? { color: pt.color } : {}),
          }))
        );
        seriesRef.current.push(ls);
        if (!primarySeriesRef.current) primarySeriesRef.current = ls;
      }
    }

    if (!primarySeriesRef.current) primarySeriesRef.current = anchor;
    onRegisterChart(indicator.instanceId, chart, primarySeriesRef.current);

    // Horizontal reference lines
    for (const hl of indicator.result.hlines) {
      primarySeriesRef.current.createPriceLine({
        price: hl.value,
        color: hl.color,
        lineWidth: 1,
        lineStyle: hl.linestyle === 'solid' ? LineStyle.Solid : LineStyle.Dashed,
        axisLabelVisible: false,
        title: hl.title,
      });
    }

    // Schedule reliable redraw after Lightweight Charts finishes layout & autoscale
    const raf1 = requestAnimationFrame(() => {
      redrawExtras();
      requestAnimationFrame(redrawExtras);
    });
    const timer = setTimeout(redrawExtras, 120);
    return () => {
      cancelAnimationFrame(raf1);
      clearTimeout(timer);
    };
  }, [indicator.result, indicator.visible, candles, redrawExtras]);

  return (
    <div
      style={{
        height,
        flexShrink: 0,
        minHeight: 32,
        borderTop: '2px solid var(--border)',
        position: 'relative',
        overflow: 'hidden',
      }}
    >
      <div
        className={`pane-resizer ${isResizing ? 'dragging' : ''}`}
        onMouseDown={startResize}
        title="Glisser pour redimensionner la hauteur"
      />
      <div ref={containerRef} style={{ width: '100%', height: '100%' }} />
      <canvas
        ref={overlayCanvasRef}
        style={{
          position: 'absolute',
          inset: 0,
          width: '100%',
          height: '100%',
          pointerEvents: 'none',
          zIndex: 4,
        }}
      />

      {/* Sub-pane header + Artemis Status Tags */}
      <div
        style={{
          position: 'absolute',
          top: 4,
          left: 8,
          zIndex: 10,
          display: 'flex',
          alignItems: 'center',
          gap: 6,
          flexWrap: 'wrap',
          background: CHART_THEMES[theme].legendBg,
          padding: '2px 7px',
          borderRadius: 4,
          fontSize: 11,
        }}
      >
        <span style={{ fontWeight: 600, opacity: indicator.visible ? 1 : 0.45 }}>{indicator.name}</span>
        {indicator.loading && <span style={{ color: 'var(--text-muted)' }}>calcul...</span>}
        {indicator.error && <span style={{ color: 'var(--bear)' }}>{indicator.error}</span>}

        {(indicator.result?.statusTags || []).map((tag, i) => (
          <span
            key={i}
            style={{
              fontSize: 10,
              fontWeight: 700,
              color: tag.color,
              border: `1px solid ${tag.color}55`,
              padding: '0px 5px',
              borderRadius: 3,
            }}
          >
            {tag.text}
          </span>
        ))}

        <button type="button" onClick={onToggle} title="Afficher/Masquer">
          {indicator.visible ? <Eye size={12} /> : <EyeOff size={12} />}
        </button>
        <button type="button" onClick={onSettings} title="Paramètres">
          <Settings size={12} />
        </button>
        <button type="button" onClick={onCode} title="Ouvrir le code Python">
          <Code2 size={12} />
        </button>
        <button type="button" onClick={onRemove} title="Fermer">
          <X size={12} />
        </button>
      </div>
    </div>
  );
};
