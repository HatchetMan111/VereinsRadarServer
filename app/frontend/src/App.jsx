import { useCallback, useEffect, useRef, useState } from 'react'
import {
  LayoutDashboard,
  Search as SearchIcon,
  Eye,
  BarChart3,
  History as HistoryIcon,
  Settings as SettingsIcon,
  Landmark,
  Sun,
  Moon,
  LogOut,
  Radar,
  Lock,
  ArrowRight,
  ShieldCheck,
  CheckCircle2,
  AlertTriangle,
  Info,
  Users,
} from 'lucide-react'
import { api } from './api'
import { Spinner } from './components/ui'
import Dashboard from './pages/Dashboard'
import SearchPage from './pages/SearchPage'
import Watchlist from './pages/Watchlist'
import Analytics from './pages/Analytics'
import History from './pages/History'
import Settings from './pages/Settings'
import Courts from './pages/Courts'

const NAV = [
  { id: 'dashboard', label: 'Übersicht', icon: LayoutDashboard },
  { id: 'search', label: 'Suche', icon: SearchIcon },
  { id: 'courts', label: 'Gerichtsfinder', icon: Landmark },
  { id: 'watchlist', label: 'Watchlist', icon: Eye },
  { id: 'analytics', label: 'Auswertung', icon: BarChart3 },
  { id: 'history', label: 'Verlauf', icon: HistoryIcon },
  { id: 'settings', label: 'Einstellungen', icon: SettingsIcon },
]

const PAGE_TITLES = Object.fromEntries(NAV.map((n) => [n.id, n.label]))

