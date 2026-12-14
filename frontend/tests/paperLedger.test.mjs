import test from 'node:test'
import assert from 'node:assert/strict'
import { inferQuoteCurrency, normalizeCurrency, paperAccount, readPaperTrades } from '../src/paperLedger.ts'

test('balances and positions are separate for each quote currency', () => {
  const rows = [
    {symbol:'BTC/USDT', currency:'USDT', price:100, qty:2, fee:0.2, time:1},
    {symbol:'ETH/BTC', currency:'BTC', price:0.1, qty:3, fee:0.0003, time:2},
    {symbol:'BTC/USDT', currency:'USDT', price:110, qty:-1, fee:0.11, time:3},
  ]
  const usdt = paperAccount(rows, 'USDT', 'BTC/USDT', 1000)
  const btc = paperAccount(rows, 'BTC', 'ETH/BTC', 10)
  assert.ok(Math.abs(usdt.cash - 909.69) < 1e-9)
  assert.equal(usdt.held, 1)
  assert.ok(Math.abs(btc.cash - 9.6997) < 1e-9)
  assert.equal(btc.held, 3)
})

test('legacy transactions remain separate and invalid storage is reported', () => {
  const old = [{symbol:'NVDA', price:100, qty:1, fee:.1, time:1}]
  const parsed = readPaperTrades(JSON.stringify(old))
  assert.equal(parsed.error, null)
  assert.equal(paperAccount(parsed.trades, null, 'NVDA', 1000).held, 1)
  assert.equal(paperAccount(parsed.trades, 'USD', 'NVDA', 1000).held, 0)
  assert.ok(readPaperTrades('{bad json').error)
  assert.ok(readPaperTrades('[{"symbol":"BTC","price":0}]').error)
})

test('only explicit pair quote currencies are inferred', () => {
  assert.equal(inferQuoteCurrency('ETH/BTC'), 'BTC')
  assert.equal(inferQuoteCurrency('AAPL'), '')
  assert.equal(normalizeCurrency(' usdt '), 'USDT')
  assert.equal(normalizeCurrency('EUR/USD'), '')
})
