import { useEffect, useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import { Square, Undo2 } from 'lucide-react'
import { api, fileName, fmtDateTime, fmtTime, RUN_STATUS, type Run } from '../api'
import { useApp } from '../App'
import ApprovalCard from '../components/ApprovalCard'
import StepList, { type StepProgress } from '../components/StepList'
import { Button, Loading, Notice, PageHeader, Quote, Screenshot, StatusText, cx } from '../components/ui'

function progressFor(run: Run): (StepProgress | null)[] {
  return run.recipe.steps.map((s, i) => {
    const r = run.step_results.find((x) => x.index === i)
    if (r) return r.status === 'done' ? { tone: 'done', label: 'Done' } : { tone: 'problem', label: 'Stopped here' }
    const ap = run.approvals?.find((x) => x.step_index === i)
    if (ap?.status === 'pending') return { tone: 'needs', label: 'Waiting for you' }
    if (ap?.status === 'declined') return { tone: 'neutral', label: run.status === 'stopped' ? 'Stopped here' : 'You said no' }
    if (s.type === 'ask' && ap?.status === 'approved') return { tone: 'done', label: 'You said yes' }
    if (i === run.current_step && run.status === 'running') return { tone: 'running', label: 'Working' }
    if (i === run.current_step && run.status === 'stopped') return { tone: 'neutral', label: 'Stopped here' }
    if (s.type === 'note' && run.status === 'completed') return { tone: 'done', label: 'Done' }
    return { tone: 'neutral', label: 'Not reached' }
  })
}

const STEP_OUTPUT_TITLE: Record<string, string> = {
  ai: 'What the AI said', list_files: 'Files it found', read_files: 'Text it read', sort_files: 'What it moved', write_file: 'File it saved',
  web_read: 'What it read on the page', web_changes: 'What changed on the page', web_fill: 'The page after sending' }

export default function RunPage() {
  const { id } = useParams()
  const { tick, refresh } = useApp()
  const [run, setRun] = useState<Run | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [stopping, setStopping] = useState(false)
  const [undoing, setUndoing] = useState(false)
  const [undoResult, setUndoResult] = useState<{ undone: number; skipped: string[] } | null>(null)

  const load = () => api<Run>(`/runs/${id}`).then((r) => { setRun(r); setError(null) }).catch((e) => setError(e.message))
  useEffect(() => { load() }, [id, tick])
  useEffect(() => {
    if (run?.status !== 'running') return
    const t = setInterval(load, 1000); return () => clearInterval(t)
  }, [run?.status, id])

  if (error && !run) return <div className="mx-auto max-w-[1040px]"><Notice tone="problem" title="Couldn't open this run.">{error}</Notice></div>
  if (!run) return <div className="mx-auto max-w-[1040px]"><Loading /></div>

  const st = RUN_STATUS[run.status]
  const pending = run.approvals?.find((a) => a.status === 'pending')
  const outputs = run.step_results.filter((r) => r.status === 'done' && r.output)
  const changes = run.changes || []
  const undoable = changes.filter((c) => !c.undone_at).length

  const stop = async () => {
    setStopping(true)
    try { setRun(await api<Run>(`/runs/${run.id}/stop`, { method: 'POST' })); refresh() } catch (e: any) { setError(e.message) } finally { setStopping(false) }
  }
  const undo = async () => {
    if (!confirm(`Put back ${undoable} change${undoable === 1 ? '' : 's'} made by this run?`)) return
    setUndoing(true)
    try { const r = await api<any>(`/runs/${run.id}/undo`, { method: 'POST' }); setUndoResult(r); setRun(r.run) } catch (e: any) { setError(e.message) } finally { setUndoing(false) }
  }

  return (
    <div className="mx-auto flex max-w-[1040px] flex-col gap-8">
      <PageHeader back={{ to: `/automations/${run.automation_id}`, label: run.automation_name || 'Automation' }}
        title={<span className="flex flex-wrap items-baseline gap-x-4 gap-y-1">{run.automation_name}<StatusText tone={st.tone} pulse={run.status === 'running'}>{st.label}</StatusText></span>}
        intro={<>Started {fmtDateTime(run.created_at)} {run.trigger === 'schedule' ? 'on schedule' : run.trigger === 'new_file' ? 'by a new file' : 'by you'}{run.completed_at ? ` · ended ${fmtTime(run.completed_at)}` : ''}</>}
        action={(run.status === 'running' || run.status === 'waiting_for_you') && <Button variant="danger" icon={Square} loading={stopping} onClick={stop}>Stop</Button>} />

      {run.status === 'running' && (
        <div role="status" className="flex items-center gap-3 rounded-[12px] border border-line bg-running-bg px-4 py-3 text-[14.5px] text-running">
          <span aria-hidden className="h-2 w-2 animate-pulse rounded-full bg-running" />
          <span>Step {run.current_step + 1} of {run.recipe.steps.length}{run.progress ? ` · ${run.progress}` : ''}</span>
        </div>
      )}
      {run.summary && <Notice tone={run.status === 'failed' ? 'problem' : 'info'} title={run.summary} />}
      {pending && <ApprovalCard approval={{ ...pending, input: run.input, automation_name: run.automation_name, automation_id: run.automation_id,
        step_type: run.recipe.steps[pending.step_index]?.type }} onDecided={() => { load(); refresh() }} />}

      <div className="flex flex-wrap items-start gap-10">
        <div className="flex min-w-0 flex-[999_1_520px] flex-col gap-8">
          {run.input && (
            <section className="flex flex-col gap-2">
              <h2 className="m-0 text-[13px] font-semibold uppercase tracking-[0.06em] text-text-2">It worked on</h2>
              <Quote className="bg-bg-subtle">{run.input}</Quote>
            </section>
          )}
          <section aria-labelledby="steps" className="flex flex-col gap-2">
            <h2 id="steps" className="m-0 text-[13px] font-semibold uppercase tracking-[0.06em] text-text-2">Steps</h2>
            <StepList steps={run.recipe.steps} progress={progressFor(run)} />
          </section>

          {changes.length > 0 && (
            <section aria-labelledby="changes" className="flex flex-col gap-3">
              <div className="flex flex-wrap items-center gap-3">
                <h2 id="changes" className="m-0 text-[13px] font-semibold uppercase tracking-[0.06em] text-text-2">Changes made to your files</h2>
                {undoable > 0 && run.status !== 'running' && <Button size="sm" icon={Undo2} className="ml-auto" loading={undoing} onClick={undo}>Undo all changes</Button>}
              </div>
              {undoResult && (
                <Notice tone={undoResult.skipped.length ? 'needs' : 'info'} title={`Put back ${undoResult.undone} change${undoResult.undone === 1 ? '' : 's'}.`}>
                  {undoResult.skipped.length > 0 && <ul className="m-0 mt-1 pl-5">{undoResult.skipped.map((s) => <li key={s}>{s}</li>)}</ul>}
                </Notice>
              )}
              <ul className="m-0 list-none border-t border-line p-0 text-[14px]">
                {changes.map((c) => (
                  <li key={c.id} className={cx('flex flex-wrap items-baseline gap-x-3 border-b border-line py-2.5', c.undone_at && 'text-text-3 line-through')}>
                    <span className="min-w-0 flex-1 break-all">
                      {c.action === 'move' ? <>Moved <span className="font-mono text-[13px]">{fileName(c.src || '')}</span> into <span className="font-medium">{fileName(c.dst.replace(/[\\/][^\\/]*$/, ''))}</span></>
                        : <>Created <span className="font-mono text-[13px]">{fileName(c.dst)}</span></>}
                    </span>
                    {c.undone_at ? <span className="text-[12.5px] no-underline">undone</span> : c.undo_note && <span className="text-[12.5px] text-needs">{c.undo_note}</span>}
                  </li>
                ))}
              </ul>
            </section>
          )}

          {outputs.map((r) => (
            <section key={r.index} className="flex flex-col gap-1.5">
              <div className="flex items-baseline gap-3 text-[14px]">
                <span className="font-medium">Step {r.index + 1} · {STEP_OUTPUT_TITLE[r.type] || 'Result'}</span>
                {r.ai_call_id && <Link to={`/activity/ai/${r.ai_call_id}`} className="ml-auto shrink-0 text-[13.5px]">Technical details</Link>}
              </div>
              <Quote className="max-h-[320px] overflow-auto">{r.output}</Quote>
              {r.screenshot && <Screenshot name={r.screenshot} alt={`Screenshot from step ${r.index + 1}`} className="mt-1" />}
              {r.skipped && r.skipped.length > 0 && <p className="m-0 text-[13px] text-text-3">Skipped: {r.skipped.join('; ')}</p>}
            </section>
          ))}
        </div>

        <aside aria-labelledby="log" className="flex min-w-0 flex-[1_1_320px] flex-col gap-3">
          <h2 id="log" className="m-0 text-[15px] font-semibold">What happened</h2>
          <ol className="m-0 list-none border-t border-line p-0" aria-live="polite">
            {run.events?.map((e) => (
              <li key={e.id} className="flex gap-3 border-b border-line py-3 text-[14px]">
                <span className="w-12 shrink-0 font-mono text-[12px] leading-[1.7] text-text-3">{fmtTime(e.created_at)}</span>
                <div className="min-w-0 flex-1">
                  <p className={cx('m-0', e.kind === 'run_failed' && 'text-problem')}>{e.message}</p>
                  {e.detail && e.kind !== 'file_moved' && <p className="m-0 mt-0.5 whitespace-pre-line break-words text-[12.5px] text-text-3">{e.detail}</p>}
                  {e.screenshot && <Screenshot name={e.screenshot} alt={`Screenshot: ${e.message}`} className="mt-2 max-w-[260px]" />}
                </div>
              </li>
            ))}
          </ol>
        </aside>
      </div>
    </div>
  )
}
