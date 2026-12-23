import { useState } from 'react'

/** Reads and writes a choice kept in this browser. In a private window that refuses, it lasts until reload. */
export const stored = (key: string, fallback: string) => {
  try { return localStorage.getItem(key) ?? fallback } catch { return fallback }
}
export const store = (key: string, value: string) => {
  try { localStorage.setItem(key, value) } catch { /* see above */ }
}

export function useStored(key: string, fallback: string) {
  const [value, setValue] = useState(() => stored(key, fallback))
  return [value, (next: string) => { setValue(next); store(key, next) }] as const
}
