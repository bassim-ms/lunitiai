import { useEffect, useState } from 'react'
import { Link, useNavigate, useSearchParams } from 'react-router-dom'
import { Search } from 'lucide-react'
import { api, fmtDateTime, fmtMs, fmtNum, fmtTime, type LogEvent } from '../api'
import { useApp } from '../App'
import { Button, EmptyState, Loading, Notice, PageHeader, StatusText, Tabs, cx, inputCls } from '../components/ui'

type Tab = 'feed' | 'ai' | 'numbers'

export default function ActivityPage() {
  const [sp, setSp] = useSearchParams()
  const tab = (sp.get('tab') as Tab) || 'feed'
  return (
    <div className="mx-auto flex max-w-[1040px] flex-col gap-7">
      <PageHeader title="Activity" intro="Everything lunitiAI has done, in order. Technical records are kept for every AI request." />
      <Tabs value={tab} onChange={(t) => setSp(t === 'feed' ? {} : { tab: t }, { replace: true })}
        items={[{ id: 'feed', label: 'What happened' }, { id: 'ai', label: 'AI requests' }, { id: 'numbers', label: 'Numbers' }]} />
      {tab === 'feed' && <Feed />}
      {tab === 'ai' && <AIRequests />}
      {tab === 'numbers' && <Numbers />}
    </div>
  )
}

function dayLabel(iso: string) {
  const d = new Date(iso), today = new Date()
  const y = new Date(); y.setDate(today.getDate() - 1)
  if (d.toDateString() === today.toDateString()) return 'Today'
  if (d.toDateString() === y.toDateString()) return 'Yesterday'
  return d.toLocaleDateString(undefined, { weekday: 'long', month: 'long', day: 'numeric' })
}

function Feed() {
  const { tick } = useApp()
  const [items, setItems] = useState<LogEvent[] | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [more, setMore] = useState(true)
  const PAGE = 60

  useEffect(() => { api<LogEvent[]>(`/activity?limit=${PAGE}`).then((x) => { setItems(x); setMore(x.length === PAGE) }).catch((e) => setError(e.message)) }, [tick])
  const loadMore = async () => {
    if (!items?.length) return
    const next = await api<LogEvent[]>(`/activity?limit=${PAGE}&before_id=${items[items.length - 1].id}`)
    setItems([...items, ...next]); setMore(next.length === PAGE)
  }

  if (error) return <Notice tone="problem" title="Couldn't load activity.">{error}</Notice>
  if (!items) return <Loading />
  if (!items.length) return <EmptyState title="Nothing has happened yet.">When an automation runs, every step it takes is written here in plain language.</EmptyState>

  const groups: { day: string; events: LogEvent[] }[] = []
  for (const e of items) {
    const day = dayLabel(e.created_at)
    if (groups[groups.length - 1]?.day !== day) groups.push({ day, events: [] })
    groups[groups.length - 1].events.push(e)
  }
  return (
    <div className="flex flex-col gap-8">
      {groups.map((g) => (
        <section key={g.day} className="flex flex-col gap-2">
          <h2 className="m-0 text-[13px] font-semibold uppercase tracking-[0.06em] text-text-2">{g.day}</h2>
          <ol className="m-0 list-none border-t border-line p-0">
            {g.events.map((e) => (
              <li key={e.id} className="flex items-baseline gap-4 border-b border-line px-1 py-3">
                <span className="w-12 shrink-0 font-mono text-[12.5px] text-text-3">{fmtTime(e.created_at)}</span>
                <span className={cx('min-w-0 flex-1 text-[14.5px]', e.kind === 'run_failed' && 'text-problem', e.kind === 'waiting_for_you' && 'text-needs')}>
                  {e.message}
                  {e.automation_name && <span className="text-text-3"> · {e.automation_name}</span>}
                </span>
                {e.run_id && <Link to={`/runs/${e.run_id}`} className="shrink-0 text-[13.5px]">Run</Link>}
              </li>
            ))}
          </ol>
        </section>
      ))}
      {more && <Button className="self-start" onClick={loadMore}>Show older</Button>}
    </div>
  )
}

