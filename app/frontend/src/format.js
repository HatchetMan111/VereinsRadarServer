export const FIELD_LABELS = {
  name: 'Vereinsname',
  seat: 'Sitz',
  state: 'Bundesland',
  court: 'Registergericht',
  register_number: 'Registernummer',
  register_type: 'Registerart',
  status: 'Status',
  documents: 'Dokumente',
  history: 'Historie',
}

export function fmtDateTime(iso) {
  if (!iso) return '–'
  const d = new Date(iso)
  if (Number.isNaN(d.getTime())) return iso
  return d.toLocaleString('de-DE', {
    day: '2-digit',
    month: '2-digit',
    year: 'numeric',
    hour: '2-digit',
    minute: '2-digit',
  })
}

export function fmtDate(iso) {
  if (!iso) return '–'
  const d = new Date(iso)
  if (Number.isNaN(d.getTime())) return iso
  return d.toLocaleDateString('de-DE', { day: '2-digit', month: '2-digit', year: 'numeric' })
}

export function fmtRelative(iso) {
  if (!iso) return '–'
  const d = new Date(iso)
  if (Number.isNaN(d.getTime())) return iso
  const diff = Date.now() - d.getTime()
  const future = diff < 0
  const abs = Math.abs(diff)
  const mins = Math.round(abs / 60000)
  const hours = Math.round(abs / 3600000)
  const days = Math.round(abs / 86400000)
  let text
  if (mins < 1) text = 'gerade eben'
  else if (mins < 60) text = `${mins} Min.`
  else if (hours < 24) text = `${hours} Std.`
  else text = `${days} Tg.`
  if (text === 'gerade eben') return text
  return future ? `in ${text}` : `vor ${text}`
}

export function fmtBytes(n) {
  if (n === null || n === undefined) return '–'
  if (n < 1024) return `${n} B`
  if (n < 1024 * 1024) return `${(n / 1024).toFixed(1)} KB`
  return `${(n / (1024 * 1024)).toFixed(1)} MB`
}

export function truncate(value, max = 30) {
  const s = String(value ?? '')
  return s.length > max ? `${s.slice(0, max - 1)}…` : s
}

export function formatChangeValue(field, value) {
  if (value === null || value === undefined || value === '') return '–'
  try {
    if (field === 'history') {
      const arr = JSON.parse(value)
      if (Array.isArray(arr)) {
        if (arr.length === 0) return '–'
        return arr.map((h) => `${h.name}${h.seat ? ` (${h.seat})` : ''}`).join(' → ')
      }
    }
    if (field === 'documents') {
      const arr = JSON.parse(value)
      if (Array.isArray(arr)) return arr.length ? arr.join(', ') : '–'
    }
  } catch {
    /* normaler Text */
  }
  return String(value)
}

export function statusTone(status) {
  const s = (status || '').toLowerCase()
  if (s.includes('aktuell')) return 'green'
  if (s.includes('gelöscht') || s.includes('aufgehoben')) return 'red'
  if (s.includes('insolvenz')) return 'amber'
  return 'neutral'
}

export function fmtMoney(value, compact = true) {
  if (value === null || value === undefined || Number.isNaN(Number(value))) return '–'
  const n = Number(value)
  const abs = Math.abs(n)
  if (compact && abs >= 1_000_000_000) return `${(n / 1_000_000_000).toLocaleString('de-DE', { maximumFractionDigits: 2 })} Mrd. €`
  if (compact && abs >= 1_000_000) return `${(n / 1_000_000).toLocaleString('de-DE', { maximumFractionDigits: 2 })} Mio. €`
  if (compact && abs >= 10_000) return `${(n / 1_000).toLocaleString('de-DE', { maximumFractionDigits: 1 })} Tsd. €`
  return `${n.toLocaleString('de-DE', { maximumFractionDigits: 0 })} €`
}

export function fmtPercent(value, digits = 1) {
  if (value === null || value === undefined || Number.isNaN(Number(value))) return '–'
  return `${Number(value).toLocaleString('de-DE', { minimumFractionDigits: digits, maximumFractionDigits: digits })} %`
}

export function fmtNumber(value, digits = 0) {
  if (value === null || value === undefined || Number.isNaN(Number(value))) return '–'
  return Number(value).toLocaleString('de-DE', { maximumFractionDigits: digits })
}

export function riskTone(level) {
  if (level === 'high') return 'red'
  if (level === 'medium') return 'amber'
  if (level === 'low') return 'green'
  return 'neutral'
}

export const RISK_LABELS = { high: 'Erhöht', medium: 'Mittel', low: 'Gering', unknown: 'Offen' }

export const QUADRANT_LABELS = {
  favorites: 'Solide Favoriten',
  profit_pearls: 'Ertragsperlen',
  substance: 'Substanzstark',
  critical: 'Kritisch prüfen',
}

export function quadrantFor(x, y, thresholds = { equity: 30, margin: 5 }) {
  if (x === null || x === undefined || y === null || y === undefined) return null
  const strongEquity = x >= (thresholds.equity ?? 30)
  const strongMargin = y >= (thresholds.margin ?? 5)
  if (strongEquity && strongMargin) return 'favorites'
  if (!strongEquity && strongMargin) return 'profit_pearls'
  if (strongEquity && !strongMargin) return 'substance'
  return 'critical'
}

export const QUADRANT_TONES = { favorites: 'green', profit_pearls: 'blue', substance: 'violet', critical: 'red' }

export const INSIGHT_SEVERITY_TONES = { critical: 'red', warning: 'amber', info: 'blue', positive: 'green' }
