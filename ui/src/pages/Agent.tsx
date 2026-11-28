/* The browser agent: "What would you like me to do?" -> understanding -> plan (you approve) -> live browser ->
   approvals / sign-in pauses -> report with evidence. */
import { useEffect, useMemo, useRef, useState, type FormEvent, type ReactNode } from 'react'
import { Link, useNavigate, useParams } from 'react-router-dom'
import {
  AlertTriangle, ArrowRight, ArrowUp, Check, CheckCircle2, ExternalLink, Eye, FileText, Globe, Hand, KeyRound,
  ListChecks, Loader2, MessageCircleQuestion, MousePointerClick, PenLine, Search, ShieldCheck, Sparkles, Square, XCircle,
} from 'lucide-react'
import {
  ACTIVE_TASK, TASK_STATUS, api, fmtTime, hostOf, screenshotUrl, timeAgo,
  type AgentStep, type AgentTask, type Pending, type TaskSummary,
} from '../api'
import { useApp } from '../App'
import { BrowserView } from '../components/BrowserView'
import { Button, Notice, Quote, StatusText, cx, inputCls } from '../components/ui'

const EXAMPLES = [
  'Open Google Docs and create a beginner-friendly research paper about quantum physics.',
  'Find five good beginner resources about general relativity, compare them, and create a Google Doc summarising what you found.',
  'Go to wikipedia.org, find the James Webb Space Telescope article and tell me when it launched and what it studies.',
]

export default function AgentPage() {
  const { id } = useParams()
  return id ? <Workspace id={id} key={id} /> : <Composer />
}

