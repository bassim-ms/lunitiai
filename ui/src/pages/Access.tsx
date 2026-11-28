import { useEffect, useState } from 'react'
import { FolderPlus } from 'lucide-react'
import { api, fmtDateTime, type Folder, type Site } from '../api'
import { useApp } from '../App'
import { Button, Field, Loading, Notice, PageHeader, Panel, cx, inputCls } from '../components/ui'

const LEVELS = [
  { id: 'read', label: 'Look only', help: 'List and read files. Changes nothing.' },
  { id: 'organise', label: 'Look and organise', help: 'Also move files into subfolders and add new files. Never deletes or overwrites; every change can be undone.' },
] as const

interface Preset { id: string; name: string; base_url: string; cost: string; help: string; key_url: string | null }

/** Step one for a new person: choose an AI service and paste their own key (kept in Windows Credential Manager). */
function AIConnection({ s, onChanged }: { s: any; onChanged: (settings: any) => void }) {
  const [presets, setPresets] = useState<Preset[]>([])
  const [presetId, setPresetId] = useState('custom')
  const [name, setName] = useState<string>(s.provider)
  const [baseUrl, setBaseUrl] = useState<string>(s.base_url)
  const [key, setKey] = useState('')
  const [busy, setBusy] = useState(false)
  const [result, setResult] = useState<any>(null)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    api<Preset[]>('/connection/presets').then((p) => {
      setPresets(p)
      setPresetId(p.find((x) => x.base_url && x.base_url === s.base_url)?.id || 'custom')
    }).catch(() => {})
  }, [])
  const preset = presets.find((p) => p.id === presetId)
  const choose = (p: Preset) => { setPresetId(p.id); setResult(null); if (p.id !== 'custom') { setName(p.name); setBaseUrl(p.base_url) } }

  const saveAndTest = async () => {
    setBusy(true); setError(null); setResult(null)
    try {
      let n = await api('/connection', { method: 'PUT', json: { provider_name: name.trim() || 'AI service', base_url: baseUrl.trim(), api_key: key.trim() || null } })
      const t = await api<any>('/settings/test', { method: 'POST' })
      if (t.ok) {
        const m = await api<any>('/models')
        const ids: string[] = (m.models || []).map((x: any) => x.id)
        if (ids.length && !ids.includes(n.default_model)) n = await api('/settings', { method: 'PUT', json: { default_model: ids[0] } })
      }
      setKey(''); setResult(t); onChanged(n)
    } catch (e: any) { setError(e.message) } finally { setBusy(false) }
  }
  const forget = async () => {
    if (!confirm('Remove the saved AI key from this computer?')) return
    try { onChanged(await api('/connection/key', { method: 'DELETE' })); setResult(null) } catch (e: any) { setError(e.message) }
  }

  return (
    <section aria-labelledby="ai-conn" id="ai" className="flex flex-col gap-4">
      <div className="flex flex-col gap-1">
        <h2 id="ai-conn" className="m-0 text-[13px] font-semibold uppercase tracking-[0.06em] text-text-2">AI connection</h2>
        <p className="m-0 text-[14.5px] text-text-2">
          {s.key_configured ? <>lunitiAI is connected to <strong className="font-medium text-text">{s.provider}</strong>.</> : 'lunitiAI needs an AI service to think with. Pick one and paste your own key: it stays on this computer, in Windows Credential Manager.'}
        </p>
      </div>
      <Panel className="flex flex-col gap-5">
        <div role="radiogroup" aria-label="AI service" className="grid grid-cols-1 gap-2 sm:grid-cols-2 lg:grid-cols-3">
          {presets.map((p) => (
            <button key={p.id} type="button" role="radio" aria-checked={presetId === p.id} onClick={() => choose(p)}
              className={cx('flex flex-col items-start gap-1 rounded-[12px] border px-4 py-3 text-left transition-colors',
                presetId === p.id ? 'border-focus bg-accent-soft ring-[3px] ring-focus-soft' : 'border-line bg-bg hover:border-line-strong')}>
              <span className="flex w-full items-center gap-2"><span className="font-medium">{p.name}</span>
                {p.cost && <span className={cx('ml-auto rounded-full px-2 text-[11.5px] font-medium leading-[20px]',
                  p.cost === 'Paid' ? 'bg-needs-fill text-needs' : 'bg-done-fill text-done')}>{p.cost}</span>}</span>
            </button>
          ))}
        </div>
        {preset && <p className="-mt-1 m-0 text-[14px] text-text-2">{preset.help} {preset.key_url && <a href={preset.key_url} target="_blank" rel="noreferrer">Get a key ↗</a>}</p>}
        <div className="grid gap-4 sm:grid-cols-2">
          <Field label="Name" htmlFor="conn-name"><input id="conn-name" className={inputCls} value={name} maxLength={60} onChange={(e) => setName(e.target.value)} /></Field>
          <Field label="Service address" htmlFor="conn-url" hint={presetId !== 'custom' ? 'Filled in for you.' : 'Ends in /v1 for most services.'}>
            <input id="conn-url" className={cx(inputCls, 'font-mono text-[13.5px]')} value={baseUrl} placeholder="https://…/v1" onChange={(e) => setBaseUrl(e.target.value)} />
          </Field>
        </div>
        <Field label="Your key" htmlFor="conn-key" hint={s.key_configured ? 'A key is saved (hidden). Paste a new one only to replace it.' : 'Paste it here. lunitiAI never shows it again.'}>
          <input id="conn-key" type="password" autoComplete="off" spellCheck={false} className={cx(inputCls, 'font-mono text-[13.5px]')} value={key}
            placeholder={s.key_configured ? '••••••••••••••••' : 'Paste your key'} onChange={(e) => setKey(e.target.value)} />
        </Field>
        <div className="flex flex-wrap items-center gap-2.5">
          <Button variant="primary" loading={busy} disabled={!/^https?:\/\/\S{3,}$/.test(baseUrl.trim()) || (!s.key_configured && !key.trim())} onClick={saveAndTest}>Save and test</Button>
          {s.key_configured && <Button variant="ghost" onClick={forget}>Forget the key</Button>}
        </div>
        {error && <Notice tone="problem" title="Not saved.">{error}</Notice>}
        {result && <Notice tone={result.ok ? 'info' : 'problem'} title={result.ok ? `Connected. ${result.message.replace(/^Connected to [^.]*\.\s*/, '')}` : result.message}>
          {fmtDateTime(result.checked_at)}{result.latency_ms != null && ` · answered in ${result.latency_ms} ms`}</Notice>}
      </Panel>
    </section>
  )
}

