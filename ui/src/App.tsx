import { createContext, useCallback, useContext, useEffect, useState } from 'react'
import { NavLink, Route, Routes, useLocation } from 'react-router-dom'
import { Activity as ActivityIcon, History, LayoutGrid, ShieldCheck, Sparkles, Square, Zap } from 'lucide-react'
import { api, plural } from './api'
import { Button, Logo, cx } from './components/ui'
import Home from './pages/Home'
import AgentPage from './pages/Agent'
import Tasks from './pages/Tasks'
import Automations from './pages/Automations'
import AutomationPage from './pages/Automation'
import RunPage from './pages/Run'
import ActivityPage from './pages/Activity'
import AICallPage from './pages/AICall'
import Access from './pages/Access'

interface Health { status: string; provider: string; key_configured: boolean; paused: boolean }
interface Ctx {
  health: Health | null; offline: boolean; needsYou: number; running: number; paused: boolean
  refresh: () => void; tick: number; applyTheme: (t: string) => void; stopEverything: () => Promise<void>; resume: () => Promise<void>
}
const AppCtx = createContext<Ctx>({} as Ctx)
export const useApp = () => useContext(AppCtx)

const NAV = [
  { to: '/', label: 'Agent', icon: Sparkles },
  { to: '/tasks', label: 'Tasks', icon: History },
  { to: '/overview', label: 'Overview', icon: LayoutGrid },
  { to: '/automations', label: 'Automations', icon: Zap },
  { to: '/activity', label: 'Activity', icon: ActivityIcon },
  { to: '/access', label: 'Access & settings', icon: ShieldCheck },
]

