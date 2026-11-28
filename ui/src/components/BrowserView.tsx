/* The agent's browser, shown live: tab strip, address bar, controls, a loading bar and the page itself.
   The picture is a real screenshot of lunitiAI's Edge window, refreshed a few times a second while it works. */
import { useEffect, useRef, useState, type FormEvent } from 'react'
import { ArrowLeft, ArrowRight, Globe, Lock, MonitorX, RotateCw } from 'lucide-react'
import { api, hostOf, type BrowserState } from '../api'
import { cx } from './ui'

export function BrowserView({ driving, waiting, className }: { driving: boolean; waiting?: boolean; className?: string }) {
  const [state, setState] = useState<BrowserState | null>(null)
  const [src, setSrc] = useState<string | null>(null)
  const [address, setAddress] = useState('')
  const [editing, setEditing] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [busyNav, setBusyNav] = useState(false)
  const frame = useRef(0)

  useEffect(() => {
    let alive = true
    const tick = async () => {
      try {
        const s = await api<BrowserState>('/browser/state')
        if (!alive) return
        setState(s)
        if (s.open) {
          const url = `/api/browser/live?f=${++frame.current}`
          const img = new Image()                 // load off-screen first, so the view never flickers
          img.onload = () => alive && setSrc(url)
          img.src = url
        } else setSrc(null)
      } catch { /* engine restarting: keep the last picture */ }
    }
    tick()
    const t = setInterval(tick, driving ? 800 : 2500)
    return () => { alive = false; clearInterval(t) }
  }, [driving])

  useEffect(() => { if (!editing) setAddress(state?.url && state.url !== 'about:blank' ? state.url : '') }, [state?.url, editing])

  const locked = driving || !!state?.busy
  const nav = async (path: string, json?: unknown) => {
    setError(null); setBusyNav(true)
    try { setState(await api<BrowserState>(path, { method: 'POST', json })) } catch (e: any) { setError(e.message) } finally { setBusyNav(false) }
  }
  const go = (e: FormEvent) => { e.preventDefault(); setEditing(false); if (address.trim()) nav('/browser/open', { url: address.trim() }) }

  const secure = state?.url?.startsWith('https://')
  const status = driving ? { text: 'lunitiAI is using the browser', cls: 'bg-running-fill text-running', pulse: true }
    : waiting ? { text: 'Paused: waiting for you', cls: 'bg-needs-fill text-needs', pulse: false }
    : state?.open ? { text: 'You can look around', cls: 'bg-bg-muted text-text-2', pulse: false } : null

  return (
    <section aria-label="lunitiAI's browser" className={cx('flex min-h-[420px] flex-col overflow-hidden rounded-[18px] bg-bg glow-frame', driving && 'live', className)}>
      {/* tabs */}
      <div className="flex items-end gap-1 overflow-x-auto bg-bg-subtle px-2 pt-2">
        <span aria-hidden className="mb-2.5 ml-1 mr-2 flex gap-1.5">
          <span className="h-2.5 w-2.5 rounded-full bg-line-strong" /><span className="h-2.5 w-2.5 rounded-full bg-line-strong" /><span className="h-2.5 w-2.5 rounded-full bg-line-strong" />
        </span>
        {(state?.tabs?.length ? state.tabs : [{ index: 0, title: state?.open ? 'New tab' : 'Browser closed', url: '', active: true }]).map((t) => (
          <div key={t.index} title={t.url}
            className={cx('flex h-9 min-w-0 max-w-[220px] items-center gap-2 rounded-t-[10px] px-3 text-[12.5px]',
              t.active ? 'bg-bg text-text' : 'text-text-3')}>
            <Globe size={13} aria-hidden className="shrink-0" />
            <span className="truncate">{t.title && t.title !== 'about:blank' ? t.title : hostOf(t.url) || 'New tab'}</span>
          </div>
        ))}
      </div>

      {/* toolbar */}
      <div className="flex items-center gap-1.5 border-b border-line bg-bg px-2.5 py-2">
        {[{ icon: ArrowLeft, label: 'Back', path: '/browser/back' }, { icon: ArrowRight, label: 'Forward', path: '/browser/forward' },
          { icon: RotateCw, label: 'Reload', path: '/browser/reload' }].map(({ icon: Icon, label, path }) => (
          <button key={label} type="button" aria-label={label} title={locked ? 'lunitiAI is using the browser' : label}
            disabled={locked || !state?.open || busyNav} onClick={() => nav(path)}
            className="grid h-8 w-8 place-items-center rounded-full text-text-2 hover:bg-bg-muted hover:text-text disabled:opacity-35 disabled:hover:bg-transparent">
            <Icon size={15} aria-hidden />
          </button>
        ))}
        <form onSubmit={go} className="flex min-w-0 flex-1">
          <label htmlFor="addr" className="sr-only">Web address</label>
          <div className="flex h-8 min-w-0 flex-1 items-center gap-2 rounded-full bg-bg-muted px-3 text-[13px]">
            {secure ? <Lock size={12} aria-hidden className="shrink-0 text-done" /> : <Globe size={12} aria-hidden className="shrink-0 text-text-3" />}
            <input id="addr" value={address} readOnly={locked} placeholder={locked ? '' : 'Type a web address to look around'}
              onFocus={() => setEditing(true)} onBlur={() => setEditing(false)} onChange={(e) => setAddress(e.target.value)}
              className="min-w-0 flex-1 bg-transparent font-mono text-[12.5px] text-text outline-none placeholder:font-sans placeholder:text-text-3" />
          </div>
        </form>
      </div>
      <div aria-hidden className={cx('h-[2px]', (driving || state?.loading || busyNav) ? 'loading-bar bg-transparent' : 'bg-transparent')} />

      {/* the page */}
      <div className="relative flex-1 bg-bg-subtle">
        {src ? (
          <img src={src} alt={`Live view of lunitiAI's browser${state?.title ? `: ${state.title}` : ''}`}
            className="block h-auto w-full select-none" draggable={false} />
        ) : (
          <div className="grid h-full min-h-[360px] place-items-center p-8 text-center">
            <div className="flex max-w-[340px] flex-col items-center gap-3">
              <MonitorX size={26} className="text-text-3" aria-hidden />
              <p className="m-0 text-[14.5px] font-medium">{state?.signin_window_open ? 'The sign-in window is open' : "lunitiAI's browser is closed"}</p>
              <p className="m-0 text-[13.5px] text-text-2">
                {state?.signin_window_open ? 'Sign in there, close that window, then press Continue.'
                  : 'It opens by itself when a task starts. It has its own profile: none of your normal browser’s logins or history.'}
              </p>
            </div>
          </div>
        )}
        {status && (
          <span role="status" className={cx('pill absolute bottom-3 left-3 inline-flex items-center gap-2 px-3 py-1.5 text-[12.5px] font-medium shadow-lg', status.cls)}>
            <span aria-hidden className={cx('h-1.5 w-1.5 rounded-full bg-current', status.pulse && 'animate-pulse')} />{status.text}
          </span>
        )}
      </div>
      {error && <p role="alert" className="m-0 border-t border-problem-line bg-problem-bg px-4 py-2 text-[13px] text-problem">{error}</p>}
    </section>
  )
}