function parseHash() {
  const raw = window.location.hash.replace(/^#\/?/, '') || 'dashboard'
  const [pathRaw, qs] = raw.split('?')
  const page = NAV.some((n) => n.id === pathRaw) ? pathRaw : 'dashboard'
  return { page, params: new URLSearchParams(qs || ''), nonce: Date.now() + Math.random() }
}

function LogoMark({ size = 36 }) {
  return (
    <span className="logo-mark" style={{ width: size, height: size }}>
      <Users size={Math.round(size * 0.56)} strokeWidth={2.2} />
    </span>
  )
}

function AuthScreen({ setupRequired, onDone, theme, onToggleTheme }) {
  const [password, setPassword] = useState('')
  const [confirm, setConfirm] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')

  const submit = async (e) => {
    e.preventDefault()
    setError('')
    if (setupRequired) {
      if (password.length < 8) {
        setError('Das Passwort muss mindestens 8 Zeichen lang sein.')
        return
      }
      if (password !== confirm) {
        setError('Die Passwörter stimmen nicht überein.')
        return
      }
    }
    setBusy(true)
    try {
      if (setupRequired) {
        await api('/api/auth/setup', { method: 'POST', body: JSON.stringify({ password }) })
      } else {
        await api('/api/auth/login', { method: 'POST', body: JSON.stringify({ password }) })
      }
      onDone()
    } catch (err) {
      setError(err.message)
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="auth-page">
      <div className="auth-bg" aria-hidden="true" />
      <button type="button" className="icon-btn auth-theme" onClick={onToggleTheme} aria-label="Design wechseln">
        {theme === 'dark' ? <Sun size={18} /> : <Moon size={18} />}
      </button>
      <div className="auth-card">
        <div className="auth-logo">
          <LogoMark size={54} />
          <div>
            <div className="auth-brand">VereinsRadar</div>
            <div className="auth-brand-sub">Vereinsregister-Recherche für Deutschland</div>
          </div>
        </div>
        <h1>{setupRequired ? 'Erste Einrichtung' : 'Anmelden'}</h1>
        <p className="auth-text">
          {setupRequired
            ? 'Lege ein Admin-Passwort für deine VereinsRadar-Instanz fest. Es wird sicher gehasht gespeichert.'
            : 'Bitte melde dich mit dem Admin-Passwort an, um Vereine zu recherchieren und zu beobachten.'}
        </p>
        <form onSubmit={submit} className="auth-form">
          <label className="field-label" htmlFor="auth-password">
            Passwort
          </label>
          <div className="input-icon">
            <Lock size={16} aria-hidden="true" />
            <input
              id="auth-password"
              className="input"
              type="password"
              autoComplete={setupRequired ? 'new-password' : 'current-password'}
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              placeholder={setupRequired ? 'Mindestens 8 Zeichen' : 'Admin-Passwort'}
              required
              autoFocus
            />
          </div>
          {setupRequired && (
            <>
              <label className="field-label" htmlFor="auth-confirm">
                Passwort wiederholen
              </label>
              <div className="input-icon">
                <ShieldCheck size={16} aria-hidden="true" />
                <input
                  id="auth-confirm"
                  className="input"
                  type="password"
                  autoComplete="new-password"
                  value={confirm}
                  onChange={(e) => setConfirm(e.target.value)}
                  placeholder="Passwort erneut eingeben"
                  required
                />
              </div>
            </>
          )}
          {error && (
            <div className="banner banner-error" role="alert">
              <AlertTriangle size={16} />
              <div className="banner-body">{error}</div>
            </div>
          )}
          <button type="submit" className="btn btn-primary btn-block" disabled={busy}>
            {busy ? <Spinner /> : <ArrowRight size={17} />}
            {setupRequired ? 'Einrichtung abschließen' : 'Anmelden'}
          </button>
        </form>
        <p className="auth-foot">
          <Info size={13} /> Datenquelle: gemeinsames Registerportal der Länder (handelsregister.de), Registerart VR.
          Keine Rechtsberatung.
        </p>
      </div>
    </div>
  )
}

export default function App() {
  const [auth, setAuth] = useState({ loading: true, setup_required: false, authenticated: false })
  const [meta, setMeta] = useState(null)
  const [openChanges, setOpenChanges] = useState(0)
  const [route, setRoute] = useState(parseHash)
  const [theme, setTheme] = useState(() => localStorage.getItem('vr-theme') || 'dark')
  const [toast, setToast] = useState(null)
  const toastTimer = useRef(null)
  const dark = theme === 'dark'

  const showToast = useCallback((message, tone = 'info') => {
    setToast({ message, tone, id: Date.now() })
    if (toastTimer.current) clearTimeout(toastTimer.current)
    toastTimer.current = setTimeout(() => setToast(null), 4500)
  }, [])

  const toggleTheme = useCallback(() => {
    setTheme((t) => (t === 'dark' ? 'light' : 'dark'))
  }, [])

  useEffect(() => {
    document.documentElement.dataset.theme = theme
    localStorage.setItem('vr-theme', theme)
  }, [theme])

  useEffect(() => {
    const onHash = () => setRoute(parseHash())
    window.addEventListener('hashchange', onHash)
    return () => window.removeEventListener('hashchange', onHash)
  }, [])

  useEffect(() => {
    const onUnauthorized = () => {
      setAuth({ loading: false, setup_required: false, authenticated: false })
      setMeta(null)
    }
    window.addEventListener('vr-unauthorized', onUnauthorized)
    return () => window.removeEventListener('vr-unauthorized', onUnauthorized)
  }, [])

  useEffect(() => {
    let active = true
    api('/api/auth/status')
      .then((res) => {
        if (active) setAuth({ loading: false, ...res })
      })
      .catch(() => {
        if (active) setAuth({ loading: false, setup_required: false, authenticated: false, offline: true })
      })
    return () => {
      active = false
    }
  }, [])

  const refreshMeta = useCallback(async () => {
    try {
      const [m, ov] = await Promise.all([api('/api/meta'), api('/api/stats/overview?days=7')])
      setMeta(m)
      setOpenChanges(ov.changes_open || 0)
    } catch {
      /* 401 wird global behandelt */
    }
  }, [])

  useEffect(() => {
    if (auth.authenticated) refreshMeta()
  }, [auth.authenticated, refreshMeta])

  const navigate = useCallback((page) => {
    const target = NAV.some((n) => n.id === page) ? page : 'dashboard'
    window.location.hash = `#/${target}`
    setRoute({ page: target, params: new URLSearchParams(), nonce: Date.now() + Math.random() })
  }, [])

  const openSearch = useCallback((q) => {
    const params = new URLSearchParams()
    if (q) params.set('q', q)
    window.location.hash = `#/search?${params.toString()}`
    setRoute({ page: 'search', params, nonce: Date.now() + Math.random() })
  }, [])

  const openSearchParams = useCallback((searchParams) => {
    const params = new URLSearchParams()
    for (const [key, value] of Object.entries(searchParams || {})) {
      if (value === '' || value === null || value === undefined || value === false) continue
      params.set(key, value === true ? 'true' : String(value))
    }
    const qs = params.toString()
    window.location.hash = `#/search${qs ? `?${qs}` : ''}`
    setRoute({ page: 'search', params, nonce: Date.now() + Math.random() })
  }, [])

  const logout = async () => {
    try {
      await api('/api/auth/logout', { method: 'POST' })
    } catch {
      /* egal */
    }
    setAuth({ loading: false, setup_required: false, authenticated: false })
    setMeta(null)
    setRoute({ page: 'dashboard', params: new URLSearchParams(), nonce: Date.now() })
  }

  if (auth.loading) {
    return (
      <div className="app-loading">
        <LogoMark size={56} />
        <Spinner size={20} />
      </div>
    )
  }

  if (!auth.authenticated) {
    return (
      <>
        <AuthScreen
          setupRequired={auth.setup_required}
          onDone={() => setAuth({ loading: false, setup_required: false, authenticated: true })}
          theme={theme}
          onToggleTheme={toggleTheme}
        />
        {toast && <Toast toast={toast} />}
      </>
    )
  }

  if (!meta) {
    return (
      <div className="app-loading">
        <LogoMark size={56} />
        <Spinner size={20} />
        <span className="muted">Lade VereinsRadar …</span>
      </div>
    )
  }

  const quota = meta.quota || { used: 0, limit: 20, remaining: 20 }
  const quotaTone = quota.remaining === 0 ? 'red' : quota.remaining <= quota.limit * 0.25 ? 'amber' : 'green'
  const pageProps = { meta, refreshMeta, navigate, openSearch, openSearchParams, toast: showToast, dark }
  const currentPage = NAV.find((n) => n.id === route.page)

  return (
    <div className="app-shell">
      <aside className="sidebar">
        <div className="brand">
          <LogoMark size={38} />
          <div>
            <div className="brand-name">VereinsRadar</div>
            <div className="brand-sub">Vereinsregister-Cockpit</div>
          </div>
        </div>
        <nav className="side-nav" aria-label="Hauptnavigation">
          {NAV.map((item) => {
            const Icon = item.icon
            const active = route.page === item.id
            return (
              <button
                key={item.id}
                type="button"
                className={`nav-item ${active ? 'active' : ''}`}
                onClick={() => navigate(item.id)}
                aria-current={active ? 'page' : undefined}
              >
                <Icon size={18} />
                <span>{item.label}</span>
                {item.id === 'watchlist' && openChanges > 0 && <span className="nav-badge">{openChanges}</span>}
              </button>
            )
          })}
        </nav>
        <div className="sidebar-foot">
          <div className="quota-mini">
            <div className="quota-mini-head">
              <span>Portal-Kontingent</span>
              <strong>
                {quota.remaining}/{quota.limit} frei
              </strong>
            </div>
            <div className="quota-bar">
              <span
                className={`quota-bar-fill tone-${quotaTone}`}
                style={{ width: `${Math.min(100, (quota.used / Math.max(1, quota.limit)) * 100)}%` }}
              />
            </div>
            <span className="quota-mini-sub">{quota.used} Live-Suchen in der letzten Stunde</span>
          </div>
          <div className="sidebar-actions">
            <button type="button" className="btn btn-ghost btn-sm" onClick={toggleTheme}>
              {dark ? <Sun size={16} /> : <Moon size={16} />} Design
            </button>
            <button type="button" className="btn btn-ghost btn-sm" onClick={logout}>
              <LogOut size={16} /> Abmelden
            </button>
          </div>
        </div>
      </aside>

      <div className="main-wrap">
        <header className="topbar">
          <div className="topbar-left">
            <span className="mobile-brand">
              <LogoMark size={32} />
              <span>VereinsRadar</span>
            </span>
            <span className="topbar-title">{currentPage?.label}</span>
          </div>
          <div className="topbar-actions">
            <span className={`quota-pill tone-${quotaTone}`} title="Portal-Kontingent der letzten Stunde">
              <span className="dot" /> {quota.used}/{quota.limit}
            </span>
            <button type="button" className="icon-btn" onClick={toggleTheme} aria-label="Design wechseln">
              {dark ? <Sun size={18} /> : <Moon size={18} />}
            </button>
            <button type="button" className="icon-btn" onClick={logout} aria-label="Abmelden" title="Abmelden">
              <LogOut size={18} />
            </button>
          </div>
        </header>

        <main className="content">
          {route.page === 'dashboard' && <Dashboard {...pageProps} />}
          {route.page === 'search' && (
            <SearchPage {...pageProps} routeParams={route.params} routeNonce={route.nonce} />
          )}
          {route.page === 'courts' && <Courts {...pageProps} />}
          {route.page === 'watchlist' && <Watchlist {...pageProps} />}
          {route.page === 'analytics' && <Analytics {...pageProps} />}
          {route.page === 'history' && <History {...pageProps} />}
          {route.page === 'settings' && <Settings {...pageProps} />}
        </main>
      </div>

      <nav className="bottom-nav" aria-label="Mobile Navigation">
        {NAV.filter((n) => ['dashboard', 'search', 'courts', 'watchlist', 'settings'].includes(n.id)).map((item) => {
          const Icon = item.icon
          const active = route.page === item.id
          return (
            <button
              key={item.id}
              type="button"
              className={`bottom-item ${active ? 'active' : ''}`}
              onClick={() => navigate(item.id)}
              aria-current={active ? 'page' : undefined}
            >
              <span className="bottom-icon">
                <Icon size={20} />
                {item.id === 'watchlist' && openChanges > 0 && <span className="nav-badge dot-badge">{openChanges}</span>}
              </span>
              <span>{item.label === 'Einstellungen' ? 'Mehr' : item.label === 'Gerichtsfinder' ? 'Gerichte' : item.label}</span>
            </button>
          )
        })}
      </nav>

      {toast && <Toast toast={toast} />}
    </div>
  )
}

function Toast({ toast }) {
  const Icon = toast.tone === 'success' ? CheckCircle2 : toast.tone === 'error' || toast.tone === 'warning' ? AlertTriangle : Info
  return (
    <div className={`toast toast-${toast.tone}`} role="status" key={toast.id}>
      <Icon size={17} />
      <span>{toast.message}</span>
    </div>
  )
}
