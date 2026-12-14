import test from 'node:test'
import assert from 'node:assert/strict'
import { candleCloseTime, lastClosedIndex, mergeFreshCandles } from '../src/candleTiming.ts'

const utc = value => Date.parse(value) / 1000
const candle = (time, is_closed) => ({ time, is_closed, open: 100, high: 101, low: 99, close: 100, volume: 1 })

test('monthly bars close at the next UTC calendar month', () => {
  assert.equal(candleCloseTime(utc('2024-01-01T00:00:00Z'), '1M'), utc('2024-02-01T00:00:00Z'))
  assert.equal(candleCloseTime(utc('2024-02-01T00:00:00Z'), '1M'), utc('2024-03-01T00:00:00Z'))
  assert.equal(candleCloseTime(utc('2024-01-31T12:00:00Z'), '1M'), utc('2024-02-29T12:00:00Z'))
})

test('closed mode keeps a completed last candle and excludes an open one', () => {
  const candles = [candle(0), candle(3600), candle(7200)]
  assert.equal(lastClosedIndex(candles, '1h', 8000), 1)
  assert.equal(lastClosedIndex(candles, '1h', 10800), 2)
  assert.equal(lastClosedIndex([candle(7200, true)], '1h', 8000), 0)
  assert.equal(lastClosedIndex([candle(7200)], '1h', 8000), -1)
})

test('unknown or invalid timeframes do not silently close a bar', () => {
  assert.equal(candleCloseTime(0, 'bad'), null)
  assert.equal(candleCloseTime(0, '0h'), null)
  assert.equal(lastClosedIndex([candle(0)], 'bad', 9000), -1)
})

test('live candles received during a history request are kept without reviving older bars', () => {
  const history = [candle(0), candle(3600), candle(7200)]
  const live = [{...candle(3600), close: 99}, {...candle(7200), close: 102}, candle(10800)]
  const merged = mergeFreshCandles(history, live)
  assert.deepEqual(merged.map(c => c.time), [0, 3600, 7200, 10800])
  assert.equal(merged[1].close, 100)
  assert.equal(merged[2].close, 102)
  assert.equal(history[2].close, 100)
})
