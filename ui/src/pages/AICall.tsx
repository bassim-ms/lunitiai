import { useEffect, useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import { api, fmtDateTime, fmtMs, type AICall } from '../api'
import { useApp } from '../App'
import { Loading, Notice, PageHeader, Quote, StatusText } from '../components/ui'

const nr = (n?: number | null) => (n == null ? 'Not reported' : n.toLocaleString())

function Fact({ k, v, mono }: { k: string; v: React.ReactNode; mono?: boolean }) {
  return (
    <div className="flex min-w-0 flex-col gap-0.5 border-t border-line pt-2.5">
      <dt className="text-[12.5px] text-text-3">{k}</dt>
      <dd className={mono ? 'm-0 truncate font-mono text-[13px]' : 'm-0 truncate text-[14.5px]'}>{v ?? '—'}</dd>
    </div>
  )
}

/** Technical record of one AI request: the MVP's execution detail page, in the Ledger style. */
export default function AICallPage() {
  const { id } = useParams()
  const { tick } = useApp()
  const [c, setC] = useState<AICall | null>(null)
  const [error, setError] = useState<string | null>(null)
  useEffect(() => { api<AICall>(`/ai-calls/${id}`).then(setC).catch((e) => setError(e.message)) }, [id, tick])

  if (error) return <div className="mx-auto max-w-[1040px]"><Notice tone="problem" title="Couldn't open this record.">{error}</Notice></div>
  if (!c) return <div className="mx-auto max-w-[1040px]"><Loading /></div>
  const ok = c.status === 'success'
  const t0 = new Date(c.events?.[0]?.created_at || c.created_at).getTime()

  return (
    <div className="mx-auto flex max-w-[1040px] flex-col gap-8">
      <PageHeader back={{ to: '/activity?tab=ai', label: 'AI requests' }}
        title={<span className="flex flex-wrap items-baseline gap-x-4 gap-y-1">AI request
          <StatusText tone={ok ? 'done' : c.status === 'failed' ? 'problem' : 'running'}>{ok ? 'Answered' : c.status === 'failed' ? 'Failed' : 'In progress'}</StatusText></span>}
        intro={<>{fmtDateTime(c.created_at)} · {c.source === 'automation' ? 'part of an automation' : c.source === 'drafting' ? 'drafting an automation' : 'asked from Home'}
          {c.run_id && <> · <Link to={`/runs/${c.run_id}`}>open the run</Link></>}</>} />

      {!ok && c.error && (
        <Notice tone="problem" title={c.plain_error || 'This request failed.'}>
          <span className="break-words font-mono text-[12.5px]">{c.error}</span>
        </Notice>
      )}

      <dl className="m-0 grid grid-cols-2 gap-x-8 gap-y-4 md:grid-cols-4">
        <Fact k="Model asked for" v={c.model_requested} mono />
        <Fact k="Model that answered" v={c.model_used || (ok ? 'Not reported' : '—')} mono />
        <Fact k="Provider behind it" v={c.upstream_provider || (ok ? 'Not reported' : '—')} />
        <Fact k="Through" v={c.provider} />
        <Fact k="AI response time" v={fmtMs(c.latency_ms)} mono />
        <Fact k="Start to finish" v={fmtMs(c.total_ms)} mono />
        <Fact k="Tokens in / out" v={`${nr(c.input_tokens)} / ${nr(c.output_tokens)}`} mono />
        <Fact k="Tokens total" v={nr(c.total_tokens)} mono />
        <Fact k="Creativity setting" v={c.temperature ?? 'Default'} />
        <Fact k="Router fallbacks" v={c.fallback_attempts ?? 0} />
        <Fact k="Cost" v="Unavailable" />
        <Fact k="Record ID" v={c.id} mono />
      </dl>

      <div className="flex flex-wrap items-start gap-10">
        <div className="flex min-w-0 flex-[999_1_480px] flex-col gap-6">
          {c.system_prompt && <section className="flex flex-col gap-1.5"><h2 className="m-0 text-[13px] font-semibold uppercase tracking-[0.06em] text-text-2">Background instructions</h2><Quote className="font-mono text-[13px]">{c.system_prompt}</Quote></section>}
          <section className="flex flex-col gap-1.5"><h2 className="m-0 text-[13px] font-semibold uppercase tracking-[0.06em] text-text-2">What was asked</h2><Quote className="font-mono text-[13px]">{c.prompt}</Quote></section>
          <section className="flex flex-col gap-1.5"><h2 className="m-0 text-[13px] font-semibold uppercase tracking-[0.06em] text-text-2">The answer</h2>
            {ok ? <Quote>{c.response || '(The AI answered with nothing.)'}</Quote> : <p className="m-0 text-[14px] text-text-2">No answer. The request failed.</p>}</section>
        </div>
        <aside className="flex min-w-0 flex-[1_1_320px] flex-col gap-3">
          <h2 className="m-0 text-[15px] font-semibold">Timeline</h2>
          <ol className="m-0 list-none border-t border-line p-0">
            {c.events?.map((e) => (
              <li key={e.id} className="flex gap-3 border-b border-line py-3 text-[14px]">
                <span className="w-16 shrink-0 text-right font-mono text-[12px] leading-[1.7] text-text-3">+{new Date(e.created_at).getTime() - t0} ms</span>
                <div className="min-w-0 flex-1"><p className="m-0">{e.message}</p>{e.detail && <p className="m-0 mt-0.5 break-words text-[12.5px] text-text-3">{e.detail}</p>}</div>
              </li>
            ))}
          </ol>
        </aside>
      </div>
    </div>
  )
}
