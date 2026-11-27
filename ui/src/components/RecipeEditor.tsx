import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { ArrowDown, ArrowUp, Plus, Sparkles, Trash2, X } from 'lucide-react'
import { api, CHECK_TYPES, DAY_SHORT, siteFor, STEP_KIND, type Automation, type Check, type FormField, type Folder, type Site, type Step, type StepType, type Trigger } from '../api'
import { Button, Field, Notice, inputCls, cx } from './ui'

export interface RecipeDraft { name: string; description: string; status: 'active' | 'draft'; trigger: Trigger; steps: Step[] }

export const BLANK_DRAFT: RecipeDraft = {
  name: '', description: '', status: 'active', trigger: { type: 'manual' },
  steps: [
    { type: 'ai', label: 'Summarise what I give it', prompt: 'Summarise this in two sentences:\n\n{{input}}', save_as: 'answer_1', temperature: 0.3 },
    { type: 'ask', label: 'Ask me before recording it', question: 'Record this summary?', show: 'answer_1' },
    { type: 'note', label: 'Record the summary', text: 'Recorded the summary in lunitiAI.' },
  ],
}

const SAVE_PREFIX: Partial<Record<StepType, string>> = { ai: 'answer', list_files: 'files', read_files: 'text', sort_files: 'sorted', web_read: 'page', web_changes: 'changes', web_fill: 'form' }
const RESULT_WORD: Partial<Record<StepType, string>> = { ai: 'Answer', list_files: 'File list', read_files: 'Text read', sort_files: 'What was moved', web_read: 'Page text', web_changes: 'Page changes', web_fill: 'Page after sending' }

function newStep(type: StepType, saveAs: string, lastAnswer: string | undefined, folderId: string, siteHost?: string): Step {
  const url = siteHost ? `https://${siteHost}/` : 'https://'
  switch (type) {
    case 'ai': return { type, label: '', prompt: '{{input}}', save_as: saveAs, temperature: 0.3 }
    case 'check': return { type, label: '', target: lastAnswer || 'input', checks: [{ type: 'not_empty' }] }
    case 'ask': return { type, label: 'Ask me first', question: '', show: lastAnswer || null }
    case 'note': return { type, label: 'Record a note', text: '' }
    case 'list_files': return { type, label: 'Look at the files', folder_id: folderId, pattern: '*', save_as: saveAs }
    case 'read_files': return { type, label: 'Read the files', folder_id: folderId, pattern: '*.txt', max_files: 10, save_as: saveAs }
    case 'sort_files': return { type, label: 'Sort the files into folders', folder_id: folderId, pattern: '*', method: 'by_type', categories: [], confirm: true, save_as: saveAs }
    case 'write_file': return { type, label: 'Save a text file', folder_id: folderId, filename: 'lunitiAI note {{date}}.txt', content: lastAnswer ? `{{${lastAnswer}}}` : '' }
    case 'web_read': return { type, label: 'Read the page', url, selector: null, save_as: saveAs }
    case 'web_changes': return { type, label: 'Check the page for changes', url, selector: null, save_as: saveAs }
    case 'web_fill': return { type, label: 'Fill in the form', url, fields: [{ label: '', value: '' }], submit: '', save_as: saveAs }
  }
}

/** Results available to step i: the input, today's date, and every earlier step's saved result. */
function resultsBefore(steps: Step[], i: number) {
  const list = [{ value: 'input', label: 'What it was given when it ran' }, { value: 'date', label: "Today's date" }]
  steps.slice(0, i).forEach((s, j) => {
    if (s.save_as && RESULT_WORD[s.type]) list.push({ value: s.save_as, label: `${RESULT_WORD[s.type]} from step ${j + 1}${s.label ? ` (${s.label})` : ''}` })
  })
  return list
}

export function useSites() {
  const [sites, setSites] = useState<Site[]>([])
  useEffect(() => { api<Site[]>('/sites').then(setSites).catch(() => {}) }, [])
  return sites
}

export function useFolders() {
  const [folders, setFolders] = useState<Folder[]>([])
  useEffect(() => { api('/folders').then((r) => setFolders(r.folders)).catch(() => {}) }, [])
  return folders
}

