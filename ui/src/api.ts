/* API client, shared types and the product's plain-language vocabulary. */

export async function api<T = any>(path: string, opts: RequestInit & { json?: unknown } = {}): Promise<T> {
  const { json, ...rest } = opts
  let res: Response
  try {
    res = await fetch(`/api${path}`, {
      ...rest,
      headers: { ...(json !== undefined ? { 'Content-Type': 'application/json' } : {}), ...(rest.headers || {}) },
      body: json !== undefined ? JSON.stringify(json) : rest.body,
    })
  } catch {
    throw new Error("lunitiAI's engine isn't running. Start it and try again.")
  }
  let data: any = null
  try { data = await res.json() } catch { /* not JSON */ }
  if (!res.ok) {
    const d = data?.detail
    const msg = Array.isArray(d)
      ? d.map((x: any) => String(x.msg).replace(/^Value error, /, '')).join(' ')
      : d || `Something went wrong (HTTP ${res.status}).`
    throw new Error(msg)
  }
  return data as T
}

export const requestId = () => (crypto.randomUUID ? crypto.randomUUID() : Math.random().toString(36).slice(2))

/* ---------- types ---------- */
export type StepType = 'ai' | 'check' | 'ask' | 'note' | 'list_files' | 'read_files' | 'sort_files' | 'write_file' | 'web_read' | 'web_changes' | 'web_fill'
export interface Check { type: string; value?: string | number | null }
export interface Step {
  type: StepType; label: string
  prompt?: string; system?: string | null; model?: string | null; temperature?: number | null; save_as?: string
  target?: string; checks?: Check[]
  question?: string; show?: string | null
  text?: string
  folder_id?: string; pattern?: string; max_files?: number
  method?: 'by_type' | 'by_ai'; categories?: string[]; instructions?: string | null; confirm?: boolean
  filename?: string; content?: string
  url?: string; selector?: string | null; fields?: FormField[]; submit?: string
}
export interface FormField { label?: string | null; selector?: string | null; value: string }
export type Trigger =
  | { type: 'manual' }
  | { type: 'schedule'; time: string; days: number[] }
  | { type: 'new_file'; folder_id: string; pattern: string }
export interface Recipe { trigger: Trigger; steps: Step[] }
export interface SiteNeed { host: string; needs: 'read' | 'fill'; granted: string | null; ok: boolean }
export interface AccessNeed { folder_id: string; label: string | null; needs: 'read' | 'organise'; granted: string | null; ok: boolean }
export interface Automation {
  id: string; name: string; description: string | null; status: 'draft' | 'active'; recipe: Recipe
  created_at: string; updated_at: string; last_run_status: RunStatus | null; access: AccessNeed[]; sites: SiteNeed[]
  stats: { runs: number; completed: number; failed: number; waiting: number; declined: number; running: number; last_run_at: string | null }
  runs?: Run[]
}
export type RunStatus = 'running' | 'waiting_for_you' | 'completed' | 'failed' | 'declined' | 'stopped'
export interface LogEvent { id: number; created_at: string; kind: string; message: string; detail: string | null; screenshot?: string | null; run_id?: string | null; ai_call_id?: string | null; automation_name?: string; automation_id?: string }
export interface Approval {
  id: string; run_id: string; step_index: number; kind: 'ask' | 'confirm'; question: string; preview: string | null
  status: 'pending' | 'approved' | 'declined'; created_at: string; decided_at: string | null; note: string | null; screenshot?: string | null
  input?: string; automation_name?: string; automation_id?: string; step_type?: StepType
}
export interface StepResult { index: number; type: StepType; status: 'done' | 'failed'; ai_call_id?: string; output?: string; skipped?: string[]; screenshot?: string; verdict?: { passed: boolean; checks: { type: string; passed: boolean; detail: string }[] } }
export interface Change { id: number; action: 'move' | 'create'; src: string | null; dst: string; created_at: string; undone_at: string | null; undo_note: string | null }
export interface Run {
  id: string; automation_id: string; automation_name?: string; status: RunStatus; recipe: Recipe; input: string
  current_step: number; outputs: Record<string, string>; step_results: StepResult[]; summary: string | null
  progress: string | null; trigger: 'manual' | 'schedule' | 'new_file'
  created_at: string; completed_at: string | null; events?: LogEvent[]; approvals?: Approval[]; changes?: Change[]
}
export interface Site { id: string; host: string; label: string; level: 'read' | 'fill'; level_label: string }
export interface Folder { id: string; path: string; label: string; level: 'read' | 'organise'; level_label: string; exists: boolean }
export interface AICall {
  id: string; created_at: string; completed_at: string | null; source: string; run_id: string | null; prompt: string
  system_prompt: string | null; temperature: number | null; response: string | null; model_requested: string
  model_used: string | null; provider: string; upstream_provider: string | null; status: 'running' | 'success' | 'failed'
  latency_ms: number | null; total_ms: number | null; input_tokens: number | null; output_tokens: number | null
  total_tokens: number | null; fallback_attempts: number | null; error: string | null; error_type: string | null
  plain_error: string | null; events?: LogEvent[]
}

