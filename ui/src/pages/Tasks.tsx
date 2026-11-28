/* Every task the browser agent has done, newest first. */
import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { api, type TaskSummary } from '../api'
import { EmptyState, Loading, PageHeader } from '../components/ui'
import { TaskRow } from './Agent'

export default function Tasks() {
  const [items, setItems] = useState<TaskSummary[] | null>(null)
  useEffect(() => {
    const load = () => api<TaskSummary[]>('/agent/tasks?limit=100').then(setItems).catch(() => setItems([]))
    load()
    const t = setInterval(load, 5000)
    return () => clearInterval(t)
  }, [])
  return (
    <div className="mx-auto flex max-w-[980px] flex-col gap-8">
      <PageHeader title="Tasks" intro="Everything the browser agent has done, with every step, screenshot and AI call kept on this computer." />
      {!items ? <Loading /> : items.length === 0 ? (
        <EmptyState title="No tasks yet" action={<Link to="/">Give lunitiAI its first task →</Link>}>
          Describe something you’d like done in a browser, and it will plan it, ask for your OK, and do it while you watch.
        </EmptyState>
      ) : (
        <ul className="m-0 flex list-none flex-col gap-2 p-0">{items.map((t) => <TaskRow key={t.id} t={t} />)}</ul>
      )}
    </div>
  )
}