/* ================================================================ the start screen */
function Composer() {
  const nav = useNavigate()
  const { health } = useApp()
  const [text, setText] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [recent, setRecent] = useState<TaskSummary[]>([])
  const box = useRef<HTMLTextAreaElement>(null)

  useEffect(() => { api<TaskSummary[]>('/agent/tasks?limit=4').then(setRecent).catch(() => {}) }, [])

  const start = async (e?: FormEvent) => {
    e?.preventDefault()
    if (text.trim().length < 3) { box.current?.focus(); return }
    setBusy(true); setError(null)
    try {
      const t = await api<AgentTask>('/agent/tasks', { method: 'POST', json: { instruction: text.trim() } })
      nav(`/agent/${t.id}`)
    } catch (err: any) { setError(err.message); setBusy(false) }
  }

  return (
    <div className="mx-auto flex max-w-[860px] flex-col gap-10 pt-4 sm:pt-12">
      <div className="rise flex flex-col gap-5">
        <p className="eyebrow m-0 flex items-center gap-2"><span aria-hidden className="h-1.5 w-1.5 animate-pulse rounded-full bg-done" />Browser agent · works in its own browser</p>
        <h1 className="display m-0 text-[44px] sm:text-[68px]">What would you like me <span className="serif-accent font-normal">to do?</span></h1>
        <p className="m-0 max-w-[600px] text-[16.5px] text-text-2">
          Describe a task in your own words. I’ll explain what I understood, show you a plan, and only start when you say so.
          You can watch every step and stop me at any time.
        </p>
      </div>

      {health && !health.key_configured && (
        <Notice tone="needs" title="Connect an AI service first"
          action={<Link to="/access" className="text-[14px] font-medium">Open Settings →</Link>}>
          lunitiAI uses your own AI key (bring your own key). It stays on this computer in Windows Credential Manager.
        </Notice>
      )}

      <form onSubmit={start} className="rise flex flex-col gap-3" style={{ animationDelay: '80ms' }}>
        <label htmlFor="task" className="sr-only">Your task</label>
        <div className="glow-frame relative rounded-[22px] bg-bg p-2 focus-within:shadow-[0_0_0_1px_var(--focus),0_30px_90px_-40px_var(--glow)]">
          <textarea id="task" ref={box} value={text} onChange={(e) => setText(e.target.value)} rows={3} maxLength={4000}
            onKeyDown={(e) => { if (e.key === 'Enter' && (e.ctrlKey || e.metaKey)) start() }}
            placeholder="e.g. Find three beginner guides to black holes and write me a short Google Doc comparing them"
            className="block w-full resize-none rounded-[16px] bg-transparent px-4 pb-14 pt-4 text-[17px] leading-relaxed text-text outline-none placeholder:text-text-3" />
          <div className="absolute inset-x-4 bottom-3.5 flex items-center gap-3">
            <span className="hidden text-[12.5px] text-text-3 sm:inline">Ctrl + Enter to start</span>
            <button type="submit" disabled={busy || text.trim().length < 3}
              className="pill ml-auto inline-flex h-10 items-center gap-2 bg-accent px-4 text-[14.5px] font-semibold text-on-accent transition hover:bg-accent-hover disabled:opacity-40">
              {busy ? <Loader2 size={16} className="animate-spin" aria-hidden /> : <ArrowUp size={16} aria-hidden />}Plan it
            </button>
          </div>
        </div>
        {error && <p role="alert" className="m-0 text-[14px] text-problem">{error}</p>}
        <div className="flex flex-wrap gap-2">
          {EXAMPLES.map((ex) => (
            <button key={ex} type="button" onClick={() => { setText(ex); box.current?.focus() }}
              className="pill max-w-full truncate border border-line bg-bg-subtle px-3.5 py-1.5 text-left text-[13px] text-text-2 hover:border-line-strong hover:text-text">
              {ex}
            </button>
          ))}
        </div>
      </form>

      <ul className="rise m-0 grid list-none gap-3 p-0 sm:grid-cols-3" style={{ animationDelay: '160ms' }}>
        {[{ icon: ListChecks, title: 'Plans first', text: 'You see and approve the plan before anything happens.' },
          { icon: Hand, title: 'Asks before it matters', text: 'Sending, posting, buying or deleting always waits for your yes.' },
          { icon: KeyRound, title: 'You sign in yourself', text: 'It pauses at sign-in pages. It never sees or types passwords.' }].map(({ icon: Icon, title, text }) => (
          <li key={title} className="flex flex-col gap-1.5 rounded-[16px] border border-line bg-bg/60 p-4">
            <Icon size={17} className="text-done" aria-hidden />
            <p className="m-0 text-[14.5px] font-semibold">{title}</p>
            <p className="m-0 text-[13.5px] text-text-2">{text}</p>
          </li>
        ))}
      </ul>

      {recent.length > 0 && (
        <section className="flex flex-col gap-3">
          <div className="flex items-center justify-between">
            <h2 className="eyebrow m-0">Recent tasks</h2>
            <Link to="/tasks" className="text-[13.5px]">All tasks →</Link>
          </div>
          <ul className="m-0 flex list-none flex-col gap-2 p-0">
            {recent.map((t) => <TaskRow key={t.id} t={t} />)}
          </ul>
        </section>
      )}
    </div>
  )
}

export function TaskRow({ t }: { t: TaskSummary }) {
  const st = TASK_STATUS[t.status]
  return (
    <li>
      <Link to={`/agent/${t.id}`} className="flex items-center gap-4 rounded-[14px] border border-line bg-bg px-4 py-3 text-text no-underline hover:border-line-strong hover:no-underline">
        {t.last_screenshot
          ? <img src={screenshotUrl(t.last_screenshot)} alt="" className="hidden h-12 w-20 shrink-0 rounded-md border border-line object-cover object-top sm:block" />
          : <span aria-hidden className="hidden h-12 w-20 shrink-0 place-items-center rounded-md border border-line bg-bg-subtle sm:grid"><Globe size={16} className="text-text-3" /></span>}
        <span className="flex min-w-0 flex-1 flex-col gap-0.5">
          <span className="truncate text-[14.5px] font-medium">{t.instruction}</span>
          <span className="truncate text-[13px] text-text-3">{t.report?.summary || t.understanding || '—'}</span>
        </span>
        <span className="hidden text-[12.5px] text-text-3 md:inline">{timeAgo(t.created_at)}</span>
        <StatusText tone={st.tone} pulse={t.status === 'running' || t.status === 'planning'}>{st.label}</StatusText>
      </Link>
    </li>
  )
}

