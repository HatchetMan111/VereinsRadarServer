import { useCallback, useEffect, useMemo, useState } from 'react'
import { History as HistoryIcon, Search as SearchIcon, RefreshCw, Eye, Database } from 'lucide-react'
import { api } from '../api'
import { Badge, Card, EmptyState, ErrorBanner, Skeleton } from '../components/ui'
import { fmtDateTime } from '../format'

const SOURCE_LABELS = { user: 'Suche', watchlist: 'Watchlist', demo: 'Demo' }
const MODE_LABELS = { all: 'Alle Wörter', min: 'Mindestens eins', exact: 'Exakter Name' }

export default function History({ openSearchParams, navigate }) {
  const [items, setItems] = useState([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const [filter, setFilter] = useState('')

  const load = useCallback(async () => {
    setError('')
    setLoading(true)
    try {
      const res = await api('/api/history?limit=100')
      setItems(res.items || [])
    } catch (err) {
      setError(err.message)
    } finally {
      setLoading(false)
    }
  }, [])

  useEffect(() => {
    load()
  }, [load])

  const filtered = useMemo(() => {
    const f = filter.trim().toLowerCase()
    return f ? items.filter((i) => (i.q || i.params?.city || '').toLowerCase().includes(f)) : items
  }, [items, filter])

  return (
    <div className="page">
      <div className="page-head">
        <div>
          <h1>Suchverlauf</h1>
          <p>Deine letzten Suchanfragen – klicke einen Begriff, um ihn erneut auszuführen.</p>
        </div>
        <div className="page-actions">
          <button type="button" className="btn btn-secondary" onClick={load}>
            <RefreshCw size={16} /> Aktualisieren
          </button>
        </div>
      </div>

      {error && <ErrorBanner message={error} onRetry={load} />}

      <Card>
        <div className="history-head">
          <input
            className="input"
            placeholder="Verlauf filtern …"
            value={filter}
            onChange={(e) => setFilter(e.target.value)}
            aria-label="Verlauf filtern"
          />
          <span className="muted small">{filtered.length} Einträge</span>
        </div>

        {loading ? (
          <div className="history-list">
            {[0, 1, 2, 3].map((i) => (
              <div className="history-row" key={i}>
                <Skeleton height={16} width="40%" />
              </div>
            ))}
          </div>
        ) : filtered.length === 0 ? (
          <EmptyState
            icon={HistoryIcon}
            title={items.length ? 'Keine Treffer im Filter' : 'Noch keine Suchen'}
            text={items.length ? 'Anderen Begriff versuchen.' : 'Starte eine Vereinssuche, um den Verlauf zu füllen.'}
          >
            {!items.length && (
              <button type="button" className="btn btn-primary" onClick={() => navigate('search')}>
                <SearchIcon size={16} /> Zur Suche
              </button>
            )}
          </EmptyState>
        ) : (
          <div className="history-list">
            {filtered.map((item) => (
              <div className="history-row" key={item.id}>
                <div className="history-time muted small">{fmtDateTime(item.ts)}</div>
                <div className="history-main">
                  <button type="button" className="link-btn history-term" onClick={() => openSearchParams(item.params || {})}>
                    <SearchIcon size={14} /> {item.q || [item.params?.city, item.params?.court && 'Gericht'].filter(Boolean).join(' · ') || 'Ort/Gericht'}
                  </button>
                  <div className="history-meta">
                    {item.params?.mode && <Badge tone="neutral">{MODE_LABELS[item.params.mode] || item.params.mode}</Badge>}
                    {item.params?.state && <Badge tone="neutral">{item.params.state}</Badge>}
                    {item.params?.city && <Badge tone="neutral">{item.params.city}</Badge>}
                    {item.params?.include_deleted && <Badge tone="amber">inkl. gelöscht</Badge>}
                    {item.source === 'watchlist' && (
                      <Badge tone="green">
                        <Eye size={10} /> Watchlist
                      </Badge>
                    )}
                    {item.source === 'demo' && (
                      <Badge tone="amber">
                        <Database size={10} /> Demo
                      </Badge>
                    )}
                  </div>
                </div>
                <div className="history-right">
                  <Badge tone={item.cached ? 'violet' : 'blue'}>{item.cached ? 'Cache' : 'Live'}</Badge>
                  <span className="muted small">{item.result_count} Treffer</span>
                  <button type="button" className="btn btn-ghost btn-sm" onClick={() => openSearchParams(item.params || {})}>
                    Erneut suchen
                  </button>
                </div>
              </div>
            ))}
          </div>
        )}
      </Card>
      <p className="muted small page-note">
        Hinweis: „Live“ bedeutet eine echte Abfrage beim Registerportal. „Cache“ bedient sich aus den lokal
        gespeicherten Ergebnissen und verbraucht kein Kontingent.
      </p>
    </div>
  )
}
