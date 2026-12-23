import { FilePlus2 } from 'lucide-react'
import { useRef, useState, type DragEvent } from 'react'

/** Lets files be dropped anywhere on an element. Spread `handlers` on it and show the veil while `over`. */
export function useFileDrop(onFiles: (files: File[]) => void) {
  const [over, setOver] = useState(false)
  return {
    over,
    handlers: {
      onDragOver: (e: DragEvent) => {
        if (!e.dataTransfer.types.includes('Files')) return
        e.preventDefault()
        setOver(true)
      },
      onDragLeave: (e: DragEvent) => { if (!e.currentTarget.contains(e.relatedTarget as Node)) setOver(false) },
      onDrop: (e: DragEvent) => {
        if (!e.dataTransfer.types.includes('Files')) return
        e.preventDefault()
        setOver(false)
        onFiles([...e.dataTransfer.files])
      },
    },
  }
}

export const DropVeil = () => (
  <div className="drop-veil" aria-hidden>
    <span className="blank-page" /><span className="blank-page" /><span className="blank-page" />
    <p>Drop your PDFs here</p>
  </div>
)

export function AddPdf({ className, onFiles, children = 'Add PDF' }: { className: string; onFiles: (files: File[]) => void; children?: string }) {
  const input = useRef<HTMLInputElement>(null)
  return (
    <>
      <input ref={input} type="file" accept="application/pdf,.pdf" multiple hidden aria-label="PDF files"
        onChange={(e) => { onFiles([...e.target.files!]); e.target.value = '' }} />
      <button type="button" className={className} onClick={() => input.current!.click()}><FilePlus2 size={16} aria-hidden /> {children}</button>
    </>
  )
}
