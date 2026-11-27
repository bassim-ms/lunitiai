/* Ledger design-system components. Tokens live in index.css; see docs/DESIGN_SYSTEM.md. */
import type { ButtonHTMLAttributes, ReactNode } from 'react'
import { Link } from 'react-router-dom'
import { ArrowLeft, Loader2, type LucideIcon } from 'lucide-react'
import type { Tone } from '../api'

export const cx = (...c: (string | false | null | undefined)[]) => c.filter(Boolean).join(' ')

/* ---------- Button ---------- */
type Variant = 'primary' | 'secondary' | 'ghost' | 'danger'
const VARIANTS: Record<Variant, string> = {
  primary: 'bg-accent text-on-accent hover:bg-accent-hover',
  secondary: 'border border-line-strong bg-bg text-text hover:bg-bg-subtle',
  ghost: 'text-text-2 hover:text-text hover:bg-bg-muted',
  danger: 'border border-problem-line bg-bg text-problem hover:bg-problem-bg',
}
export function Button({ variant = 'secondary', size = 'md', loading, icon: Icon, children, className, ...p }:
  ButtonHTMLAttributes<HTMLButtonElement> & { variant?: Variant; size?: 'md' | 'sm'; loading?: boolean; icon?: LucideIcon }) {
  return (
    <button type="button" {...p} disabled={p.disabled || loading} aria-busy={loading || undefined}
      className={cx('inline-flex shrink-0 items-center justify-center gap-2 rounded-[10px] font-medium transition-colors duration-100',
        'disabled:cursor-not-allowed disabled:opacity-50', size === 'md' ? 'h-11 px-4 text-[15px]' : 'h-9 px-3 text-[14px]',
        VARIANTS[variant], className)}>
      {loading ? <Loader2 size={16} className="animate-spin" aria-hidden /> : Icon && <Icon size={16} aria-hidden />}
      {children}
    </button>
  )
}

/* ---------- Form fields ---------- */
export const inputCls = 'w-full rounded-[10px] border border-line-strong bg-bg px-3.5 py-2.5 text-[15px] text-text placeholder:text-text-3 outline-none focus:border-focus focus:ring-[3px] focus:ring-focus-soft'

/** The lunitiAI mark: an "L" on enamel white with three dots in baby blue, green and orange. */
export function Logo({ size = 24 }: { size?: number }) {
  return (
    <svg width={size} height={size} viewBox="0 0 32 32" aria-hidden>
      <rect x="1" y="1" width="30" height="30" rx="9" fill="var(--bg)" stroke="var(--line-strong)" />
      <path d="M10.5 8.5v15h9" stroke="var(--text)" strokeWidth="2.8" fill="none" strokeLinecap="round" strokeLinejoin="round" />
      <circle cx="17" cy="10" r="2.4" fill="#BFDDF7" /><circle cx="22.5" cy="13.5" r="2.4" fill="#C7EBD5" /><circle cx="22.5" cy="20" r="2.4" fill="#FFDDB9" />
    </svg>
  )
}

export function Field({ label, hint, error, htmlFor, children }: { label: ReactNode; hint?: ReactNode; error?: ReactNode; htmlFor?: string; children: ReactNode }) {
  return (
    <div className="flex flex-col gap-1.5">
      <label htmlFor={htmlFor} className="text-[13.5px] font-medium text-text-2">{label}</label>
      {children}
      {error ? <p className="m-0 text-[13px] text-problem">{error}</p> : hint && <p className="m-0 text-[13px] text-text-3">{hint}</p>}
    </div>
  )
}

/* ---------- Layout ---------- */
export function PageHeader({ title, intro, action, back }: { title: ReactNode; intro?: ReactNode; action?: ReactNode; back?: { to: string; label: string } }) {
  return (
    <header className="flex flex-col gap-3">
      {back && <Link to={back.to} className="inline-flex w-fit items-center gap-1.5 text-[14px] text-text-2 hover:text-text"><ArrowLeft size={14} aria-hidden />{back.label}</Link>}
      <div className="flex flex-wrap items-start gap-x-6 gap-y-4">
        <div className="flex min-w-0 flex-[1_1_420px] flex-col gap-1.5">
          <h1 className="m-0 text-[30px] font-semibold leading-[1.15] tracking-[-0.02em]">{title}</h1>
          {intro && <p className="m-0 max-w-[620px] text-[16px] text-text-2">{intro}</p>}
        </div>
        {action && <div className="flex flex-wrap items-center gap-2.5">{action}</div>}
      </div>
    </header>
  )
}

const TONE_TEXT: Record<Tone, string> = { needs: 'text-needs', running: 'text-running', done: 'text-done', problem: 'text-problem', neutral: 'text-text-2' }
const TONE_DOT: Record<Tone, string> = { needs: 'bg-needs', running: 'bg-running', done: 'bg-done', problem: 'bg-problem', neutral: 'bg-text-3' }
const TONE_PILL: Record<Tone, string> = { needs: 'bg-needs-fill text-needs', running: 'bg-running-fill text-running', done: 'bg-done-fill text-done', problem: 'bg-problem-fill text-problem', neutral: 'bg-bg-muted text-text-2' }

export function SectionLabel({ children, count, tone = 'neutral', action, id }: { children: ReactNode; count?: number; tone?: Tone; action?: ReactNode; id?: string }) {
  return (
    <div className="flex items-center gap-2.5">
      <h2 id={id} className={cx('m-0 text-[13px] font-semibold uppercase tracking-[0.06em]', TONE_TEXT[tone])}>{children}</h2>
      {count != null && <span className={cx('min-w-[22px] rounded-full px-1.5 text-center font-mono text-[12px] font-medium leading-[20px]', TONE_PILL[tone])}>{count}</span>}
      {action && <div className="ml-auto text-[14px]">{action}</div>}
    </div>
  )
}

