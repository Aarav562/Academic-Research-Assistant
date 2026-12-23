/** Whether a text has every word that was typed, in any order. */
export const matches = (text: string, search: string) => {
  const lower = text.toLowerCase()
  return search.toLowerCase().split(/\s+/).every((word) => lower.includes(word))
}
