import type {
  BacktestResult,
  Candle,
  Drawing,
  IndicatorResult,
  LabRun,
  OptimizeResponse,
  ScriptMeta,
  SearchSymbolResult,
  WatchlistItem,
} from './types';

async function jsonFetch<T>(url: string, init?: RequestInit): Promise<T> {
  const res = await fetch(url, {
    headers: { 'Content-Type': 'application/json', ...(init?.headers || {}) },
    ...init,
  });
  if (!res.ok) {
    const body = await res.text();
    let message = body;
    if (res.headers.get('Content-Type')?.includes('application/json')) {
      try {
        const detail: unknown = JSON.parse(body)?.detail;
        if (typeof detail === 'string' && detail.trim()) message = detail;
      } catch {
        // Keep the response text if the server returned malformed JSON.
      }
    }
    throw new Error(message || `HTTP ${res.status}`);
  }
  return res.json();
}

const pending = new Map<string,Promise<any>>()
function shared<T>(key:string, load:()=>Promise<T>):Promise<T>{
  const current=pending.get(key)
  if(current)return current
  const job=load().finally(()=>pending.delete(key))
  pending.set(key,job)
  return job
}

export const api = {
  getCandles(symbol: string, timeframe: string, provider?: string, limit = 1000, refresh = true, before?: number) {
    const params = new URLSearchParams({
      symbol,
      timeframe,
      limit: String(limit),
      refresh: String(refresh),
    });
    if (provider) params.set('provider', provider);
    if (before !== undefined) params.set('before', String(before));
    return jsonFetch<{ symbol: string; provider: string; timeframe: string; candles: Candle[] }>(
      `/api/candles?${params.toString()}`
    );
  },

  getHistoryStats(symbol: string, provider: string, timeframe: string) {
    const params = new URLSearchParams({ symbol, provider, timeframe });
    return jsonFetch<{
      symbol: string;
      provider: string;
      timeframe: string;
      count: number;
      oldest: number | null;
      newest: number | null;
    }>(`/api/history/stats?${params.toString()}`);
  },

  startBackfill(payload: {
    symbol: string;
    provider: string;
    timeframe: string;
    max_bars?: number;
    align_ratio?: boolean;
  }) {
    return jsonFetch<{
      job_id: string;
      status: string;
      current_source: string;
      fetched_bars: number;
      oldest_ts: number | null;
      message: string;
      error: string | null;
    }>('/api/history/backfill', {
      method: 'POST',
      body: JSON.stringify(payload),
    });
  },

  getBackfillStatus(jobId: string) {
    return jsonFetch<{
      job_id: string;
      status: string;
      current_source: string;
      fetched_bars: number;
      oldest_ts: number | null;
      message: string;
      error: string | null;
    }>(`/api/history/backfill/${encodeURIComponent(jobId)}`);
  },

  importCsv(payload: { symbol: string; provider: string; timeframe: string; csv_text: string }) {
    return jsonFetch<{ symbol: string; provider: string; timeframe: string; imported: number }>(
      '/api/history/import-csv',
      {
        method: 'POST',
        body: JSON.stringify(payload),
      }
    );
  },

  rebuildIndices() {
    return jsonFetch<{ rebuilt: { symbol: string; timeframe: string; bars: number }[]; items: WatchlistItem[] }>(
      '/api/indices/rebuild',
      { method: 'POST' }
    );
  },

  searchSymbols(q: string) {
    return jsonFetch<{ results: SearchSymbolResult[] }>(
      `/api/symbols/search?q=${encodeURIComponent(q)}`
    );
  },

  getWatchlist() {
    return jsonFetch<{ items: WatchlistItem[] }>('/api/watchlist');
  },

  addWatchlist(item: {
    symbol: string;
    display_name?: string;
    provider?: string;
    asset_class?: string;
    section?: string;
  }) {
    return jsonFetch<{ item: WatchlistItem }>('/api/watchlist', {
      method: 'POST',
      body: JSON.stringify(item),
    });
  },

  updateFlag(symbol: string, flag: string | null) {
    return jsonFetch<{ ok: boolean }>(`/api/watchlist/${encodeURIComponent(symbol)}/flag`, {
      method: 'PATCH',
      body: JSON.stringify({ flag }),
    });
  },

  deleteWatchlist(symbol: string) {
    return jsonFetch<{ ok: boolean }>(`/api/watchlist/${encodeURIComponent(symbol)}`, {
      method: 'DELETE',
    });
  },

  refreshWatchlist() {
    return jsonFetch<{ updated: number; items: WatchlistItem[] }>('/api/watchlist/refresh', {
      method: 'POST',
    });
  },

  listIndicators() {
    return jsonFetch<{ indicators: ScriptMeta[] }>('/api/scripts/indicators');
  },

  listStrategies() {
    return jsonFetch<{ strategies: ScriptMeta[] }>('/api/scripts/strategies');
  },

  reloadScripts() {
    return jsonFetch<{ indicators: ScriptMeta[]; strategies: ScriptMeta[] }>('/api/scripts/reload', {
      method: 'POST',
    });
  },

  getScriptSource(kind: 'indicator' | 'strategy', scriptId: string) {
    return jsonFetch<{ id: string; name: string; kind: string; file: string; code: string }>(
      `/api/scripts/${kind}/${encodeURIComponent(scriptId)}/source`
    );
  },

  saveScriptSource(kind: 'indicator' | 'strategy', scriptId: string, code: string) {
    return jsonFetch<{ ok: boolean; id: string }>(
      `/api/scripts/${kind}/${encodeURIComponent(scriptId)}/source`,
      {
        method: 'PUT',
        body: JSON.stringify({ code }),
      }
    );
  },

  runIndicator(payload: {
    before?: number; latest?: Candle;
    script_id: string;
    symbol: string;
    provider?: string;
    timeframe: string;
    limit?: number;
    inputs?: Record<string, any>;
  }) {
    return shared(JSON.stringify(payload),()=>jsonFetch<{
      script_id: string;
      name: string;
      inputs: Record<string, any>;
      result: IndicatorResult;
    }>('/api/indicators/run', {
      method: 'POST',
      body: JSON.stringify(payload),
    }));
  },

  runBacktest(payload: {
    strategy_id: string;
    symbol: string;
    provider?: string;
    timeframe: string;
    limit?: number;
    inputs?: Record<string, any>;
    initial_capital: number;
    position_size_mode: string;
    position_size_value: number;
    fee_pct: number;
    slippage_pct: number;
    fill_on: string;
    allow_short: boolean;
    stop_loss_pct: number | null;
    take_profit_pct: number | null;
    trailing_stop_pct: number | null;
    atr_sl_mult?: number | null;
    atr_tp_mult?: number | null;
    risk_per_trade_pct?: number | null;
    htf_tf?: string | null;
    htf_filter?: string | null;
    train_pct?: number;
    save_run?: boolean;
  }) {
    return jsonFetch<BacktestResult>('/api/backtest/run', {
      method: 'POST',
      body: JSON.stringify(payload),
    });
  },

  listLabRuns(limit = 100, beforeId?: number) {
    const params = new URLSearchParams({limit: String(limit)});
    if (beforeId !== undefined) params.set('before_id', String(beforeId));
    return jsonFetch<{ runs: LabRun[] }>(`/api/lab/runs?${params}`);
  },

  verifyLabRun(runId: number) {
    return jsonFetch<{id: number; status: 'match' | 'different'; differences: string[]; limitations: string}>(
      `/api/lab/runs/${runId}/verify`, {method: 'POST'}
    );
  },

  deleteLabRun(runId: number) {
    return jsonFetch<{ ok: boolean }>(`/api/lab/runs/${runId}`, { method: 'DELETE' });
  },

  optimizeStrategy(payload: {
    strategy_id: string;
    symbol: string;
    provider?: string;
    timeframe: string;
    limit?: number;
    base_inputs?: Record<string, any>;
    param_ranges: Record<string, { min: number; max: number; step: number }>;
    initial_capital: number;
    fee_pct: number;
    slippage_pct: number;
    fill_on: string;
    allow_short: boolean;
    stop_loss_pct: number | null;
    take_profit_pct: number | null;
    trailing_stop_pct?: number | null;
    atr_sl_mult?: number | null;
    atr_tp_mult?: number | null;
    risk_per_trade_pct?: number | null;
    train_pct: number;
    rank_by: string;
    max_combos?: number;
  }) {
    return jsonFetch<OptimizeResponse>('/api/lab/optimize', {
      method: 'POST',
      body: JSON.stringify(payload),
    });
  },

  getAiStatus() {
    return jsonFetch<{ online: boolean; url: string; models: string[] }>('/api/lab/ai/status');
  },

  generateAiStrategy(payload: { model: string; prompt: string; context_summary?: string }) {
    return jsonFetch<{ model: string; reply: string; code: string | null }>('/api/lab/ai/generate', {
      method: 'POST',
      body: JSON.stringify(payload),
    });
  },

  saveAiStrategy(payload: { filename: string; code: string }) {
    return jsonFetch<{ ok: boolean; file: string; strategies: ScriptMeta[] }>('/api/lab/ai/save-strategy', {
      method: 'POST',
      body: JSON.stringify(payload),
    });
  },

  discoverStrategies(payload: {
    symbol: string;
    provider?: string;
    timeframe: string;
    initial_capital: number;
    fee_pct: number;
    slippage_pct: number;
    fill_on: string;
    train_pct: number;
    min_trades: number;
    min_oos_sharpe: number;
    min_oos_pf: number;
    max_dd_pct: number;
  }) {
    return jsonFetch<{
      symbol: string;
      timeframe: string;
      bars: number;
      tested_combos: number;
      matched_count: number;
      results: {
        entry_id: string;
        entry_label: string;
        filter_id: string;
        filter_label: string;
        exit_id: string;
        exit_label: string;
        trailing_stop_pct: number | null;
        metrics: any;
        in_sample: any;
        out_of_sample: any;
      }[];
    }>('/api/lab/discover', {
      method: 'POST',
      body: JSON.stringify(payload),
    });
  },

  exportDiscoveredStrategy(payload: {
    entry_id: string;
    filter_id: string;
    exit_id: string;
    profile?: string | null;
    htf_tf?: string | null;
    htf_filter_id?: string | null;
    filter2_id?: string | null;
    mode?: 'long_only' | 'short_only' | 'both';
    risk?: Record<string, number | null>;
  }) {
    return jsonFetch<{ ok: boolean; file: string; strategy_id: string; strategies: ScriptMeta[] }>(
      '/api/lab/discover/export',
      {
        method: 'POST',
        body: JSON.stringify(payload),
      }
    );
  },

  runMultiTf(payload: {
    strategy_id: string;
    symbol: string;
    provider?: string;
    inputs: Record<string, any>;
    initial_capital: number;
    fee_pct: number;
    slippage_pct: number;
    fill_on: string;
    allow_short: boolean;
  }) {
    return jsonFetch<{ symbol: string; strategy_id: string; results: { timeframe: string; bars: number; metrics: any }[] }>(
      '/api/lab/multi-tf',
      { method: 'POST', body: JSON.stringify(payload) }
    );
  },

  runMultiAsset(payload: {
    strategy_id: string;
    timeframe: string;
    inputs: Record<string, any>;
    initial_capital: number;
    fee_pct: number;
    slippage_pct: number;
    fill_on: string;
    allow_short: boolean;
  }) {
    return jsonFetch<{ strategy_id: string; timeframe: string; results: { symbol: string; display_name: string; bars: number; metrics: any }[] }>(
      '/api/lab/multi-asset',
      { method: 'POST', body: JSON.stringify(payload) }
    );
  },

  runWalkForward(payload: {
    strategy_id: string;
    symbol: string;
    provider?: string;
    timeframe: string;
    inputs: Record<string, any>;
    initial_capital: number;
    fee_pct: number;
    slippage_pct: number;
    fill_on: string;
    allow_short: boolean;
    folds?: number;
  }) {
    return jsonFetch<{ folds: any[]; avg_oos_sharpe: number; avg_oos_profit_pct: number }>(
      '/api/lab/walk-forward',
      { method: 'POST', body: JSON.stringify(payload) }
    );
  },

  runMonteCarlo(payload: { trades: any[]; initial_capital: number; simulations?: number }) {
    return jsonFetch<{
      simulations: number;
      trades_count: number;
      median_return_pct: number;
      p5_return_pct: number;
      p95_return_pct: number;
      median_max_dd_pct: number;
      p95_max_dd_pct: number;
      prob_profit_pct: number;
    }>('/api/lab/monte-carlo', { method: 'POST', body: JSON.stringify(payload) });
  },

  createVariant(payload: { strategy_id: string; variant_name: string; overrides: Record<string, any> }) {
    return jsonFetch<{ ok: boolean; file: string; strategies: ScriptMeta[] }>(
      '/api/lab/create-variant',
      { method: 'POST', body: JSON.stringify(payload) }
    );
  },

  startWizard(payload: {
    final_pct?: number;
    symbol: string;
    provider?: string;
    timeframe: string;
    initial_capital: number;
    fee_pct: number;
    slippage_pct: number;
    fill_on: string;
    train_pct: number;
    min_trades: number;
    min_oos_sharpe: number;
    min_oos_pf: number;
    max_dd_pct: number;
    mode: 'long_only' | 'short_only' | 'both';
    check_cross_assets: boolean;
    locked_entry?: string | null;
    locked_filter?: string | null;
    locked_exit?: string | null;
    locked_risk?: string | null;
    htf_tf?: string | null;
    locked_htf_filter?: string | null;
  }) {
    return jsonFetch<{
      job_id: string;
      status: string;
      done: number;
      total: number;
      pct: number;
      message: string;
      result: any | null;
      error: string | null;
    }>('/api/lab/wizard/start', { method: 'POST', body: JSON.stringify(payload) });
  },

  getWizardStatus(jobId: string) {
    return jsonFetch<{
      job_id: string;
      status: string;
      done: number;
      total: number;
      pct: number;
      message: string;
      result: any | null;
      error: string | null;
    }>(`/api/lab/wizard/${encodeURIComponent(jobId)}`);
  },

  cancelWizard(jobId: string) {
    return jsonFetch<{ ok: boolean }>(`/api/lab/wizard/${encodeURIComponent(jobId)}/cancel`, {
      method: 'POST',
    });
  },

  runEdgeProfiler(payload: {
    symbol: string;
    provider?: string;
    timeframe: string;
    htf_tf?: string;
    htf_filter_id?: string;
  }) {
    return jsonFetch<{
      symbol: string;
      timeframe: string;
      bars: number;
      htf_tf: string | null;
      htf_filter_id: string;
      htf_filter_label: string;
      htf_benchmark: {
        id: string;
        label: string;
        bull_ret_10: number;
        bear_ret_10: number;
        spread_10: number;
        bull_bars_pct: number;
        bull_n: number;
        bear_n: number;
      }[];
      signals: {
        id: string;
        label: string;
        archetype: string;
        side: 'LONG' | 'SHORT';
        wizard_entry_id: string | null;
        n_total: number;
        ret_3: number;
        ret_5: number;
        ret_10: number;
        ret_20: number;
        win_10: number;
        t_stat_10: number;
        bull_ret_10: number;
        bull_win_10: number;
        bull_t_10: number;
        bull_n: number;
        bear_ret_10: number;
        bear_win_10: number;
        bear_t_10: number;
        bear_n: number;
        best_regime: string;
        edge_score: number;
      }[];
    }>('/api/lab/edge-profiler', { method: 'POST', body: JSON.stringify(payload) });
  },

  runScanner(payload: { mode: string; timeframe: string; lookback_bars?: number }) {
    return jsonFetch<{
      mode: string;
      timeframe: string;
      lookback_bars: number;
      items: {
        symbol: string;
        display_name: string;
        provider: string;
        last_price: number;
        signals: { signal: string; side: 'bull' | 'bear' | 'warn'; bars_ago: number }[];
      }[];
    }>('/api/lab/scanner', { method: 'POST', body: JSON.stringify(payload) });
  },

  runWizard(payload: {
    symbol: string;
    provider?: string;
    timeframe: string;
    initial_capital: number;
    fee_pct: number;
    slippage_pct: number;
    fill_on: string;
    train_pct: number;
    min_trades: number;
    min_oos_sharpe: number;
    min_oos_pf: number;
    max_dd_pct: number;
  }) {
    return jsonFetch<{
      symbol: string;
      primary_tf: string;
      bars: number;
      tested_combos: number;
      matched_count: number;
      podium: any[];
      monte_carlo: any | null;
    }>('/api/lab/wizard', { method: 'POST', body: JSON.stringify(payload) });
  },

  getDrawings(symbol: string) {
    return jsonFetch<{ drawings: Drawing[] }>(`/api/drawings?symbol=${encodeURIComponent(symbol)}`);
  },

  saveDrawing(drawing: Drawing) {
    return jsonFetch<{ drawing: Drawing }>('/api/drawings', {
      method: 'POST',
      body: JSON.stringify(drawing),
    });
  },

  deleteDrawing(id: string) {
    return jsonFetch<{ ok: boolean }>(`/api/drawings/${encodeURIComponent(id)}`, {
      method: 'DELETE',
    });
  },

  clearDrawings(symbol: string) {
    return jsonFetch<{ ok: boolean }>(`/api/drawings?symbol=${encodeURIComponent(symbol)}`, {
      method: 'DELETE',
    });
  },
};

export function wsUrl(path: string): string {
  const proto = window.location.protocol === 'https:' ? 'wss:' : 'ws:';
  return `${proto}//${window.location.host}${path}`;
}