const SITE_LEVELS = [
  { id: 'read', label: 'Read pages', help: 'Open pages and read them. Changes nothing.' },
  { id: 'fill', label: 'Read pages and fill in forms', help: 'Also fill in forms. Every form is shown to you before it is sent. Never passwords or payment details.' },
] as const

/** The websites lunitiAI may open in its own browser: the only places its web steps can reach. */
function Websites() {
  const [sites, setSites] = useState<Site[] | null>(null)
  const [text, setText] = useState('')
  const [level, setLevel] = useState<'read' | 'fill'>('read')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const load = () => api<Site[]>('/sites').then(setSites).catch((e) => setError(e.message))
  useEffect(() => { load() }, [])

  const add = async () => {
    if (!text.trim()) return
    setBusy(true); setError(null)
    try { await api('/sites', { method: 'POST', json: { site: text, level } }); setText(''); await load() }
    catch (e: any) { setError(e.message) } finally { setBusy(false) }
  }
  const change = async (s: Site, lvl: 'read' | 'fill') => {
    try { await api('/sites', { method: 'POST', json: { site: s.host, level: lvl, label: s.label } }); await load() } catch (e: any) { setError(e.message) }
  }
  const remove = async (s: Site) => {
    if (!confirm(`Stop lunitiAI from visiting ${s.host}? Automations that use it will stop at that step until you add it back.`)) return
    try { await api(`/sites/${s.id}`, { method: 'DELETE' }); await load() } catch (e: any) { setError(e.message) }
  }

  return (
    <section aria-labelledby="sites" className="flex flex-col gap-4">
      <div className="flex flex-col gap-1">
        <h2 id="sites" className="m-0 text-[13px] font-semibold uppercase tracking-[0.06em] text-text-2">Websites automations may visit</h2>
        <p className="m-0 text-[14.5px] text-text-2">Automations open these in lunitiAI's own browser, separate from yours. It can't see your bookmarks, logins or cookies. Anything a page tries to load from other sites is blocked. (The browser agent doesn't use this list: it asks you about each task's plan instead.)</p>
      </div>
      {!sites ? <Loading /> : sites.length === 0 ? (
        <p className="m-0 text-[14.5px]">None yet, so automations can't open any websites.</p>
      ) : (
        <ul className="m-0 list-none border-t border-line p-0">
          {sites.map((s) => (
            <li key={s.id} className="flex flex-wrap items-center gap-x-4 gap-y-2 border-b border-line py-3.5">
              <div className="flex min-w-0 flex-[1_1_300px] flex-col">
                <span className="font-medium">{s.host}</span>
                <span className="text-[12.5px] text-text-3">Includes pages like www.{s.host} and shop.{s.host}</span>
              </div>
              <select aria-label={`Access level for ${s.host}`} className="h-10 rounded-[10px] border border-line-strong bg-bg px-3 text-[14px]" value={s.level} onChange={(e) => change(s, e.target.value as any)}>
                {SITE_LEVELS.map((l) => <option key={l.id} value={l.id}>{l.label}</option>)}
              </select>
              <Button size="sm" variant="ghost" onClick={() => remove(s)}>Remove</Button>
            </li>
          ))}
        </ul>
      )}
      <Panel className="flex flex-col gap-4">
        <fieldset className="m-0 flex flex-col gap-2 border-0 p-0">
          <legend className="mb-1.5 p-0 text-[13.5px] font-medium text-text-2">When adding a website, allow lunitiAI to</legend>
          {SITE_LEVELS.map((l) => (
            <label key={l.id} className="flex items-start gap-2.5 text-[14.5px]">
              <input type="radio" name="site-level" className="mt-1 accent-[var(--control)]" checked={level === l.id} onChange={() => setLevel(l.id)} />
              <span><span className="font-medium">{l.label}</span><span className="block text-[13px] text-text-3">{l.help}</span></span>
            </label>
          ))}
        </fieldset>
        <Field label="Website" htmlFor="site-input" hint="Type its name (example.com) or paste any address from it.">
          <div className="flex gap-2">
            <input id="site-input" className={inputCls} value={text} placeholder="example.com" onChange={(e) => setText(e.target.value)} onKeyDown={(e) => { if (e.key === 'Enter') add() }} />
            <Button loading={busy} disabled={!text.trim()} onClick={add}>Add website</Button>
          </div>
        </Field>
        {error && <Notice tone="problem" title="That website wasn't added.">{error}</Notice>}
      </Panel>
    </section>
  )
}

