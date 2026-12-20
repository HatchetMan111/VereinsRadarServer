import { useCallback, useEffect, useMemo, useState } from 'react'
import {
  Search as SearchIcon,
  SlidersHorizontal,
  ChevronDown,
  MapPin,
  Landmark,
  Hash,
  History as HistoryIcon,
  FileText,
  Eye,
  EyeOff,
  RefreshCw,
  AlertTriangle,
  Clock,
  Info,
} from 'lucide-react'
import { api } from '../api'
import { Badge, Card, EmptyState, ErrorBanner, Skeleton, Spinner } from '../components/ui'
import VereinDetail from '../components/VereinDetail'
import { fmtDateTime, fmtRelative, statusTone } from '../format'

const DEFAULT_FILTERS = {
  q: '',
  mode: 'all',
  similar: false,
  include_deleted: false,
  state: '',
  court: '',
  register_number: '',
  city: '',
  page_size: 100,
}

const QUICK_TERMS = ['Sportverein', 'Schützenverein', 'Musikverein', 'Förderverein', 'Feuerwehr']

export default function SearchPage({ meta, routeParams, routeNonce, toast, refreshMeta, openSearch, openSearchParams }) {
  const [filters, setFilters] = useState({ ...DEFAULT_FILTERS })
  const [advancedOpen, setAdvancedOpen] = useState(false)
  const [loading, setLoading] = useState(false)
  const [result, setResult] = useState(null)
  const [error, setError] = useState('')
  const [quotaError, setQuotaError] = useState(null)
  const [detailId, setDetailId] = useState(null)
  const [watchBusy, setWatchBusy] = useState(null)

  const set = (key, value) => setFilters((prev) => ({ ...prev, [key]: value }))

  const canSearch = useCallback(
    (f) =>
      Boolean(
        String(f.q || '').trim() ||
          String(f.city || '').trim() ||
          String(f.court || '').trim() ||
          String(f.register_number || '').trim()
      ),
    []
  )

  const runSearch = useCallback(
    async (overrides = {}, opts = {}) => {
      const payload = { ...filters, ...overrides }
      if (!canSearch(payload)) {
        setError('Bitte einen Suchbegriff, einen Ort oder ein Registergericht angeben.')
        return
      }
      if (!opts.silent) setLoading(true)
      setError('')
      setQuotaError(null)
      try {
        const res = await api('/api/search', {
          method: 'POST',
          body: JSON.stringify({ ...payload, refresh: Boolean(opts.refresh) }),
        })
        setResult(res)
        refreshMeta?.()
      } catch (err) {
        if (err.code === 'quota_exceeded') {
          setQuotaError(err.data?.quota || { limit: 0, used: 0, remaining: 0, reset_at: null })
          setError(err.message)
        } else {
          setError(err.message)
        }
        setResult(null)
      } finally {
        if (!opts.silent) setLoading(false)
      }
    },
    [filters, refreshMeta, canSearch]
  )

  useEffect(() => {
    if (!routeParams) return
    const next = { ...DEFAULT_FILTERS }
    const boolKeys = ['similar', 'include_deleted']
    const textKeys = ['q', 'mode', 'state', 'court', 'register_number', 'city']
    let touched = false
    for (const key of textKeys) {
      if (routeParams.has(key)) {
        next[key] = routeParams.get(key) || ''
        touched = true
      }
    }
    for (const key of boolKeys) {
      if (routeParams.has(key)) {
        next[key] = ['true', '1', 'on', 'yes'].includes(String(routeParams.get(key)).toLowerCase())
        touched = true
      }
    }
    if (routeParams.has('page_size')) {
      const size = Number(routeParams.get('page_size'))
      if ([10, 25, 50, 100].includes(size)) next.page_size = size
      touched = true
    }
    if (!touched) return
    setFilters(next)
    if (canSearch(next)) {
      runSearch(next)
    }
    // Absichtlich nur bei neuer Route (openSearch/openSearchParams) auslösen, nicht bei jeder Filteränderung.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [routeNonce])

  const submit = (e) => {
    e.preventDefault()
    runSearch()
  }

  const activeFilterCount = useMemo(() => {
    let n = 0
    for (const key of ['state', 'court', 'register_number']) {
      if (filters[key]) n += 1
    }
    if (filters.similar) n += 1
    if (filters.include_deleted) n += 1
    return n
  }, [filters])

  const resetFilters = () => {
    setFilters((prev) => ({
      ...DEFAULT_FILTERS,
      q: prev.q,
      city: prev.city,
      mode: prev.mode,
      page_size: prev.page_size,
    }))
  }

  const refreshFromPortal = () => {
    if (!result) return
    if ((result.quota?.remaining ?? 0) <= 0) {
      toast('Stunden-Kontingent erschöpft. Bitte später erneut versuchen.', 'error')
      return
    }
    if (!window.confirm('Live-Abfrage beim Registerportal starten? Das verbraucht 1 Kontingent-Einheit.')) return
    runSearch({}, { refresh: true })
  }

  const toggleWatch = async (verein) => {
    setWatchBusy(verein.id)
    try {
      if (verein.watched) {
        await api(`/api/watchlist/${verein.id}`, { method: 'DELETE' })
        toast('Von der Beobachtungsliste entfernt', 'info')
      } else {
        await api('/api/watchlist', { method: 'POST', body: JSON.stringify({ verein_id: verein.id }) })
        toast('Zur Beobachtungsliste hinzugefügt', 'success')
      }
      setResult((prev) =>
        prev
          ? { ...prev, results: prev.results.map((c) => (c.id === verein.id ? { ...c, watched: !c.watched } : c)) }
          : prev
      )
      refreshMeta?.()
    } catch (err) {
      toast(err.message, 'error')
    } finally {
      setWatchBusy(null)
    }
  }

  const handleDetailChange = (updated) => {
    if (updated) {
      setResult((prev) =>
        prev
          ? {
              ...prev,
              results: prev.results.map((c) =>
                c.id === updated.id
                  ? {
                      ...c,
                      watched: updated.watched,
                      status: updated.status,
                      seat: updated.seat,
                      state: updated.state,
                      history: updated.history,
                      documents: updated.documents,
                    }
                  : c
              ),
            }
          : prev
      )
    }
    refreshMeta?.()
  }

  const quota = meta?.quota || {}
  const ttl = meta?.settings?.cache_ttl_hours || 24
  const states = meta?.states || []
  const courts = meta?.courts || []
  const resultLimited = Boolean(result?.truncated)

  return (
    <div className="page">
      <div className="page-head">
        <div>
          <h1>Vereinssuche</h1>
          <p>Im gemeinsamen Registerportal der Länder recherchieren – bundesweit, Registerart VR.</p>
        </div>
        <div className="page-actions">
          <span className="quota-pill" title="Live-Suchen im laufenden Stundenfenster">
            <Clock size={14} /> {quota.used ?? 0}/{quota.limit ?? 20} Live-Abrufe
          </span>
        </div>
      </div>

      <Card className="search-panel">
        <form onSubmit={submit}>
          <div className="search-bar">
            <SearchIcon size={19} className="search-bar-icon" aria-hidden="true" />
            <input
              className="search-input"
              type="text"
              placeholder="Vereinsname oder Schlagwort, z. B. Schützenverein"
              value={filters.q}
              onChange={(e) => set('q', e.target.value)}
              maxLength={200}
              aria-label="Suchbegriff"
            />
            <button type="submit" className="btn btn-primary search-submit" disabled={loading || !canSearch(filters)}>
              {loading ? <Spinner /> : <SearchIcon size={17} />} Suchen
            </button>
          </div>

          <div className="filter-grid filter-grid-quick">
            <div className="field">
              <label htmlFor="f-city">
                <MapPin size={13} /> Ort
              </label>
              <input
                id="f-city"
                className="input"
                placeholder="z. B. Tauberbischofsheim"
                value={filters.city}
                onChange={(e) => set('city', e.target.value)}
                maxLength={100}
              />
            </div>
            <div className="field">
              <label htmlFor="f-state">Bundesland</label>
              <select id="f-state" className="input" value={filters.state} onChange={(e) => set('state', e.target.value)}>
                <option value="">Alle Bundesländer</option>
                {states.map((s) => (
                  <option key={s} value={s}>
                    {s}
                  </option>
                ))}
              </select>
            </div>
            <div className="filter-actions">
              <button
                type="button"
                className={`btn btn-ghost btn-sm filter-toggle ${advancedOpen ? 'open' : ''}`}
                onClick={() => setAdvancedOpen((o) => !o)}
                aria-expanded={advancedOpen}
              >
                <SlidersHorizontal size={15} /> Erweiterte Filter
                {activeFilterCount > 0 && <span className="count-pill">{activeFilterCount}</span>}
                <ChevronDown size={15} className="chev" />
              </button>
            </div>
          </div>

          <div className="search-options-row">
            <div className="segmented" role="group" aria-label="Suchmodus">
              {[
                ['all', 'Alle Wörter'],
                ['min', 'Mindestens eins'],
                ['exact', 'Exakter Name'],
              ].map(([value, label]) => (
                <button
                  key={value}
                  type="button"
                  className={filters.mode === value ? 'active' : ''}
                  onClick={() => set('mode', value)}
                >
                  {label}
                </button>
              ))}
            </div>
            <label className="check">
              <input type="checkbox" checked={filters.similar} onChange={(e) => set('similar', e.target.checked)} />
              Ähnlich lautend
            </label>
            <label className="check">
              <input
                type="checkbox"
                checked={filters.include_deleted}
                onChange={(e) => set('include_deleted', e.target.checked)}
              />
              Auch gelöschte
            </label>
          </div>

          {advancedOpen && (
            <div className="filter-grid">
              <div className="field">
                <label htmlFor="f-court">Registergericht</label>
                <select id="f-court" className="input" value={filters.court} onChange={(e) => set('court', e.target.value)}>
                  <option value="">Alle Gerichte</option>
                  {courts
                    .filter((c) => c.value)
                    .map((c) => (
                      <option key={c.value} value={c.value}>
                        Amtsgericht {c.label}
                      </option>
                    ))}
                </select>
              </div>
              <div className="field">
                <label htmlFor="f-regno">
                  <Hash size={13} /> Registernummer
                </label>
                <input
                  id="f-regno"
                  className="input"
                  placeholder="z. B. 560010"
                  value={filters.register_number}
                  onChange={(e) => set('register_number', e.target.value)}
                />
              </div>
              <div className="field">
                <label htmlFor="f-page">Ergebnisse pro Seite</label>
                <select
                  id="f-page"
                  className="input"
                  value={filters.page_size}
                  onChange={(e) => set('page_size', Number(e.target.value))}
                >
                  {[10, 25, 50, 100].map((n) => (
                    <option key={n} value={n}>
                      {n}
                    </option>
                  ))}
                </select>
              </div>
              <div className="filter-actions">
                <button type="button" className="btn btn-ghost btn-sm" onClick={resetFilters}>
                  Filter zurücksetzen
                </button>
              </div>
            </div>
          )}
        </form>
        <p className="search-hint">
          <Info size={13} /> Suche nach Name, Ort oder Gericht (auch ohne Suchbegriff). Wiederholte Suchen kommen{' '}
          {ttl} h aus dem Cache und verbrauchen kein Kontingent. Das Portal liefert maximal 100 Treffer pro Suche –
          die Nutzungsordnung erlaubt max. 60 Abrufe/Stunde.
        </p>
      </Card>

      {quotaError && (
        <div className="banner banner-warn" role="alert">
          <Clock size={18} />
          <div className="banner-body">
            <strong>Stunden-Kontingent erschöpft.</strong> Genutzt: {quotaError.used}/{quotaError.limit}.{' '}
            {quotaError.reset_at ? `Nächste Freigabe ${fmtRelative(quotaError.reset_at)}.` : 'Bitte später erneut versuchen.'}{' '}
            Bereits gecachte Suchen funktionieren weiterhin.
          </div>
        </div>
      )}

      {error && !quotaError && <ErrorBanner message={error} onRetry={() => runSearch()} />}

      {loading && (
        <div className="results-list">
          {[0, 1, 2].map((i) => (
            <Card key={i} className="result-card">
              <Skeleton height={16} width="30%" />
              <Skeleton height={24} width="70%" style={{ marginTop: 12 }} />
              <Skeleton height={14} width="55%" style={{ marginTop: 12 }} />
            </Card>
          ))}
        </div>
      )}

      {!loading && result && (
        <>
          <div className="result-summary">
            <div className="result-summary-main">
              <strong>{resultLimited ? '100' : result.total_count}</strong> Treffer
              {resultLimited && ' (Portal-Limit erreicht – es werden nur die ersten 100 angezeigt)'}
              {!resultLimited && result.results.length !== result.total_count && ` · ${result.results.length} angezeigt`}
              <Badge tone={result.cached ? 'violet' : 'blue'}>{result.cached ? 'Aus Cache' : 'Live vom Portal'}</Badge>
              <span className="muted small">Abruf {fmtDateTime(result.fetched_at)}</span>
            </div>
            <button
              type="button"
              className="btn btn-secondary btn-sm"
              onClick={refreshFromPortal}
              disabled={loading || (result.quota?.remaining ?? 0) <= 0}
              title={
                (result.quota?.remaining ?? 0) <= 0
                  ? 'Kontingent erschöpft – bitte später erneut versuchen'
                  : 'Erzwingt eine neue Live-Abfrage (1 Kontingent-Einheit)'
              }
            >
              <RefreshCw size={15} /> Neu vom Portal
            </button>
          </div>

          {resultLimited && (
            <div className="banner banner-warn" role="alert">
              <AlertTriangle size={18} />
              <div className="banner-body">
                <strong>Mehr als 100 Treffer.</strong> Das Registerportal zeigt höchstens 100 Ergebnisse und keine
                weiteren Seiten. Schränke die Suche ein – z. B. über Ort, Bundesland, Registergericht oder einen
                genaueren Suchbegriff – und starte die Abfrage neu.
              </div>
            </div>
          )}

          {result.results.length === 0 ? (
            <Card>
              <EmptyState
                icon={SearchIcon}
                title="Keine Treffer"
                text="Keine Vereine zu dieser Suche gefunden. Prüfe die Schreibweise oder aktiviere „Ähnlich lautend“ bzw. „Auch gelöschte“."
              />
            </Card>
          ) : (
            <div className="results-list">
              {result.results.map((c) => (
                <Card className="result-card" key={c.id}>
                  <div className="result-main">
                    <div className="badge-row">
                      <Badge tone="blue">{c.register_type || 'VR'}</Badge>
                      <Badge tone={statusTone(c.status)}>{c.status || 'unbekannt'}</Badge>
                      {c.is_demo && <Badge tone="amber">Demo</Badge>}
                      {c.watched && (
                        <Badge tone="green">
                          <Eye size={11} /> beobachtet
                        </Badge>
                      )}
                    </div>
                    <h3 className="result-name">{c.name}</h3>
                    <div className="result-meta">
                      <span>
                        <MapPin size={14} /> {c.seat || '–'}
                        {c.state ? `, ${c.state}` : ''}
                      </span>
                      <span>
                        <Landmark size={14} /> {c.court}
                      </span>
                      <span>
                        <Hash size={14} /> {c.register_number}
                      </span>
                    </div>
                    {(c.history || []).length > 0 && (
                      <details className="history-details">
                        <summary>
                          <HistoryIcon size={14} /> Historie ({c.history.length})
                        </summary>
                        <ol className="timeline compact">
                          {c.history.map((h, i) => (
                            <li key={`${h.name}-${i}`}>
                              <span className="timeline-dot" />
                              <div>
                                <div className="timeline-main">{h.name}</div>
                                <div className="timeline-sub">{h.seat}</div>
                              </div>
                            </li>
                          ))}
                        </ol>
                      </details>
                    )}
                    {(c.documents || []).length > 0 && (
                      <div className="doc-row">
                        <FileText size={14} />
                        {c.documents.map((d) => (
                          <span className="doc-chip" key={d}>
                            {d}
                          </span>
                        ))}
                      </div>
                    )}
                  </div>
                  <div className="result-actions">
                    <button type="button" className="btn btn-secondary btn-sm" onClick={() => setDetailId(c.id)}>
                      Details
                    </button>
                    <button
                      type="button"
                      className={`btn btn-sm ${c.watched ? 'btn-watched' : 'btn-ghost'}`}
                      onClick={() => toggleWatch(c)}
                      disabled={watchBusy === c.id}
                    >
                      {watchBusy === c.id ? <Spinner /> : c.watched ? <EyeOff size={15} /> : <Eye size={15} />}
                      {c.watched ? 'Beobachtet' : 'Beobachten'}
                    </button>
                  </div>
                </Card>
              ))}
            </div>
          )}
        </>
      )}

      {!loading && !result && !error && (
        <Card className="search-empty-intro">
          <EmptyState
            icon={SearchIcon}
            title="Verein nachschlagen"
            text="Gib einen Vereinsnamen, ein Schlagwort, einen Ort oder ein Registergericht ein. Treffer zeigen Gericht, Registernummer, Status, Dokumente und frühere Namen."
          >
            <div className="quick-terms">
              {QUICK_TERMS.map((term) => (
                <button
                  type="button"
                  className="chip-btn"
                  key={term}
                  onClick={() => {
                    set('q', term)
                    runSearch({ q: term })
                  }}
                >
                  <SearchIcon size={13} /> {term}
                </button>
              ))}
            </div>
            <div className="quick-terms" style={{ marginTop: 10 }}>
              <button
                type="button"
                className="chip-btn"
                onClick={() => {
                  setFilters({ ...DEFAULT_FILTERS, city: 'Tauberbischofsheim', state: 'Baden-Württemberg' })
                  runSearch({ q: '', city: 'Tauberbischofsheim', state: 'Baden-Württemberg' })
                }}
              >
                <MapPin size={13} /> Vereine in Tauberbischofsheim
              </button>
              <button type="button" className="chip-btn" onClick={() => openSearchParams?.({ city: 'Tauberbischofsheim' })}>
                <Landmark size={13} /> Tipp: Gerichtsfinder
              </button>
            </div>
          </EmptyState>
        </Card>
      )}

      {detailId && (
        <VereinDetail
          vereinId={detailId}
          onClose={() => setDetailId(null)}
          onChange={handleDetailChange}
          toast={toast}
          portalUrl={meta?.portal_search_url}
        />
      )}
    </div>
  )
}