function AIRequests() {
  const { tick } = useApp()
  const nav = useNavigate()
  const [data, setData] = useState<any>(null)
  const [error, setError] = useState<string | null>(null)
  const [q, setQ] = useState('')
  const [status, setStatus] = useState('')
  const [source, setSource] = useState('')
  const [model, setModel] = useState('')
  const [from, setFrom] = useState('')
  const [to, setTo] = useState('')
  const [page, setPage] = useState(0)
  const PAGE = 25

  useEffect(() => {
    const t = setTimeout(() => {
      const p = new URLSearchParams({ limit: String(PAGE), offset: String(page * PAGE) })
      if (q) p.set('q', q); if (status) p.set('status', status); if (source) p.set('source', source); if (model) p.set('model', model)
      if (from) p.set('date_from', new Date(`${from}T00:00:00`).toISOString())
      if (to) p.set('date_to', new Date(`${to}T23:59:59.999`).toISOString())
      api(`/ai-calls?${p}`).then((d) => { setData(d); setError(null) }).catch((e) => setError(e.message))
    }, q ? 250 : 0)
    return () => clearTimeout(t)
  }, [q, status, source, model, from, to, page, tick])

  const sel = 'h-10 rounded-[10px] border border-line-strong bg-bg px-3 text-[14px]'
  const filtered = !!(q || status || source || model || from || to)
  return (
    <div className="flex flex-col gap-4">
      <div className="flex flex-wrap items-center gap-2">
        <div className="relative min-w-[220px] flex-1">
          <Search size={15} className="absolute left-3 top-1/2 -translate-y-1/2 text-text-3" aria-hidden />
          <input aria-label="Search AI requests" className={cx(inputCls, 'h-10 py-0 pl-9')} placeholder="Search what was asked or answered" value={q} onChange={(e) => { setQ(e.target.value); setPage(0) }} />
        </div>
        <select aria-label="Result" className={sel} value={status} onChange={(e) => { setStatus(e.target.value); setPage(0) }}>
          <option value="">Any result</option><option value="success">Answered</option><option value="failed">Failed</option><option value="running">In progress</option>
        </select>
        <select aria-label="Source" className={sel} value={source} onChange={(e) => { setSource(e.target.value); setPage(0) }}>
          <option value="">From anywhere</option><option value="quick_task">Asked from Home</option><option value="automation">From automations</option><option value="drafting">Drafting automations</option>
        </select>
        <select aria-label="Model" className={sel} value={model} onChange={(e) => { setModel(e.target.value); setPage(0) }}>
          <option value="">Any model</option>
          {(data?.models || []).map((m: string) => <option key={m} value={m}>{m}</option>)}
        </select>
        <input aria-label="From date" type="date" className={sel} value={from} onChange={(e) => { setFrom(e.target.value); setPage(0) }} />
        <input aria-label="To date" type="date" className={sel} value={to} onChange={(e) => { setTo(e.target.value); setPage(0) }} />
        {filtered && <Button size="sm" variant="ghost" onClick={() => { setQ(''); setStatus(''); setSource(''); setModel(''); setFrom(''); setTo(''); setPage(0) }}>Clear</Button>}
      </div>
      {error && <Notice tone="problem" title="Couldn't load AI requests.">{error}</Notice>}
      {!data ? <Loading /> : data.items.length === 0 ? (
        <EmptyState title={filtered ? 'No AI requests match.' : 'No AI requests yet.'}>{filtered ? 'Try clearing a filter.' : 'Ask something on Home or run an automation.'}</EmptyState>
      ) : (
        <div className="overflow-x-auto">
          <table className="w-full min-w-[760px] border-collapse text-[14px]">
            <thead>
              <tr className="border-b border-line text-left text-[12.5px] text-text-3">
                <th className="py-2 pr-3 font-medium">Result</th><th className="px-3 font-medium">Asked</th><th className="px-3 font-medium">Model</th>
                <th className="px-3 text-right font-medium">Time</th><th className="px-3 text-right font-medium">Tokens</th><th className="py-2 pl-3 text-right font-medium">When</th>
              </tr>
            </thead>
            <tbody>
              {data.items.map((c: any) => (
                <tr key={c.id} onClick={() => nav(`/activity/ai/${c.id}`)} className="cursor-pointer border-b border-line hover:bg-bg-subtle">
                  <td className="py-3 pr-3"><StatusText tone={c.status === 'success' ? 'done' : c.status === 'failed' ? 'problem' : 'running'}>{c.status === 'success' ? 'Answered' : c.status === 'failed' ? 'Failed' : 'In progress'}</StatusText></td>
                  <td className="max-w-[340px] truncate px-3"><Link to={`/activity/ai/${c.id}`} className="text-text" onClick={(e) => e.stopPropagation()}>{c.prompt}</Link></td>
                  <td className="whitespace-nowrap px-3 font-mono text-[12.5px] text-text-2">{c.model_used || c.model_requested}</td>
                  <td className="whitespace-nowrap px-3 text-right font-mono text-[12.5px]">{fmtMs(c.latency_ms)}</td>
                  <td className="whitespace-nowrap px-3 text-right font-mono text-[12.5px] text-text-2">{fmtNum(c.total_tokens)}</td>
                  <td className="whitespace-nowrap py-3 pl-3 text-right text-[13px] text-text-3">{fmtDateTime(c.created_at)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {data && data.total > PAGE && (
        <div className="flex items-center gap-2 text-[13.5px] text-text-2">
          <span>{data.total} requests</span>
          <Button size="sm" variant="ghost" className="ml-auto" disabled={page === 0} onClick={() => setPage(page - 1)}>Previous</Button>
          <Button size="sm" variant="ghost" disabled={(page + 1) * PAGE >= data.total} onClick={() => setPage(page + 1)}>Next</Button>
        </div>
      )}
    </div>
  )
}

function Numbers() {
  const { tick } = useApp()
  const [s, setS] = useState<any>(null)
  const [error, setError] = useState<string | null>(null)
  useEffect(() => { api('/stats').then(setS).catch((e) => setError(e.message)) }, [tick])
  if (error) return <Notice tone="problem" title="Couldn't load the numbers.">{error}</Notice>
  if (!s) return <Loading />
  const max = Math.max(1, ...s.daily.map((d: any) => d.success + d.failed))
  const figures = [
    ['AI requests', fmtNum(s.ai_calls)], ['Answered', fmtNum(s.success)], ['Failed', fmtNum(s.failed)],
    ['Success rate', s.success_rate == null ? '—' : `${s.success_rate}%`], ['Typical response time', fmtMs(s.avg_latency_ms)],
    ['Tokens used', fmtNum(s.total_tokens)],
  ]
  return (
    <div className="flex flex-col gap-9">
      <dl className="m-0 grid grid-cols-2 gap-x-8 gap-y-5 sm:grid-cols-3">
        {figures.map(([k, v]) => (
          <div key={k} className="border-t border-line pt-3"><dt className="text-[13px] text-text-2">{k}</dt><dd className="m-0 mt-1 font-mono text-[22px] tracking-[-0.01em]">{v}</dd></div>
        ))}
      </dl>
      <p className="m-0 text-[13.5px] text-text-2">
        Tokens: {fmtNum(s.input_tokens)} in · {fmtNum(s.output_tokens)} out · reported for {s.calls_with_usage} of {s.ai_calls} requests.
        Cost: <span className="font-medium text-text">unavailable</span>. The AI provider doesn't report prices, so lunitiAI doesn't guess.
      </p>
      <section className="flex flex-col gap-3">
        <h2 className="m-0 text-[13px] font-semibold uppercase tracking-[0.06em] text-text-2">Last 14 days</h2>
        <div className="flex h-28 items-end gap-1.5" role="img" aria-label="AI requests per day over the last 14 days">
          {s.daily.map((d: any) => (
            <div key={d.day} className="flex h-full flex-1 flex-col justify-end" title={`${d.day}: ${d.success} answered, ${d.failed} failed`}>
              <div className="w-full rounded-t-sm bg-problem" style={{ height: `${(d.failed / max) * 100}%` }} />
              <div className="w-full bg-done" style={{ height: `${(d.success / max) * 100}%`, minHeight: d.success + d.failed ? 0 : 1, opacity: d.success + d.failed ? 1 : 0.25 }} />
            </div>
          ))}
        </div>
        <p className="m-0 text-[12.5px] text-text-3"><span className="text-done">■</span> answered <span className="ml-3 text-problem">■</span> failed</p>
      </section>
      <div className="flex flex-wrap gap-10">
        <section className="flex min-w-0 flex-[1_1_320px] flex-col gap-2">
          <h2 className="m-0 text-[13px] font-semibold uppercase tracking-[0.06em] text-text-2">Models used</h2>
          {s.models.length === 0 ? <p className="m-0 text-[14px] text-text-2">None yet.</p> : (
            <ul className="m-0 list-none border-t border-line p-0 text-[14px]">
              {s.models.map((m: any) => (
                <li key={m.model} className="flex justify-between gap-3 border-b border-line py-2.5">
                  <span className="truncate font-mono text-[13px]">{m.model}</span>
                  <span className="shrink-0 font-mono text-[13px] text-text-2">{m.count} · {fmtMs(m.avg_latency ? Math.round(m.avg_latency) : null)}</span>
                </li>
              ))}
            </ul>
          )}
        </section>
        <section className="flex min-w-0 flex-[1_1_320px] flex-col gap-2">
          <h2 className="m-0 text-[13px] font-semibold uppercase tracking-[0.06em] text-text-2">Recent problems</h2>
          {s.recent_errors.length === 0 ? <p className="m-0 text-[14px] text-text-2">No problems recorded.</p> : (
            <ul className="m-0 list-none border-t border-line p-0 text-[14px]">
              {s.recent_errors.map((e: any) => (
                <li key={e.id} className="border-b border-line py-2.5">
                  <Link to={`/activity/ai/${e.id}`} className="line-clamp-2 text-text">{e.error}</Link>
                  <span className="text-[12.5px] text-text-3">{fmtDateTime(e.created_at)}</span>
                </li>
              ))}
            </ul>
          )}
        </section>
      </div>
    </div>
  )
}
