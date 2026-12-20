import { useCallback, useEffect, useState } from 'react'
import {
  Landmark,
  MapPin,
  Phone,
  Mail,
  Printer,
  ShieldCheck,
  ExternalLink,
  Search as SearchIcon,
  Info,
  Clock,
  FileText,
  AlertTriangle,
  ArrowRight,
} from 'lucide-react'
import { api } from '../api'
import { Badge, Card, EmptyState, ErrorBanner, Spinner } from '../components/ui'

function PlaceLine({ places }) {
  if (!places?.length) return null
  return (
    <div className="court-places">
      {places.map((p, i) => (
        <span className="court-place" key={`${p.postal_code}-${p.name}-${i}`}>
          <MapPin size={14} /> {p.postal_code} {p.name}
          {p.municipality_name && p.municipality_name !== p.name ? ` · ${p.municipality_name}` : ''}
          {p.district_name ? ` · ${p.district_name}` : ''}
          {p.state_name ? ` · ${p.state_name}` : ''}
        </span>
      ))}
    </div>
  )
}

function CourtCard({ court, place, stateName, openSearchParams }) {
  if (!court) return null
  const addr = court.address || {}
  return (
    <Card className="court-card">
      <div className="court-head">
        <div className="court-icon">
          <Landmark size={20} />
        </div>
        <div>
          <div className="badge-row">
            <Badge tone="blue">Zuständige Stelle</Badge>
            {court.role && <Badge tone="violet">{court.role}</Badge>}
          </div>
          <h3 className="result-name">{court.name}</h3>
        </div>
      </div>
      <div className="detail-grid court-grid">
        <div className="detail-item">
          <span className="detail-label">
            <MapPin size={13} /> Anschrift
          </span>
          <span>
            {addr.street || '–'}
            {addr.zip || addr.city ? (
              <>
                <br />
                {addr.zip} {addr.city}
              </>
            ) : null}
          </span>
        </div>
        {court.phone && (
          <div className="detail-item">
            <span className="detail-label">
              <Phone size={13} /> Telefon
            </span>
            <a href={`tel:${court.phone.replace(/[^0-9+]/g, '')}`}>{court.phone}</a>
          </div>
        )}
        {court.email && (
          <div className="detail-item">
            <span className="detail-label">
              <Mail size={13} /> E-Mail
            </span>
            <a href={`mailto:${court.email}`} className="court-link">
              {court.email}
            </a>
          </div>
        )}
        {court.fax && (
          <div className="detail-item">
            <span className="detail-label">
              <Printer size={13} /> Fax
            </span>
            <span>{court.fax}</span>
          </div>
        )}
        {court.egvp && (
          <div className="detail-item detail-item-wide">
            <span className="detail-label">
              <ShieldCheck size={13} /> EGVP / beA
            </span>
            <span className="court-egvp">{court.egvp}</span>
          </div>
        )}
      </div>
      <div className="court-actions">
        {place?.name && (
          <button
            type="button"
            className="btn btn-primary btn-sm"
            onClick={() =>
              openSearchParams?.({
                city: place.name,
                state: stateName || '',
              })
            }
          >
            <SearchIcon size={15} /> Vereine in {place.name} suchen <ArrowRight size={14} />
          </button>
        )}
      </div>
    </Card>
  )
}

