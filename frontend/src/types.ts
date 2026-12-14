export interface Candle {
  time: number;
  open: number;
  high: number;
  low: number;
  close: number;
  volume: number;
  is_closed?: boolean;
}

export interface WatchlistItem {
  id: number;
  symbol: string;
  display_name: string;
  provider: 'binance' | 'yahoo' | string;
  asset_class: string;
  section: string;
  flag: string | null;
  sort_order: number;
  last_price: number | null;
  change_pct: number | null;
  updated_at: string | null;
}

export interface SearchSymbolResult {
  symbol: string;
  display_name: string;
  provider: string;
  asset_class: string;
}

export interface ScriptInputSchema {
  key: string;
  label: string;
  type: 'int' | 'float' | 'bool' | 'select' | 'color';
  default: string | number | boolean;
  min?: number | null;
  max?: number | null;
  step?: number | null;
  options?: string[] | null;
  group?: string;
}

export interface ScriptMeta {
  id: string;
  name: string;
  kind: 'indicator' | 'strategy';
  description: string;
  overlay: boolean;
  file: string;
  inputs: ScriptInputSchema[];
  best_score?: number | null;
  best_params?: Record<string, any> | null;
  best_context?: string | null;
  profile?: string | null;
  backtest_defaults?: Record<string, number | null>;
  backtest_mode?: 'long_only' | 'short_only' | 'both' | null;
}

export interface PlotPoint {
  time: number;
  value: number;
  color?: string;
}

export interface IndicatorPlot {
  id: string;
  title: string;
  color: string;
  linewidth: number;
  style: 'line' | 'circles' | 'histogram' | 'stepline';
  data: PlotPoint[];
}

export interface IndicatorHLine {
  value: number;
  title: string;
  color: string;
  linestyle: string;
}

export interface IndicatorFill {
  title: string;
  color: string;
  data: { time: number; upper: number; lower: number }[];
}

export interface IndicatorBgColor {
  title: string;
  data: { time: number; color: string }[];
}

export interface IndicatorMarker {
  time: number;
  text: string;
  color: string;
  textColor: string;
  shape: 'labelup' | 'labeldown' | 'circle' | 'dot';
  value: number | null;
  title: string;
}

export interface IndicatorResult {
  overlay: boolean;
  plots: IndicatorPlot[];
  hlines: IndicatorHLine[];
  fills: IndicatorFill[];
  bgcolors: IndicatorBgColor[];
  markers: IndicatorMarker[];
  statusTags: { text: string; color: string }[];
}

export interface ActiveIndicator {
  instanceId: string;
  scriptId: string;
  name: string;
  overlay: boolean;
  visible: boolean;
  inputs: Record<string, any>;
  result?: IndicatorResult;
  loading?: boolean;
  error?: string;
}

export type DrawingTool = 'select' | 'trendline' | 'hline' | 'ray' | 'rect' | 'fib' | 'ruler' | 'brush' | 'text';

export interface DrawingPoint {
  time: number;
  price: number;
}

export interface Drawing {
  id: string;
  symbol: string;
  timeframe: string;
  tool: Exclude<DrawingTool, 'select'>;
  points: DrawingPoint[];
  style: { color?: string; lineWidth?: number; text?: string };
  created_at?: string;
}

export interface BacktestTrade {
  id: number;
  side: 'LONG' | 'SHORT';
  entry_time: number;
  exit_time: number;
  entry_price: number;
  exit_price: number;
  qty: number;
  pnl: number;
  pnl_pct: number;
  fees: number;
  exit_reason: string;
  bars_held: number;
}

export interface BacktestMarker {
  time: number;
  position: 'aboveBar' | 'belowBar';
  color: string;
  shape: 'arrowUp' | 'arrowDown' | 'circle';
  text: string;
}

export interface BacktestMetrics {
  algo_score?: number;
  initial_capital: number;
  final_equity: number;
  net_profit: number;
  net_profit_pct: number;
  buy_and_hold_pct: number;
  total_trades: number;
  winning_trades: number;
  losing_trades: number;
  win_rate_pct: number;
  profit_factor: number;
  max_drawdown_pct: number;
  max_drawdown_abs: number;
  sharpe_ratio: number;
  avg_trade_pct: number;
  avg_win_pct: number;
  avg_loss_pct: number;
  total_fees: number;
}

export interface BacktestResult {
  run_id?: number | null;
  strategy_id: string;
  name: string;
  symbol: string;
  timeframe: string;
  inputs: Record<string, any>;
  metrics: BacktestMetrics;
  split?: {
    train_pct: number;
    is_bars: number;
    oos_bars: number;
    split_time: number;
    in_sample: BacktestMetrics;
    out_of_sample: BacktestMetrics;
  } | null;
  equity_curve: { time: number; equity: number; drawdown_pct: number }[];
  trades: BacktestTrade[];
  markers: BacktestMarker[];
}

export interface LabRun {
  id: number;
  strategy_id: string;
  symbol: string;
  timeframe: string;
  params: Record<string, any>;
  metrics: BacktestMetrics;
  created_at: string;
}

export interface OptimizeResultRow {
  params: Record<string, any>;
  metrics: BacktestMetrics;
  in_sample: BacktestMetrics;
  out_of_sample: BacktestMetrics | null;
}

export interface OptimizeResponse {
  strategy_id: string;
  symbol: string;
  timeframe: string;
  train_pct: number;
  tested_combos: number;
  rank_by: string;
  results: OptimizeResultRow[];
}