/* ================================================================ the workspace */
function Workspace({ id }: { id: string }) {
  const [task, setTask] = useState<AgentTask | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [stopping, setStopping] = useState(false)
  const { refresh } = useApp()

  const load = async () => {
    try { setTask(await api<AgentTask>(`/agent/tasks/${id}`)); setError(null) } catch (e: any) { setError(e.message) }
  }
  useEffect(() => { load() }, [id])
  const active = task ? ACTIVE_TASK.includes(task.status) : true
  useEffect(() => {
    if (!active) return
    const t = setInterval(load, task?.status === 'running' || task?.status === 'planning' ? 900 : 2500)
    return () => clearInterval(t)
  }, [active, task?.status])

  const act = async (path: string, json?: unknown) => {
    const t = await api<AgentTask>(`/agent/tasks/${id}/${path}`, { method: 'POST', json: json ?? {} })
    setTask(t); refresh()
  }
  const stop = async () => { setStopping(true); try { await act('stop') } finally { setStopping(false) } }

  if (!task) return error ? <Notice tone="problem" title="Couldn't open this task">{error}</Notice>
    : <p className="flex items-center gap-2 text-text-2"><Loader2 size={15} className="animate-spin" />Opening…</p>

  const st = TASK_STATUS[task.status]
  const driving = task.status === 'running'

  return (
    <div className="flex flex-col gap-6">
      <header className="flex flex-wrap items-center gap-x-4 gap-y-3">
        <Link to="/" className="text-[13.5px] text-text-2 hover:text-text">← New task</Link>
        <StatusText tone={st.tone} pulse={driving || task.status === 'planning'}>{st.label}</StatusText>
        <span className="text-[12.5px] text-text-3">{task.steps.filter((s) => s.kind === 'action').length} actions · {task.ai_calls} AI calls</span>
        {active && (
          <Button variant="danger" size="sm" icon={Square} loading={stopping} onClick={stop} className="pill ml-auto">Stop</Button>
        )}
      </header>

      <div className="grid items-start gap-6 xl:grid-cols-[minmax(360px,440px)_minmax(0,1fr)]">
        <Flow task={task} act={act} />
        <div className="flex flex-col gap-3 xl:sticky xl:top-6">
          <BrowserView driving={driving} waiting={task.status === 'waiting_for_you'} />
          <p className="m-0 px-1 text-[12.5px] text-text-3">
            This is a live picture of lunitiAI’s own Edge window. Screenshots stay on this computer.
          </p>
        </div>
      </div>
    </div>
  )
}

/* ---------------------------------------------------------------- the left column: Agent Flow */
function Flow({ task, act }: { task: AgentTask; act: (path: string, json?: unknown) => Promise<void> }) {
  const done = task.status === 'completed'
  const progress = done ? task.plan.length + 1 : task.plan_progress || (task.status === 'running' ? 1 : 0)
  return (
    <div className="flex min-w-0 flex-col gap-4">
      <Card label="You asked">
        <p className="m-0 text-[16px] font-medium leading-snug">{task.instruction}</p>
      </Card>

      <Card label="What I understood" icon={Sparkles}>
        {task.understanding
          ? <p className="m-0 text-[14.5px] text-text-2">{task.understanding}</p>
          : <p className="shimmer m-0 text-[14.5px] font-medium">Reading your request and thinking it through…</p>}
      </Card>

      {task.plan.length > 0 && (
        <Card label="Plan" icon={ListChecks}>
          <ol className="m-0 flex list-none flex-col gap-2 p-0">
            {task.plan.map((p, i) => {
              const n = i + 1
              const state = n < progress ? 'done' : n === progress && task.status !== 'awaiting_approval' ? 'now' : 'todo'
              return (
                <li key={i} className="flex items-start gap-3 text-[14px]">
                  <span aria-hidden className={cx('mt-0.5 grid h-5 w-5 shrink-0 place-items-center rounded-full text-[11px] font-semibold',
                    state === 'done' ? 'bg-done text-[var(--page)]' : state === 'now' ? 'bg-running-fill text-running ring-1 ring-running' : 'bg-bg-muted text-text-3')}>
                    {state === 'done' ? <Check size={12} strokeWidth={3} /> : n}
                  </span>
                  <span className={cx(state === 'done' ? 'text-text-2' : state === 'now' ? 'font-medium text-text' : 'text-text-2')}>
                    {p}{state === 'now' && <span className="sr-only"> (working on this now)</span>}
                  </span>
                </li>
              )
            })}
          </ol>
        </Card>
      )}

      {task.pending && <PendingCard task={task} pending={task.pending} act={act} />}
      {task.report && <ReportCard task={task} />}
      <Timeline steps={task.steps} working={task.status === 'running'} />
      {task.notes.length > 0 && (
        <Card label={`Notes I saved (${task.notes.length})`} icon={PenLine}>
          <ul className="m-0 flex flex-col gap-2 pl-4 text-[13.5px] text-text-2">
            {task.notes.map((n, i) => <li key={i} className="break-words"><Linkify text={n} /></li>)}
          </ul>
        </Card>
      )}
    </div>
  )
}

