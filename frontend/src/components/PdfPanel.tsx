import { useQuery } from '@tanstack/react-query'
import { ChevronLeft, ChevronRight, ExternalLink, Highlighter, NotebookPen, ZoomIn, ZoomOut } from 'lucide-react'
import { Suspense, useEffect, useLayoutEffect, useRef, useState } from 'react'
import { Document, Page, pdfjs } from 'react-pdf'
import 'react-pdf/dist/Page/TextLayer.css'
import workerUrl from 'pdfjs-dist/build/pdf.worker.min.mjs?url'
import { api, paperName } from '../lib/api'
import { useWorkspace, type PdfView } from '../lib/workspace'
import { IconButton, Notice, Panel } from './ui'

pdfjs.GlobalWorkerOptions.workerSrc = workerUrl

type Rect = [left: number, top: number, width: number, height: number]

export default function PdfPanel({ view, sheet }: { view: PdfView; sheet: boolean }) {
  const { closePdf, attach } = useWorkspace()
  const { paper, page: target, citation } = view
  const fileUrl = `/api/papers/${paper.id}/file`
  const scroller = useRef<HTMLDivElement>(null)
  const [width, setWidth] = useState(0)
  const [zoom, setZoom] = useState(1)
  const [pages, setPages] = useState(0)
  const [ratio, setRatio] = useState(1.3) // height / width of the first page; stands in for pages not drawn yet
  const [current, setCurrent] = useState(target)

  const { data: rects } = useQuery({
    queryKey: ['locate', paper.id, target, citation?.excerpt],
    queryFn: () =>
      api<{ rects: Rect[] }>(`papers/${paper.id}/locate?${new URLSearchParams({ page: String(target), text: citation!.excerpt })}`).then((r) => r.rects),
    enabled: !!citation,
    staleTime: Infinity,
  })

  useLayoutEffect(() => {
    const box = scroller.current!
    const observer = new ResizeObserver(() => setWidth(box.clientWidth - 24))
    observer.observe(box)
    return () => observer.disconnect()
  }, [])

  const pageWidth = Math.max(240, width * zoom)
  const pageHeight = pageWidth * ratio

  const goTo = (page: number, top = 0, behavior: ScrollBehavior = 'auto') => {
    const element = scroller.current?.querySelector<HTMLElement>(`[data-page="${page}"]`)
    if (element) scroller.current!.scrollTo({ top: element.offsetTop + Math.max(0, top) - 12, behavior })
    return !!element
  }
  const citedTop = rects?.length ? Math.min(...rects.map((r) => r[1])) * pageHeight - 120 : 0

  // Go to the cited lines, or to the top of the page if they can't be located.
  const settled = !citation || rects !== undefined
  const reasons = useRef<unknown[]>([])
  useEffect(() => {
    // React's strict mode runs effects again in development, which would undo your scrolling.
    const now = [view, pages, ratio, settled, width > 0]
    if (now.every((reason, i) => reason === reasons.current[i])) return
    reasons.current = now
    if (settled && width && goTo(target, citedTop)) setCurrent(target)
    // Zooming and resizing must not jump back to the citation.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [view, pages, ratio, settled, width > 0])

  const onScroll = () => {
    const box = scroller.current!
    const middle = box.scrollTop + box.clientHeight / 2
    const shown = [...box.querySelectorAll<HTMLElement>('[data-page]')].findLast((p) => p.offsetTop <= middle)
    if (shown) setCurrent(Number(shown.dataset.page))
  }

  return (
    <Panel label={paperName(paper)} className="pdf-panel" sheet={sheet} onClose={closePdf}
      actions={
        <>
          {citation && (
            <IconButton label="Add this source to a note" onClick={() => attach({ citations: [citation], session: null })}>
              <NotebookPen size={17} />
            </IconButton>
          )}
          <a className="icon-button" href={`${fileUrl}#page=${current}`} target="_blank" rel="noreferrer" aria-label="Open the PDF in a new tab" title="Open the PDF in a new tab">
            <ExternalLink size={17} />
          </a>
        </>
      }
    >
      <div className="pdf-tools">
        <IconButton label="Previous page" disabled={current <= 1} onClick={() => goTo(current - 1)}><ChevronLeft size={18} /></IconButton>
        <span className="pdf-page-number" aria-live="polite">{pages ? `Page ${current} of ${pages}` : 'Opening the PDF'}</span>
        <IconButton label="Next page" disabled={current >= pages} onClick={() => goTo(current + 1)}><ChevronRight size={18} /></IconButton>
        {citation && current !== target && (
          <button type="button" className="button cited-page" onClick={() => goTo(target, citedTop, 'smooth')}><Highlighter size={15} aria-hidden /> Back to page {target}</button>
        )}
        <span className="pdf-gap" />
        <IconButton label="Zoom out" disabled={zoom <= 0.6} onClick={() => setZoom((z) => z - 0.2)}><ZoomOut size={17} /></IconButton>
        <IconButton label="Zoom in" disabled={zoom >= 2.4} onClick={() => setZoom((z) => z + 0.2)}><ZoomIn size={17} /></IconButton>
      </div>
      {pages > 0 && (
        <div className="pdf-progress" aria-hidden>
          <span className="read" style={{ transform: `scaleX(${current / pages})` }} />
          {citation && <span className="cited" style={{ left: `${((target - 1) / pages) * 100}%`, width: `${100 / pages}%` }} />}
        </div>
      )}
      {citation && rects?.length === 0 && <Notice>The cited lines couldn't be marked, but they are on page {target}.</Notice>}
      <div className="pdf-scroll" ref={scroller} onScroll={onScroll} tabIndex={0} role="region" aria-label={`Pages of ${paperName(paper)}`}>
        {/* The PDF and each of its pages suspend while they load. Without these, the whole panel would vanish meanwhile. */}
        <Suspense>
          <Document key={paper.id} file={fileUrl} loading={null}
            error={<Notice tone="error">This PDF can't be opened. The file may be missing on the server.</Notice>}
            onLoadSuccess={async (pdf) => {
              const { width: w, height: h } = (await pdf.getPage(1)).getViewport({ scale: 1 })
              setRatio(h / w)
              setPages(pdf.numPages)
            }}
          >
            {Array.from({ length: pages }, (_, i) => (
              <div key={i} data-page={i + 1} className="pdf-page" style={{ width: pageWidth, minHeight: pageHeight }}>
                {Math.abs(i + 1 - current) <= 2 && width > 0 && (
                  <Suspense><Page pageNumber={i + 1} width={pageWidth} renderAnnotationLayer={false} loading={null} /></Suspense>
                )}
                {i + 1 === target && rects?.map((r, n) => (
                  <mark key={`${citation?.id}-${n}`} className="pdf-mark" style={{ animationDelay: `${250 + n * 160}ms`, left: `${r[0] * 100}%`, top: `${r[1] * 100}%`, width: `${r[2] * 100}%`, height: `${r[3] * 100}%` }} />
                ))}
              </div>
            ))}
          </Document>
        </Suspense>
      </div>
    </Panel>
  )
}
