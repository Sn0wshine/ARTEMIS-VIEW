import { Desk } from './components/Desk';
import { lastClosedIndex, mergeFreshCandles } from './candleTiming';
import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { X } from 'lucide-react';
import { api, wsUrl } from './api';
import { ChartCanvas } from './components/ChartCanvas';
import { IndicatorSettingsDialog } from './components/IndicatorSettingsDialog';
import { LabWorkspace } from './components/LabWorkspace';
import { LeftToolbar } from './components/LeftToolbar';
import { ScriptEditorDrawer } from './components/ScriptEditorDrawer';
import { TopBar } from './components/TopBar';
import { Watchlist } from './components/Watchlist';
import type {
  ActiveIndicator,
  BacktestResult,
  Candle,
  Drawing,
  DrawingTool,
  ScriptMeta,
  WatchlistItem,
} from './types';

export default function App() {
  const [theme, setTheme] = useState<'dark' | 'light'>(() => {
    const saved = localStorage.getItem('artemisview_theme');
    return saved === 'light' ? 'light' : 'dark';
  });
  const [showMainGrid, setShowMainGrid] = useState<boolean>(
    () => localStorage.getItem('artemisview_main_grid') !== 'false'
  );
  const [showSubGrid, setShowSubGrid] = useState<boolean>(
    () => localStorage.getItem('artemisview_sub_grid') === 'true'
  );
  const [showVolume, setShowVolume] = useState<boolean>(
    () => localStorage.getItem('artemisview_volume') !== 'false'
  );
  const [chartStyle, setChartStyle] = useState<'candles' | 'line'>(() =>
    localStorage.getItem('artemisview_chart_style') === 'line' ? 'line' : 'candles'
  );
  const optionsDialogRef = useRef<HTMLDialogElement>(null);

  // Escape key returns to Select cursor
  useEffect(() => {
    document.documentElement.dataset.theme = theme;
    localStorage.setItem('artemisview_theme', theme);
  }, [theme]);

  // Escape key returns to Select cursor
  useEffect(() => {
    localStorage.setItem('artemisview_main_grid', String(showMainGrid));
  }, [showMainGrid]);

  // Escape key returns to Select cursor
  useEffect(() => {
    localStorage.setItem('artemisview_sub_grid', String(showSubGrid));
  }, [showSubGrid]);

  // Escape key returns to Select cursor
  useEffect(() => {
    localStorage.setItem('artemisview_volume', String(showVolume));
  }, [showVolume]);

  useEffect(() => {
    localStorage.setItem('artemisview_chart_style', chartStyle);
  }, [chartStyle]);

  const savedLayout = (() => {
    try {
      const raw = localStorage.getItem('artemisview_layout_v1');
      return raw ? JSON.parse(raw) : null;
    } catch {
      return null;
    }
  })();

  const [symbol, setSymbol] = useState<string>(savedLayout?.symbol || 'BTC/USDT');
  const [displayName, setDisplayName] = useState<string>(savedLayout?.displayName || 'BTCUSDT');
  const [provider, setProvider] = useState<string>(savedLayout?.provider || 'binance');
  const [timeframe, setTimeframe] = useState<string>(savedLayout?.timeframe || '1h');
  const layoutRestoredRef = useRef(false);
  const [layoutDirty, setLayoutDirty] = useState(false);
  const [lastSavedAt, setLastSavedAt] = useState<string | null>(null);
  const layoutDirtyRef = useRef(false);
  layoutDirtyRef.current = layoutDirty;

  const [confirmed,setConfirmed]=useState(false)
  const [replay,seek]=useState<number|null>(null)
  const [connected,setConnected]=useState('…')
  const requests=useRef(new Map<string,number>())
  const loadId=useRef(0)
  const liveRevision=useRef(0)
  const recentLive=useRef<Candle[]>([])
  const [candles, setCandles] = useState<Candle[]>([]);
  const [loadingCandles, setLoadingCandles] = useState(false);
  const [candlesError, setCandlesError] = useState<string | null>(null);
  const [clockSeconds, setClockSeconds] = useState(() => Date.now() / 1000);
  useEffect(() => {
    const timer = window.setInterval(() => setClockSeconds(Date.now() / 1000), 30000);
    return () => window.clearInterval(timer);
  }, []);

  const [watchlist, setWatchlist] = useState<WatchlistItem[]>([]);
  const [watchlistOpen, setWatchlistOpen] = useState(true);
  const [watchlistWidth, setWatchlistWidth] = useState<number>(() => {
    const saved = Number(localStorage.getItem('artemisview_watchlist_width'));
    return Number.isFinite(saved) && saved >= 220 && saved <= 650 ? saved : 320;
  });
  const [isResizingWl, setIsResizingWl] = useState(false);
  const [refreshingWl, setRefreshingWl] = useState(false);

  const [availableIndicators, setAvailableIndicators] = useState<ScriptMeta[]>([]);
  const [availableStrategies, setAvailableStrategies] = useState<ScriptMeta[]>([]);
  const [activeIndicators, setActiveIndicators] = useState<ActiveIndicator[]>([]);
  const [settingsInstanceId, setSettingsInstanceId] = useState<string | null>(null);

  const [activeTool, setActiveTool] = useState<DrawingTool>('select');
  const [magnet, setMagnet] = useState(false);
  const [drawingsLocked, setDrawingsLocked] = useState(false);
  const [drawingsHidden, setDrawingsHidden] = useState(false);
  const [drawings, setDrawings] = useState<Drawing[]>([]);

  const [backtestOpen, setBacktestOpen] = useState(false);
  const [backtestResult, setBacktestResult] = useState<BacktestResult | null>(null);
  const [backtestMarkersVisible, setBacktestMarkersVisible] = useState(true);

  const [editorOpen, setEditorOpen] = useState(false);
  const [editorTarget, setEditorTarget] = useState<{ kind: 'indicator' | 'strategy'; id: string } | null>(null);

  const historyDialogRef = useRef<HTMLDialogElement>(null);
  const [histStats, setHistStats] = useState<{ count: number; oldest: number | null; newest: number | null } | null>(null);
  const [backfillJob, setBackfillJob] = useState<{ job_id: string; status: string; message: string } | null>(null);
  const [alignRatio, setAlignRatio] = useState(true);
  const [csvMsg, setCsvMsg] = useState<string | null>(null);
  const [rebuildingIdx, setRebuildingIdx] = useState(false);
  const loadingMoreRef = useRef(false);
  const noMoreHistoryRef = useRef(false);

  const [hotReloadNotice, setHotReloadNotice] = useState<string | null>(null);

  const activeIndicatorsRef = useRef(activeIndicators);
  activeIndicatorsRef.current = activeIndicators;

  useEffect(() => {
    localStorage.setItem('artemisview_watchlist_width', String(watchlistWidth));
  }, [watchlistWidth]);

  const startResizeWatchlist = (e: React.MouseEvent) => {
    e.preventDefault();
    setIsResizingWl(true);
    const startX = e.clientX;
    const startWidth = watchlistWidth;

    const onMove = (ev: MouseEvent) => {
      const delta = startX - ev.clientX;
      const next = Math.min(650, Math.max(220, startWidth + delta));
      setWatchlistWidth(next);
    };
    const onUp = () => {
      setIsResizingWl(false);
      window.removeEventListener('mousemove', onMove);
      window.removeEventListener('mouseup', onUp);
    };
    window.addEventListener('mousemove', onMove);
    window.addEventListener('mouseup', onUp);
  };
  // Escape key returns to Select cursor
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') setActiveTool('select');
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, []);

  // Load initial watchlist + scripts (auto-attach Artemis Momentum by default!)
  // Escape key returns to Select cursor
  useEffect(() => {
    (async () => {
      try {
        const [wl, inds, strats] = await Promise.all([
          api.getWatchlist(),
          api.listIndicators(),
          api.listStrategies(),
        ]);
        setWatchlist(wl.items);
        setAvailableIndicators(inds.indicators);
        setAvailableStrategies(strats.strategies);

        // Restore saved indicators layout (or pre-load Artemis Momentum by default on first launch)
        let restored: ActiveIndicator[] | null = null;
        try {
          const raw = localStorage.getItem('artemisview_layout_v1');
          const parsed = raw ? JSON.parse(raw) : null;
          if (parsed && Array.isArray(parsed.indicators)) {
            restored = parsed.indicators
              .map((saved: any, idx: number) => {
                const meta = inds.indicators.find((i) => i.id === saved.scriptId);
                if (!meta) return null;
                const mergedInputs: Record<string, any> = {};
                for (const inp of meta.inputs) mergedInputs[inp.key] = inp.default;
                if (saved.inputs && typeof saved.inputs === 'object') {
                  Object.assign(mergedInputs, saved.inputs);
                }
                return {
                  instanceId: `${meta.id}_${idx}_${Date.now()}`,
                  scriptId: meta.id,
                  name: meta.name,
                  overlay: meta.overlay,
                  visible: saved.visible !== false,
                  inputs: mergedInputs,
                } as ActiveIndicator;
              })
              .filter(Boolean) as ActiveIndicator[];
          }
        } catch {
          restored = null;
        }

        if (restored !== null) {
          setActiveIndicators(restored);
        } else {
          const artemis = inds.indicators.find((i) => i.id === 'artemis_momentum');
          if (artemis) {
            const defaultInputs: Record<string, any> = {};
            for (const inp of artemis.inputs) defaultInputs[inp.key] = inp.default;
            setActiveIndicators([
              {
                instanceId: 'artemis_default',
                scriptId: artemis.id,
                name: artemis.name,
                overlay: artemis.overlay,
                visible: true,
                inputs: defaultInputs,
              },
            ]);
          }
        }
        layoutRestoredRef.current = true;
      } catch (err) {
        console.error('Bootstrap error:', err);
      }
    })();
  }, []);

  // Manual + 3-minute autosave of layout (active indicators + inputs + visibility + symbol/timeframe)
  const latestLayoutRef = useRef({ symbol, displayName, provider, timeframe, activeIndicators });
  latestLayoutRef.current = { symbol, displayName, provider, timeframe, activeIndicators };

  const saveLayoutNow = useCallback(() => {
    if (!layoutRestoredRef.current) return;
    try {
      const cur = latestLayoutRef.current;
      const payload = {
        symbol: cur.symbol,
        displayName: cur.displayName,
        provider: cur.provider,
        timeframe: cur.timeframe,
        indicators: cur.activeIndicators.map((ind) => ({
          scriptId: ind.scriptId,
          visible: ind.visible,
          inputs: ind.inputs,
        })),
      };
      localStorage.setItem('artemisview_layout_v1', JSON.stringify(payload));
      setLayoutDirty(false);
      const now = new Date();
      setLastSavedAt(
        `${String(now.getHours()).padStart(2, '0')}:${String(now.getMinutes()).padStart(2, '0')}`
      );
    } catch {
      // ignore storage quota errors
    }
  }, []);

  // Mark layout dirty when user changes symbol, timeframe, or indicators
  useEffect(() => {
    if (!layoutRestoredRef.current) return;
    setLayoutDirty(true);
  }, [symbol, displayName, provider, timeframe, activeIndicators]);

  // Autosave every 3 minutes (only when dirty) + Ctrl+S + beforeunload safety save
  useEffect(() => {
    const timer = window.setInterval(() => {
      if (layoutDirtyRef.current) saveLayoutNow();
    }, 3 * 60 * 1000);

    const onKeyDown = (e: KeyboardEvent) => {
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 's') {
        e.preventDefault();
        saveLayoutNow();
      }
    };
    const onBeforeUnload = () => {
      if (layoutDirtyRef.current) saveLayoutNow();
    };

    window.addEventListener('keydown', onKeyDown);
    window.addEventListener('beforeunload', onBeforeUnload);
    return () => {
      window.clearInterval(timer);
      window.removeEventListener('keydown', onKeyDown);
      window.removeEventListener('beforeunload', onBeforeUnload);
    };
  }, [saveLayoutNow]);

  // Load candles + drawings whenever symbol/timeframe changes
  const loadCandles = useCallback(
    async (forceRefresh = true) => {
      const id=++loadId.current;
      const startRevision=liveRevision.current;
      setLoadingCandles(true);
      try {
        const res = await api.getCandles(symbol, timeframe, provider, 6000, forceRefresh);
        if(id===loadId.current){
          const fresh = liveRevision.current !== startRevision ? recentLive.current : []
          const merged = mergeFreshCandles(res.candles, fresh)
          if (!merged.length) throw new Error('Aucune bougie disponible')
          setCandles(merged)
          setCandlesError(null)
          if(provider !== 'binance') setConnected('Relevé actualisé')
        }
      } catch (err) {
        console.error('Failed loading candles:', err);
        if(id===loadId.current){
          setCandlesError(err instanceof Error ? err.message : 'Chargement des bougies impossible')
          if(provider !== 'binance') setConnected('Échec du relevé')
        }
      } finally {
        if(id===loadId.current)setLoadingCandles(false);
      }
    },
    [symbol, timeframe, provider]
  );

  // Escape key returns to Select cursor
  useEffect(() => {
    setCandles([])
    setCandlesError(null)
    recentLive.current = []
    seek(null)
    requests.current.clear()
    noMoreHistoryRef.current = false;
    loadCandles(true);
    setBacktestResult(null);
    api
      .getDrawings(symbol)
      .then((res) => setDrawings(res.drawings))
      .catch(() => setDrawings([]));
  }, [symbol, timeframe, provider, loadCandles]);

  const handleLoadMoreHistory = useCallback(async () => {
    const load=loadId.current
    if (replay || loadingMoreRef.current || noMoreHistoryRef.current || candles.length === 0) return;
    loadingMoreRef.current = true;
    try {
      const oldest = candles[0].time;
      const res = await api.getCandles(symbol, timeframe, provider, 5000, false, oldest);
      if(load!==loadId.current)return
      if (res.candles.length === 0) {
        noMoreHistoryRef.current = true;
      } else {
        setCandles((prev) => {
          const existing = new Set(prev.map((c) => c.time));
          const older = res.candles.filter((c) => !existing.has(c.time));
          return older.length > 0 ? [...older, ...prev] : prev;
        });
      }
    } catch {
      // ignore
    } finally {
      loadingMoreRef.current = false;
    }
  }, [candles, symbol, timeframe, provider,replay]);

  const openHistoryModal = async () => {
    setCsvMsg(null);
    historyDialogRef.current?.showModal();
    try {
      const s = await api.getHistoryStats(symbol, provider, timeframe);
      setHistStats({ count: s.count, oldest: s.oldest, newest: s.newest });
    } catch {
      setHistStats(null);
    }
  };

  const handleStartBackfill = async () => {
    try {
      const job = await api.startBackfill({ symbol, provider, timeframe, max_bars: 15000, align_ratio: alignRatio });
      setBackfillJob(job);
      const poll = setInterval(async () => {
        try {
          const st = await api.getBackfillStatus(job.job_id);
          setBackfillJob(st);
          if (st.status === 'done' || st.status === 'error') {
            clearInterval(poll);
            setCandles([])
    seek(null)
    requests.current.clear()
    noMoreHistoryRef.current = false;
            const s = await api.getHistoryStats(symbol, provider, timeframe);
            setHistStats({ count: s.count, oldest: s.oldest, newest: s.newest });
            loadCandles(false);
          }
        } catch {
          clearInterval(poll);
        }
      }, 900);
    } catch (err: any) {
      setBackfillJob({ job_id: '', status: 'error', message: err?.message || 'Erreur' });
    }
  };

  // Run all active indicators whenever candles or indicator configs change
  const candlesLenRef = useRef(candles.length);
  candlesLenRef.current = candles.length;

  const lastBar=candles.at(-1)
  const selectedBar = replay !== null ? candles[replay - 1]
    : confirmed ? candles[lastClosedIndex(candles, timeframe, clockSeconds)] : lastBar
  const before = (replay !== null || confirmed) && selectedBar ? selectedBar.time + 1 : undefined
  const selectedRef=useRef(selectedBar)
  selectedRef.current=selectedBar
  const recomputeIndicator = useCallback(
    async (ind: ActiveIndicator) => {
      if ((confirmed || replay !== null) && !selectedRef.current) {
        setActiveIndicators(prev => prev.map(x => x.instanceId === ind.instanceId
          ? {...x, result: undefined, loading: false, error: 'Aucune bougie clôturée disponible'} : x))
        return
      }
      const token=performance.now()
      requests.current.set(ind.instanceId,token)
      setActiveIndicators((prev) =>
        prev.map((x) => (x.instanceId === ind.instanceId ? { ...x, loading: true, error: undefined } : x))
      );
      try {
        const res = await api.runIndicator({
          before, latest: selectedRef.current,
          script_id: ind.scriptId,
          symbol,
          provider,
          timeframe,
          limit: Math.max(1000, candlesLenRef.current),
          inputs: ind.inputs,
        });
        setActiveIndicators((prev) =>
          prev.map((x) =>
            x.instanceId === ind.instanceId && requests.current.get(ind.instanceId)===token ? { ...x, loading: false, result: res.result } : x
          )
        );
      } catch (err: any) {
        setActiveIndicators((prev) =>
          prev.map((x) =>
            x.instanceId === ind.instanceId && requests.current.get(ind.instanceId)===token ? { ...x, loading: false, error: err?.message || 'Erreur' } : x
          )
        );
      }
    },
    [symbol, provider, timeframe,before,confirmed,replay]
  );

  // Debounce indicator recalculation when candles.length changes (history load / new bar)
  useEffect(() => {
    if (candles.length === 0) return;
    if ((confirmed || replay !== null) && !selectedBar) {
      setActiveIndicators(prev => prev.map(x => x.result || x.loading || x.error !== 'Aucune bougie clôturée disponible'
        ? {...x, result: undefined, loading: false, error: 'Aucune bougie clôturée disponible'} : x))
      requests.current.clear()
      return;
    }
    const t = window.setTimeout(() => {
      for (const ind of activeIndicatorsRef.current) {
        recomputeIndicator(ind);
      }
    }, 250);
    return () => window.clearTimeout(t);
  }, [candles.length, symbol, timeframe, provider, recomputeIndicator, confirmed, replay, selectedBar, before ? null : lastBar]);

  // Live Binance WebSocket ticks (throttled to avoid cloning 6000-bar array on every tick)
  useEffect(() => {
    if (provider !== 'binance') {
      setConnected('Relevé en cours')
      const timer=setInterval(()=>loadCandles(true),60000)
      return ()=>clearInterval(timer)
    }
    const url = wsUrl(
      `/ws/live?symbol=${encodeURIComponent(symbol)}&timeframe=${encodeURIComponent(timeframe)}&provider=binance`
    );
    let closed=false
    let retry=0
    let ws:WebSocket
    let flushTimer: number | null = null;
    let watchdog: number | null = null;
    function connect(){
    ws = new WebSocket(url);
    let lastMessage=Date.now()
    ws.onopen=()=>setConnected('Connexion au flux…')
    watchdog=window.setInterval(()=>{if(!closed && Date.now()-lastMessage>15000)setConnected('Flux sans mise à jour')},5000)
    ws.onclose=()=>{
      if(watchdog!==null)window.clearInterval(watchdog)
      if(flushTimer!==null){window.clearTimeout(flushTimer);flushTimer=null}
      if(!closed){setConnected('Reconnexion…');retry=window.setTimeout(connect,4000)}
    }
    let lastFlush = 0;
    let pendingBar: Candle | null = null;
    const flushBar = () => {
      if (closed || !pendingBar) return;
      const bar = pendingBar;
      pendingBar = null;
      lastFlush = performance.now();
      setConnected('Flux connecté')
      liveRevision.current++
      recentLive.current=mergeFreshCandles(recentLive.current, [bar]).slice(-4)
      setCandles((prev) => {
        if (prev.length === 0) return [bar];
        const last = prev[prev.length - 1];
        if (last.time === bar.time) {
          return [...prev.slice(0, -1), bar];
        }
        if (bar.time > last.time) {
          return [...prev, bar];
        }
        return prev;
      });
    };

    ws.onmessage = (ev) => {
      try {
        const msg = JSON.parse(ev.data);
        if (msg.event === 'kline' && msg.candle) {
          lastMessage=Date.now()
          pendingBar = msg.candle;
          const elapsed = performance.now() - lastFlush;
          if (elapsed >= 1500) {
            flushBar();
          } else if (flushTimer === null) {
            flushTimer = window.setTimeout(() => {
              flushTimer = null;
              flushBar();
            }, 1500 - elapsed);
          }
        }
      } catch {
        // ignore
      }
    };
    }
    connect()
    return () => {
      closed=true
      window.clearTimeout(retry)
      if(flushTimer!==null)window.clearTimeout(flushTimer)
      if(watchdog!==null)window.clearInterval(watchdog)

      ws.close();
    };
  }, [symbol, timeframe, provider]);

  // Hot-reload WebSocket when user edits Python scripts in IDE
  // Escape key returns to Select cursor
  useEffect(() => {
    const ws = new WebSocket(wsUrl('/ws/hot-reload'));
    ws.onmessage = async (ev) => {
      try {
        const msg = JSON.parse(ev.data);
        if (msg.event === 'scripts_reloaded') {
          const [inds, strats] = await Promise.all([api.listIndicators(), api.listStrategies()]);
          setAvailableIndicators(inds.indicators);
          setAvailableStrategies(strats.strategies);
          setHotReloadNotice('Scripts Python rechargés');
          setTimeout(() => setHotReloadNotice(null), 3000);
          for (const ind of activeIndicatorsRef.current) {
            recomputeIndicator(ind);
          }
        }
      } catch {
        // ignore
      }
    };
    return () => ws.close();
  }, [recomputeIndicator]);

  const handleAddIndicator = (script: ScriptMeta) => {
    const defaultInputs: Record<string, any> = {};
    for (const inp of script.inputs) defaultInputs[inp.key] = inp.default;
    const inst: ActiveIndicator = {
      instanceId: `${script.id}_${Date.now()}`,
      scriptId: script.id,
      name: script.name,
      overlay: script.overlay,
      visible: true,
      inputs: defaultInputs,
    };
    setActiveIndicators((prev) => [...prev, inst]);
    recomputeIndicator(inst);
  };

  const settingsTarget = useMemo(
    () => activeIndicators.find((i) => i.instanceId === settingsInstanceId) || null,
    [activeIndicators, settingsInstanceId]
  );

  const settingsSchema = useMemo(() => {
    if (!settingsTarget) return [];
    return availableIndicators.find((s) => s.id === settingsTarget.scriptId)?.inputs || [];
  }, [settingsTarget, availableIndicators]);

  return (
    <div className="app-shell">
      <TopBar
        symbol={symbol}
        displayName={displayName}
        provider={provider}
        timeframe={timeframe}
        onSelectSymbol={(sym, prov, disp) => {
          setSymbol(sym);
          setProvider(prov);
          setDisplayName(disp || sym);
        }}
        onSelectTimeframe={setTimeframe}
        chartStyle={chartStyle}
        onToggleChartStyle={() => setChartStyle((s) => (s === 'candles' ? 'line' : 'candles'))}
        availableIndicators={availableIndicators}
        onAddIndicator={handleAddIndicator}
        backtestOpen={backtestOpen}
        onToggleBacktest={() => {
          setBacktestOpen((v) => !v);
          setEditorOpen(false);
        }}
        editorOpen={editorOpen}
        onToggleEditor={() => {
          setEditorOpen((v) => !v);
          setBacktestOpen(false);
        }}
        onOpenHistory={openHistoryModal}
        watchlistOpen={watchlistOpen}
        onToggleWatchlist={() => setWatchlistOpen((v) => !v)}
        onRefreshCandles={() => loadCandles(true)}
        loadingCandles={loadingCandles}
        hotReloadNotice={hotReloadNotice}
        layoutDirty={layoutDirty}
        lastSavedAt={lastSavedAt}
        onSaveLayout={saveLayoutNow}
      />

      <div
        className={`app-body ${watchlistOpen ? '' : 'watchlist-hidden'}`}
        style={{
          gridTemplateColumns: watchlistOpen ? `56px 1fr ${watchlistWidth}px` : '56px 1fr 0px',
        }}
      >
        <LeftToolbar
          activeTool={activeTool}
          onSelectTool={setActiveTool}
          magnet={magnet}
          onToggleMagnet={() => setMagnet((v) => !v)}
          drawingsLocked={drawingsLocked}
          onToggleLock={() => setDrawingsLocked((v) => !v)}
          drawingsHidden={drawingsHidden}
          onToggleHide={() => setDrawingsHidden((v) => !v)}
          drawingsCount={drawings.length}
          theme={theme}
          onToggleTheme={() => setTheme((t) => (t === 'dark' ? 'light' : 'dark'))}
          onOpenOptions={() => optionsDialogRef.current?.showModal()}
          onClearDrawings={async () => {
            await api.clearDrawings(symbol);
            setDrawings([]);
          }}
        />

        <main className="center-col">
          <Desk bars={candles} symbol={symbol} tf={timeframe} theme={theme} confirmed={confirmed} setConfirmed={setConfirmed} candlesError={candlesError}
            replay={replay} seek={n=>{seek(n);setBacktestOpen(false)}} save={saveLayoutNow} connected={connected}
            toggleAll={visible=>setActiveIndicators(prev=>prev.map(x=>({...x,visible})))} lab={()=>setBacktestOpen(true)}/>
          <div style={{ display: backtestOpen ? 'flex' : 'none', flex: 1, minHeight: 0, flexDirection: 'column' }}>
            <LabWorkspace
              theme={theme}
              symbol={symbol}
              provider={provider}
              timeframe={timeframe}
              strategies={availableStrategies}
              lastResult={backtestResult}
              onResultChange={setBacktestResult}
              onStrategiesUpdated={setAvailableStrategies}
              onSelectSymbolFromLab={(sym, prov, disp) => {
                setSymbol(sym);
                setProvider(prov);
                setDisplayName(disp);
              }}
              onBackToChart={() => setBacktestOpen(false)}
            />
          </div>
          {!backtestOpen && (
            <>
              <ChartCanvas
                theme={theme}
                chartStyle={chartStyle}
                showMainGrid={showMainGrid}
                showSubGrid={showSubGrid}
                showVolume={showVolume}
                symbol={symbol}
                timeframe={timeframe}
                candles={replay?candles.slice(0,replay):candles}
                activeIndicators={activeIndicators}
                onToggleIndicator={(id) =>
                  setActiveIndicators((prev) =>
                    prev.map((x) => (x.instanceId === id ? { ...x, visible: !x.visible } : x))
                  )
                }
                onRemoveIndicator={(id) =>
                  setActiveIndicators((prev) => prev.filter((x) => x.instanceId !== id))
                }
                onOpenSettings={(id) => setSettingsInstanceId(id)}
                onOpenCode={(scriptId) => {
                  setEditorTarget({ kind: 'indicator', id: scriptId });
                  setEditorOpen(true);
                  setBacktestOpen(false);
                }}
                backtestMarkers={!replay && backtestResult ? backtestResult.markers : []}
                backtestStrategyName={backtestResult?.name || null}
                backtestMarkersVisible={backtestMarkersVisible}
                onToggleBacktestMarkers={() => setBacktestMarkersVisible((v) => !v)}
                onClearBacktestMarkers={() => setBacktestResult(null)}
                activeTool={activeTool}
                onToolDone={() => setActiveTool('select')}
                magnet={magnet}
                drawingsLocked={drawingsLocked}
                drawingsHidden={drawingsHidden}
                drawings={drawings}
                onCreateDrawing={async (d) => {
                  setDrawings((prev) => [...prev, d]);
                  await api.saveDrawing(d);
                }}
                onUpdateDrawing={async (d) => {
                  setDrawings((prev) => prev.map((x) => (x.id === d.id ? d : x)));
                  await api.saveDrawing(d);
                }}
                onDeleteDrawing={async (id) => {
                  setDrawings((prev) => prev.filter((d) => d.id !== id));
                  await api.deleteDrawing(id);
                }}
                onLoadMoreHistory={handleLoadMoreHistory}
              />

              {editorOpen && (
                <ScriptEditorDrawer
                  indicators={availableIndicators}
                  strategies={availableStrategies}
                  initialTarget={editorTarget}
                  onSaved={async () => {
                    const [inds, strats] = await Promise.all([api.listIndicators(), api.listStrategies()]);
                    setAvailableIndicators(inds.indicators);
                    setAvailableStrategies(strats.strategies);
                    for (const ind of activeIndicatorsRef.current) {
                      recomputeIndicator(ind);
                    }
                  }}
                  onClose={() => setEditorOpen(false)}
                />
              )}
            </>
          )}
        </main>

        {watchlistOpen && (
          <div style={{ position: 'relative', display: 'flex', minHeight: 0, overflow: 'hidden' }}>
            <div
              className={`watchlist-resizer ${isResizingWl ? 'dragging' : ''}`}
              onMouseDown={startResizeWatchlist}
              title="Glisser pour redimensionner la watchlist"
            />
            <Watchlist
              items={watchlist}
              activeSymbol={symbol}
              onSelect={(item) => {
                setSymbol(item.symbol);
                setProvider(item.provider);
                setDisplayName(item.display_name);
              }}
              onToggleFlag={async (sym, nextFlag) => {
                setWatchlist((prev) =>
                  prev.map((w) => (w.symbol === sym ? { ...w, flag: nextFlag } : w))
                );
                await api.updateFlag(sym, nextFlag);
              }}
              onDelete={async (sym) => {
                setWatchlist((prev) => prev.filter((w) => w.symbol !== sym));
                await api.deleteWatchlist(sym);
              }}
              onAdd={async (sym, section) => {
                const res = await api.addWatchlist({ symbol: sym, section });
                setWatchlist((prev) => [...prev.filter((w) => w.symbol !== res.item.symbol), res.item]);
              }}
              onRefreshAll={async () => {
                setRefreshingWl(true);
                try {
                  const res = await api.refreshWatchlist();
                  setWatchlist(res.items);
                } finally {
                  setRefreshingWl(false);
                }
              }}
              refreshing={refreshingWl}
            />
          </div>
        )}
      </div>

      {settingsTarget && (
        <IndicatorSettingsDialog
          open={true}
          title={settingsTarget.name}
          schema={settingsSchema}
          values={settingsTarget.inputs}
          plots={settingsTarget.result?.plots}
          onApply={(nextInputs) => {
            const updated = { ...settingsTarget, inputs: nextInputs };
            setActiveIndicators((prev) =>
              prev.map((x) => (x.instanceId === updated.instanceId ? updated : x))
            );
            recomputeIndicator(updated);
          }}
          onClose={() => setSettingsInstanceId(null)}
        />
      )}

      {/* Native Chart Options Modal */}
      <dialog
        ref={optionsDialogRef}
        className="tv-dialog"
        aria-labelledby="chart-options-title"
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
          <h1 id="chart-options-title" style={{ margin: 0, fontSize: 15 }}>
            Options du graphique
          </h1>
          <button type="button" onClick={() => optionsDialogRef.current?.close()} aria-label="Fermer">
            <X size={16} />
          </button>
        </div>
        <div style={{ padding: 16, display: 'flex', flexDirection: 'column', gap: 12 }}>
          <label style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between' }}>
            <span>Quadrillage sur le graphique principal</span>
            <input
              type="checkbox"
              checked={showMainGrid}
              onChange={(e) => setShowMainGrid(e.target.checked)}
            />
          </label>
          <label style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between' }}>
            <span>Quadrillage sur les sous-panneaux (indicateurs)</span>
            <input
              type="checkbox"
              checked={showSubGrid}
              onChange={(e) => setShowSubGrid(e.target.checked)}
            />
          </label>
          <label style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between' }}>
            <span>Afficher le volume</span>
            <input
              type="checkbox"
              checked={showVolume}
              onChange={(e) => setShowVolume(e.target.checked)}
            />
          </label>
          <label style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between' }}>
            <span>Courbe simple (Close uniquement, sans bougies)</span>
            <input
              type="checkbox"
              checked={chartStyle === 'line'}
              onChange={(e) => setChartStyle(e.target.checked ? 'line' : 'candles')}
            />
          </label>
          <label style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between' }}>
            <span>Mode clair</span>
            <input
              type="checkbox"
              checked={theme === 'light'}
              onChange={(e) => setTheme(e.target.checked ? 'light' : 'dark')}
            />
          </label>
        </div>
        <div
          style={{
            display: 'flex',
            justifyContent: 'flex-end',
            padding: '10px 16px',
            borderTop: '1px solid var(--border)',
          }}
        >
          <button
            type="button"
            className="tb-btn primary"
            onClick={() => optionsDialogRef.current?.close()}
          >
            Fermer
          </button>
        </div>
      </dialog>

      {/* Deep History / Multi-exchange Stitching / CSV Import / Synthetic Indices Modal */}
      <dialog
        ref={historyDialogRef}
        className="tv-dialog"
        aria-labelledby="history-modal-title"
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
          <h1 id="history-modal-title" style={{ margin: 0, fontSize: 15 }}>
            Historique profond & Indices ({symbol} · {timeframe})
          </h1>
          <button type="button" onClick={() => historyDialogRef.current?.close()} aria-label="Fermer">
            <X size={16} />
          </button>
        </div>

        <div style={{ padding: 16, display: 'flex', flexDirection: 'column', gap: 14 }}>
          <div
            style={{
              background: 'var(--bg-elevated)',
              border: '1px solid var(--border)',
              borderRadius: 6,
              padding: 10,
              fontSize: 12,
            }}
          >
            <div>
              Bougies en cache SQLite : <b>{histStats ? histStats.count.toLocaleString('fr-FR') : '—'}</b>
            </div>
            <div style={{ color: 'var(--text-muted)', marginTop: 4 }}>
              Période :{' '}
              {histStats?.oldest
                ? new Date(histStats.oldest * 1000).toLocaleDateString('fr-FR')
                : '—'}{' '}
              →{' '}
              {histStats?.newest
                ? new Date(histStats.newest * 1000).toLocaleDateString('fr-FR')
                : '—'}
            </div>
          </div>

          <div style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
            <label style={{ display: 'flex', alignItems: 'center', gap: 8, fontSize: 12 }}>
              <input
                type="checkbox"
                checked={alignRatio}
                onChange={(e) => setAlignRatio(e.target.checked)}
              />
              Ajuster le ratio à la jonction (Coinbase / Kraken / Bitstamp → Binance)
            </label>
            <button
              type="button"
              className="tb-btn primary"
              style={{ justifyContent: 'center', padding: '8px 12px' }}
              onClick={handleStartBackfill}
              disabled={backfillJob?.status === 'running'}
            >
              {backfillJob?.status === 'running'
                ? 'Téléchargement en cours...'
                : 'Télécharger l\'historique complet (Stitching multi-exchanges)'}
            </button>
            {backfillJob && (
              <div
                style={{
                  fontSize: 11,
                  color: backfillJob.status === 'error' ? 'var(--bear)' : 'var(--bull)',
                }}
              >
                {backfillJob.message}
              </div>
            )}
          </div>

          <div style={{ borderTop: '1px solid var(--border)', paddingTop: 12, display: 'flex', flexDirection: 'column', gap: 8 }}>
            <strong style={{ fontSize: 12 }}>Indices synthétiques (panier pondéré base 100)</strong>
            <button
              type="button"
              className="tb-btn"
              style={{ justifyContent: 'center', border: '1px solid var(--border)', padding: '7px 12px' }}
              disabled={rebuildingIdx}
              onClick={async () => {
                setRebuildingIdx(true);
                try {
                  const res = await api.rebuildIndices();
                  setWatchlist(res.items);
                  setCsvMsg(`Indices reconstruits (${res.rebuilt.map((r) => `${r.symbol} ${r.timeframe}: ${r.bars}`).slice(0, 2).join(', ')}...)`);
                } finally {
                  setRebuildingIdx(false);
                }
              }}
            >
              {rebuildingIdx ? 'Reconstruction...' : 'Reconstruire INDEX:CRYPTO_MAJOR & INDEX:ALT_BASKET'}
            </button>
          </div>

          <div style={{ borderTop: '1px solid var(--border)', paddingTop: 12, display: 'flex', flexDirection: 'column', gap: 8 }}>
            <strong style={{ fontSize: 12 }}>Importer un CSV OHLCV (time, open, high, low, close, volume)</strong>
            <input
              type="file"
              accept=".csv,text/csv"
              onChange={async (e) => {
                const file = e.target.files?.[0];
                if (!file) return;
                const text = await file.text();
                try {
                  const res = await api.importCsv({ symbol, provider, timeframe, csv_text: text });
                  setCsvMsg(`${res.imported} bougies importées dans ${res.symbol} (${res.timeframe})`);
                  setCandles([])
    seek(null)
    requests.current.clear()
    noMoreHistoryRef.current = false;
                  loadCandles(false);
                } catch (err: any) {
                  setCsvMsg(`Erreur CSV : ${err?.message || err}`);
                }
              }}
            />
            {csvMsg && <div style={{ fontSize: 11, color: 'var(--bull)' }}>{csvMsg}</div>}
          </div>
        </div>
      </dialog>
    </div>
  );
}
