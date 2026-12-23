export const shortDate = (iso: string) => new Date(iso).toLocaleDateString(undefined, { day: 'numeric', month: 'short', year: 'numeric' })

const DAY = 86_400_000
const GROUPS = ['Today', 'Yesterday', 'Last 7 days', 'Older'] as const

/** Splits a list that is sorted by time into the days people think in. Empty groups are left out. */
export function byAge<T extends { updated_at: string }>(items: T[], now = new Date()): { label: string; items: T[] }[] {
  const midnight = new Date(now.getFullYear(), now.getMonth(), now.getDate()).getTime()
  const group = (item: T) => {
    const time = new Date(item.updated_at).getTime()
    return time >= midnight ? 0 : time >= midnight - DAY ? 1 : time >= midnight - 7 * DAY ? 2 : 3
  }
  return GROUPS.map((label, i) => ({ label, items: items.filter((item) => group(item) === i) })).filter((g) => g.items.length)
}