export default function Courts({ meta, openSearchParams }) {
  const [plz, setPlz] = useState('')
  const [ags, setAgs] = useState('')
  const [showAgs, setShowAgs] = useState(false)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState('')
  const [result, setResult] = useState(null)
  const [services, setServices] = useState([])
  const [servicesError, setServicesError] = useState('')

  const loadServices = useCallback(async () => {
    try {
      const res = await api('/api/zufi/services?query=Vereinsregister&limit=10')
      setServices(res.items || [])
      setServicesError('')
    } catch (err) {
      setServicesError(err.message)
    }
  }, [])

  useEffect(() => {
    loadServices()
  }, [loadServices])

  const submit = async (e) => {
    e.preventDefault()
    setError('')
    setResult(null)
    const clean = plz.trim()
    if (!/^\d{5}$/.test(clean)) {
      setError('Bitte eine gültige fünfstellige Postleitzahl eingeben.')
      return
    }
    setLoading(true)
    try {
      const params = new URLSearchParams({ plz: clean })
      if (ags.trim()) params.set('ags', ags.trim())
      const res = await api(`/api/zufi/court?${params.toString()}`)
      setResult(res)
    } catch (err) {
      setError(err.message)
    } finally {
      setLoading(false)
    }
  }

  const states = meta?.states || []
  const bwPlace = result?.places?.find((p) => p.state_name === 'Baden-Württemberg') || result?.places?.[0]
  const placeState = bwPlace?.state_name && states.includes(bwPlace.state_name) ? bwPlace.state_name : ''
  const texts = result?.service?.texts || {}
  const formulare = result?.service?.formulare || []
  const portalUrl = meta?.portal_search_url || 'https://www.handelsregister.de/rp_web/erweitertesuche/welcome.xhtml'

  return (
    <div className="page">
      <div className="page-head">
        <div>
          <h1>Gerichtsfinder</h1>
          <p>Zuständiges Amtsgericht für das Vereinsregister finden – PLZ eingeben, Gericht &amp; Kontakt erhalten.</p>
        </div>
      </div>

      <Card className="search-panel">
        <form onSubmit={submit}>
          <div className="filter-grid court-form">
            <div className="field">
              <label htmlFor="court-plz">
                <MapPin size={13} /> Postleitzahl
              </label>
              <input
                id="court-plz"
                className="input"
                inputMode="numeric"
                autoComplete="postal-code"
                placeholder="z. B. 97941"
                maxLength={5}
                value={plz}
                onChange={(e) => setPlz(e.target.value.replace(/\D/g, '').slice(0, 5))}
              />
            </div>
            <div className="filter-actions">
              <button type="submit" className="btn btn-primary" disabled={loading}>
                {loading ? <Spinner /> : <Landmark size={16} />} Gericht ermitteln
              </button>
              <button
                type="button"
                className="btn btn-ghost btn-sm"
                onClick={() => setShowAgs((v) => !v)}
                aria-expanded={showAgs}
              >
                AGS {showAgs ? 'ausblenden' : 'angeben'}
              </button>
            </div>
          </div>
          {showAgs && (
            <div className="filter-grid court-form">
              <div className="field">
                <label htmlFor="court-ags">Amtlicher Gemeindeschlüssel (AGS, optional)</label>
                <input
                  id="court-ags"
                  className="input"
                  inputMode="numeric"
                  placeholder="z. B. 08128115"
                  maxLength={9}
                  value={ags}
                  onChange={(e) => setAgs(e.target.value.replace(/\D/g, '').slice(0, 9))}
                />
              </div>
            </div>
          )}
        </form>
        <p className="search-hint">
          <Info size={13} /> PLZ → Gemeinde/AGS über die OpenPLZ-API; zuständige Stelle über den
          Zuständigkeitsfinder Baden-Württemberg (service-bw.de, Leistung 78 „Vereinsregister – Einsicht nehmen“).
          Der ZuFi deckt nur Baden-Württemberg ab – für andere Bundesländer führt das Registerportal weiter.
        </p>
      </Card>

      {error && <ErrorBanner message={error} />}

      {loading && (
        <Card>
          <div className="court-loading">
            <Spinner size={20} /> Ermittle zuständiges Gericht …
          </div>
        </Card>
      )}

      {result && (
        <>
          <PlaceLine places={result.places} />

          {result.supported ? (
            <>
              {(result.courts || []).map((court, i) => (
                <CourtCard
                  key={`${court.id || court.name}-${i}`}
                  court={court}
                  place={bwPlace}
                  stateName={placeState}
                  openSearchParams={openSearchParams}
                />
              ))}

              {result.service && (
                <Card className="court-service-card">
                  <div className="section-head-row">
                    <div>
                      <h3>{result.service.name}</h3>
                      <p className="muted small">Leistungsbeschreibung aus dem Serviceportal Baden-Württemberg</p>
                    </div>
                    <a className="btn btn-ghost btn-sm" href={`${meta?.zufi_base || 'https://www.service-bw.de'}/zufi/leistungen/78`} target="_blank" rel="noopener noreferrer">
                      <ExternalLink size={14} /> Auf service-bw.de
                    </a>
                  </div>
                  <div className="court-texts">
                    {texts['preamble'] && <p className="court-preamble">{texts['preamble']}</p>}
                    {texts['zustaendigkeit'] && (
                      <div className="court-text-block">
                        <h4>Zuständigkeit</h4>
                        <p>{texts['zustaendigkeit']}</p>
                      </div>
                    )}
                    {texts['verfahrensablauf'] && (
                      <div className="court-text-block">
                        <h4>Verfahrensablauf</h4>
                        <p>{texts['verfahrensablauf']}</p>
                      </div>
                    )}
                    {texts['kosten'] && (
                      <div className="court-text-block">
                        <h4>Kosten</h4>
                        <p>{texts['kosten']}</p>
                      </div>
                    )}
                    {texts['rechtsgrundlage'] && (
                      <div className="court-text-block">
                        <h4>Rechtsgrundlage</h4>
                        <p>{texts['rechtsgrundlage']}</p>
                      </div>
                    )}
                  </div>
                  {formulare.length > 0 && (
                    <div className="court-formulare">
                      <h4>
                        <FileText size={14} /> Online-Dienste
                      </h4>
                      {formulare.map((f) => (
                        <div className="court-formular" key={`${f.name}-${f.url}`}>
                          <div>
                            <strong>{f.name}</strong>
                            {f.description && <div className="muted small">{f.description}</div>}
                          </div>
                          {f.url && (
                            <a className="btn btn-secondary btn-sm" href={f.url} target="_blank" rel="noopener noreferrer">
                              <ExternalLink size={14} /> Öffnen
                            </a>
                          )}
                        </div>
                      ))}
                    </div>
                  )}
                </Card>
              )}
            </>
          ) : (
            <Card>
              <div className="court-unsupported">
                <AlertTriangle size={22} />
                <div>
                  <h3>{result.reason === 'plz_unknown' ? 'Postleitzahl nicht gefunden' : 'Außerhalb von Baden-Württemberg'}</h3>
                  <p>{result.hint}</p>
                  <div className="court-actions">
                    {bwPlace?.name && (
                      <button
                        type="button"
                        className="btn btn-primary btn-sm"
                        onClick={() =>
                          openSearchParams?.({
                            city: bwPlace.name,
                            state: placeState,
                          })
                        }
                      >
                        <SearchIcon size={15} /> Vereine in {bwPlace.name} suchen <ArrowRight size={14} />
                      </button>
                    )}
                    <a className="btn btn-ghost btn-sm" href={portalUrl} target="_blank" rel="noopener noreferrer">
                      <ExternalLink size={14} /> Zum Registerportal
                    </a>
                  </div>
                </div>
              </div>
            </Card>
          )}
        </>
      )}

      {!result && !loading && !error && (
        <Card className="search-empty-intro">
          <EmptyState
            icon={Landmark}
            title="Welches Gericht ist zuständig?"
            text="Gib die Postleitzahl des Vereinssitzes ein. Für Baden-Württemberg zeigt VereinsRadar das zuständige Amtsgericht mit Anschrift, Telefon, E-Mail und den Leistungstexten. Für alle anderen Bundesländer führt die Suche direkt ins Registerportal."
          >
            <div className="quick-terms">
              {['97941', '68159', '79098', '89073'].map((p) => (
                <button
                  type="button"
                  className="chip-btn"
                  key={p}
                  onClick={() => {
                    setPlz(p)
                  }}
                >
                  <MapPin size={13} /> {p}
                </button>
              ))}
            </div>
          </EmptyState>
        </Card>
      )}

      <Card className="court-services-card">
        <div className="section-head-row">
          <div>
            <h3>Leistungen rund um Vereine</h3>
            <p className="muted small">Aus dem Serviceportal Baden-Württemberg (ZuFi-Suche nach „Vereinsregister“)</p>
          </div>
        </div>
        {servicesError && <p className="muted small">Leistungen konnten nicht geladen werden: {servicesError}</p>}
        {services.length === 0 && !servicesError ? (
          <p className="muted small">Keine Leistungen gefunden.</p>
        ) : (
          <div className="court-service-list">
            {services.map((s) => (
              <a
                className="court-service-row"
                key={s.id}
                href={s.url}
                target="_blank"
                rel="noopener noreferrer"
              >
                <span>
                  <strong>{s.name}</strong>
                  {s.summary && <span className="muted small"> – {s.summary}</span>}
                </span>
                <ExternalLink size={14} />
              </a>
            ))}
          </div>
        )}
      </Card>
    </div>
  )
}
