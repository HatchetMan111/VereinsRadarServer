import { useCallback, useEffect, useState } from 'react'
import {
  X,
  MapPin,
  Landmark,
  FileText,
  History as HistoryIcon,
  StickyNote,
  Eye,
  EyeOff,
  ExternalLink,
  RefreshCw,
  Check,
  Clock,
  Hash,
  Building2,
  UserCheck,
  Scale,
  CalendarDays,
  Info,
  Download,
} from 'lucide-react'
import { api } from '../api'
import { Badge, ErrorBanner, Skeleton, Spinner } from './ui'
import { FIELD_LABELS, fmtDateTime, formatChangeValue, statusTone } from '../format'

function fmtIsoDate(value) {
  if (!value) return ''
  const m = /^(\d{4})-(\d{2})-(\d{2})/.exec(String(value))
  return m ? `${m[3]}.${m[2]}.${m[1]}` : String(value)
}

export default function VereinDetail({ vereinId, onClose, onChange, toast, portalUrl }) {
  const [detail, setDetail] = useState(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const [note, setNote] = useState('')
  const [tags, setTags] = useState('')
  const [savingNote, setSavingNote] = useState(false)
  const [watchBusy, setWatchBusy] = useState(false)
  const [detailsBusy, setDetailsBusy] = useState(false)
  const [detailsError, setDetailsError] = useState('')

  const load = useCallback(
    async (silent = false) => {
      if (!silent) setLoading(true)
      setError('')
      try {
        const data = await api(`/api/vereine/${vereinId}`)
        setDetail(data)
        setNote(data.note || '')
        setTags((data.tags || []).join(', '))
        return data
      } catch (err) {
        setError(err.message)
        return null
      } finally {
        if (!silent) setLoading(false)
      }
    },
    [vereinId]
  )

  useEffect(() => {
    load()
  }, [load])

  useEffect(() => {
    const onKey = (e) => {
      if (e.key === 'Escape') onClose()
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [onClose])

  const saveNote = async () => {
    setSavingNote(true)
    try {
      const tagList = tags
        .split(',')
        .map((t) => t.trim())
        .filter(Boolean)
      const updated = await api(`/api/vereine/${vereinId}/notes`, {
        method: 'PATCH',
        body: JSON.stringify({ note, tags: tagList }),
      })
      setDetail(updated)
      setTags((updated.tags || []).join(', '))
      toast('Notiz gespeichert', 'success')
      onChange?.(updated)
    } catch (err) {
      toast(err.message, 'error')
    } finally {
      setSavingNote(false)
    }
  }

  const loadDetails = async (refresh = false) => {
    setDetailsBusy(true)
    setDetailsError('')
    try {
      const res = await api(`/api/vereine/${vereinId}/details`, {
        method: 'POST',
        body: JSON.stringify({ refresh }),
      })
      const updated = await load(true)
      onChange?.(updated)
      if (res.cached) toast('Registerdetails aus dem Cache geladen', 'info')
      else toast('Registerdetails vom Registerportal geladen', 'success')
    } catch (err) {
      setDetailsError(err.message)
      toast(err.message, 'error')
    } finally {
      setDetailsBusy(false)
    }
  }

  const toggleWatch = async () => {
    if (!detail) return
    setWatchBusy(true)
    try {
      if (detail.watched) {
        await api(`/api/watchlist/${vereinId}`, { method: 'DELETE' })
        toast('Von der Beobachtungsliste entfernt', 'info')
      } else {
        await api('/api/watchlist', { method: 'POST', body: JSON.stringify({ verein_id: vereinId }) })
        toast('Zur Beobachtungsliste hinzugefügt', 'success')
      }
      const updated = await load(true)
      onChange?.(updated)
    } catch (err) {
      toast(err.message, 'error')
    } finally {
      setWatchBusy(false)
    }
  }

  return (
    <div
      className="drawer-overlay"
      onMouseDown={(e) => {
        if (e.target === e.currentTarget) onClose()
      }}
    >
      <aside className="drawer" role="dialog" aria-modal="true" aria-label="Vereinsdetails">
        {loading ? (
          <>
            <div className="drawer-head">
              <div className="drawer-head-main">
                <Skeleton height={22} width="60%" />
                <Skeleton height={14} width="40%" style={{ marginTop: 10 }} />
              </div>
              <button type="button" className="icon-btn" onClick={onClose} aria-label="Schließen">
                <X size={20} />
              </button>
            </div>
            <div className="drawer-body">
              <Skeleton height={90} />
              <Skeleton height={140} style={{ marginTop: 14 }} />
              <Skeleton height={110} style={{ marginTop: 14 }} />
            </div>
          </>
        ) : error ? (
          <>
            <div className="drawer-head">
              <div className="drawer-head-main">
                <h2>Vereinsdetails</h2>
              </div>
              <button type="button" className="icon-btn" onClick={onClose} aria-label="Schließen">
                <X size={20} />
              </button>
            </div>
            <div className="drawer-body">
              <ErrorBanner message={error} onRetry={load} />
            </div>
          </>
        ) : detail ? (
          <>
            <div className="drawer-head">
              <div className="drawer-head-main">
                <div className="badge-row">
                  <Badge tone="blue">{detail.register_type || 'VR'}</Badge>
                  <Badge tone={statusTone(detail.status)}>{detail.status || 'unbekannt'}</Badge>
                  {detail.is_demo && <Badge tone="amber">Demo</Badge>}
                </div>
                <h2 className="drawer-title">{detail.name}</h2>
              </div>
              <button type="button" className="icon-btn" onClick={onClose} aria-label="Schließen">
                <X size={20} />
              </button>
            </div>
            <div className="drawer-body">
              <div className="detail-actions">
                <button
                  type="button"
                  className={`btn ${detail.watched ? 'btn-secondary' : 'btn-primary'}`}
                  onClick={toggleWatch}
                  disabled={watchBusy}
                >
                  {watchBusy ? <Spinner /> : detail.watched ? <EyeOff size={16} /> : <Eye size={16} />}
                  {detail.watched ? 'Nicht mehr beobachten' : 'Beobachten'}
                </button>
                <a
                  className="btn btn-ghost"
                  href={detail.source_url || portalUrl || 'https://www.handelsregister.de/'}
                  target="_blank"
                  rel="noopener noreferrer"
                >
                  <ExternalLink size={16} /> Im Registerportal öffnen
                </a>
                <button type="button" className="btn btn-ghost" onClick={() => load()} title="Details neu laden">
                  <RefreshCw size={16} />
                </button>
              </div>

              {detail.watch && (
                <div className="info-strip">
                  <Clock size={15} />
                  <span>
                    Beobachtet seit {fmtDateTime(detail.watch.created_at)} · nächste automatische Prüfung{' '}
                    {fmtDateTime(detail.watch.next_check_at)}
                  </span>
                </div>
              )}

              <section className="detail-section">
                <h3>Stammdaten</h3>
                <div className="detail-grid">
                  <div className="detail-item">
                    <span className="detail-label">
                      <MapPin size={13} /> Sitz
                    </span>
                    <span>{detail.seat || '–'}</span>
                  </div>
                  <div className="detail-item">
                    <span className="detail-label">
                      <Building2 size={13} /> Bundesland
                    </span>
                    <span>{detail.state || '–'}</span>
                  </div>
                  <div className="detail-item">
                    <span className="detail-label">
                      <Landmark size={13} /> Registergericht
                    </span>
                    <span>{detail.court || '–'}</span>
                  </div>
                  <div className="detail-item">
                    <span className="detail-label">
                      <Hash size={13} /> Registernummer
                    </span>
                    <span>{detail.register_number || '–'}</span>
                  </div>
                  <div className="detail-item">
                    <span className="detail-label">
                      <FileText size={13} /> Dokumente
                    </span>
                    <span className="chip-row">
                      {(detail.documents || []).length ? (
                        detail.documents.map((d) => (
                          <span className="doc-chip" key={d}>
                            {d}
                          </span>
                        ))
                      ) : (
                        '–'
                      )}
                    </span>
                  </div>
                </div>
                <p className="detail-meta">
                  Erfasst {fmtDateTime(detail.first_seen)} · Letzter Abruf {fmtDateTime(detail.last_seen)} ·{' '}
                  {detail.snapshots} Snapshot{detail.snapshots === 1 ? '' : 's'}
                </p>
              </section>

              <RegisterDetailsSection
                detail={detail}
                busy={detailsBusy}
                error={detailsError}
                onLoad={loadDetails}
              />

              {(detail.history || []).length > 0 && (
                <section className="detail-section">
                  <h3>
                    <HistoryIcon size={15} /> Historie ({detail.history.length})
                  </h3>
                  <ol className="timeline">
                    {detail.history.map((h, i) => (
                      <li key={`${h.name}-${i}`}>
                        <span className="timeline-dot" />
                        <div>
                          <div className="timeline-main">{h.name}</div>
                          <div className="timeline-sub">{h.seat || '–'}</div>
                        </div>
                      </li>
                    ))}
                  </ol>
                </section>
              )}

              <section className="detail-section">
                <h3>
                  <StickyNote size={15} /> Notiz &amp; Tags
                </h3>
                <label className="field-label" htmlFor="detail-note">
                  Interne Notiz
                </label>
                <textarea
                  id="detail-note"
                  className="input"
                  rows={3}
                  placeholder="z. B. Ansprechpartner, Mitgliederversammlung, Prüfvermerk …"
                  value={note}
                  onChange={(e) => setNote(e.target.value)}
                />
                <label className="field-label" htmlFor="detail-tags">
                  Tags (kommagetrennt)
                </label>
                <input
                  id="detail-tags"
                  className="input"
                  placeholder="sport, jugend, förderverein"
                  value={tags}
                  onChange={(e) => setTags(e.target.value)}
                />
                <div className="detail-note-actions">
                  {(detail.tags || []).length > 0 && (
                    <div className="chip-row">
                      {detail.tags.map((t) => (
                        <span className="tag-chip" key={t}>
                          #{t}
                        </span>
                      ))}
                    </div>
                  )}
                  <button type="button" className="btn btn-primary btn-sm" onClick={saveNote} disabled={savingNote}>
                    {savingNote ? <Spinner /> : <Check size={15} />} Speichern
                  </button>
                </div>
              </section>

              {(detail.changes || []).length > 0 && (
                <section className="detail-section">
                  <h3>Erkannte Änderungen ({detail.changes.length})</h3>
                  <div className="change-list compact">
                    {detail.changes.map((c) => (
                      <div className="change-item" key={c.id}>
                        <div className="change-head">
                          <Badge tone={c.acknowledged ? 'neutral' : 'amber'}>{FIELD_LABELS[c.field] || c.field}</Badge>
                          <span className="muted small">{fmtDateTime(c.detected_at)}</span>
                        </div>
                        <div className="change-diff">
                          <span className="diff-old">{formatChangeValue(c.field, c.old_value)}</span>
                          <span className="diff-arrow">→</span>
                          <span className="diff-new">{formatChangeValue(c.field, c.new_value)}</span>
                        </div>
                      </div>
                    ))}
                  </div>
                </section>
              )}
            </div>
          </>
        ) : null}
      </aside>
    </div>
  )
}

function RegisterDetailsSection({ detail, busy, error, onLoad }) {
  const d = detail.details
  return (
    <section className="detail-section">
      <h3>
        <Scale size={15} /> Registerdetails
      </h3>
      {error && <ErrorBanner message={error} onRetry={() => onLoad(false)} />}
      {d ? (
        <>
          <div className="badge-row">
            {d.dissolved ? (
              <Badge tone="red">Aufgelöst / Liquidation</Badge>
            ) : (
              <Badge tone="green">Aktueller Registerinhalt</Badge>
            )}
            {d.entry_count !== null && d.entry_count !== undefined && (
              <Badge tone="neutral">{d.entry_count} Eintragung{d.entry_count === 1 ? '' : 'en'}</Badge>
            )}
            {d.legal_form && <Badge tone="blue">{d.legal_form}</Badge>}
          </div>

          <div className="detail-grid">
            {(d.representation_rule || d.special_representation_rule) && (
              <div className="detail-item detail-item-wide">
                <span className="detail-label">
                  <UserCheck size={13} /> Vertretungsregelung
                </span>
                <span>{d.representation_rule || d.special_representation_rule}</span>
                {d.representation_rule && d.special_representation_rule && (
                  <span className="detail-extra">{d.special_representation_rule}</span>
                )}
              </div>
            )}
            {d.statute_date && (
              <div className="detail-item">
                <span className="detail-label">
                  <CalendarDays size={13} /> Erste Satzung
                </span>
                <span>{fmtIsoDate(d.statute_date)}</span>
              </div>
            )}
            {d.statute_changed_date && (
              <div className="detail-item">
                <span className="detail-label">
                  <CalendarDays size={13} /> Satzung zuletzt geändert
                </span>
                <span>{fmtIsoDate(d.statute_changed_date)}</span>
              </div>
            )}
            {d.last_entry_date && (
              <div className="detail-item">
                <span className="detail-label">
                  <Clock size={13} /> Letzte Eintragung
                </span>
                <span>{fmtIsoDate(d.last_entry_date)}</span>
              </div>
            )}
            {d.seat && (
              <div className="detail-item">
                <span className="detail-label">
                  <MapPin size={13} /> Sitz laut Registerinhalt
                </span>
                <span>{d.seat}</span>
              </div>
            )}
          </div>

          {(d.officers || []).length > 0 && (
            <div className="register-subsection">
              <h4>
                <UserCheck size={14} /> Vertretungsberechtigte Personen ({d.officers.length})
              </h4>
              <ul className="officer-list">
                {d.officers.map((o, i) => (
                  <li key={`${o.name}-${i}`}>
                    <span className="officer-name">{o.name}</span>
                    <span className="officer-meta">
                      {[
                        o.birth_date ? `geb. ${fmtIsoDate(o.birth_date)}` : '',
                        o.city || '',
                      ]
                        .filter(Boolean)
                        .join(' · ') || '–'}
                    </span>
                  </li>
                ))}
              </ul>
              <p className="detail-meta">
                Personenbezogene Angaben (Name, Geburtsdatum, Wohnort) sind nach § 64 BGB Teil des
                öffentlichen Vereinsregisters. Sie werden hier nur aus dem Portalinhalt angezeigt.
              </p>
            </div>
          )}

          {(d.entries || []).length > 0 && (
            <div className="register-subsection">
              <h4>
                <FileText size={14} /> Eintragungstexte ({d.entries.length})
              </h4>
              <ul className="entry-list">
                {d.entries.map((e, i) => (
                  <li key={i}>
                    <span className="entry-col">{e.column_label || 'Eintragung'}</span>
                    <span className="entry-text">{e.text}</span>
                  </li>
                ))}
              </ul>
            </div>
          )}

          <div className="register-footer">
            <p className="detail-meta">
              Stand des Registerinhalts: {fmtDateTime(detail.details_fetched_at)}
              {detail.details_filename ? ` · Quelle: SI-XML (${detail.details_filename})` : ' · Quelle: SI-XML'}
              {d.retrieved_at ? ` · Abrufdatum laut Portal: ${fmtIsoDate(d.retrieved_at)}` : ''}
            </p>
            <div className="register-actions">
              <a
                className="btn btn-ghost btn-sm"
                href={detail.source_url || portalUrl || 'https://www.handelsregister.de/'}
                target="_blank"
                rel="noopener noreferrer"
              >
                <ExternalLink size={15} /> Abdruck (AD/CD) im Portal
              </a>
              <button type="button" className="btn btn-ghost btn-sm" onClick={() => onLoad(true)} disabled={busy}>
                {busy ? <Spinner /> : <RefreshCw size={15} />} Aktualisieren
              </button>
            </div>
          </div>
        </>
      ) : (
        <>
          <p className="detail-meta register-intro">
            Das Registerportal veröffentlicht neben der Trefferliste den vollständigen aktuellen
            Registerinhalt (SI-XML): Vertretungsregelung, vertretungsberechtigte Personen mit
            Geburtsdatum und Wohnort, Satzungstermine, letzte Eintragung und alle Eintragungstexte.
            Der Abruf ist ein Live-Zugriff auf das Portal und kostet 2 Quota-Einheiten
            (Suche + Dokument-Download); danach wird er 7 Tage zwischengespeichert.
          </p>
          {detail.is_demo ? (
            <p className="detail-meta">
              <Info size={13} /> Demo-Datensätze sind fiktiv und haben keine Registerdetails.
            </p>
          ) : (
            <div className="register-actions">
              <button type="button" className="btn btn-secondary btn-sm" onClick={() => onLoad(false)} disabled={busy}>
                {busy ? <Spinner /> : <Download size={15} />}{' '}
                {busy ? 'Lade Registerdetails …' : 'Registerdetails laden'}
              </button>
            </div>
          )}
        </>
      )}
    </section>
  )
}