/* ---------- vocabulary ---------- */
export type Tone = 'needs' | 'running' | 'done' | 'problem' | 'neutral'
export const RUN_STATUS: Record<RunStatus, { label: string; tone: Tone }> = {
  running: { label: 'Running', tone: 'running' },
  waiting_for_you: { label: 'Waiting for you', tone: 'needs' },
  completed: { label: 'Finished', tone: 'done' },
  failed: { label: 'Stopped by a problem', tone: 'problem' },
  declined: { label: 'You said no', tone: 'neutral' },
  stopped: { label: 'You stopped it', tone: 'neutral' },
}

export const STEP_KIND: Record<StepType, { name: string; kind: string; help: string; group: 'think' | 'files' | 'web' | 'control' }> = {
  ai: { name: 'Ask the AI', kind: 'AI decides', group: 'think', help: 'The AI reads, sorts, summarises or writes something. Its answer is kept for later steps.' },
  check: { name: 'Check the answer', kind: 'Check · stops if it fails', group: 'control', help: 'lunitiAI checks an earlier answer. If a check fails, the run stops and nothing after it happens.' },
  ask: { name: 'Ask me first', kind: 'You decide', group: 'control', help: 'The run pauses and waits for your OK on the Home screen.' },
  note: { name: 'Record a note', kind: 'Recorded in lunitiAI', group: 'control', help: 'Writes a note in the activity log. It does not touch anything outside lunitiAI.' },
  list_files: { name: 'Look at files', kind: 'Looks only', group: 'files', help: 'Lists the files in one of your folders. Changes nothing.' },
  read_files: { name: 'Read files', kind: 'Looks only', group: 'files', help: 'Reads the text of files (text, CSV, Markdown, PDF) so the AI can use it. Changes nothing.' },
  sort_files: { name: 'Sort files into folders', kind: 'Organises files · can be undone', group: 'files', help: 'Moves files into subfolders, by type or by the AI’s choice. Never deletes or overwrites; every move can be undone.' },
  write_file: { name: 'Save a text file', kind: 'Adds a file · can be undone', group: 'files', help: 'Saves a new text file, e.g. a summary. Never overwrites an existing file.' },
  web_read: { name: 'Read a web page', kind: 'Looks only', group: 'web', help: 'Opens a page on an allowed website in lunitiAI’s own browser and reads its text. Takes a screenshot.' },
  web_changes: { name: 'Check a page for changes', kind: 'Looks only · remembers the last version', group: 'web', help: 'Reads a page and tells you what was added or removed since the last run. The first run just remembers it.' },
  web_fill: { name: 'Fill in a web form', kind: 'Fills a form · always asks before sending', group: 'web', help: 'Fills in a form on an allowed website and shows you the values and a screenshot. Nothing is sent until you say yes. Never fills in passwords or payment details.' },
}

export const CHECK_TYPES: Record<string, { label: string; needs?: 'text' | 'number'; placeholder?: string }> = {
  not_empty: { label: "Isn't empty" },
  contains_any: { label: 'Contains at least one of', needs: 'text', placeholder: 'positive, neutral, negative' },
  contains_all: { label: 'Contains all of', needs: 'text', placeholder: 'order, refund' },
  not_contains: { label: "Doesn't contain", needs: 'text', placeholder: 'sorry, error' },
  max_length: { label: 'Is at most (characters)', needs: 'number', placeholder: '600' },
  min_length: { label: 'Is at least (characters)', needs: 'number', placeholder: '20' },
}

export const DAY_NAMES = ['Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday', 'Sunday']
export const DAY_SHORT = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun']

export function describeTrigger(t: Trigger | undefined, folders: Folder[] = []): string {
  if (!t || t.type === 'manual') return 'You press Run'
  if (t.type === 'schedule') {
    const d = [...t.days].sort()
    const days = d.length === 7 ? 'Every day' : d.join() === '0,1,2,3,4' ? 'Every weekday'
      : d.join() === '5,6' ? 'Every weekend day' : `Every ${d.map((x) => DAY_NAMES[x]).join(', ').replace(/, ([^,]*)$/, ' and $1')}`
    return `${days} at ${t.time}`
  }
  const f = folders.find((x) => x.id === t.folder_id)
  return `A new ${t.pattern && t.pattern !== '*' ? `${t.pattern} ` : ''}file appears in ${f ? `“${f.label}”` : 'a folder'}`
}