function Card({ label, icon: Icon, children, tone, className }: { label: string; icon?: any; children: ReactNode; tone?: 'needs' | 'done' | 'problem'; className?: string }) {
  return (
    <section className={cx('rise flex flex-col gap-3 rounded-[18px] border p-5', tone === 'needs' ? 'border-needs-line bg-needs-bg'
      : tone === 'done' ? 'border-done-fill bg-done-bg' : tone === 'problem' ? 'border-problem-line bg-problem-bg' : 'border-line bg-bg', className)}>
      <h2 className={cx('eyebrow m-0 flex items-center gap-2', tone === 'needs' && '!text-needs', tone === 'done' && '!text-done', tone === 'problem' && '!text-problem')}>
        {Icon && <Icon size={13} aria-hidden />}{label}
      </h2>
      {children}
    </section>
  )
}

/* ---------------------------------------------------------------- what lunitiAI is waiting for */
function PendingCard({ pending, act }: { task: AgentTask; pending: Pending; act: (p: string, j?: unknown) => Promise<void> }) {
  const [busy, setBusy] = useState<string | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [note, setNote] = useState('')
  const [changing, setChanging] = useState(false)
  const run = async (key: string, path: string, json?: unknown) => {
    setBusy(key); setError(null)
    try { await act(path, json) } catch (e: any) { setError(e.message) } finally { setBusy(null) }
  }
  const err = error && <p role="alert" className="m-0 text-[13.5px] text-problem">{error}</p>

  if (pending.kind === 'plan') return (
    <Card label="Your OK to start" icon={ShieldCheck} tone="needs">
      <p className="m-0 text-[15px] font-medium">Shall I go ahead with this plan?</p>
      <ul className="m-0 flex flex-col gap-1.5 pl-0 text-[13.5px] text-text-2" style={{ listStyle: 'none' }}>
        {pending.sites.length > 0 && <li><Globe size={13} className="mr-1.5 inline" aria-hidden />Websites: {pending.sites.join(', ')}</li>}
        {pending.needs_signin.length > 0 && <li><KeyRound size={13} className="mr-1.5 inline" aria-hidden />You’ll sign in yourself to: {pending.needs_signin.join(', ')}</li>}
        {pending.needs_ok.length > 0 && <li><Hand size={13} className="mr-1.5 inline" aria-hidden />I’ll ask you again before: {pending.needs_ok.join('; ')}</li>}
      </ul>
      {changing ? (
        <div className="flex flex-col gap-2">
          <label htmlFor="change" className="text-[13.5px] font-medium">What should I change?</label>
          <textarea id="change" rows={2} value={note} onChange={(e) => setNote(e.target.value)} className={inputCls} placeholder="e.g. Use only university or museum websites" />
          <div className="flex flex-wrap gap-2">
            <Button variant="primary" size="sm" className="pill" disabled={!note.trim()} loading={busy === 'change'} onClick={() => run('change', 'decline', { note })}>Update the plan</Button>
            <Button variant="ghost" size="sm" onClick={() => setChanging(false)}>Never mind</Button>
          </div>
        </div>
      ) : (
        <div className="flex flex-wrap gap-2">
          <Button variant="primary" className="pill" icon={ArrowRight} loading={busy === 'go'} onClick={() => run('go', 'approve')}>Start</Button>
          <Button variant="secondary" className="pill" onClick={() => setChanging(true)}>Change the plan</Button>
          <Button variant="ghost" loading={busy === 'no'} onClick={() => run('no', 'decline', {})}>Cancel</Button>
        </div>
      )}
      {err}
    </Card>
  )

  if (pending.kind === 'action') return (
    <Card label="Needs your OK" icon={Hand} tone="needs">
      <p className="m-0 text-[15.5px] font-semibold">{pending.title}?</p>
      <p className="m-0 text-[13.5px] text-text-2">{pending.reason}</p>
      {pending.preview && <Quote className="max-h-[280px] overflow-auto text-[13.5px]">{pending.preview}</Quote>}
      {pending.screenshot && <Shot name={pending.screenshot} alt="The page at the moment lunitiAI asked" />}
      <label htmlFor="why" className="sr-only">Optional note for lunitiAI</label>
      <input id="why" value={note} onChange={(e) => setNote(e.target.value)} className={inputCls} placeholder="Optional: tell lunitiAI why, or what to do instead" />
      <div className="flex flex-wrap gap-2">
        <Button variant="primary" className="pill" icon={Check} loading={busy === 'yes'} onClick={() => run('yes', 'approve')}>Yes, do it</Button>
        <Button variant="secondary" className="pill" icon={XCircle} loading={busy === 'no'} onClick={() => run('no', 'decline', { note })}>No</Button>
      </div>
      {err}
    </Card>
  )

  if (pending.kind === 'signin' || pending.kind === 'captcha') return (
    <Card label={pending.kind === 'captcha' ? 'A website check for you' : 'Please sign in'} icon={KeyRound} tone="needs">
      <p className="m-0 text-[15px] font-medium">
        {pending.kind === 'captcha' ? `${pending.site} wants to check you’re a person.` : `${pending.site} needs you to sign in.`}
      </p>
      <ol className="m-0 flex flex-col gap-1 pl-5 text-[13.5px] text-text-2">
        <li>Press <b>Open sign-in window</b>: a normal Edge window opens, on lunitiAI’s own profile.</li>
        <li>{pending.kind === 'captcha' ? 'Complete the check there yourself.' : 'Sign in there yourself. lunitiAI can’t see that window or your password.'}</li>
        <li>Close that window, then press <b>Continue</b>.</li>
      </ol>
      <div className="flex flex-wrap gap-2">
        <Button variant={pending.window_open ? 'secondary' : 'primary'} className="pill" icon={ExternalLink} loading={busy === 'win'} onClick={() => run('win', 'signin-window')}>
          {pending.window_open ? 'Open it again' : 'Open sign-in window'}
        </Button>
        <Button variant={pending.window_open ? 'primary' : 'secondary'} className="pill" icon={ArrowRight} loading={busy === 'done'} onClick={() => run('done', 'signed-in')}>Continue</Button>
      </div>
      <p className="m-0 text-[12.5px] text-text-3">Your sign-in is remembered in lunitiAI’s browser profile for next time. lunitiAI never stores your password.</p>
      {err}
    </Card>
  )

  if (pending.kind === 'retry') return (
    <Card label={pending.reason === 'restart' ? 'Paused' : 'The AI service is busy'} icon={AlertTriangle} tone="needs">
      <p className="m-0 text-[15px] font-medium">
        {pending.reason === 'restart'
          ? 'lunitiAI was closed while this task was running, so it paused.'
          : 'The AI service isn’t answering right now, so lunitiAI paused.'}
      </p>
      <p className="m-0 text-[13.5px] text-text-2">
        {pending.reason === 'restart'
          ? 'Everything done so far is kept. Press Try again to carry on, or stop the task.'
          : 'Everything done so far is kept. Free AI services are sometimes busy for a minute or two. Try again shortly, or stop the task.'}
      </p>
      <div className="flex gap-2">
        <Button variant="primary" className="pill" icon={ArrowRight} loading={busy === 'retry'} onClick={() => run('retry', 'answer', { text: 'Try again' })}>Try again</Button>
      </div>
      {err}
    </Card>
  )

  if (pending.kind !== 'question') return null
  return (
    <Card label="A question for you" icon={MessageCircleQuestion} tone="needs">
      <p className="m-0 text-[15px] font-medium">{pending.question}</p>
      <label htmlFor="answer" className="sr-only">Your answer</label>
      <textarea id="answer" rows={2} value={note} onChange={(e) => setNote(e.target.value)} className={inputCls} placeholder="Your answer" />
      <div className="flex gap-2">
        <Button variant="primary" className="pill" disabled={!note.trim()} loading={busy === 'ans'} onClick={() => run('ans', 'answer', { text: note })}>Send answer</Button>
      </div>
      {err}
    </Card>
  )
}