export default function App() {
  const [health, setHealth] = useState<Health | null>(null)
  const [offline, setOffline] = useState(false)
  const [needsYou, setNeedsYou] = useState(0)
  const [running, setRunning] = useState(0)
  const [tick, setTick] = useState(0)
  const [stopping, setStopping] = useState(false)
  const loc = useLocation()
  const refresh = useCallback(() => setTick((t) => t + 1), [])

  const applyTheme = useCallback((t: string) => { document.documentElement.classList.toggle('dark', t === 'dark') }, [])
  const poll = useCallback(async () => {
    try {
      const [h, home] = await Promise.all([api<Health>('/health'), api<any>('/home')])
      setHealth(h); setNeedsYou(home.needs_you.length); setRunning(home.running.length); setOffline(false)
    } catch { setOffline(true) }
  }, [])

  useEffect(() => { api('/settings').then((s) => applyTheme(s.theme)).catch(() => {}) }, [applyTheme])
  useEffect(() => { const t = setInterval(poll, running ? 2_000 : 8_000); return () => clearInterval(t) }, [poll, running])
  useEffect(() => { poll() }, [loc.pathname, tick, poll])
  useEffect(() => {
    if (!loc.hash) { window.scrollTo(0, 0); return }
    const t = setTimeout(() => document.getElementById(loc.hash.slice(1))?.scrollIntoView({ block: 'start' }), 120)
    return () => clearTimeout(t)
  }, [loc.pathname, loc.hash])

  const stopEverything = async () => {
    setStopping(true)
    try { await api('/stop-everything', { method: 'POST' }) } finally { setStopping(false); refresh() }
  }
  const resume = async () => { await api('/resume', { method: 'POST' }); refresh() }
  const paused = !!health?.paused

  const connection = offline ? { dot: 'bg-problem', text: "lunitiAI's engine isn't running" }
    : !health ? { dot: 'bg-text-3', text: 'Connecting…' }
    : !health.key_configured ? { dot: 'bg-needs', text: 'AI not connected yet' }
    : { dot: 'bg-done', text: `AI connected · ${health.provider}` }

  return (
    <AppCtx.Provider value={{ health, offline, needsYou, running, paused, refresh, tick, applyTheme, stopEverything, resume }}>
      <div className="flex min-h-full flex-col sm:flex-row">
        <aside className="flex shrink-0 flex-col gap-6 marble border-b border-line px-4 py-5 sm:sticky sm:top-0 sm:h-screen sm:w-[232px] sm:gap-8 sm:border-b-0 sm:border-r sm:px-5 sm:py-7">
          <NavLink to="/" className="flex items-center gap-2.5 px-2 text-text no-underline hover:text-text hover:no-underline">
            <Logo size={26} />
            <span className="text-[17px] font-extrabold tracking-[-0.03em]">luniti<span className="serif-accent font-normal">AI</span></span>
          </NavLink>
          <nav aria-label="Main" className="flex flex-row flex-wrap gap-0.5 sm:flex-col">
            {NAV.map(({ to, label, icon: Icon }) => (
              <NavLink key={to} to={to} end={to === '/'}
                className={({ isActive }) => (isActive = isActive || (to === '/' && loc.pathname.startsWith('/agent/')), cx('flex items-center gap-2.5 rounded-lg px-2.5 py-2 text-[14.5px] no-underline hover:no-underline',
                  isActive ? 'bg-bg font-medium text-text shadow-[var(--shadow-soft)] ring-1 ring-line hover:text-text' : 'text-text-2 hover:bg-bg/70 hover:text-text'))}>
                <Icon size={17} strokeWidth={1.8} aria-hidden />
                {label}
                {to === '/overview' && needsYou > 0 && (
                  <span className="ml-auto rounded-md bg-needs-bg px-1.5 font-mono text-[12px] font-medium text-needs ring-1 ring-needs-line" aria-label={`${needsYou} waiting for you`}>{needsYou}</span>
                )}
              </NavLink>
            ))}
          </nav>

          <div className="flex flex-col gap-2.5 sm:mt-auto">
            {paused ? (
              <div className="flex flex-col gap-2 rounded-[12px] border border-needs-line bg-needs-bg p-3">
                <p className="m-0 text-[13px] font-medium text-needs">lunitiAI is paused</p>
                <p className="m-0 text-[12.5px] text-text-2">Nothing starts on its own until you resume.</p>
                <Button size="sm" variant="secondary" onClick={resume}>Resume</Button>
              </div>
            ) : running > 0 && (
              <p role="status" className="m-0 flex items-center gap-2 px-2 text-[13px] text-running">
                <span aria-hidden className="h-[7px] w-[7px] animate-pulse rounded-full bg-running" />{plural(running, 'automation')} running
              </p>
            )}
            {!paused && (<>
              <Button variant="danger" icon={Square} loading={stopping} onClick={stopEverything} aria-describedby="stop-help">Stop everything</Button>
              <p id="stop-help" className="m-0 -mt-1 px-1 text-[12px] leading-snug text-text-3">Stops anything running and pauses automations until you resume.</p>
            </>)}
            <NavLink to="/access" className="hidden items-center gap-2 rounded-lg px-2.5 py-2 text-[13px] text-text-2 no-underline hover:bg-bg-muted hover:text-text hover:no-underline sm:flex">
              <span aria-hidden className={cx('h-2 w-2 rounded-full', connection.dot)} />{connection.text}
            </NavLink>
          </div>
        </aside>

        <main className="min-w-0 flex-1 px-5 pb-20 pt-8 sm:px-10 sm:pt-12">
          <Routes>
            <Route path="/" element={<AgentPage />} />
            <Route path="/agent/:id" element={<AgentPage />} />
            <Route path="/tasks" element={<Tasks />} />
            <Route path="/overview" element={<Home />} />
            <Route path="/automations" element={<Automations />} />
            <Route path="/automations/:id" element={<AutomationPage />} />
            <Route path="/runs/:id" element={<RunPage />} />
            <Route path="/activity" element={<ActivityPage />} />
            <Route path="/activity/ai/:id" element={<AICallPage />} />
            <Route path="/access" element={<Access />} />
            <Route path="*" element={<p className="text-text-2">This page doesn't exist.</p>} />
          </Routes>
        </main>
      </div>
    </AppCtx.Provider>
  )
}