export default function RecipeEditor({ initial, automationId, onClose, onSaved, notice }: {
  initial: RecipeDraft; automationId?: string; onClose: () => void; onSaved: (a: Automation) => void; notice?: string
}) {
  const [d, setD] = useState<RecipeDraft>(() => JSON.parse(JSON.stringify(initial)))
  const [models, setModels] = useState<string[]>([])
  const folders = useFolders()
  const sites = useSites()
  const [saving, setSaving] = useState(false)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => { api('/models').then((r) => setModels(r.models.map((m: any) => m.id))).catch(() => {}) }, [])
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => { if (e.key === 'Escape') onClose() }
    window.addEventListener('keydown', onKey); return () => window.removeEventListener('keydown', onKey)
  }, [onClose])

  const setStep = (i: number, patch: Partial<Step>) => setD({ ...d, steps: d.steps.map((s, j) => (j === i ? { ...s, ...patch } : s)) })
  const move = (i: number, by: number) => { const steps = [...d.steps]; const [s] = steps.splice(i, 1); steps.splice(i + by, 0, s); setD({ ...d, steps }) }
  const addStep = (type: StepType) => {
    const used = new Set(d.steps.map((s) => s.save_as))
    const prefix = SAVE_PREFIX[type] || 'result'
    let n = 1; while (used.has(`${prefix}_${n}`)) n++
    const lastAnswer = [...d.steps].reverse().find((s) => s.type === 'ai')?.save_as
    setD({ ...d, steps: [...d.steps, newStep(type, `${prefix}_${n}`, lastAnswer, folders[0]?.id || '', sites[0]?.host)] })
  }
  const usesFiles = d.steps.some((s) => STEP_KIND[s.type].group === 'files') || d.trigger.type === 'new_file'
  const usesWeb = d.steps.some((s) => STEP_KIND[s.type].group === 'web')

  const save = async () => {
    setError(null)
    if (!d.name.trim()) return setError('Give the automation a name.')
    const unnamed = d.steps.findIndex((s) => !s.label.trim())
    if (unnamed >= 0) return setError(`Step ${unnamed + 1} needs a short description.`)
    const noFolder = d.steps.findIndex((s) => STEP_KIND[s.type].group === 'files' && !s.folder_id)
    if (noFolder >= 0 || (d.trigger.type === 'new_file' && !d.trigger.folder_id)) return setError('Choose a folder for every file step. Add folders in Access & settings first.')
    const badUrl = d.steps.findIndex((s) => STEP_KIND[s.type].group === 'web' && !/^https?:\/\/\S{3,}$/.test(s.url || ''))
    if (badUrl >= 0) return setError(`Step ${badUrl + 1} needs a full web address, starting with https://`)
    const badFill = d.steps.findIndex((s) => s.type === 'web_fill' && (!s.submit?.trim() || (s.fields || []).some((f) => !f.label?.trim())))
    if (badFill >= 0) return setError(`Step ${badFill + 1}: give every field its label and say which button sends the form.`)
    setSaving(true)
    try {
      const steps = d.steps.map((s) => s.type === 'check'
        ? { ...s, checks: (s.checks || []).map((c) => ({ type: c.type, value: CHECK_TYPES[c.type]?.needs === 'number' ? Number(c.value) : c.value ?? null })) }
        : s)
      const body = { name: d.name, description: d.description || null, status: d.status, recipe: { trigger: d.trigger, steps } }
      onSaved(await api<Automation>(automationId ? `/automations/${automationId}` : '/automations', { method: automationId ? 'PUT' : 'POST', json: body }))
    } catch (e: any) { setError(e.message) } finally { setSaving(false) }
  }

  const groups: { title: string; types: StepType[] }[] = [
    { title: 'Think', types: ['ai'] },
    { title: 'Files', types: ['list_files', 'read_files', 'sort_files', 'write_file'] },
    { title: 'Web', types: ['web_read', 'web_changes', 'web_fill'] },
    { title: 'Control', types: ['check', 'ask', 'note'] },
  ]

  return (
    <div className="fixed inset-0 z-50 flex justify-end bg-black/30" onClick={onClose}>
      <div role="dialog" aria-modal="true" aria-labelledby="editor-title" onClick={(e) => e.stopPropagation()}
        className="flex h-full w-full max-w-[760px] flex-col border-l border-line bg-bg">
        <div className="flex h-16 shrink-0 items-center gap-3 border-b border-line px-6">
          <h2 id="editor-title" className="m-0 text-[18px] font-semibold">{automationId ? 'Edit automation' : 'New automation'}</h2>
          <button type="button" onClick={onClose} aria-label="Close" className="ml-auto flex h-10 w-10 items-center justify-center rounded-lg text-text-2 hover:bg-bg-muted hover:text-text"><X size={18} /></button>
        </div>

        <div className="flex-1 overflow-y-auto px-6 py-6">
          <div className="flex flex-col gap-8">
            {notice && <Notice tone="needs" title="Check this draft before you switch it on.">{notice}</Notice>}
            <div className="flex flex-col gap-4">
              <Field label="Name" htmlFor="ed-name"><input id="ed-name" className={inputCls} value={d.name} maxLength={120} placeholder="e.g. Tidy my Downloads" onChange={(e) => setD({ ...d, name: e.target.value })} /></Field>
              <Field label="What it does, in one sentence (optional)" htmlFor="ed-desc"><input id="ed-desc" className={inputCls} value={d.description} maxLength={1000} onChange={(e) => setD({ ...d, description: e.target.value })} /></Field>
            </div>

            <TriggerEditor trigger={d.trigger} folders={folders} onChange={(trigger) => setD({ ...d, trigger })} />

            <div className="flex flex-col gap-3">
              <h3 className="m-0 text-[13px] font-semibold uppercase tracking-[0.06em] text-text-2">Then</h3>
              {usesWeb && sites.length === 0 && (
                <Notice tone="needs" title="lunitiAI can't visit any websites yet." action={<Link to="/access" className="text-[14px] font-medium">Allow websites</Link>}>
                  Choose which websites it may open in Access & settings, then come back.
                </Notice>
              )}
              {usesFiles && folders.length === 0 && (
                <Notice tone="needs" title="lunitiAI can't use any folders yet." action={<Link to="/access" className="text-[14px] font-medium">Give access</Link>}>
                  Choose which folders it may use in Access & settings, then come back.
                </Notice>
              )}
              {d.steps.map((s, i) => (
                <StepEditor key={i} index={i} step={s} count={d.steps.length} results={resultsBefore(d.steps, i)} models={models} folders={folders} sites={sites}
                  onChange={(p) => setStep(i, p)} onMove={(by) => move(i, by)} onRemove={() => setD({ ...d, steps: d.steps.filter((_, j) => j !== i) })} />
              ))}
              <div className="flex flex-col gap-3 rounded-[14px] border border-dashed border-line-strong p-4">
                <span className="text-[13.5px] font-medium text-text-2">Add a step</span>
                {groups.map((g) => (
                  <div key={g.title} className="flex flex-wrap items-center gap-2">
                    <span className="w-16 text-[12.5px] text-text-3">{g.title}</span>
                    {g.types.map((t) => <Button key={t} size="sm" icon={Plus} onClick={() => addStep(t)} title={STEP_KIND[t].help}>{STEP_KIND[t].name}</Button>)}
                  </div>
                ))}
              </div>
            </div>
            {error && <Notice tone="problem" title="Not saved yet.">{error}</Notice>}
          </div>
        </div>

        <div className="flex shrink-0 items-center gap-2.5 border-t border-line px-6 py-4">
          <label className="flex items-center gap-2 text-[14px] text-text-2">
            <input type="checkbox" checked={d.status === 'active'} onChange={(e) => setD({ ...d, status: e.target.checked ? 'active' : 'draft' })} className="h-4 w-4 accent-[var(--control)]" />
            Switched on
          </label>
          <Button variant="ghost" className="ml-auto" onClick={onClose}>Cancel</Button>
          <Button variant="primary" loading={saving} onClick={save}>{automationId ? 'Save changes' : 'Save automation'}</Button>
        </div>
      </div>
    </div>
  )
}

