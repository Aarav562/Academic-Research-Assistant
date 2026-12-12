import { X } from 'lucide-react'
import { useEffect, useRef, useState, useSyncExternalStore, type ButtonHTMLAttributes, type ReactNode } from 'react'

export function useMedia(query: string) {
  return useSyncExternalStore(
    (notify) => {
      const media = matchMedia(query)
      media.addEventListener('change', notify)
      return () => media.removeEventListener('change', notify)
    },
    () => matchMedia(query).matches,
  )
}

export const useIsMobile = () => useMedia('(max-width: 760px)')

export function IconButton({ label, children, ...props }: { label: string } & ButtonHTMLAttributes<HTMLButtonElement>) {
  return (
    <button type="button" {...props} className={`icon-button ${props.className ?? ''}`} aria-label={label} title={label}>
      {children}
    </button>
  )
}

/**
 * A side panel. Beside the page on desktop, where the rest stays usable; on phones a sheet over it,
 * where the native modal dialog keeps focus inside.
 */
export function Panel({ label, className, sheet, onClose, actions, children }: {
  label: string
  className: string
  sheet: boolean
  onClose: () => void
  actions?: ReactNode
  children: ReactNode
}) {
  const ref = useRef<HTMLDialogElement>(null)
  const close = useRef(onClose)
  close.current = onClose

  useEffect(() => {
    const dialog = ref.current!
    const opener = document.activeElement
    if (sheet) dialog.showModal()
    else dialog.show()
    dialog.querySelector<HTMLElement>('[data-autofocus]')?.focus()
    return () => {
      dialog.close()
      if (opener instanceof HTMLElement && opener.isConnected) opener.focus({ preventScroll: true })
    }
  }, [sheet])

  return (
    <dialog
      ref={ref}
      className={`panel ${className} ${sheet ? 'sheet' : ''}`}
      aria-label={label}
      onCancel={(e) => {
        if (e.target !== e.currentTarget) return // a file picker inside was cancelled
        e.preventDefault()
        close.current()
      }}
      onKeyDown={(e) => {
        if (e.key === 'Escape' && !sheet) {
          e.stopPropagation()
          close.current()
        }
      }}
      onClick={(e) => e.target === e.currentTarget && sheet && close.current()}
    >
      <div className="panel-inner">
        <header className="panel-header">
          <h2>{label}</h2>
          {actions}
          <IconButton label="Close" onClick={onClose}>
            <X size={18} />
          </IconButton>
        </header>
        {children}
      </div>
    </dialog>
  )
}

/** Asks for a second click in place, instead of opening a dialog. */
export function ConfirmButton({ label, question, confirm, onConfirm, icon }: {
  label: string
  question: string
  confirm: string
  onConfirm: () => void
  icon?: ReactNode
}) {
  const [asking, setAsking] = useState(false)
  if (!asking) {
    return icon ? (
      <IconButton label={label} onClick={() => setAsking(true)}>{icon}</IconButton>
    ) : (
      <button type="button" className="button quiet" onClick={() => setAsking(true)}>{label}</button>
    )
  }
  return (
    <span className="confirm" role="group" aria-label={question} onKeyDown={(e) => e.key === 'Escape' && setAsking(false)}>
      <span>{question}</span>
      <button type="button" className="button danger" autoFocus onClick={() => { setAsking(false); onConfirm() }}>{confirm}</button>
      <button type="button" className="button quiet" onClick={() => setAsking(false)}>Cancel</button>
    </span>
  )
}

export function Notice({ tone, children, action }: { tone?: 'error'; children: ReactNode; action?: ReactNode }) {
  return (
    <div className={`notice ${tone ?? ''}`} role={tone === 'error' ? 'alert' : undefined}>
      <div>{children}</div>
      {action}
    </div>
  )
}
