import type { CSSProperties } from 'react'

/** The background of the sign-in page: papers whose passages get cited and linked, one after another. */

const PAGE = { width: 220, height: 292, margin: 20, column: 82, gap: 16, top: 80, step: 12, lines: 17 }
const STEP = 4 // seconds from one citation to the next

const PAGES = [
  { x: -150, y: 60 }, { x: 110, y: -40, figure: true }, { x: 372, y: 34 }, { x: 640, y: -62 }, { x: 904, y: 20, figure: true },
  { x: -70, y: 372, figure: true }, { x: 190, y: 300 }, { x: 452, y: 378, figure: true }, { x: 716, y: 282 }, { x: 978, y: 360 },
  { x: -150, y: 706 }, { x: 112, y: 640 }, { x: 374, y: 718 }, { x: 638, y: 622 }, { x: 900, y: 700 },
]

/** Each passage starts at a line of a column. The last one leads back to the first. */
const PASSAGES = [
  { page: 2, column: 1, line: 7 },
  { page: 8, column: 0, line: 6 },
  { page: 6, column: 1, line: 8 },
  { page: 3, column: 0, line: 12 },
  { page: 7, column: 0, line: 2 },
]

const lineY = (line: number) => PAGE.top + line * PAGE.step
const columnX = (column: number) => PAGE.margin + column * (PAGE.column + PAGE.gap)
const lineWidth = (page: number, column: number, line: number) => PAGE.column * ((line + page * 2 + column * 3) % 7 === 6 ? 0.55 : 1)

function text(page: number, figure?: boolean) {
  let path = ''
  for (const column of [0, 1]) {
    for (let line = figure && column === 1 ? 8 : 0; line < PAGE.lines; line++) path += `M${columnX(column)} ${lineY(line)}h${lineWidth(page, column, line)}`
  }
  return path
}

type Passage = (typeof PASSAGES)[number]

/** Citation numbers sit on the page's edge, beside their passage. */
const numberAt = ({ column, line }: Passage) => ({ x: column * PAGE.width, y: lineY(line + 1) })

function onScene(passage: Passage) {
  const page = PAGES[passage.page]!
  const number = numberAt(passage)
  return { x: page.x + number.x, y: page.y + number.y }
}

const after = (seconds: number) => ({ animationDelay: `${seconds}s` })

/**
 * Draws itself by sliding a clip over the line while the line slides back. Animating the dash offset
 * would look the same, but repaints all the time and keeps a CPU core half busy.
 */
function Link({ index }: { index: number }) {
  const [a, b] = [onScene(PASSAGES[index]!), onScene(PASSAGES[(index + 1) % PASSAGES.length]!)]
  const middle = (a.x + b.x) / 2
  const style = { ...after(index * STEP + 1.7), '--wipe': `${a.x - b.x}px` } as CSSProperties
  return (
    <>
      <clipPath id={`scene-clip-${index}`}>
        <rect x={Math.min(a.x, b.x)} y={Math.min(a.y, b.y) - 2} width={Math.abs(a.x - b.x)} height={Math.abs(a.y - b.y) + 4} />
      </clipPath>
      <g className="scene-link" style={style} clipPath={`url(#scene-clip-${index})`}>
        <path style={style} d={`M${a.x} ${a.y}C${middle} ${a.y} ${middle} ${b.y} ${b.x} ${b.y}`} />
      </g>
    </>
  )
}

export function PaperScene() {
  return (
    <svg className="paper-scene" viewBox="0 0 1000 1000" preserveAspectRatio="xMidYMid slice" aria-hidden="true">
      {PASSAGES.map((_, i) => <Link key={i} index={i} />)}
      {PAGES.map(({ x, y, figure }, page) => (
        <g key={page} transform={`translate(${x} ${y})`}>
          <g className="scene-page" style={{ animationDuration: `${7 + (page * 3) % 5}s`, animationDelay: `${-page * 1.7}s` }}>
            <rect className="scene-shade" x={8} y={12} width={PAGE.width} height={PAGE.height} rx={5} />
            <rect className="scene-sheet" width={PAGE.width} height={PAGE.height} rx={5} />
            <path className="scene-title" d="M20 28h150M20 42h96" />
            <path className="scene-text" d={`M20 58h64${text(page, figure)}`} />
            {figure && <path className="scene-figure" d="M118 76h82v78h-82zM126 142l16-22 16 8 16-26 18-12" />}
            {PASSAGES.map((passage, i) => passage.page === page && (
              <g key={i}>
                {[0, 1, 2].map((k) => {
                  const [x, y, width] = [columnX(passage.column), lineY(passage.line + k), lineWidth(page, passage.column, passage.line + k)]
                  return (
                    <g key={k} className="scene-mark" style={after(i * STEP + k * 0.35)}>
                      <path className="scene-highlight" d={`M${x - 5} ${y}h${width + 10}`} />
                      <path className="scene-marked-text" d={`M${x} ${y}h${width}`} />
                    </g>
                  )
                })}
                <g transform={`translate(${numberAt(passage).x} ${numberAt(passage).y})`}>
                  <g className="scene-number" style={after(i * STEP + 1.2)}>
                    <rect x={-12} y={-11} width={24} height={22} rx={5} />
                    <text y={5}>{i + 1}</text>
                  </g>
                </g>
              </g>
            ))}
          </g>
        </g>
      ))}
    </svg>
  )
}