/* ---------------------------------------------------------------- the result */
function ReportCard({ task }: { task: AgentTask }) {
  const r = task.report!
  const tone = task.status === 'completed' ? 'done' : task.status === 'failed' ? 'problem' : undefined
  return (
    <Card label={task.status === 'completed' ? 'Result' : task.status === 'failed' ? 'What went wrong' : 'Stopped'}
      icon={task.status === 'completed' ? CheckCircle2 : task.status === 'failed' ? AlertTriangle : Square} tone={tone}>
      <p className="m-0 whitespace-pre-wrap text-[15px] leading-relaxed">{r.summary}</p>
      {(r.checked || []).map((c) => (
        <div key={c.url} className="flex flex-col gap-1.5 rounded-[12px] border border-line bg-bg p-3.5">
          <p className="m-0 flex items-center gap-2 text-[14px] font-semibold"><FileText size={15} aria-hidden />{c.title}</p>
          <p className={cx('m-0 text-[13px]', c.verified ? 'text-done' : 'text-needs')}>
            {c.verified ? 'Checked by lunitiAI: ' : 'Only partly saved: '}
            {c.paragraphs_found} of {c.paragraphs_expected} paragraphs saved as separate paragraphs
            {c.headings_expected != null && `, ${c.headings_found} of ${c.headings_expected} headings saved as real headings`}
            {c.title_set ? ', title set' : ', title not confirmed'}
            {c.leftover_marks ? `, but ${c.leftover_marks} formatting mark(s) show as text` : ''}.
          </p>
          {c.sources && (
            <p className={cx('m-0 text-[13px]', c.sources.links && !c.sources.unvisited.length ? 'text-done' : 'text-needs')}>
              {c.sources.links
                ? `Sources: ${c.sources.links_visited} of ${c.sources.links} links were pages lunitiAI opened in this task`
                  + (c.links_saved != null ? `; ${c.links_saved} of ${c.links_expected} links saved in the doc` : '') + '.'
                : 'This document contains no source links.'}
              {c.sources.unvisited.length > 0 && ` Not opened: ${c.sources.unvisited.join(', ')}`}
            </p>
          )}
          <a href={c.url} target="_blank" rel="noreferrer" className="w-fit text-[13.5px]">Open the document ↗</a>
        </div>
      ))}
      {(r.pages_read?.length ?? 0) > 0 && (
        <div className="flex flex-col gap-1.5">
          <p className="eyebrow m-0">Pages lunitiAI read in full ({r.pages_read!.length})</p>
          <ul className="m-0 flex flex-col gap-1 pl-4 text-[13.5px] text-text-2">
            {r.pages_read!.map((u) => <li key={u} className="break-all"><a href={u} target="_blank" rel="noreferrer">{u}</a></li>)}
          </ul>
        </div>
      )}
      {r.evidence.length > 0 && (
        <div className="flex flex-col gap-1.5">
          <p className="eyebrow m-0">Evidence the agent gave</p>
          <ul className="m-0 flex flex-col gap-1 pl-4 text-[13.5px] text-text-2">
            {r.evidence.map((e, i) => <li key={i} className="break-words"><Linkify text={e} /></li>)}
          </ul>
        </div>
      )}
      {r.screenshot && <Shot name={r.screenshot} alt="The browser at the end of the task" />}
      {r.final_url && hostOf(r.final_url) && <p className="m-0 text-[12.5px] text-text-3">Last page: <a href={r.final_url} target="_blank" rel="noreferrer">{r.final_url}</a></p>}
    </Card>
  )
}

