import { useEffect, useRef, useState } from 'react'
import { Link, useNavigate, useParams } from 'react-router-dom'
import { Pencil, Play } from 'lucide-react'
import { api, describeTrigger, requestId, RUN_STATUS, type Automation, type Run } from '../api'
import { useApp } from '../App'
import RecipeEditor, { useFolders } from '../components/RecipeEditor'
import StepList from '../components/StepList'
import { Button, Field, Loading, Notice, PageHeader, Panel, StatusText, Switch, inputCls, cx } from '../components/ui'

export default function AutomationPage() {
  const { id } = useParams()
  const { tick, refresh, health } = useApp()
  const nav = useNavigate()
  const folders = useFolders()
  const [a, setA] = useState<Automation | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [editing, setEditing] = useState(false)
  const [toggling, setToggling] = useState(false)

  const load = () => api<Automation>(`/automations/${id}`).then((x) => { setA(x); setError(null) }).catch((e) => setError(e.message))
  useEffect(() => { load() }, [id, tick])

  if (error && !a) return <div className="mx-auto max-w-[1040px]"><Notice tone="problem" title="Couldn't open this automation.">{error}</Notice></div>
  if (!a) return <div className="mx-auto max-w-[1040px]"><Loading /></div>

  const toggle = async (on: boolean) => {
    setToggling(true); setError(null)
    try { await api(`/automations/${a.id}`, { method: 'PUT', json: { name: a.name, description: a.description, status: on ? 'active' : 'draft', recipe: a.recipe } }); await load() }
    catch (e: any) { setError(e.message) } finally { setToggling(false) }
  }
  const remove = async () => {
    if (!confirm(`Delete “${a.name}”? Its run history is removed too. Records of AI requests and file changes are kept.`)) return
    try { await api(`/automations/${a.id}`, { method: 'DELETE' }); refresh(); nav('/automations') } catch (e: any) { setError(e.message) }
  }
  const steps = a.recipe.steps
  const usesAI = steps.some((s) => s.type === 'ai' || (s.type === 'sort_files' && s.method === 'by_ai'))
  const asks = steps.map((s, i) => ({ s, i })).filter(({ s }) => s.type === 'ask' || (s.type === 'sort_files' && s.confirm !== false) || s.type === 'web_fill')
  const changesFiles = steps.some((s) => s.type === 'sort_files' || s.type === 'write_file')
  const auto = a.recipe.trigger.type !== 'manual'

  return (
    <div className="mx-auto flex max-w-[1040px] flex-col gap-8">
      <PageHeader back={{ to: '/automations', label: 'Automations' }} title={a.name} intro={a.description}
        action={<>
          <Button icon={Pencil} onClick={() => setEditing(true)}>Edit</Button>
          <Switch checked={a.status === 'active'} onChange={toggle} disabled={toggling} label={`${a.name} is ${a.status === 'active' ? 'on' : 'off'}`} />
        </>} />
      {error && <Notice tone="problem" title="Something went wrong.">{error}</Notice>}
      {(a.sites || []).some((x) => !x.ok) && (
        <Notice tone="needs" title="This automation can't use one of its websites right now." action={<Link to="/access" className="text-[14px] font-medium">Fix access</Link>}>
          {(a.sites || []).filter((x) => !x.ok).map((x) => x.granted ? `${x.host} is set to Read pages, but this automation fills in a form there.` : `${x.host} isn't on the allowed list any more.`).join(' ')}
        </Notice>
      )}
      {a.access.some((x) => !x.ok) && (
        <Notice tone="needs" title="This automation can't use one of its folders right now." action={<Link to="/access" className="text-[14px] font-medium">Fix access</Link>}>
          {a.access.filter((x) => !x.ok).map((x) => x.label ? `“${x.label}” is Look only but needs Look and organise.` : 'A folder it uses was removed.').join(' ')}
        </Notice>
      )}

      <div className="flex flex-wrap items-start gap-10">
        <div className="flex min-w-0 flex-[999_1_520px] flex-col gap-8">
          <section className="flex flex-col gap-2">
            <h2 className="m-0 text-[13px] font-semibold uppercase tracking-[0.06em] text-text-2">When</h2>
            <p className="m-0 text-[17px]">{describeTrigger(a.recipe.trigger, folders)}</p>
            {auto && a.status !== 'active' && <p className="m-0 text-[13.5px] text-text-3">It's switched off, so it won't start on its own.</p>}
          </section>
          <section aria-labelledby="then" className="flex flex-col gap-2">
            <h2 id="then" className="m-0 text-[13px] font-semibold uppercase tracking-[0.06em] text-text-2">Then</h2>
            <StepList steps={steps} />
          </section>
          <RunNow automation={a} disabled={a.status !== 'active'} noAI={usesAI && !!health && !health.key_configured} onStarted={(r) => { refresh(); nav(`/runs/${r.id}`) }} />
        </div>

        <aside className="flex min-w-0 flex-[1_1_300px] flex-col gap-7">
          <Panel className="flex flex-col gap-3.5">
            <h2 className="m-0 text-[15px] font-semibold">What it's allowed to do</h2>
            <ul className="m-0 flex list-none flex-col gap-2.5 p-0 text-[14px]">
              {usesAI && <li className="flex gap-2.5"><span className="font-semibold text-done" aria-hidden>✓</span>Ask the AI ({health?.provider ?? 'your AI service'})</li>}
              {a.access.map((x) => (
                <li key={x.folder_id} className="flex gap-2.5"><span className={cx('font-semibold', x.ok ? 'text-done' : 'text-problem')} aria-hidden>{x.ok ? '✓' : '!'}</span>
                  {x.needs === 'organise' ? 'Look at and organise' : 'Look at'} files in {x.label ? `“${x.label}”` : 'a folder that was removed'}</li>
              ))}
              {(a.sites || []).map((x) => (
                <li key={x.host} className="flex gap-2.5"><span className={cx('font-semibold', x.ok ? (x.needs === 'fill' ? 'text-needs' : 'text-done') : 'text-problem')} aria-hidden>{x.ok ? (x.needs === 'fill' ? '!' : '✓') : '!'}</span>
                  {x.needs === 'fill' ? `Fill in forms on ${x.host}, only after you approve each one` : `Read pages on ${x.host}`}{!x.ok && ' (not allowed right now)'}</li>
              ))}
              {asks.map(({ i, s }) => (
                <li key={i} className="flex gap-2.5"><span className="font-semibold text-needs" aria-hidden>!</span>{s.type === 'ask' ? `Waits for your OK at step ${i + 1}` : s.type === 'web_fill' ? `Shows you the filled-in form and waits before sending (step ${i + 1})` : `Shows you the plan and waits before moving files (step ${i + 1})`}</li>
              ))}
              {changesFiles && <li className="flex gap-2.5 text-text-3"><span className="font-semibold" aria-hidden>×</span>Never deletes or overwrites files; changes can be undone</li>}
              {(a.sites || []).length > 0 && <li className="flex gap-2.5 text-text-3"><span className="font-semibold" aria-hidden>×</span>Never types passwords or payment details</li>}
              <li className="flex gap-2.5 text-text-3"><span className="font-semibold" aria-hidden>×</span>Can't touch email, other apps{a.access.length ? ', other folders' : ', your files'}{(a.sites || []).length ? ' or other websites' : ' or websites'}</li>
            </ul>
          </Panel>

          <section aria-labelledby="runs" className="flex flex-col gap-2.5">
            <h2 id="runs" className="m-0 text-[15px] font-semibold">Recent runs</h2>
            {!a.runs?.length ? <p className="m-0 text-[14px] text-text-2">Not run yet.</p> : (
              <ul className="m-0 list-none p-0 text-[14px]">
                {a.runs.slice(0, 8).map((r) => (
                  <li key={r.id} className="border-b border-line">
                    <Link to={`/runs/${r.id}`} className="flex items-baseline justify-between gap-3 py-2.5 text-text hover:no-underline">
                      <span className="min-w-0 truncate">{r.input || (r.trigger === 'schedule' ? 'Scheduled run' : 'Run')}</span>
                      <span className="shrink-0"><StatusText tone={RUN_STATUS[r.status].tone} pulse={r.status === 'running'}>{RUN_STATUS[r.status].label}</StatusText></span>
                    </Link>
                  </li>
                ))}
              </ul>
            )}
          </section>
          <Button variant="danger" size="sm" className="self-start" onClick={remove}>Delete automation</Button>
        </aside>
      </div>

      {editing && (
        <RecipeEditor automationId={a.id} onClose={() => setEditing(false)} onSaved={(x) => { setA(x); setEditing(false) }}
          initial={{ name: a.name, description: a.description || '', status: a.status, trigger: a.recipe.trigger, steps: a.recipe.steps }} />
      )}
    </div>
  )
}

