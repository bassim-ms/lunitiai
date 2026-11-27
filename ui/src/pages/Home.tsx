import { useEffect, useRef, useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { Sparkles, Square } from 'lucide-react'
import { api, fmtTime, greeting, plural, requestId, type AICall, type Approval } from '../api'
import { useApp } from '../App'
import ApprovalCard from '../components/ApprovalCard'
import RecipeEditor, { type RecipeDraft } from '../components/RecipeEditor'
import { Button, EmptyState, Loading, Notice, Panel, Quote, SectionLabel, StatusText, cx } from '../components/ui'
import { DRAFT_NOTICE } from './Automations'

interface HomeData {
  paused: boolean
  needs_you: Approval[]
  running: { id: string; automation_name: string; automation_id: string; current_step: number; total_steps: number; current_label: string | null; progress: string | null }[]
  done_today: { id: string; status: 'completed' | 'failed' | 'declined' | 'stopped'; summary: string; completed_at: string; automation_name: string }[]
}

const SUGGESTIONS = [
  { label: 'Summarise some text', text: 'Summarise this in three short bullet points:\n\n' },
  { label: 'Draft a polite reply', text: 'Write a short, polite reply to this message:\n\n' },
  { label: 'Sort a list into groups', text: 'Sort these items into sensible groups and name each group:\n\n' },
]

export default function Home() {
  const { tick, refresh, health, resume } = useApp()
  const nav = useNavigate()
  const [data, setData] = useState<HomeData | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [stopping, setStopping] = useState<string | null>(null)
  const [draft, setDraft] = useState<RecipeDraft | null>(null)

  const load = () => api<HomeData>('/home').then((d) => { setData(d); setError(null) }).catch((e) => setError(e.message))
  useEffect(() => { load() }, [tick])
  useEffect(() => { const t = setInterval(load, data?.running.length ? 1500 : 10_000); return () => clearInterval(t) }, [data?.running.length])

  const stop = async (runId: string) => {
    setStopping(runId)
    try { await api(`/runs/${runId}/stop`, { method: 'POST' }); load(); refresh() } catch (e: any) { setError(e.message) } finally { setStopping(null) }
  }

  const summary = data && [
    data.needs_you.length ? `${plural(data.needs_you.length, 'thing')} ${data.needs_you.length === 1 ? 'needs' : 'need'} you.` : 'Nothing needs you right now.',
    data.running.length ? `${plural(data.running.length, 'automation')} ${data.running.length === 1 ? 'is' : 'are'} working.` : null,
    `${plural(data.done_today.length, 'job')} finished today.`,
  ].filter(Boolean).join(' ')

  return (
    <div className="mx-auto flex max-w-[760px] flex-col gap-11">
      <header className="flex flex-col gap-1.5">
        <h1 className="m-0 text-[32px] font-semibold leading-[1.15] tracking-[-0.02em]">{greeting()}</h1>
        <p className="m-0 min-h-6 text-[16px] text-text-2">{summary}</p>
      </header>

      {data && (
        <nav aria-label="At a glance" className="-mt-4 grid grid-cols-3 gap-3">
          <Tile href="#needs" count={data.needs_you.length} label="Needs you" cls="bg-needs-fill text-needs" />
          <Tile href="#running" count={data.running.length} label="Running now" cls="bg-running-fill text-running" />
          <Tile href="#done" count={data.done_today.length} label="Done today" cls="bg-done-fill text-done" />
        </nav>
      )}

      {data?.paused && (
        <Notice tone="needs" title="lunitiAI is paused." action={<Button size="sm" onClick={resume}>Resume</Button>}>
          You pressed Stop everything. Schedules and folder watchers won't start anything until you resume. You can still run automations yourself.
        </Notice>
      )}
      {health && !health.key_configured && (
        <Notice tone="needs" title="Welcome! First, connect lunitiAI to an AI service."
          action={<Link to="/access#ai" className="rounded-[10px] bg-accent px-3.5 py-2 text-[14px] font-medium text-on-accent no-underline hover:bg-accent-hover hover:text-on-accent hover:no-underline">Connect an AI</Link>}>
          It takes about two minutes: pick a free service, create a key there, and paste it in. Your key stays on this computer.
        </Notice>
      )}

      <AskOnce onDraft={setDraft} />

      {error && <Notice tone="problem" title="Couldn't load your overview.">{error}</Notice>}
      {!data && !error && <Loading />}
      {data && (<>
        <section aria-labelledby="needs" className="flex flex-col gap-3.5">
          <SectionLabel id="needs" tone="needs" count={data.needs_you.length}>Needs you</SectionLabel>
          {data.needs_you.length === 0
            ? <p className="m-0 text-[14.5px] text-text-2">When an automation wants your OK before doing something, it will wait here.</p>
            : data.needs_you.map((a) => <ApprovalCard key={a.id} approval={a} onDecided={() => { load(); refresh() }} />)}
        </section>

        {data.running.length > 0 && (
          <section aria-labelledby="running" className="flex flex-col gap-3.5">
            <SectionLabel id="running" tone="running" count={data.running.length}>Running now</SectionLabel>
            {data.running.map((r) => (
              <Panel key={r.id} as="article" className="flex flex-wrap items-center gap-4">
                <div className="flex min-w-0 flex-1 flex-col gap-1">
                  <h3 className="m-0 text-[16px] font-semibold"><Link to={`/runs/${r.id}`} className="text-text">{r.automation_name}</Link></h3>
                  <p role="status" className="m-0 text-[14px] text-text-2">
                    Step {Math.min(r.current_step + 1, r.total_steps)} of {r.total_steps}{r.progress ? ` · ${r.progress}` : r.current_label ? ` · ${r.current_label}` : ''}
                  </p>
                  <div aria-hidden className="mt-1.5 h-1.5 overflow-hidden rounded-full bg-running-bg">
                    <div className="h-full rounded-full bg-running transition-all" style={{ width: `${(100 * (r.current_step + 0.5)) / r.total_steps}%` }} />
                  </div>
                </div>
                <Button variant="danger" size="sm" icon={Square} loading={stopping === r.id} onClick={() => stop(r.id)}>Stop</Button>
              </Panel>
            ))}
          </section>
        )}

        <section aria-labelledby="done" className="flex flex-col gap-2">
          <div className="mb-1.5"><SectionLabel id="done" tone="done" count={data.done_today.length} action={<Link to="/activity">See all activity</Link>}>Done today</SectionLabel></div>
          {data.done_today.length === 0 ? (
            <EmptyState title="Nothing has finished today yet.">
              Run one of your <Link to="/automations">automations</Link> and its outcome will appear here.
            </EmptyState>
          ) : (
            <ul className="m-0 list-none border-t border-line p-0">
              {data.done_today.map((r) => (
                <li key={r.id} className="flex items-baseline gap-4 border-b border-line px-1 py-3.5">
                  <span className="w-14 shrink-0 font-mono text-[12.5px] text-text-3">{fmtTime(r.completed_at)}</span>
                  <span className={cx('min-w-0 flex-1', r.status === 'failed' && 'text-problem')}>
                    <span className="font-medium">{r.automation_name}:</span> {r.summary}
                  </span>
                  <Link to={`/runs/${r.id}`} className="shrink-0 text-[14px]">Details</Link>
                </li>
              ))}
            </ul>
          )}
        </section>
      </>)}

      {draft && <RecipeEditor initial={draft} notice={DRAFT_NOTICE} onClose={() => setDraft(null)} onSaved={(a) => nav(`/automations/${a.id}`)} />}
    </div>
  )
}

function Tile({ href, count, label, cls }: { href: string; count: number; label: string; cls: string }) {
  return (
    <a href={href} className={cx('flex flex-col gap-0.5 rounded-[16px] px-4 py-3.5 no-underline transition-[filter] hover:no-underline hover:brightness-[0.98]', cls)}>
      <span className="font-mono text-[26px] font-medium leading-none tracking-[-0.02em]">{count}</span>
      <span className="text-[13.5px] font-medium">{label}</span>
    </a>
  )
}

/** One-off task, plus a shortcut to turn the same sentence into an automation. */
function AskOnce({ onDraft }: { onDraft: (d: RecipeDraft) => void }) {
  const { refresh } = useApp()
  const [text, setText] = useState('')
  const [busy, setBusy] = useState<null | 'once' | 'draft'>(null)
  const [result, setResult] = useState<AICall | null>(null)
  const [error, setError] = useState<string | null>(null)
  const inflight = useRef(false)
  const inputRef = useRef<HTMLTextAreaElement>(null)

  const run = async () => {
    if (inflight.current || !text.trim()) return
    inflight.current = true; setBusy('once'); setError(null); setResult(null)
    try {
      const r = await api<AICall>('/quick-tasks', { method: 'POST', json: { prompt: text, client_request_id: requestId() } })
      setResult(r); if (r.status === 'success') setText(''); refresh()
    } catch (e: any) { setError(e.message) } finally { inflight.current = false; setBusy(null) }
  }
  const makeAutomatic = async () => {
    if (inflight.current || text.trim().length < 3) return
    inflight.current = true; setBusy('draft'); setError(null); setResult(null)
    try {
      const r = await api<{ draft: any }>('/automations/draft', { method: 'POST', json: { sentence: text } })
      onDraft({ name: r.draft.name, description: r.draft.description, status: 'draft', trigger: r.draft.recipe.trigger, steps: r.draft.recipe.steps })
    } catch (e: any) { setError(e.message) } finally { inflight.current = false; setBusy(null) }
  }

  return (
    <section aria-label="Ask lunitiAI to do something" className="flex flex-col gap-3">
      <label htmlFor="ask" className="text-[13.5px] font-medium text-text-2">What would you like lunitiAI to take care of?</label>
      <div className="flex flex-col gap-2 rounded-[14px] border border-line-strong bg-bg py-2 pl-4 pr-2 shadow-[var(--shadow-soft)] focus-within:border-focus focus-within:ring-[3px] focus-within:ring-focus-soft sm:flex-row sm:items-end sm:gap-2.5">
        <textarea id="ask" ref={inputRef} rows={Math.min(8, Math.max(1, text.split('\n').length))} value={text} maxLength={20000}
          placeholder="e.g. Every evening, tidy my Downloads folder"
          onChange={(e) => setText(e.target.value)}
          onKeyDown={(e) => { if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); run() } }}
          className="min-h-[72px] flex-1 resize-none border-0 bg-transparent py-2.5 text-[16px] leading-[1.5] text-text outline-none placeholder:text-text-3 sm:min-h-11" />
        <div className="flex gap-2">
          <Button variant="secondary" icon={Sparkles} loading={busy === 'draft'} disabled={!!busy || text.trim().length < 3} onClick={makeAutomatic}>Make it automatic</Button>
          <Button variant="primary" loading={busy === 'once'} disabled={!!busy || !text.trim()} onClick={run}>Do it now</Button>
        </div>
      </div>
      <div className="flex flex-wrap items-center gap-2">
        {SUGGESTIONS.map((s) => (
          <button key={s.label} type="button" onClick={() => { setText(s.text); inputRef.current?.focus() }}
            className="min-h-9 rounded-full border border-line bg-bg-subtle px-3 text-[13.5px] text-text-2 hover:border-line-strong hover:text-text">{s.label}</button>
        ))}
      </div>
      <p className="m-0 text-[13px] text-text-3"><strong className="font-medium text-text-2">Do it now</strong> asks the AI once and shows the answer. <strong className="font-medium text-text-2">Make it automatic</strong> drafts an automation for you to check before it's switched on.</p>
      {busy === 'once' && <p role="status" className="m-0 text-[14px] text-text-2">Asking the AI. Free AI services can take up to half a minute…</p>}
      {busy === 'draft' && <p role="status" className="m-0 text-[14px] text-text-2">Drafting an automation. You'll review it before anything is switched on…</p>}
      {error && <Notice tone="problem" title="That didn't work.">{error}</Notice>}
      {result && (
        result.status === 'success' ? (
          <Panel className="flex flex-col gap-3">
            <div className="flex items-center gap-3"><StatusText tone="done">Done</StatusText>
              <Link to={`/activity/ai/${result.id}`} className="ml-auto text-[14px]">Technical details</Link></div>
            <Quote className="border-0 bg-bg-subtle">{result.response || 'The AI answered with nothing.'}</Quote>
          </Panel>
        ) : (
          <Notice tone="problem" title={result.plain_error || "That didn't work."}
            action={<Link to={`/activity/ai/${result.id}`} className="text-[14px]">What happened</Link>}>
            Nothing was changed. You can try again.
          </Notice>
        )
      )}
    </section>
  )
}