/* ---------- formatting ---------- */
export const fmtTime = (iso?: string | null) => (iso ? new Date(iso).toLocaleTimeString(undefined, { hour: '2-digit', minute: '2-digit' }) : '')
export const fmtDateTime = (iso?: string | null) =>
  iso ? new Date(iso).toLocaleString(undefined, { month: 'short', day: 'numeric', hour: '2-digit', minute: '2-digit' }) : '—'
export const fmtMs = (ms?: number | null) => (ms == null ? '—' : ms < 1000 ? `${ms} ms` : `${(ms / 1000).toFixed(ms < 10000 ? 1 : 0)} s`)
export const fmtNum = (n?: number | null) => (n == null ? '—' : n.toLocaleString())
export function timeAgo(iso?: string | null) {
  if (!iso) return ''
  const s = Math.max(0, (Date.now() - new Date(iso).getTime()) / 1000)
  if (s < 50) return 'just now'
  if (s < 3600) return `${Math.round(s / 60)} min ago`
  if (s < 86400) return `${Math.round(s / 3600)} h ago`
  return fmtDateTime(iso)
}
export function greeting() {
  const h = new Date().getHours()
  return h < 12 ? 'Good morning' : h < 18 ? 'Good afternoon' : 'Good evening'
}
export const plural = (n: number, one: string, many = `${one}s`) => `${n} ${n === 1 ? one : many}`
export const fileName = (p: string) => p.split(/[\\/]/).pop() || p

export const screenshotUrl = (name: string) => `/api/screenshots/${encodeURIComponent(name)}`
export function hostOf(url: string): string | null {
  try { const u = new URL(url); return /^https?:$/.test(u.protocol) ? u.hostname.toLowerCase() : null } catch { return null }
}
export function siteFor(url: string, sites: Site[]): Site | null {
  const h = hostOf(url)
  if (!h) return null
  return sites.find((s) => h === s.host || h.endsWith(`.${s.host}`)) || null
}

/* ---------- the browser agent ---------- */
export type TaskStatus = 'planning' | 'awaiting_approval' | 'running' | 'waiting_for_you' | 'completed' | 'failed' | 'stopped'
export type AgentStepKind = 'plan' | 'think' | 'action' | 'check' | 'approval' | 'signin' | 'question' | 'report' | 'error'
export interface AgentStep {
  id: number; kind: AgentStepKind; title: string; detail: string | null; action: Record<string, any> | null
  url: string | null; screenshot: string | null; ok: 0 | 1 | null; created_at: string
}
export type Pending =
  | { kind: 'plan'; sites: string[]; needs_signin: string[]; needs_ok: string[] }
  | { kind: 'action'; action: Record<string, any>; title: string; reason: string; preview: string | null; screenshot?: string | null }
  | { kind: 'signin' | 'captcha'; url: string; site: string; window_open?: boolean; screenshot?: string | null }
  | { kind: 'question'; question: string; screenshot?: string | null }
  | { kind: 'retry'; error?: string; reason?: 'restart'; screenshot?: string | null }
export interface CheckedDoc { kind: 'google_doc'; url: string; title: string; title_set: boolean; paragraphs_expected: number; paragraphs_found: number; headings_expected?: number; headings_found?: number; method?: string; leftover_marks?: number; links_expected?: number; links_saved?: number; sources?: { links: number; links_visited: number; unvisited: string[] }; verified: boolean }
export interface Report { summary: string; evidence: string[]; checked?: CheckedDoc[]; notes?: string[]; final_url?: string | null; screenshot?: string | null; actions?: number; pages_read?: string[] }
export interface AgentTask {
  id: string; instruction: string; status: TaskStatus; understanding: string | null; plan: string[]; plan_progress: number
  notes: string[]; report: Report | null; pending: Pending | null; stop_requested: boolean; created_at: string
  completed_at: string | null; steps: AgentStep[]; ai_calls: number
}
export interface TaskSummary { id: string; instruction: string; status: TaskStatus; understanding: string | null; created_at: string; completed_at: string | null; report: Report | null; actions: number; last_screenshot: string | null }
export interface BrowserState { open: boolean; tabs: { index: number; title: string; url: string; active: boolean }[]; url: string; title: string; loading: boolean; signin_window_open?: boolean; busy?: boolean }

export const TASK_STATUS: Record<TaskStatus, { label: string; tone: Tone }> = {
  planning: { label: 'Planning', tone: 'running' },
  awaiting_approval: { label: 'Plan needs your OK', tone: 'needs' },
  running: { label: 'Working', tone: 'running' },
  waiting_for_you: { label: 'Waiting for you', tone: 'needs' },
  completed: { label: 'Done', tone: 'done' },
  failed: { label: 'Stopped by a problem', tone: 'problem' },
  stopped: { label: 'Stopped', tone: 'neutral' },
}
export const ACTIVE_TASK: TaskStatus[] = ['planning', 'awaiting_approval', 'running', 'waiting_for_you']