function FolderSelect({ id, value, folders, onChange, needs }: { id: string; value?: string; folders: Folder[]; onChange: (v: string) => void; needs: 'read' | 'organise' }) {
  const chosen = folders.find((f) => f.id === value)
  return (
    <Field label="Folder" htmlFor={id}
      error={chosen && needs === 'organise' && chosen.level === 'read' ? <>“{chosen.label}” is Look only. Change it to Look and organise in <Link to="/access">Access & settings</Link>.</> : undefined}>
      <select id={id} className={inputCls} value={value || ''} onChange={(e) => onChange(e.target.value)}>
        <option value="" disabled>Choose a folder…</option>
        {folders.map((f) => <option key={f.id} value={f.id}>{f.label} · {f.level_label}</option>)}
      </select>
    </Field>
  )
}

function TriggerEditor({ trigger: t, folders, onChange }: { trigger: Trigger; folders: Folder[]; onChange: (t: Trigger) => void }) {
  const opts: { type: Trigger['type']; label: string }[] = [
    { type: 'manual', label: 'When I press Run' }, { type: 'schedule', label: 'On a schedule' }, { type: 'new_file', label: 'When a new file appears' }]
  const pick = (type: Trigger['type']) => onChange(type === 'manual' ? { type } : type === 'schedule'
    ? { type, time: '18:00', days: [0, 1, 2, 3, 4, 5, 6] } : { type, folder_id: folders[0]?.id || '', pattern: '*' })
  return (
    <fieldset className="m-0 flex flex-col gap-3 border-0 p-0">
      <legend className="mb-2 p-0 text-[13px] font-semibold uppercase tracking-[0.06em] text-text-2">When</legend>
      <div className="flex flex-wrap gap-2" role="radiogroup">
        {opts.map((o) => (
          <button key={o.type} type="button" role="radio" aria-checked={t.type === o.type} onClick={() => pick(o.type)}
            className={cx('h-11 rounded-[10px] border px-4 text-[14.5px]', t.type === o.type ? 'border-text font-medium' : 'border-line-strong text-text-2 hover:text-text')}>{o.label}</button>
        ))}
      </div>
      {t.type === 'schedule' && (
        <div className="flex flex-wrap items-end gap-4">
          <Field label="Time" htmlFor="tr-time"><input id="tr-time" type="time" className={cx(inputCls, 'w-[130px]')} value={t.time} onChange={(e) => onChange({ ...t, time: e.target.value })} /></Field>
          <div className="flex flex-col gap-1.5">
            <span className="text-[13.5px] font-medium text-text-2">Days</span>
            <div className="flex gap-1">
              {DAY_SHORT.map((d, i) => {
                const on = t.days.includes(i)
                return <button key={d} type="button" aria-pressed={on} onClick={() => onChange({ ...t, days: on ? t.days.filter((x) => x !== i) : [...t.days, i].sort() })}
                  className={cx('h-11 w-11 rounded-[10px] border text-[13px]', on ? 'border-text bg-bg-muted font-medium' : 'border-line-strong text-text-3')}>{d}</button>
              })}
            </div>
          </div>
          <p className="m-0 basis-full text-[13px] text-text-3">Runs only while lunitiAI is open. If it was closed at that time, it waits for the next one instead of running late.</p>
        </div>
      )}
      {t.type === 'new_file' && (
        <div className="grid grid-cols-[minmax(0,1fr)_180px] gap-3">
          <FolderSelect id="tr-folder" value={t.folder_id} folders={folders} needs="read" onChange={(v) => onChange({ ...t, folder_id: v })} />
          <Field label="Only files like (optional)" htmlFor="tr-pattern"><input id="tr-pattern" className={inputCls} value={t.pattern} placeholder="*.pdf" onChange={(e) => onChange({ ...t, pattern: e.target.value || '*' })} /></Field>
          <p className="col-span-2 m-0 text-[13px] text-text-3">It reacts to files that arrive after you switch it on, once they've finished downloading. The new file names are what it's given to work on.</p>
        </div>
      )}
    </fieldset>
  )
}

