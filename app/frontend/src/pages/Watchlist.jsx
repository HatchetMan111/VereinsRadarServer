import { useCallback, useEffect, useState } from 'react'
import {
  Eye,
  RefreshCw,
  Trash2,
  Check,
  CheckCheck,
  Bell,
  Clock,
  MapPin,
  Landmark,
  Hash,
  ArrowRight,
  Search as SearchIcon,
} from 'lucide-react'
import { api } from '../api'
import { Badge, Card, EmptyState, ErrorBanner, Skeleton, Spinner } from '../components/ui'
import VereinDetail from '../components/VereinDetail'
import { FIELD_LABELS, fmtDateTime, fmtRelative, formatChangeValue, statusTone } from '../format'

export default function Watchlist({ meta, refreshMeta, navigate, toast }) {
  const [items, setItems] = useState([])
  const [changes, setChanges] = useState([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const [openOnly, setOpenOnly] = useState(true)
  const [busyId, setBusyId] = useState(null)
  const [removingId, setRemovingId] = useState(null)
  const [detailId, setDetailId] = useState(null)
  const [acking, setAcking] = useState(false)

  const load = useCallback(async () => {
    setError('')
    try {
      const [watchRes, changeRes] = await Promise.all([
        api('/api/watchlist'),
        api('/api/changes?limit=100'),
      ])
      setItems(watchRes.items || [])
      setChanges(changeRes.items || [])
    } catch (err) {
      setError(err.message)
    } finally {
      setLoading(false)
    }
  }, [])

  useEffect(() => {
    load()
  }, [load])

  const checkNow = async (verein) => {
    setBusyId(verein.id)
    try {
      const res = await api(`/api/watchlist/${verein.id}/check`, { method: 'POST' })
      if (res.changes?.length) {
        toast(`${res.changes.length} Änderung${res.changes.length === 1 ? '' : 'en'} bei „${verein.name}“ erkannt`, 'warning')
      } else if (res.found) {
        toast(`Keine Änderungen bei „${verein.name}“`, 'success')
      } else {
        toast(`„${verein.name}“ wurde im Portal nicht gefunden`, 'info')
      }
      await load()
      refreshMeta?.()
    } catch (err) {
      if (err.code === 'quota_exceeded') {
        toast('Stunden-Kontingent erschöpft – bitte später erneut prüfen.', 'error')
      } else {
        toast(err.message, 'error')
      }
    } finally {
      setBusyId(null)
    }
  }

  const remove = async (verein) => {
    if (!window.confirm(`„${verein.name}“ nicht mehr beobachten?`)) return
    setRemovingId(verein.id)
    try {
      await api(`/api/watchlist/${verein.id}`, { method: 'DELETE' })
      toast('Von der Beobachtungsliste entfernt', 'info')
      await load()
      refreshMeta?.()
    } catch (err) {
      toast(err.message, 'error')
    } finally {
      setRemovingId(null)
    }
  }

  const ack = async (change) => {
    try {
      await api(`/api/changes/${change.id}/ack`, { method: 'POST' })
      setChanges((prev) =>
        openOnly ? prev.filter((c) => c.id !== change.id) : prev.map((c) => (c.id === change.id ? { ...c, acknowledged: true } : c))
      )
      refreshMeta?.()
    } catch (err) {
      toast(err.message, 'error')
    }
  }

  const ackAll = async () => {
    setAcking(true)
    try {
      const res = await api('/api/changes/ack-all', { method: 'POST' })
      toast(`${res.updated} Änderung${res.updated === 1 ? '' : 'en'} als gelesen markiert`, 'success')
      await load()
      refreshMeta?.()
    } catch (err) {
      toast(err.message, 'error')
    } finally {
      setAcking(false)
    }
  }

  const openChanges = changes.filter((c) => !c.acknowledged).length
  const visibleChanges = openOnly ? changes.filter((c) => !c.acknowledged) : changes
  const interval = meta?.settings?.watch_interval_hours || 24

  return (
    <div className="page">
      <div className="page-head">
        <div>
          <h1>Beobachtungsliste</h1>
          <p>
            Vereine im Blick behalten – automatische Prüfung alle {interval} h, Änderungen werden protokolliert.
          </p>
        </div>
        <div className="page-actions">
          <button type="button" className="btn btn-secondary" onClick={load}>
            <RefreshCw size={16} /> Aktualisieren
          </button>
        </div>
      </div>

      {error && <ErrorBanner message={error} onRetry={load} />}

      {loading ? (
        <div className="results-list">
          {[0, 1].map((i) => (
            <Card key={i}>
              <Skeleton height={20} width="45%" />
              <Skeleton height={14} width="60%" style={{ marginTop: 12 }} />
              <Skeleton height={38} width="220px" style={{ marginTop: 16 }} />
            </Card>
          ))}
        </div>
      ) : items.length === 0 && changes.length === 0 ? (
        <Card>
          <EmptyState
            icon={Eye}
            title="Noch keine Vereine beobachtet"
            text="Füge Vereine aus der Suche zur Beobachtungsliste hinzu. VereinsRadar prüft sie im Hintergrund und meldet Status-, Namens- oder Sitzänderungen."
          >
            <button type="button" className="btn btn-primary" onClick={() => navigate('search')}>
              <SearchIcon size={16} /> Zur Vereinssuche
            </button>
          </EmptyState>
        </Card>
      ) : (
        <>
          {items.length === 0 ? (
            <Card>
              <EmptyState icon={Eye} title="Beobachtungsliste ist leer" text="Füge Vereine über die Suche hinzu." />
            </Card>
          ) : (
            <div className="watch-list">
              {items.map((item) => (
                <Card className="watch-card" key={item.id}>
                  <div className="watch-main">
                    <div className="badge-row">
                      <Badge tone="blue">{item.register_type || 'Register'}</Badge>
                      <Badge tone={statusTone(item.status)}>{item.status || 'unbekannt'}</Badge>
                      {item.changes_open > 0 && (
                        <Badge tone="amber">
                          <Bell size={11} /> {item.changes_open} neu
                        </Badge>
                      )}
                    </div>
                    <h3 className="result-name">{item.name}</h3>
                    <div className="result-meta">
                      <span>
                        <MapPin size={14} /> {item.seat}
                        {item.state ? `, ${item.state}` : ''}
                      </span>
                      <span>
                        <Landmark size={14} /> {item.court}
                      </span>
                      <span>
                        <Hash size={14} /> {item.register_number}
                      </span>
                    </div>
                    <div className="watch-times">
                      <span>
                        <Clock size={13} /> Zuletzt geprüft:{' '}
                        {item.watch?.last_checked_at ? fmtDateTime(item.watch.last_checked_at) : 'noch nie'}
                      </span>
                      <span>
                        Nächste Prüfung:{' '}
                        {item.watch?.next_check_at ? fmtRelative(item.watch.next_check_at) : '–'}
                      </span>
                    </div>
                  </div>
                  <div className="watch-actions">
                    <button type="button" className="btn btn-primary btn-sm" onClick={() => checkNow(item)} disabled={busyId === item.id}>
                      {busyId === item.id ? <Spinner /> : <RefreshCw size={15} />} Jetzt prüfen
                    </button>
                    <button type="button" className="btn btn-secondary btn-sm" onClick={() => setDetailId(item.id)}>
                      Details
                    </button>
                    <button
                      type="button"
                      className="btn btn-ghost btn-sm danger"
                      onClick={() => remove(item)}
                      disabled={removingId === item.id}
                      aria-label={`${item.name} entfernen`}
                    >
                      {removingId === item.id ? <Spinner /> : <Trash2 size={15} />}
                    </button>
                  </div>
                </Card>
              ))}
            </div>
          )}

          <Card className="changes-card">
            <div className="section-head-row">
              <div>
                <h3>Änderungsprotokoll</h3>
                <p className="muted small">
                  {openChanges} offene Änderung{openChanges === 1 ? '' : 'en'} · {changes.length} insgesamt
                </p>
              </div>
              <div className="changes-tools">
                <label className="check">
                  <input type="checkbox" checked={openOnly} onChange={(e) => setOpenOnly(e.target.checked)} />
                  Nur offene
                </label>
                {openChanges > 0 && (
                  <button type="button" className="btn btn-ghost btn-sm" onClick={ackAll} disabled={acking}>
                    {acking ? <Spinner /> : <CheckCheck size={15} />} Alle als gelesen
                  </button>
                )}
              </div>
            </div>

            {visibleChanges.length === 0 ? (
              <EmptyState
                icon={Bell}
                title={openChanges === 0 && changes.length > 0 ? 'Alles gelesen' : 'Keine Änderungen'}
                text="Sobald sich bei beobachteten Vereinen etwas ändert, erscheint es hier."
              />
            ) : (
              <div className="change-list">
                {visibleChanges.map((c) => (
                  <div className={`change-item ${c.acknowledged ? 'acknowledged' : ''}`} key={c.id}>
                    <div className="change-head">
                      <button type="button" className="change-company link-btn" onClick={() => setDetailId(c.verein_id)}>
                        {c.verein_name} <ArrowRight size={13} />
                      </button>
                      <span className="muted small">{fmtDateTime(c.detected_at)}</span>
                    </div>
                    <div className="change-meta">
                      <Badge tone={c.acknowledged ? 'neutral' : 'amber'}>{FIELD_LABELS[c.field] || c.field}</Badge>
                      <div className="change-diff">
                        <span className="diff-old">{formatChangeValue(c.field, c.old_value)}</span>
                        <span className="diff-arrow">→</span>
                        <span className="diff-new">{formatChangeValue(c.field, c.new_value)}</span>
                      </div>
                    </div>
                    {!c.acknowledged && (
                      <button type="button" className="btn btn-ghost btn-sm change-ack" onClick={() => ack(c)}>
                        <Check size={14} /> Gelesen
                      </button>
                    )}
                  </div>
                ))}
              </div>
            )}
          </Card>
        </>
      )}

      {detailId && (
        <VereinDetail
          vereinId={detailId}
          onClose={() => setDetailId(null)}
          onChange={() => {
            load()
            refreshMeta?.()
          }}
          toast={toast}
        />
      )}
    </div>
  )
}