/* ---------------------------------------------------------------- every step, as it happens */
const STEP_ICON: Record<string, any> = {
  plan: ListChecks, think: Sparkles, check: ShieldCheck, approval: Hand, signin: KeyRound, question: MessageCircleQuestion,
  report: CheckCircle2, error: AlertTriangle,
}
const ACTION_ICON: Record<string, any> = { goto: Globe, search: Search, click: MousePointerClick, type: PenLine, read: Eye, note: PenLine, google_doc: FileText }

function Timeline({ steps, working }: { steps: AgentStep[]; working: boolean }) {
  const shown = useMemo(() => steps.filter((s) => s.kind !== 'plan' && !(s.kind === 'think' && s.title.startsWith('Reading your request'))), [steps])
  const end = useRef<HTMLLIElement>(null)
  useEffect(() => { if (working) end.current?.scrollIntoView({ block: 'nearest', behavior: 'smooth' }) }, [shown.length, working])
  if (!shown.length && !working) return null
  return (
    <Card label="What I did" icon={ListChecks}>
      <ol className="m-0 flex list-none flex-col p-0" aria-live="polite">
        {shown.map((s) => <StepRow key={s.id} s={s} />)}
        {working && (
          <li ref={end} className="flex items-center gap-3 py-2 text-[13.5px]">
            <Loader2 size={15} className="animate-spin text-running" aria-hidden /><span className="shimmer font-medium">Looking at the page and deciding the next step…</span>
          </li>
        )}
      </ol>
    </Card>
  )
}

