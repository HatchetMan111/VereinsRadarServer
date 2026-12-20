import { useCallback, useEffect, useState } from 'react'
import {
  Settings as SettingsIcon,
  Database,
  Download,
  KeyRound,
  RefreshCw,
  ShieldCheck,
  Server,
  Trash2,
  Info,
  Check,
  ExternalLink,
} from 'lucide-react'
import { api } from '../api'
import { Badge, Card, ErrorBanner, Skeleton, Spinner } from '../components/ui'
import { fmtBytes, fmtDateTime } from '../format'

export default function Settings({ toast, refreshMeta }) {
  const [settings, setSettings] = useState(null)
  const [status, setStatus] = useState(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const [form, setForm] = useState({ quota_per_hour: 20, cache_ttl_hours: 24, watch_interval_hours: 24 })
  const [saving, setSaving] = useState(false)
  const [demoBusy, setDemoBusy] = useState(false)
  const [pw, setPw] = useState({ current_password: '', new_password: '', confirm: '' })
  const [pwSaving, setPwSaving] = useState(false)

  const load = useCallback(async () => {
    setError('')
    try {
      const [s, st] = await Promise.all([api('/api/settings'), api('/api/system/status')])
      setSettings(s)
      setStatus(st)
      setForm({
        quota_per_hour: s.quota_per_hour,
        cache_ttl_hours: s.cache_ttl_hours,
        watch_interval_hours: s.watch_interval_hours,
      })
    } catch (err) {
      setError(err.message)
    } finally {
      setLoading(false)
    }
  }, [])

  useEffect(() => {
    load()
  }, [load])

  const saveSettings = async (e) => {
    e.preventDefault()
    setSaving(true)
    try {
      const updated = await api('/api/settings', {
        method: 'PATCH',
        body: JSON.stringify({
          quota_per_hour: Number(form.quota_per_hour),
          cache_ttl_hours: Number(form.cache_ttl_hours),
          watch_interval_hours: Number(form.watch_interval_hours),
        }),
      })
      setSettings(updated)
      toast('Einstellungen gespeichert', 'success')
      refreshMeta?.()
      load()
    } catch (err) {
      toast(err.message, 'error')
    } finally {
      setSaving(false)
    }
  }

  const seedDemo = async () => {
    setDemoBusy(true)
    try {
      const res = await api('/api/demo/seed', { method: 'POST' })
      toast(`${res.vereine} Demo-Vereine und 30 Tage Suchaktivität geladen`, 'success')
      await load()
      refreshMeta?.()
    } catch (err) {
      toast(err.message, 'error')
    } finally {
      setDemoBusy(false)
    }
  }

  const clearDemo = async () => {
    if (!window.confirm('Alle Demo-Daten (Demo-Vereine, Demo-Suchen, Demo-Änderungen) entfernen?')) return
    setDemoBusy(true)
    try {
      await api('/api/demo/clear', { method: 'POST' })
      toast('Demo-Daten entfernt', 'info')
      await load()
      refreshMeta?.()
    } catch (err) {
      toast(err.message, 'error')
    } finally {
      setDemoBusy(false)
    }
  }

  const changePassword = async (e) => {
    e.preventDefault()
    if (pw.new_password.length < 8) {
      toast('Das neue Passwort muss mindestens 8 Zeichen lang sein.', 'error')
      return
    }
    if (pw.new_password !== pw.confirm) {
      toast('Die neuen Passwörter stimmen nicht überein.', 'error')
      return
    }
    setPwSaving(true)
    try {
      await api('/api/auth/password', {
        method: 'POST',
        body: JSON.stringify({ current_password: pw.current_password, new_password: pw.new_password }),
      })
      setPw({ current_password: '', new_password: '', confirm: '' })
      toast('Passwort geändert – andere Sitzungen wurden abgemeldet.', 'success')
    } catch (err) {
      toast(err.message, 'error')
    } finally {
      setPwSaving(false)
    }
  }

  if (loading) {
    return (
      <div className="page">
        <div className="page-head">
          <Skeleton height={30} width={200} />
        </div>
        <Card>
          <Skeleton height={160} />
        </Card>
      </div>
    )
  }

  return (
    <div className="page">
      <div className="page-head">
        <div>
          <h1>Einstellungen</h1>
          <p>Portal-Kontingent, Beobachtung, Datenexport und Zugang verwalten.</p>
        </div>
        <div className="page-actions">
          <button type="button" className="btn btn-secondary" onClick={load}>
            <RefreshCw size={16} /> Aktualisieren
          </button>
        </div>
      </div>

      {error && <ErrorBanner message={error} onRetry={load} />}

      <div className="settings-grid">
        <Card>
          <div className="settings-head">
            <span className="kpi-icon blue">
              <ShieldCheck size={18} />
            </span>
            <div>
              <h3>Portal-Kontingent &amp; Cache</h3>
              <p className="muted small">Das Registerportal erlaubt maximal 60 Abrufe pro Stunde.</p>
            </div>
          </div>
          <form onSubmit={saveSettings} className="settings-form">
            <div className="field">
              <label htmlFor="s-quota">Live-Suchen pro Stunde</label>
              <input
                id="s-quota"
                className="input"
                type="number"
                min={1}
                max={settings?.max_quota_per_hour || 60}
                value={form.quota_per_hour}
                onChange={(e) => setForm((f) => ({ ...f, quota_per_hour: e.target.value }))}
              />
              <span className="field-hint">
                Jede Live-Suche erzeugt 3 HTTP-Anfragen an das Portal. Empfehlung: 20 (≈ 60 Anfragen/h). Max. 60.
              </span>
            </div>
            <div className="field">
              <label htmlFor="s-ttl">Cache-Gültigkeit (Stunden)</label>
              <input
                id="s-ttl"
                className="input"
                type="number"
                min={1}
                max={168}
                value={form.cache_ttl_hours}
                onChange={(e) => setForm((f) => ({ ...f, cache_ttl_hours: e.target.value }))}
              />
              <span className="field-hint">Identische Suchen kommen innerhalb dieser Zeit aus der lokalen Datenbank.</span>
            </div>
            <div className="field">
              <label htmlFor="s-watch">Watchlist-Prüfintervall (Stunden)</label>
              <input
                id="s-watch"
                className="input"
                type="number"
                min={1}
                max={168}
                value={form.watch_interval_hours}
                onChange={(e) => setForm((f) => ({ ...f, watch_interval_hours: e.target.value }))}
              />
              <span className="field-hint">Wie oft jeder beobachtete Verein automatisch neu geprüft wird (quota-schonend).</span>
            </div>
            <button type="submit" className="btn btn-primary" disabled={saving}>
              {saving ? <Spinner /> : <Check size={16} />} Speichern
            </button>
          </form>
        </Card>

        <Card>
          <div className="settings-head">
            <span className="kpi-icon amber">
              <Database size={18} />
            </span>
            <div>
              <h3>Demo-Daten</h3>
              <p className="muted small">Beispieldaten zum Ausprobieren von Dashboard, Suche und Auswertung.</p>
            </div>
          </div>
          {settings?.demo_seeded ? (
            <>
              <p className="settings-text">
                Demo-Daten sind aktiv. Sie sind in Vereinslisten und Exporten mit <Badge tone="amber">Demo</Badge>{' '}
                gekennzeichnet und können jederzeit vollständig entfernt werden.
              </p>
              <button type="button" className="btn btn-danger" onClick={clearDemo} disabled={demoBusy}>
                {demoBusy ? <Spinner /> : <Trash2 size={16} />} Demo-Daten entfernen
              </button>
            </>
          ) : (
            <>
              <p className="settings-text">
                Lädt 30 fiktive Vereine aus allen Bundesländern, 30 Tage Suchaktivität, Watchlist und Änderungen – ohne Portal-Abruf.
              </p>
              <button type="button" className="btn btn-secondary" onClick={seedDemo} disabled={demoBusy}>
                {demoBusy ? <Spinner /> : <Database size={16} />} Demo-Daten laden
              </button>
            </>
          )}
        </Card>

        <Card>
          <div className="settings-head">
            <span className="kpi-icon green">
              <Download size={18} />
            </span>
            <div>
              <h3>Datenexport</h3>
              <p className="muted small">Gespeicherte Daten als CSV oder JSON herunterladen.</p>
            </div>
          </div>
          <div className="export-grid">
            <a className="btn btn-secondary btn-sm" href="/api/export?kind=vereine&fmt=csv" download>
              Vereine (CSV)
            </a>
            <a className="btn btn-secondary btn-sm" href="/api/export?kind=vereine&fmt=json" download>
              Vereine (JSON)
            </a>
            <a className="btn btn-secondary btn-sm" href="/api/export?kind=watchlist&fmt=csv" download>
              Watchlist (CSV)
            </a>
            <a className="btn btn-secondary btn-sm" href="/api/export?kind=changes&fmt=csv" download>
              Änderungen (CSV)
            </a>
            <a className="btn btn-secondary btn-sm" href="/api/export?kind=changes&fmt=json" download>
              Änderungen (JSON)
            </a>
          </div>
        </Card>

        <Card>
          <div className="settings-head">
            <span className="kpi-icon violet">
              <KeyRound size={18} />
            </span>
            <div>
              <h3>Passwort ändern</h3>
              <p className="muted small">Admin-Zugang für die Weboberfläche.</p>
            </div>
          </div>
          <form onSubmit={changePassword} className="settings-form">
            <div className="field">
              <label htmlFor="pw-current">Aktuelles Passwort</label>
              <input
                id="pw-current"
                className="input"
                type="password"
                autoComplete="current-password"
                value={pw.current_password}
                onChange={(e) => setPw((p) => ({ ...p, current_password: e.target.value }))}
                required
              />
            </div>
            <div className="field">
              <label htmlFor="pw-new">Neues Passwort (min. 8 Zeichen)</label>
              <input
                id="pw-new"
                className="input"
                type="password"
                autoComplete="new-password"
                value={pw.new_password}
                onChange={(e) => setPw((p) => ({ ...p, new_password: e.target.value }))}
                required
                minLength={8}
              />
            </div>
            <div className="field">
              <label htmlFor="pw-confirm">Neues Passwort wiederholen</label>
              <input
                id="pw-confirm"
                className="input"
                type="password"
                autoComplete="new-password"
                value={pw.confirm}
                onChange={(e) => setPw((p) => ({ ...p, confirm: e.target.value }))}
                required
              />
            </div>
            <button type="submit" className="btn btn-primary" disabled={pwSaving}>
              {pwSaving ? <Spinner /> : <KeyRound size={16} />} Passwort ändern
            </button>
          </form>
        </Card>

        <Card>
          <div className="settings-head">
            <span className="kpi-icon blue">
              <Server size={18} />
            </span>
            <div>
              <h3>Systemstatus</h3>
              <p className="muted small">Version, Datenbank und letzte Portalabfrage.</p>
            </div>
          </div>
          {status && (
            <dl className="status-list">
              <div>
                <dt>Version</dt>
                <dd>VereinsRadar {status.version}</dd>
              </div>
              <div>
                <dt>Datenbank</dt>
                <dd>{fmtBytes(status.db_bytes)}</dd>
              </div>
              <div>
                <dt>Vereine / Watchlist</dt>
                <dd>
                  {status.counts.vereine} / {status.counts.watchlist}
                </dd>
              </div>
              <div>
                <dt>Kontingent</dt>
                <dd>
                  {status.quota.used}/{status.quota.limit} genutzt · {status.quota.remaining} frei
                </dd>
              </div>
              <div>
                <dt>Letzte Portalabfrage</dt>
                <dd>
                  {status.last_portal_request
                    ? `${fmtDateTime(status.last_portal_request.ts)} · HTTP ${status.last_portal_request.status} · ${status.last_portal_request.duration_ms} ms`
                    : 'noch keine'}
                </dd>
              </div>
              <div>
                <dt>Datenquelle</dt>
                <dd>{status.portal_base}</dd>
              </div>
            </dl>
          )}
        </Card>

        <Card>
          <div className="settings-head">
            <span className="kpi-icon amber">
              <Info size={18} />
            </span>
            <div>
              <h3>Datenquelle &amp; Hinweise</h3>
              <p className="muted small">Öffentliche Registerdaten, keine Rechtsberatung.</p>
            </div>
          </div>
          <p className="settings-text">
            VereinsRadar fragt das gemeinsame Registerportal der Länder (Registerart VR) ab und speichert die
            Ergebnisse lokal. Für den Gerichtsfinder werden der Zuständigkeitsfinder Baden-Württemberg
            (service-bw.de) und die OpenPLZ-API genutzt. Es gelten die Nutzungsordnung und die
            Datenschutzhinweise des Portals. Bitte keine Massenabfragen starten – das eingebaute Kontingent
            schützt davor.
          </p>
          <ul className="legal-list">
            <li>Daten können veraltet oder unvollständig sein – maßgeblich ist der amtliche Registereintrag.</li>
            <li>Das Registerportal liefert maximal 100 Treffer pro Suche und keine weiteren Seiten.</li>
<li>Vorstandsdaten sind personenbezogen – Daten nur für den eigenen Recherchezweck verwenden.</li>
            <li>Dokumente (AD, CD, HD …) sind nur als Liste verfügbar; der Abruf erfolgt im Registerportal.</li>
          </ul>
          <a
            className="btn btn-ghost btn-sm"
            href="https://www.handelsregister.de/rp_web/information.xhtml"
            target="_blank"
            rel="noopener noreferrer"
          >
            <ExternalLink size={15} /> Nutzungsordnung des Registerportals
          </a>
        </Card>
      </div>
    </div>
  )
}