export function Panel({ children, tone, className, as: As = 'section', ...rest }: { children: ReactNode; tone?: 'needs' | 'problem'; className?: string; as?: 'section' | 'article' | 'div' } & Record<string, any>) {
  return (
    <As {...rest} className={cx('rounded-[16px] border p-5 sm:px-6',
      tone === 'needs' ? 'border-needs-line bg-needs-bg' : tone === 'problem' ? 'border-problem-line bg-problem-bg'
        : 'border-line bg-bg shadow-[var(--shadow-card)]', className)}>
      {children}
    </As>
  )
}

/** A status in plain words, as a soft pastel pill: blue running, green done, orange needs you, rose problem. */
export function StatusText({ tone, children, pulse }: { tone: Tone; children: ReactNode; pulse?: boolean }) {
  return (
    <span className={cx('inline-flex items-center gap-1.5 whitespace-nowrap rounded-full px-2.5 py-[3px] text-[12.5px] font-medium leading-[18px]', TONE_PILL[tone])}>
      <span aria-hidden className={cx('h-[6px] w-[6px] rounded-full', TONE_DOT[tone], pulse && 'animate-pulse')} />{children}
    </span>
  )
}

export function EmptyState({ title, children, action }: { title: string; children?: ReactNode; action?: ReactNode }) {
  return (
    <div className="flex flex-col items-start gap-2 rounded-[14px] border border-dashed border-line-strong px-6 py-7">
      <p className="m-0 text-[15px] font-medium">{title}</p>
      {children && <p className="m-0 max-w-[560px] text-[14px] text-text-2">{children}</p>}
      {action && <div className="mt-2">{action}</div>}
    </div>
  )
}

export function Notice({ tone = 'info', title, children, action }: { tone?: 'info' | 'problem' | 'needs'; title?: ReactNode; children?: ReactNode; action?: ReactNode }) {
  const t = { info: 'border-line bg-bg-subtle', problem: 'border-problem-line bg-problem-bg', needs: 'border-needs-line bg-needs-bg' }[tone]
  return (
    <div role={tone === 'problem' ? 'alert' : 'status'} className={cx('flex flex-wrap items-center gap-x-4 gap-y-2 rounded-[12px] border px-4 py-3 text-[14px]', t)}>
      <div className="min-w-0 flex-[1_1_320px]">
        {title && <p className={cx('m-0 font-medium', tone === 'problem' && 'text-problem', tone === 'needs' && 'text-needs')}>{title}</p>}
        {children && <div className="text-text-2">{children}</div>}
      </div>
      {action}
    </div>
  )
}

export function Loading({ label = 'Loading…' }: { label?: string }) {
  return <p role="status" className="m-0 flex items-center gap-2 py-6 text-[14px] text-text-2"><Loader2 size={15} className="animate-spin" aria-hidden />{label}</p>
}

export function Switch({ checked, onChange, label, disabled }: { checked: boolean; onChange: (v: boolean) => void; label: string; disabled?: boolean }) {
  return (
    <button type="button" role="switch" aria-checked={checked} aria-label={label} disabled={disabled} onClick={() => onChange(!checked)}
      className={cx('inline-flex h-11 items-center gap-2.5 rounded-[10px] px-3.5 text-[14px] font-semibold transition-colors disabled:opacity-50',
        checked ? 'bg-done-bg text-done' : 'bg-bg-muted text-text-2')}>
      <span aria-hidden className={cx('relative h-5 w-9 rounded-full transition-colors', checked ? 'bg-done' : 'bg-line-strong')}>
        <span className={cx('absolute top-0.5 h-4 w-4 rounded-full bg-white transition-all', checked ? 'left-[18px]' : 'left-0.5')} />
      </span>
      {checked ? 'On' : 'Off'}
    </button>
  )
}

export function Quote({ children, className }: { children: ReactNode; className?: string }) {
  return <blockquote className={cx('m-0 whitespace-pre-wrap break-words rounded-[10px] border border-line bg-bg px-4 py-3.5 text-[14.5px] leading-[1.6]', className)}>{children}</blockquote>
}

/** A screenshot lunitiAI took; opens full size in a new tab. */
export function Screenshot({ name, alt, className }: { name: string; alt: string; className?: string }) {
  const src = `/api/screenshots/${encodeURIComponent(name)}`
  return (
    <a href={src} target="_blank" rel="noreferrer" className={cx('block w-fit overflow-hidden rounded-[10px] border border-line hover:border-line-strong', className)}>
      <img src={src} alt={alt} loading="lazy" className="block h-auto w-full max-w-[520px]" />
    </a>
  )
}

export function Tabs<T extends string>({ value, onChange, items }: { value: T; onChange: (v: T) => void; items: { id: T; label: string }[] }) {
  return (
    <div role="tablist" className="flex gap-1 border-b border-line">
      {items.map((it) => (
        <button key={it.id} role="tab" type="button" aria-selected={value === it.id} onClick={() => onChange(it.id)}
          className={cx('-mb-px h-11 border-b-2 px-3 text-[14.5px] font-medium',
            value === it.id ? 'border-text text-text' : 'border-transparent text-text-2 hover:text-text')}>{it.label}</button>
      ))}
    </div>
  )
}
