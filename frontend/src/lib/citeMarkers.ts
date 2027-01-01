interface Node {
  type: string
  value?: string
  url?: string
  children?: Node[]
}

/** remark plugin: turns "[2]" in running text into a link to #cite-2, if there is a citation 2 (or every marker, with ``all``). */
export function citeMarkers({ markers, all = false }: { markers?: Set<string>; all?: boolean }) {
  const visit = (node: Node) => {
    node.children = node.children?.flatMap((child): Node[] => {
      if (child.type !== 'text') {
        if (child.type !== 'link') visit(child)
        return [child]
      }
      return child
        .value!.split(/\[(\d+)\]/)
        .map((part, i): Node => {
          if (i % 2 === 0) return { type: 'text', value: part }
          if (!all && !markers?.has(part)) return { type: 'text', value: `[${part}]` }
          return { type: 'link', url: `#cite-${part}`, children: [{ type: 'text', value: part }] }
        })
        .filter((n) => n.type !== 'text' || n.value)
    })
  }
  return visit
}
