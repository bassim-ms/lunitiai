import { STEP_KIND, type Step, type Tone } from '../api'
import { StatusText, cx } from './ui'

export interface StepProgress { tone: Tone; label: string }

/** Numbered recipe steps in plain language. `progress` (run view) adds a status per step. */
export default function StepList({ steps, progress }: { steps: Step[]; progress?: (StepProgress | null)[] }) {
  return (
    <ol className="m-0 list-none border-t border-line p-0">
      {steps.map((s, i) => {
        const isAsk = s.type === 'ask'
        const p = progress?.[i]
        return (
          <li key={i} className={cx('flex gap-4 border-b border-line py-4 pl-1 pr-3', isAsk && 'bg-needs-bg')}>
            <span className={cx('w-7 shrink-0 pt-0.5 font-mono text-[13px]', isAsk ? 'text-needs' : 'text-text-3')}>{String(i + 1).padStart(2, '0')}</span>
            <div className="flex min-w-0 flex-1 flex-col gap-0.5">
              <span className={cx('text-[16px]', isAsk && 'font-medium')}>{s.label}</span>
              <span className={cx('text-[13px]', isAsk ? 'text-needs' : 'text-text-3')}>{STEP_KIND[s.type].kind}</span>
            </div>
            {p && <div className="pt-0.5"><StatusText tone={p.tone}>{p.label}</StatusText></div>}
          </li>
        )
      })}
    </ol>
  )
}