function StepRow({ s }: { s: AgentStep }) {
  const [open, setOpen] = useState(false)
  const Icon = (s.kind === 'action' && ACTION_ICON[s.action?.type]) || STEP_ICON[s.kind] || Globe
  const failed = s.ok === 0
  const long = (s.detail?.length || 0) > 160
  return (
    <li className="fade group relative flex gap-3 border-l border-line pb-3.5 pl-4 last:pb-1">
      <span aria-hidden className={cx('absolute -left-[9.5px] top-0.5 grid h-[18px] w-[18px] place-items-center rounded-full ring-4 ring-bg',
        failed ? 'bg-problem-fill text-problem' : s.kind === 'approval' || s.kind === 'signin' || s.kind === 'question' ? 'bg-needs-fill text-needs'
          : s.kind === 'check' || s.kind === 'report' ? 'bg-done-fill text-done' : 'bg-bg-muted text-text-2')}>
        <Icon size={10} />
      </span>
      <div className="flex min-w-0 flex-1 flex-col gap-1">
        <div className="flex items-baseline gap-2">
          <p className={cx('m-0 min-w-0 flex-1 break-words text-[13.5px] font-medium', failed && 'text-problem')}>
            {s.title}{failed && <span className="sr-only"> (didn't work)</span>}
          </p>
          <time className="shrink-0 font-mono text-[11px] text-text-3">{fmtTime(s.created_at)}</time>
        </div>
        {s.detail && !s.detail.startsWith('{') && (
          <p className={cx('m-0 whitespace-pre-wrap break-words text-[12.5px] text-text-2', !open && long && 'line-clamp-3')}>{s.detail}</p>
        )}
        {long && <button type="button" onClick={() => setOpen(!open)} className="w-fit text-[12px] text-link hover:underline">{open ? 'Show less' : 'Show more'}</button>}
        {s.url && hostOf(s.url) && s.kind === 'action' && <span className="truncate font-mono text-[11px] text-text-3">{s.url}</span>}
        {s.screenshot && <Shot name={s.screenshot} alt={`Screenshot after: ${s.title}`} small />}
      </div>
    </li>
  )
}

function Shot({ name, alt, small }: { name: string; alt: string; small?: boolean }) {
  return (
    <a href={screenshotUrl(name)} target="_blank" rel="noreferrer" className={cx('block w-fit overflow-hidden rounded-[10px] border border-line hover:border-line-strong', small ? 'max-w-[180px]' : 'max-w-full')}>
      <img src={screenshotUrl(name)} alt={alt} loading="lazy" className="block h-auto w-full" />
    </a>
  )
}

function Linkify({ text }: { text: string }) {
  const parts = text.split(/(https?:\/\/[^\s)\]]+)/g)
  return <>{parts.map((p, i) => /^https?:\/\//.test(p) ? <a key={i} href={p} target="_blank" rel="noreferrer" className="break-all">{p}</a> : p)}</>
}
