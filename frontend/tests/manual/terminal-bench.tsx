import { useEffect, useState } from 'react';
import { createRoot } from 'react-dom/client';
import { flushSync } from 'react-dom';
import { ChartCanvas } from '../../src/components/ChartCanvas';
import type { ActiveIndicator, Candle } from '../../src/types';

const noop = () => {};
const frame = () => new Promise<void>(resolve => requestAnimationFrame(() => resolve()));

function heapMB() {
  const { memory } = performance as Performance & { memory?: { usedJSHeapSize: number } };
  return memory ? Math.round(memory.usedJSHeapSize / 1e6) : null;
}

function sampleIndicators(candles: Candle[]): ActiveIndicator[] {
  return Array.from({ length: 12 }, (_, i) => ({
    instanceId: String(i),
    scriptId: 'test',
    name: `Trace ${i + 1}`,
    overlay: true,
    visible: true,
    inputs: {},
    result: {
      overlay: true,
      hlines: [], fills: [], bgcolors: [], markers: [], statusTags: [],
      plots: Array.from({ length: 2 }, (_, j) => ({
        id: String(j),
        title: `Courbe ${j + 1}`,
        style: 'line',
        linewidth: 1,
        color: '#00aabc',
        data: candles.map((candle, k) => ({
          time: candle.time,
          value: 100 + i / 12 + j / 24 + Math.sin(k / 30),
        })),
      })),
    },
  }));
}

function Bench() {
  const count = new URLSearchParams(location.search).get('bars') === '20000' ? 20000 : 6000;
  const [candles] = useState<Candle[]>(() => Array.from({ length: count }, (_, i) => ({
    time: 1700000000 + i * 3600, open: 100, high: 101, low: 99, close: 100, volume: 10,
  })));
  const [initial] = useState(() => sampleIndicators(candles));
  const [indicators, setIndicators] = useState<ActiveIndicator[]>([]);
  const [readout, setReadout] = useState('Mesure en cours');

  useEffect(() => {
    let active = true;
    async function run() {
      await frame();
      await frame();
      if (!active) return;
      const heapBefore = heapMB();
      const started = performance.now();
      flushSync(() => setIndicators(initial));
      const mountCommitMs = Math.round(performance.now() - started);
      await frame();
      await frame();
      const renderMs = Math.round(performance.now() - started);
      const heapAfterMount = heapMB();
      const updateCommitMs: number[] = [];

      for (let i = 1; i <= 5 && active; i++) {
        const [indicator, ...unchangedIndicators] = initial;
        const result = indicator.result!;
        const [plot, ...unchangedPlots] = result.plots;
        const data = plot.data.slice();
        const last = data[data.length - 1];
        data[data.length - 1] = { ...last, value: last.value + i / 10 };
        const changed = { ...indicator, result: { ...result, plots: [{ ...plot, data }, ...unchangedPlots] } };
        const startedUpdate = performance.now();
        flushSync(() => setIndicators([changed, ...unchangedIndicators]));
        updateCommitMs.push(Math.round(performance.now() - startedUpdate));
        await frame();
        await frame();
      }

      if (active) setReadout(JSON.stringify({
        count, mountCommitMs, renderMs, updateCommitMs,
        heapBeforeMB: heapBefore, heapAfterMountMB: heapAfterMount, heapAfterUpdateMB: heapMB(),
      }, null, 2));
    }

    void run();
    return () => { active = false; };
  }, [count, initial]);

  return <>
    <output><pre>{readout}</pre></output>
    <div style={{ height: 600, display: 'flex', flexDirection: 'column' }}>
      <ChartCanvas theme="dark" chartStyle="candles" showMainGrid showSubGrid showVolume={false}
        symbol="TEST" timeframe="1h" candles={candles} activeIndicators={indicators}
        onToggleIndicator={noop} onRemoveIndicator={noop} onOpenSettings={noop} onOpenCode={noop}
        backtestMarkers={[]} backtestMarkersVisible={false} onToggleBacktestMarkers={noop}
        onClearBacktestMarkers={noop} activeTool="select" onToolDone={noop}
        magnet={false} drawingsLocked={false} drawingsHidden={false} drawings={[]}
        onCreateDrawing={noop} onUpdateDrawing={noop} onDeleteDrawing={noop} />
    </div>
  </>;
}

createRoot(document.getElementById('root')!).render(<Bench />);
