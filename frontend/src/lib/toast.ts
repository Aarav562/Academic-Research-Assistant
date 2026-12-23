import { useSyncExternalStore } from 'react'

/** Short messages about something that finished while you were on another page. */
export interface Toast {
  id: number
  text: string
  tone?: 'error'
  action?: { label: string; run: () => void }
}

const SECONDS = 7
let toasts: Toast[] = []
let next = 1
const listeners = new Set<() => void>()
const change = (list: Toast[]) => {
  toasts = list
  listeners.forEach((notify) => notify())
}

export const dismissToast = (id: number) => change(toasts.filter((t) => t.id !== id))

export function toast(text: string, options: Omit<Toast, 'id' | 'text'> = {}) {
  const id = next++
  change([...toasts.slice(-2), { id, text, ...options }])
  setTimeout(() => dismissToast(id), SECONDS * 1000)
}

export const useToasts = () =>
  useSyncExternalStore((notify) => {
    listeners.add(notify)
    return () => listeners.delete(notify)
  }, () => toasts)
