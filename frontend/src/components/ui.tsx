import type { ReactNode } from 'react'
import type { Color } from '../types'
import { COLOR_STYLES } from './colors'

export function ColorDots({ colors }: { colors: Color[] }) {
  return (
    <span className="inline-flex gap-0.5">
      {colors.map((c) => (
        <span key={c} title={c} className={`inline-block h-2.5 w-2.5 rounded-full ${COLOR_STYLES[c]}`} />
      ))}
    </span>
  )
}

export function Modal({
  title,
  onClose,
  children,
  large = false,
}: {
  title: string
  onClose: () => void
  children: ReactNode
  /** Fill 75% of the screen's width and height. */
  large?: boolean
}) {
  return (
    <div
      className={`fixed inset-0 z-50 flex justify-center bg-black/70 sm:items-center ${large ? 'items-center' : 'items-end'}`}
      onClick={onClose}
      role="dialog"
      aria-modal="true"
      aria-label={title}
    >
      <div
        className={
          large
            ? 'flex h-[75vh] w-[75vw] flex-col overflow-y-auto rounded-2xl bg-slate-900 p-4 shadow-xl sm:overflow-hidden'
            : 'max-h-[92vh] w-full overflow-y-auto rounded-t-2xl bg-slate-900 p-4 shadow-xl sm:max-w-lg sm:rounded-2xl'
        }
        onClick={(e) => e.stopPropagation()}
      >
        <div className="mb-3 flex items-center justify-between gap-2">
          <h2 className="text-lg font-semibold">{title}</h2>
          <button onClick={onClose} className="rounded-lg px-3 py-1 text-slate-400 hover:bg-slate-800" aria-label="Close">
            ✕
          </button>
        </div>
        {children}
      </div>
    </div>
  )
}

export function Button({
  children,
  onClick,
  variant = 'secondary',
  disabled,
  className = '',
  title,
  type = 'button',
}: {
  children: ReactNode
  onClick?: () => void
  variant?: 'primary' | 'secondary' | 'danger'
  disabled?: boolean
  className?: string
  title?: string
  /** 'button' by default, so a Button inside a form never submits it by accident. */
  type?: 'button' | 'submit'
}) {
  const styles = {
    primary: 'bg-red-600 hover:bg-red-500 text-white',
    secondary: 'bg-slate-800 hover:bg-slate-700 text-slate-100',
    danger: 'bg-slate-800 hover:bg-red-900 text-red-300',
  }[variant]
  return (
    <button
      type={type}
      title={title}
      disabled={disabled}
      onClick={onClick}
      className={`rounded-lg px-3 py-2 text-sm font-medium transition disabled:opacity-40 ${styles} ${className}`}
    >
      {children}
    </button>
  )
}
