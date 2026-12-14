import type { Candle } from './types'

/** Bar boundaries use UTC. Exchange-specific closing calendars can differ. */
export function candleCloseTime(time: number, timeframe: string): number | null {
  const parsed = /^(\d+)(m|h|d|w|M)$/.exec(timeframe)
  if (!parsed) return null
  const count = Number(parsed[1])
  if (!Number.isSafeInteger(count) || count < 1) return null
  const unit = parsed[2]
  if (unit === 'M') {
    const date = new Date(time * 1000)
    if (!Number.isFinite(date.getTime())) return null
    const day = date.getUTCDate()
    date.setUTCDate(1)
    date.setUTCMonth(date.getUTCMonth() + count)
    const lastDay = new Date(Date.UTC(date.getUTCFullYear(), date.getUTCMonth() + 1, 0)).getUTCDate()
    date.setUTCDate(Math.min(day, lastDay))
    return date.getTime() / 1000
  }
  const seconds: Record<string, number> = { m: 60, h: 3600, d: 86400, w: 604800 }
  return time + count * seconds[unit]
}

export function lastClosedIndex(candles: Candle[], timeframe: string, nowSeconds: number): number {
  for (let i = candles.length - 1; i >= 0; i--) {
    const candle = candles[i]
    if (candle.is_closed === true) return i
    const close = candleCloseTime(candle.time, timeframe)
    if (close !== null && close <= nowSeconds) return i
  }
  return -1
}

/** Preserve live updates that arrived while an HTTP history request was in flight. */
export function mergeFreshCandles(history: Candle[], live: Candle[]): Candle[] {
  const result = history.slice()
  for (const bar of live) {
    const last = result.at(-1)
    if (!last || bar.time > last.time) result.push(bar)
    else if (bar.time === last.time) result[result.length - 1] = bar
  }
  return result
}