function RunNow({ automation, disabled, noAI, onStarted }: { automation: Automation; disabled: boolean; noAI: boolean; onStarted: (r: Run) => void }) {
  const [input, setInput] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const inflight = useRef(false)
  const needsInput = automation.recipe.steps.some((s) => JSON.stringify(s).includes('{{input}}'))

  const go = async () => {
    if (inflight.current) return
    inflight.current = true; setBusy(true); setError(null)
    try { onStarted(await api<Run>(`/automations/${automation.id}/run`, { method: 'POST', json: { input, client_request_id: requestId() } })) }
    catch (e: any) { setError(e.message) } finally { inflight.current = false; setBusy(false) }
  }

  return (
    <Panel className="flex flex-col gap-4">
      <h2 className="m-0 text-[17px] font-semibold">Run it now</h2>
      {disabled && <Notice title="This automation is off.">Switch it on to run it.</Notice>}
      {noAI && <Notice tone="needs" title="lunitiAI isn't connected to an AI service.">Steps that need the AI will stop. <Link to="/access">Connect it</Link></Notice>}
      {needsInput && (
        <Field label="What should it work on?" htmlFor="run-input" hint="For example, paste a customer message or some notes.">
          <textarea id="run-input" className={cx(inputCls, 'min-h-[100px]')} value={input} maxLength={20000} onChange={(e) => setInput(e.target.value)} />
        </Field>
      )}
      <div className="flex items-center gap-3">
        <Button variant="primary" icon={Play} loading={busy} disabled={disabled || (needsInput && !input.trim())} onClick={go}>Run</Button>
        <span className="text-[13.5px] text-text-3">You'll see each step as it happens, and you can stop it at any time.</span>
      </div>
      {error && <Notice tone="problem" title="It didn't start.">{error}</Notice>}
    </Panel>
  )
}