function StepEditor({ index, step: s, count, results, models, folders, sites, onChange, onMove, onRemove }: {
  index: number; step: Step; count: number; results: { value: string; label: string }[]; models: string[]; folders: Folder[]; sites: Site[]
  onChange: (p: Partial<Step>) => void; onMove: (by: number) => void; onRemove: () => void
}) {
  const id = (f: string) => `s${index}-${f}`
  const setField = (j: number, p: Partial<FormField>) => onChange({ fields: (s.fields || []).map((f, k) => (k === j ? { ...f, ...p } : f)) })
  const site = s.url ? siteFor(s.url, sites) : null
  const urlError = s.url && s.url !== 'https://' && STEP_KIND[s.type].group === 'web'
    ? (!site ? 'This website isn’t on lunitiAI’s allowed list.' : s.type === 'web_fill' && site.level !== 'fill' ? `lunitiAI may only read ${site.host}. Allow form filling for it first.` : null)
    : null
  const insertInto = (field: 'prompt' | 'content' | 'filename', token: string) => {
    const cur = (s[field] as string) || ''
    onChange({ [field]: `${cur}${cur && !cur.endsWith('\n') && !cur.endsWith(' ') ? ' ' : ''}{{${token}}}` })
  }
  const inserts = (field: 'prompt' | 'content' | 'filename') => (
    <>Insert: {results.map((r) => (
      <button key={r.value} type="button" onClick={() => insertInto(field, r.value)} className="mr-2 text-link underline-offset-2 hover:underline">{r.label.toLowerCase()}</button>
    ))}</>
  )
  const setCheck = (j: number, p: Partial<Check>) => onChange({ checks: (s.checks || []).map((c, k) => (k === j ? { ...c, ...p } : c)) })
  const iconBtn = 'flex h-9 w-9 items-center justify-center rounded-lg text-text-2 hover:bg-bg-muted hover:text-text disabled:opacity-30'

  return (
    <div className={cx('flex flex-col gap-4 rounded-[14px] border p-4', s.type === 'ask' ? 'border-needs-line bg-needs-bg' : 'border-line')}>
      <div className="flex items-center gap-2">
        <span className="font-mono text-[13px] text-text-3">{String(index + 1).padStart(2, '0')}</span>
        <span className="text-[14px] font-semibold">{STEP_KIND[s.type].name}</span>
        <div className="ml-auto flex">
          <button type="button" className={iconBtn} disabled={index === 0} onClick={() => onMove(-1)} aria-label={`Move step ${index + 1} up`}><ArrowUp size={15} /></button>
          <button type="button" className={iconBtn} disabled={index === count - 1} onClick={() => onMove(1)} aria-label={`Move step ${index + 1} down`}><ArrowDown size={15} /></button>
          <button type="button" className={cx(iconBtn, 'hover:text-problem')} disabled={count === 1} onClick={onRemove} aria-label={`Remove step ${index + 1}`}><Trash2 size={15} /></button>
        </div>
      </div>
      <p className="-mt-2 m-0 text-[13px] text-text-3">{STEP_KIND[s.type].help}</p>

      <Field label="Describe this step in a few words" htmlFor={id('label')} hint="This is what you'll see in the recipe and the activity log.">
        <input id={id('label')} className={inputCls} value={s.label} maxLength={200} onChange={(e) => onChange({ label: e.target.value })} />
      </Field>

      {s.type === 'ai' && (<>
        <Field label="Instructions for the AI" htmlFor={id('prompt')} hint={inserts('prompt')}>
          <textarea id={id('prompt')} className={cx(inputCls, 'min-h-[110px] font-mono text-[13.5px]')} value={s.prompt || ''} maxLength={20000} onChange={(e) => onChange({ prompt: e.target.value })} />
        </Field>
        <details className="text-[14px]">
          <summary className="cursor-pointer text-text-2 hover:text-text">More options</summary>
          <div className="mt-3 flex flex-col gap-3">
            <Field label="Background instructions (optional)" htmlFor={id('system')} hint="How the AI should behave, e.g. tone or answer format.">
              <textarea id={id('system')} className={cx(inputCls, 'min-h-[70px]')} value={s.system || ''} maxLength={8000} onChange={(e) => onChange({ system: e.target.value || null })} />
            </Field>
            <div className="grid grid-cols-[minmax(0,1fr)_140px] gap-3">
              <Field label="AI model" htmlFor={id('model')}>
                <select id={id('model')} className={inputCls} value={s.model || ''} onChange={(e) => onChange({ model: e.target.value || null })}>
                  <option value="">Default (set in Access & settings)</option>
                  {s.model && !models.includes(s.model) && <option value={s.model}>{s.model}</option>}
                  {models.map((m) => <option key={m} value={m}>{m}</option>)}
                </select>
              </Field>
              <Field label="Creativity" htmlFor={id('temp')} hint="0 = precise, 2 = creative">
                <input id={id('temp')} type="number" min={0} max={2} step={0.1} className={inputCls} value={s.temperature ?? ''}
                  onChange={(e) => onChange({ temperature: e.target.value === '' ? null : Number(e.target.value) })} />
              </Field>
            </div>
          </div>
        </details>
      </>)}

      {(s.type === 'list_files' || s.type === 'read_files' || s.type === 'sort_files') && (
        <div className="grid grid-cols-[minmax(0,1fr)_180px] gap-3">
          <FolderSelect id={id('folder')} value={s.folder_id} folders={folders} needs={s.type === 'sort_files' ? 'organise' : 'read'} onChange={(v) => onChange({ folder_id: v })} />
          <Field label="Only files like" htmlFor={id('pattern')} hint="* means all files">
            <input id={id('pattern')} className={inputCls} value={s.pattern || '*'} placeholder="*.pdf" onChange={(e) => onChange({ pattern: e.target.value || '*' })} />
          </Field>
        </div>
      )}
      {s.type === 'read_files' && (
        <Field label="Read at most this many files (newest)" htmlFor={id('max')}>
          <input id={id('max')} type="number" min={1} max={20} className={cx(inputCls, 'w-[120px]')} value={s.max_files ?? 10} onChange={(e) => onChange({ max_files: Number(e.target.value) || 1 })} />
        </Field>
      )}
      {s.type === 'sort_files' && (<>
        <fieldset className="m-0 flex flex-col gap-2 border-0 p-0">
          <legend className="mb-1.5 p-0 text-[13.5px] font-medium text-text-2">How should it decide where each file goes?</legend>
          <label className="flex items-start gap-2.5 text-[14.5px]"><input type="radio" className="mt-1 accent-[var(--control)]" checked={s.method !== 'by_ai'} onChange={() => onChange({ method: 'by_type' })} />
            <span>By file type <span className="block text-[13px] text-text-3">Images, PDFs, Documents, Spreadsheets, Presentations, Archives, Installers, Audio, Video, Other</span></span></label>
          <label className="flex items-start gap-2.5 text-[14.5px]"><input type="radio" className="mt-1 accent-[var(--control)]" checked={s.method === 'by_ai'} onChange={() => onChange({ method: 'by_ai' })} />
            <span>Let the AI choose between folders I name <span className="block text-[13px] text-text-3">It only sees file names and can only pick from your list. Anything else is left where it is.</span></span></label>
        </fieldset>
        {s.method === 'by_ai' && (<>
          <Field label="Folders it may choose from (separate with commas)" htmlFor={id('cats')}>
            <input id={id('cats')} className={inputCls} defaultValue={(s.categories || []).join(', ')} placeholder="Invoices, Receipts, Contracts"
              onBlur={(e) => onChange({ categories: e.target.value.split(',').map((x) => x.trim()).filter(Boolean) })} />
          </Field>
          <Field label="Extra guidance for the AI (optional)" htmlFor={id('instr')}>
            <input id={id('instr')} className={inputCls} value={s.instructions || ''} maxLength={1000} placeholder="e.g. Bank statements count as Receipts" onChange={(e) => onChange({ instructions: e.target.value || null })} />
          </Field>
        </>)}
        <label className="flex items-start gap-2.5 rounded-[10px] bg-bg-subtle p-3 text-[14.5px]">
          <input type="checkbox" className="mt-1 h-4 w-4 accent-[var(--control)]" checked={s.confirm !== false} onChange={(e) => onChange({ confirm: e.target.checked })} />
          <span>Show me the plan and ask before moving anything <span className="block text-[13px] text-text-3">Recommended. Either way, every move is recorded and can be undone.</span></span>
        </label>
      </>)}

      {s.type === 'write_file' && (<>
        <FolderSelect id={id('folder')} value={s.folder_id} folders={folders} needs="organise" onChange={(v) => onChange({ folder_id: v })} />
        <Field label="File name" htmlFor={id('fname')} hint="If a file with this name exists, lunitiAI adds a number instead of overwriting.">
          <input id={id('fname')} className={inputCls} value={s.filename || ''} maxLength={120} onChange={(e) => onChange({ filename: e.target.value })} />
        </Field>
        <Field label="What to write in it" htmlFor={id('content')} hint={inserts('content')}>
          <textarea id={id('content')} className={cx(inputCls, 'min-h-[80px] font-mono text-[13.5px]')} value={s.content || ''} onChange={(e) => onChange({ content: e.target.value })} />
        </Field>
      </>)}

      {(s.type === 'web_read' || s.type === 'web_changes' || s.type === 'web_fill') && (<>
        <Field label="Web address" htmlFor={id('url')} error={urlError ? <>{urlError} <Link to="/access">Open Access & settings</Link></> : undefined}
          hint={site ? `On ${site.host} · ${site.level_label}` : 'Copy it from your browser’s address bar.'}>
          <input id={id('url')} className={cx(inputCls, 'font-mono text-[13.5px]')} value={s.url || ''} maxLength={500} placeholder="https://example.com/page" onChange={(e) => onChange({ url: e.target.value.trim() })} />
        </Field>
        {s.type !== 'web_fill' && (
          <details className="text-[14px]">
            <summary className="cursor-pointer text-text-2 hover:text-text">Only part of the page (optional)</summary>
            <div className="mt-3">
              <Field label="Part of the page (CSS selector)" htmlFor={id('sel')} hint="e.g. #price or .main-article. Leave empty to read the whole page. Useful so adverts or dates don't count as changes.">
                <input id={id('sel')} className={cx(inputCls, 'font-mono text-[13.5px]')} value={s.selector || ''} maxLength={200} onChange={(e) => onChange({ selector: e.target.value || null })} />
              </Field>
            </div>
          </details>
        )}
      </>)}

      {s.type === 'web_fill' && (<>
        <div className="flex flex-col gap-2">
          <span className="text-[13.5px] font-medium text-text-2">Fields to fill in</span>
          <span className="-mt-1 text-[13px] text-text-3">Use the label you see next to each field on the page. lunitiAI never fills in passwords or payment details.</span>
          {(s.fields || []).map((f, j) => (
            <div key={j} className="grid grid-cols-[minmax(0,0.8fr)_minmax(0,1.2fr)_auto] gap-2">
              <input aria-label={`Field ${j + 1} label`} className={inputCls} placeholder="Field label, e.g. Your name" value={f.label || ''} maxLength={120} onChange={(e) => setField(j, { label: e.target.value })} />
              <input aria-label={`Field ${j + 1} value`} className={inputCls} placeholder="What to type" value={f.value} maxLength={2000} onChange={(e) => setField(j, { value: e.target.value })} />
              <button type="button" className={iconBtn} disabled={(s.fields || []).length === 1} onClick={() => onChange({ fields: (s.fields || []).filter((_, k) => k !== j) })} aria-label={`Remove field ${j + 1}`}><X size={15} /></button>
            </div>
          ))}
          <p className="m-0 text-[13px] text-text-3">A value can include {results.map((r) => <code key={r.value} className="mr-1.5 text-text-2">{`{{${r.value}}}`}</code>)}</p>
          <Button size="sm" variant="ghost" icon={Plus} className="self-start" onClick={() => onChange({ fields: [...(s.fields || []), { label: '', value: '' }] })}>Add a field</Button>
        </div>
        <Field label="The button that sends the form" htmlFor={id('submit')} hint="Its text as shown on the page, e.g. Send or Submit.">
          <input id={id('submit')} className={inputCls} value={s.submit || ''} maxLength={120} onChange={(e) => onChange({ submit: e.target.value })} />
        </Field>
        <div className="rounded-[10px] border border-needs-line bg-needs-bg p-3 text-[13.5px] text-needs">Before anything is sent, lunitiAI shows you the filled-in values and a screenshot and waits for your OK. This can't be turned off.</div>
      </>)}

      {s.type === 'check' && (<>
        <Field label="Which result to check" htmlFor={id('target')}>
          <select id={id('target')} className={inputCls} value={s.target} onChange={(e) => onChange({ target: e.target.value })}>
            {results.map((a) => <option key={a.value} value={a.value}>{a.label}</option>)}
          </select>
        </Field>
        <div className="flex flex-col gap-2">
          <span className="text-[13.5px] font-medium text-text-2">Continue only if it…</span>
          {(s.checks || []).map((c, j) => (
            <div key={j} className="flex gap-2">
              <select aria-label={`Check ${j + 1}`} className={cx(inputCls, 'w-[230px] shrink-0')} value={c.type} onChange={(e) => setCheck(j, { type: e.target.value, value: '' })}>
                {Object.entries(CHECK_TYPES).map(([t, v]) => <option key={t} value={t}>{v.label}</option>)}
              </select>
              {CHECK_TYPES[c.type]?.needs
                ? <input aria-label={`Value for check ${j + 1}`} className={inputCls} type={CHECK_TYPES[c.type].needs === 'number' ? 'number' : 'text'}
                    placeholder={CHECK_TYPES[c.type].placeholder} value={c.value ?? ''} onChange={(e) => setCheck(j, { value: e.target.value })} />
                : <div className="flex-1" />}
              <button type="button" className={iconBtn} disabled={(s.checks || []).length === 1} onClick={() => onChange({ checks: (s.checks || []).filter((_, k) => k !== j) })} aria-label={`Remove check ${j + 1}`}><X size={15} /></button>
            </div>
          ))}
          <Button size="sm" variant="ghost" icon={Plus} className="self-start" onClick={() => onChange({ checks: [...(s.checks || []), { type: 'contains_any', value: '' }] })}>Add a rule</Button>
        </div>
      </>)}

      {s.type === 'ask' && (<>
        <Field label="What should lunitiAI ask you?" htmlFor={id('q')}>
          <input id={id('q')} className={inputCls} value={s.question || ''} maxLength={1000} placeholder="e.g. Save this summary?" onChange={(e) => onChange({ question: e.target.value })} />
        </Field>
        <Field label="Show me this while I decide" htmlFor={id('show')}>
          <select id={id('show')} className={inputCls} value={s.show || ''} onChange={(e) => onChange({ show: e.target.value || null })}>
            <option value="">Nothing extra</option>
            {results.map((a) => <option key={a.value} value={a.value}>{a.label}</option>)}
          </select>
        </Field>
      </>)}

      {s.type === 'note' && (
        <Field label="What should be recorded?" htmlFor={id('text')} hint="Recorded in lunitiAI's activity log only. Nothing outside lunitiAI is touched.">
          <input id={id('text')} className={inputCls} value={s.text || ''} maxLength={1000} onChange={(e) => onChange({ text: e.target.value })} />
        </Field>
      )}
    </div>
  )
}