/** The folders lunitiAI may use: the only places its file steps can reach. */
function Folders() {
  const [folders, setFolders] = useState<Folder[] | null>(null)
  const [suggestions, setSuggestions] = useState<{ label: string; path: string }[]>([])
  const [path, setPath] = useState('')
  const [level, setLevel] = useState<'read' | 'organise'>('organise')
  const [busy, setBusy] = useState<string | null>(null)
  const [error, setError] = useState<string | null>(null)
  const load = () => api('/folders').then((r) => { setFolders(r.folders); setSuggestions(r.suggestions) }).catch((e) => setError(e.message))
  useEffect(() => { load() }, [])

  const add = async (p: string, label?: string) => {
    setBusy(p); setError(null)
    try { await api('/folders', { method: 'POST', json: { path: p, level, label } }); setPath(''); await load() }
    catch (e: any) { setError(e.message) } finally { setBusy(null) }
  }
  const change = async (f: Folder, lvl: 'read' | 'organise') => {
    try { await api('/folders', { method: 'POST', json: { path: f.path, level: lvl, label: f.label } }); await load() } catch (e: any) { setError(e.message) }
  }
  const remove = async (f: Folder) => {
    if (!confirm(`Stop lunitiAI from using “${f.label}”? Automations that use it will stop at that step until you add it back.`)) return
    try { await api(`/folders/${f.id}`, { method: 'DELETE' }); await load() } catch (e: any) { setError(e.message) }
  }

  return (
    <section aria-labelledby="folders" className="flex flex-col gap-4">
      <div className="flex flex-col gap-1">
        <h2 id="folders" className="m-0 text-[13px] font-semibold uppercase tracking-[0.06em] text-text-2">Folders lunitiAI may use</h2>
        <p className="m-0 text-[14.5px] text-text-2">lunitiAI can only see and change files in the folders listed here, and nothing inside them is ever deleted.</p>
      </div>
      {!folders ? <Loading /> : folders.length === 0 ? (
        <p className="m-0 text-[14.5px]">None yet, so lunitiAI can't touch any of your files.</p>
      ) : (
        <ul className="m-0 list-none border-t border-line p-0">
          {folders.map((f) => (
            <li key={f.id} className="flex flex-wrap items-center gap-x-4 gap-y-2 border-b border-line py-3.5">
              <div className="flex min-w-0 flex-[1_1_300px] flex-col">
                <span className="font-medium">{f.label}</span>
                <span className="truncate font-mono text-[12.5px] text-text-3">{f.path}</span>
                {!f.exists && <span className="text-[13px] text-problem">This folder no longer exists.</span>}
              </div>
              <select aria-label={`Access level for ${f.label}`} className="h-10 rounded-[10px] border border-line-strong bg-bg px-3 text-[14px]" value={f.level} onChange={(e) => change(f, e.target.value as any)}>
                {LEVELS.map((l) => <option key={l.id} value={l.id}>{l.label}</option>)}
              </select>
              <Button size="sm" variant="ghost" onClick={() => remove(f)}>Remove</Button>
            </li>
          ))}
        </ul>
      )}
      <Panel className="flex flex-col gap-4">
        <fieldset className="m-0 flex flex-col gap-2 border-0 p-0">
          <legend className="mb-1.5 p-0 text-[13.5px] font-medium text-text-2">When adding a folder, allow lunitiAI to</legend>
          {LEVELS.map((l) => (
            <label key={l.id} className="flex items-start gap-2.5 text-[14.5px]">
              <input type="radio" name="level" className="mt-1 accent-[var(--control)]" checked={level === l.id} onChange={() => setLevel(l.id)} />
              <span><span className="font-medium">{l.label}</span><span className="block text-[13px] text-text-3">{l.help}</span></span>
            </label>
          ))}
        </fieldset>
        {suggestions.length > 0 && (
          <div className="flex flex-wrap items-center gap-2">
            <span className="text-[13.5px] text-text-2">Add:</span>
            {suggestions.map((sg) => <Button key={sg.path} size="sm" icon={FolderPlus} loading={busy === sg.path} onClick={() => add(sg.path, sg.label)}>{sg.label}</Button>)}
          </div>
        )}
        <Field label="Or paste a folder's full path" htmlFor="folder-path" hint="In File Explorer, click the address bar and copy it, e.g. C:\Users\you\Documents\Invoices">
          <div className="flex gap-2">
            <input id="folder-path" className={cx(inputCls, 'font-mono text-[13.5px]')} value={path} onChange={(e) => setPath(e.target.value)} onKeyDown={(e) => { if (e.key === 'Enter' && path.trim()) add(path) }} />
            <Button loading={busy === path} disabled={!path.trim()} onClick={() => add(path)}>Add folder</Button>
          </div>
        </Field>
        {error && <Notice tone="problem" title="That folder wasn't added.">{error}</Notice>}
      </Panel>
    </section>
  )
}

