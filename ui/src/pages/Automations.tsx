import { useEffect, useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { Plus } from 'lucide-react'
import { api, describeTrigger, plural, RUN_STATUS, timeAgo, type Automation } from '../api'
import { useApp } from '../App'
import RecipeEditor, { BLANK_DRAFT, DescribeIt, useFolders, type RecipeDraft } from '../components/RecipeEditor'
import { Button, EmptyState, Loading, Notice, PageHeader, Panel, StatusText } from '../components/ui'

export const DRAFT_NOTICE = 'The AI wrote this from your description. Read each step, check the folders and timing, then switch it on and save.'

export default function Automations() {
  const { tick } = useApp()
  const nav = useNavigate()
  const folders = useFolders()
  const [list, setList] = useState<Automation[] | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [editor, setEditor] = useState<{ initial: RecipeDraft; notice?: string } | null>(null)

  useEffect(() => { api<Automation[]>('/automations').then(setList).catch((e) => setError(e.message)) }, [tick])

  return (
    <div className="mx-auto flex max-w-[1040px] flex-col gap-8">
      <PageHeader title="Automations" intro="Jobs lunitiAI does for you, written as simple recipes you can read and change."
        action={<Button variant="primary" icon={Plus} onClick={() => setEditor({ initial: BLANK_DRAFT })}>New automation</Button>} />
      <Panel><DescribeIt onDraft={(d) => setEditor({ initial: d, notice: DRAFT_NOTICE })} /></Panel>

      {error && <Notice tone="problem" title="Couldn't load your automations.">{error}</Notice>}
      {!list && !error && <Loading />}
      {list && list.length === 0 && (
        <EmptyState title="You don't have any automations yet." action={<Button variant="primary" icon={Plus} onClick={() => setEditor({ initial: BLANK_DRAFT })}>Create your first one</Button>}>
          Describe one above, or build it step by step: the AI reads or writes something, lunitiAI checks it, and asks you before anything important.
        </EmptyState>
      )}
      {list && list.length > 0 && (
        <ul className="m-0 list-none border-t border-line p-0">
          {list.map((a) => (
            <li key={a.id} className="flex flex-wrap items-center gap-x-6 gap-y-2 border-b border-line px-1 py-5">
              <div className="flex min-w-0 flex-[1_1_380px] flex-col gap-1">
                <Link to={`/automations/${a.id}`} className="w-fit text-[17px] font-semibold text-text">{a.name}</Link>
                {a.description && <p className="m-0 text-[14.5px] text-text-2">{a.description}</p>}
                <p className="m-0 text-[13px] text-text-3">
                  {describeTrigger(a.recipe.trigger, folders)} · {plural(a.recipe.steps.length, 'step')} · {a.stats.runs ? `ran ${plural(a.stats.runs, 'time')}, last ${timeAgo(a.stats.last_run_at)}` : 'never run'}
                </p>
              </div>
              <div className="flex items-center gap-5">
                {a.stats.running > 0 && <StatusText tone="running" pulse>Running</StatusText>}
                {a.stats.waiting > 0 && <StatusText tone="needs">{a.stats.waiting} waiting for you</StatusText>}
                {a.last_run_status && !a.stats.waiting && !a.stats.running && <StatusText tone={RUN_STATUS[a.last_run_status].tone}>Last run: {RUN_STATUS[a.last_run_status].label.toLowerCase()}</StatusText>}
                <span className={a.status === 'active' ? 'text-[13.5px] font-medium text-done' : 'text-[13.5px] font-medium text-text-3'}>{a.status === 'active' ? 'On' : 'Off'}</span>
              </div>
            </li>
          ))}
        </ul>
      )}
      {editor && <RecipeEditor initial={editor.initial} notice={editor.notice} onClose={() => setEditor(null)} onSaved={(a) => nav(`/automations/${a.id}`)} />}
    </div>
  )
}
