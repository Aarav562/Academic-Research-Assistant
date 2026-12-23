import { CircleAlert, CircleCheck, X } from 'lucide-react'
import { dismissToast, useToasts } from '../lib/toast'
import { IconButton } from './ui'

export function Toasts() {
  return (
    <div className="toasts" role="status">
      {useToasts().map((t) => (
        <div key={t.id} className={`toast ${t.tone ?? ''}`}>
          {t.tone ? <CircleAlert size={18} aria-hidden /> : <CircleCheck size={18} aria-hidden />}
          <span className="toast-text">{t.text}</span>
          {t.action && <button type="button" className="toast-action" onClick={() => { t.action!.run(); dismissToast(t.id) }}>{t.action.label}</button>}
          <IconButton label="Dismiss" onClick={() => dismissToast(t.id)}><X size={15} /></IconButton>
        </div>
      ))}
    </div>
  )
}