export default function Access() {
  const { applyTheme, refresh } = useApp()
  const [s, setS] = useState<any>(null)
  const [models, setModels] = useState<{ id: string; owned_by?: string; execution_status?: string | null }[]>([])
  const [modelsError, setModelsError] = useState<string | null>(null)
  const [saved, setSaved] = useState(false)
  const [error, setError] = useState<string | null>(null)

  const loadModels = () => api('/models').then((r) => { setModels(r.models); setModelsError(r.error) }).catch((e) => setModelsError(e.message))
  useEffect(() => { api('/settings').then(setS).catch((e) => setError(e.message)); loadModels() }, [])

  const save = async (patch: Record<string, string | boolean>) => {
    try {
      const n = await api('/settings', { method: 'PUT', json: patch }); setS(n)
      if (typeof patch.theme === 'string') applyTheme(patch.theme)
      setSaved(true); setTimeout(() => setSaved(false), 1500)
    } catch (e: any) { setError(e.message) }
  }
  if (error && !s) return <div className="mx-auto max-w-[1040px]"><Notice tone="problem" title="Couldn't load settings.">{error}</Notice></div>
  if (!s) return <div className="mx-auto max-w-[1040px]"><Loading /></div>

  return (
    <div className="mx-auto flex max-w-[1040px] flex-col gap-8">
      <PageHeader title="Access & settings" intro="What lunitiAI can reach, and how it connects to its AI."
        action={saved ? <span role="status" className="text-[14px] font-medium text-done">Saved</span> : undefined} />

      <AIConnection s={s} onChanged={(n) => { setS(n); loadModels(); refresh() }} />
      <Folders />
      <Websites />

      <section aria-labelledby="reach" className="flex flex-col gap-3">
        <h2 id="reach" className="m-0 text-[13px] font-semibold uppercase tracking-[0.06em] text-text-2">Everything else</h2>
        <ul className="m-0 list-none border-t border-line p-0 text-[15px]">
          <li className="flex flex-wrap items-baseline gap-x-4 gap-y-1 border-b border-line py-3.5"><span className="min-w-[180px] font-medium">AI service</span><span className="text-text-2">{s.key_configured ? `Connected to ${s.provider}` : 'Not connected yet'}</span></li>
          <li className="flex flex-wrap items-baseline gap-x-4 gap-y-1 border-b border-line py-3.5"><span className="min-w-[180px] font-medium">Other folders</span><span className="text-text-2">No access. System folders can never be added.</span></li>
          <li className="flex flex-wrap items-baseline gap-x-4 gap-y-1 border-b border-line py-3.5"><span className="min-w-[180px] font-medium">Browser agent</span><span className="text-text-2">Public websites, only after you approve the task's plan. Never your own computer or local network.</span></li>
          <li className="flex flex-wrap items-baseline gap-x-4 gap-y-1 border-b border-line py-3.5"><span className="min-w-[180px] font-medium">Email and other apps</span><span className="text-text-2">No access.</span></li>
        </ul>
      </section>

      <div className="flex flex-wrap items-start gap-6">
        <Panel className="flex min-w-0 flex-[1_1_320px] flex-col gap-4">
          <h2 className="m-0 text-[17px] font-semibold">Preferences</h2>
          <Field label="Default AI model" htmlFor="default-model" hint={modelsError ? `Couldn't list models: ${modelsError}` : 'Used whenever a step doesn\'t pick its own. "auto:reliable" lets the service choose a model that is working well right now.'}>
            <select id="default-model" className={inputCls} value={s.default_model} onChange={(e) => save({ default_model: e.target.value })}>
              {!models.some((m) => m.id === s.default_model) && <option value={s.default_model}>{s.default_model}</option>}
              {models.map((m) => <option key={m.id} value={m.id}>{m.id}{m.owned_by && m.owned_by !== 'router' ? ` · ${m.owned_by}` : ''}</option>)}
            </select>
          </Field>
          <label className="flex items-start gap-2.5 text-[14.5px]">
            <input type="checkbox" className="mt-1 h-4 w-4 accent-[var(--control)]" checked={!!s.show_browser} onChange={(e) => save({ show_browser: e.target.checked })} />
            <span>Show the browser window while automations work<span className="block text-[13px] text-text-3">Watch it open pages and fill in forms. Turn off to have it work in the background; screenshots are kept either way.</span></span>
          </label>
          <label className="flex items-start gap-2.5 text-[14.5px]">
            <input type="checkbox" className="mt-1 h-4 w-4 accent-[var(--control)]" checked={!!s.agent_show_window} onChange={(e) => save({ agent_show_window: e.target.checked })} />
            <span>Open the agent’s browser as a normal Edge window (recommended)<span className="block text-[13px] text-text-3">You can watch it work there as well as on the Agent page. If you turn this off it works hidden, but many search engines then refuse it with “are you a robot?” checks.</span></span>
          </label>
          <label className="flex items-start gap-2.5 text-[14.5px]">
            <input type="checkbox" className="mt-1 h-4 w-4 accent-[var(--control)]" checked={!!s.agent_allow_local} onChange={(e) => save({ agent_allow_local: e.target.checked })} />
            <span>Allow local test sites<span className="block text-[13px] text-text-3">Lets the agent open addresses on this computer or your local network (like 127.0.0.1). Off by default; only turn on for testing.</span></span>
          </label>
          <fieldset className="m-0 flex flex-col gap-1.5 border-0 p-0">
            <legend className="mb-1.5 text-[13.5px] font-medium text-text-2">Appearance</legend>
            <div className="flex gap-2">
              {([['dark', 'Luniti (dark)'], ['light', 'Marble (light)']] as const).map(([t, label]) => (
                <button key={t} type="button" aria-pressed={s.theme === t} onClick={() => save({ theme: t })}
                  className={cx('h-11 rounded-[10px] border px-4 text-[14.5px]', s.theme === t ? 'border-text font-medium' : 'border-line-strong text-text-2')}>{label}</button>
              ))}
            </div>
          </fieldset>
        </Panel>
      </div>

      <p className="m-0 text-[13px] text-text-3">lunitiAI engine running since {fmtDateTime(s.started_at)}. Your data is stored on this computer only.</p>
    </div>
  )
}
