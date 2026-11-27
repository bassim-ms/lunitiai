import { useState } from 'react'
import { Link } from 'react-router-dom'
import { api, timeAgo, type Approval } from '../api'
import { Button, Notice, Panel, Quote, Screenshot, inputCls } from './ui'

/** A "Needs your OK" item: the question, what lunitiAI produced, and a clear yes / no. */
export default function ApprovalCard({ approval, onDecided }: { approval: Approval; onDecided: () => void }) {
  const [busy, setBusy] = useState<null | 'approve' | 'decline'>(null)
  const [note, setNote] = useState('')
  const [showNote, setShowNote] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const titleId = `ap-${approval.id}`

  const decide = async (decision: 'approve' | 'decline') => {
    if (busy) return
    setBusy(decision); setError(null)
    try {
      await api(`/approvals/${approval.id}/decision`, { method: 'POST', json: { decision, note: note || null } })
      onDecided()
    } catch (e: any) { setError(e.message); setBusy(null) }
  }

  return (
    <Panel as="article" tone="needs" aria-labelledby={titleId} className="flex flex-col gap-4">
      <div className="flex flex-col gap-1">
        <h3 id={titleId} className="m-0 text-[18px] font-semibold leading-snug tracking-[-0.01em]">{approval.question}</h3>
        {approval.input && (
          <p className="m-0 line-clamp-2 text-[14px] text-text-2">It started from: “{approval.input}”</p>
        )}
      </div>
      {approval.preview && (
        <div className="flex flex-col gap-1.5">
          <span className="text-[13px] font-medium text-text-2">{
            approval.step_type === 'web_fill' ? 'What will be sent (nothing has been sent yet)'
              : approval.kind === 'confirm' ? 'The plan (nothing has been moved yet)' : 'What lunitiAI came up with'}</span>
          <Quote className="max-h-[260px] overflow-auto">{approval.preview}</Quote>
        </div>
      )}
      {approval.screenshot && (
        <div className="flex flex-col gap-1.5">
          <span className="text-[13px] font-medium text-text-2">What the page looks like now (click to enlarge)</span>
          <Screenshot name={approval.screenshot} alt="Screenshot of the filled-in form, before sending" />
        </div>
      )}
      {showNote && (
        <div className="flex flex-col gap-1.5">
          <label htmlFor={`note-${approval.id}`} className="text-[13px] font-medium text-text-2">Note for the record (optional)</label>
          <input id={`note-${approval.id}`} className={inputCls} value={note} maxLength={1000} onChange={(e) => setNote(e.target.value)} />
        </div>
      )}
      {error && <Notice tone="problem" title="That didn't go through.">{error}</Notice>}
      <div className="flex flex-wrap items-center gap-2.5">
        <Button variant="primary" loading={busy === 'approve'} disabled={!!busy} onClick={() => decide('approve')}>Yes, go ahead</Button>
        <Button variant="secondary" loading={busy === 'decline'} disabled={!!busy} onClick={() => decide('decline')}>No, stop here</Button>
        {!showNote && <Button variant="ghost" disabled={!!busy} onClick={() => setShowNote(true)}>Add a note</Button>}
        <span className="ml-auto text-[13px] text-text-3">
          From <Link to={`/automations/${approval.automation_id}`}>{approval.automation_name}</Link> · {timeAgo(approval.created_at)}
        </span>
      </div>
    </Panel>
  )
}