/** "Describe it": the AI drafts a recipe, which always opens in the editor switched off for review. */
export function DescribeIt({ initialText = '', onDraft, compact }: { initialText?: string; onDraft: (d: RecipeDraft) => void; compact?: boolean }) {
  const [text, setText] = useState(initialText)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const go = async () => {
    if (busy || text.trim().length < 3) return
    setBusy(true); setError(null)
    try {
      const r = await api<{ draft: any }>('/automations/draft', { method: 'POST', json: { sentence: text } })
      onDraft({ name: r.draft.name, description: r.draft.description, status: 'draft', trigger: r.draft.recipe.trigger, steps: r.draft.recipe.steps })
    } catch (e: any) { setError(e.message) } finally { setBusy(false) }
  }
  return (
    <div className="flex flex-col gap-2.5">
      {!compact && <label htmlFor="describe" className="text-[13.5px] font-medium text-text-2">Describe what you'd like automated</label>}
      <div className="flex flex-col gap-2 sm:flex-row">
        <input id="describe" aria-label="Describe what you'd like automated" className={inputCls} value={text} maxLength={2000}
          placeholder="e.g. Every evening, sort my Downloads into folders by type and ask me first"
          onChange={(e) => setText(e.target.value)} onKeyDown={(e) => { if (e.key === 'Enter') go() }} />
        <Button variant="secondary" icon={Sparkles} loading={busy} disabled={text.trim().length < 3} onClick={go}>{busy ? 'Drafting…' : 'Draft it for me'}</Button>
      </div>
      {busy && <p role="status" className="m-0 text-[13.5px] text-text-2">The AI is writing a draft recipe. You'll review it before anything is switched on.</p>}
      {error && <Notice tone="problem" title="No draft this time.">{error}</Notice>}
    </div>
  )
}
