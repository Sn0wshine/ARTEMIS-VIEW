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

const indicatorCount = 12;

function sampleIndicators(candles: Candle[], paneCount: number): ActiveIndicator[] {
  return Array.from({ length: indicatorCount }, (_, i) => ({
    instanceId: String(i),
    scriptId: 'test',
    name: `Trace ${i + 1}`,
    overlay: i < indicatorCount - paneCount,
    visible: true,
    inputs: {},
    result: {
      overlay: i < indicatorCount - paneCount,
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
  const params = new URLSearchParams(location.search);
  const count = params.get('bars') === '20000' ? 20000 : 6000;
  const requestedPanes = Number(params.get('panes'));
  const paneCount = [4, 8].includes(requestedPanes) ? requestedPanes : 0;
  const [candles] = useState<Candle[]>(() => Array.from({ length: count }, (_, i) => ({
    time: 1700000000 + i * 3600, open: 100, high: 101, low: 99, close: 100, volume: 10,
  })));
  const [initial] = useState(() => sampleIndicators(candles, paneCount));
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
      let displayed = initial;
      async function measureUpdates(index: number) {
        const samples: number[] = [];
        for (let i = 1; i <= 5 && active; i++) {
          const indicator = displayed[index];
          const result = indicator.result!;
          const [plot, ...unchangedPlots] = result.plots;
          const data = plot.data.slice();
          const last = data[data.length - 1];
          data[data.length - 1] = { ...last, value: last.value + 0.1 };
          displayed = displayed.slice();
          displayed[index] = { ...indicator, result: { ...result, plots: [{ ...plot, data }, ...unchangedPlots] } };
          const startedUpdate = performance.now();
          flushSync(() => setIndicators(displayed));
          samples.push(Math.round(performance.now() - startedUpdate));
          await frame();
          await frame();
        }
        return samples;
      }

      const updateCommitMs = await measureUpdates(0);
      const paneUpdateCommitMs = paneCount ? await measureUpdates(indicatorCount - 1) : [];
      if (active) setReadout(JSON.stringify({
        count, paneCount, mountCommitMs, renderMs, updateCommitMs, paneUpdateCommitMs,
        heapBeforeMB: heapBefore, heapAfterMountMB: heapAfterMount, heapAfterUpdateMB: heapMB(),
      }, null, 2));
    }

    void run();
    return () => { active = false; };
  }, [count, initial, paneCount]);

  return <>
    <output><pre>{readout}</pre></output>
    <div style={{ height: Math.max(600, 360 + paneCount * 140), display: 'flex', flexDirection: 'column' }}>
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
