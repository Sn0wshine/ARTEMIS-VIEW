export interface PaperTrade {
  symbol: string
  price: number
  qty: number
  time: number
  fee: number
  currency?: string
}

export function inferQuoteCurrency(symbol: string): string {
  const pair = /^([^/]+)\/([A-Za-z0-9._-]+)$/.exec(symbol)
  return pair ? pair[2].toUpperCase() : ''
}

export function normalizeCurrency(value: string): string {
  const cleaned = value.trim().toUpperCase()
  return /^[A-Z0-9._-]{1,12}$/.test(cleaned) ? cleaned : ''
}

export function readPaperTrades(raw: string | null): { trades: PaperTrade[]; error: string | null } {
  if (raw === null) return { trades: [], error: null }
  try {
    const data: unknown = JSON.parse(raw)
    if (!Array.isArray(data) || !data.every((item: unknown) => {
      if (typeof item !== 'object' || item === null) return false
      const t = item as Record<string, unknown>
      return typeof t.symbol === 'string' && t.symbol.length > 0 &&
        typeof t.price === 'number' && Number.isFinite(t.price) && t.price > 0 &&
        typeof t.qty === 'number' && Number.isFinite(t.qty) && t.qty !== 0 &&
        typeof t.time === 'number' && Number.isFinite(t.time) &&
        typeof t.fee === 'number' && Number.isFinite(t.fee) && t.fee >= 0 &&
        (t.currency === undefined || (typeof t.currency === 'string' && normalizeCurrency(t.currency) === t.currency))
    })) throw new Error('Données de portefeuille invalides')
    return { trades: data as PaperTrade[], error: null }
  } catch {
    return { trades: [], error: 'Historique du portefeuille illisible. Les données existantes sont conservées.' }
  }
}

export function paperAccount(trades: PaperTrade[], currency: string | null, symbol: string, initial: number) {
  const selected = trades.filter(t => (t.currency ?? null) === currency)
  return {
    trades: selected,
    cash: selected.reduce((amount, t) => amount - t.qty * t.price - t.fee, initial),
    held: selected.filter(t => t.symbol === symbol).reduce((amount, t) => amount + t.qty, 0),
  }
}
