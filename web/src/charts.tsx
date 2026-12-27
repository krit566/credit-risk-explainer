import { type KeyboardEvent, type PointerEvent, type RefObject, useLayoutEffect, useRef, useState } from "react";
import { count, pct, type Report } from "./report";

const H = 280;
const PAD = { left: 48, right: 16, top: 24, bottom: 40 };

/** Draw at the real width of the page, so text keeps its size on phones and wide screens. */
function useScale(box: RefObject<HTMLDivElement | null>) {
  const [W, setW] = useState(640);
  useLayoutEffect(() => {
    const watch = new ResizeObserver(([entry]) => setW(Math.max(280, entry.contentRect.width)));
    watch.observe(box.current!);
    return () => watch.disconnect();
  }, [box]);
  const inner = { w: W - PAD.left - PAD.right, h: H - PAD.top - PAD.bottom };
  return { W, inner, x: (v: number) => PAD.left + v * inner.w };
}

function Tip({ at, left, children }: { at: number; left: number; children: React.ReactNode }) {
  return <div className={`tip ${at > 0.6 ? "left" : ""}`} style={{ left }}>{children}</div>;
}

/** A rectangle with rounded top corners and a square base. */
function column(x0: number, y0: number, w: number, h: number) {
  const r = Math.min(4, h, w / 2);
  return `M${x0},${y0 + h}V${y0 + r}Q${x0},${y0} ${x0 + r},${y0}H${x0 + w - r}Q${x0 + w},${y0} ${x0 + w},${y0 + r}V${y0 + h}Z`;
}

const niceTop = (max: number) => {
  const step = 10 ** Math.floor(Math.log10(max));
  return [1, 2, 4, 5, 10].map((m) => m * step).find((v) => v >= max)!;
};

/** How many customers got each score, and what they did. Drag anywhere on it to move the cut-off. */
export function ScoreChart({ r, index, onChange }: { r: Report; index: number; onChange: (i: number) => void }) {
  const box = useRef<HTMLDivElement>(null);
  const svg = useRef<SVGSVGElement>(null);
  const { W, inner, x } = useScale(box);
  const [hover, setHover] = useState<number | null>(null);
  const { paid, defaulted } = r.histogram;
  const top = niceTop(Math.max(...paid.map((n, i) => n + defaulted[i])));
  const y = (n: number) => PAD.top + inner.h * (1 - n / top);
  const cut = r.cutoffs[index];
  const slot = inner.w / paid.length;

  const valueAt = (e: PointerEvent) => {
    const area = svg.current!.getBoundingClientRect();
    return Math.min(1, Math.max(0, (((e.clientX - area.left) / area.width) * W - PAD.left) / inner.w));
  };
  const drag = (e: PointerEvent) => onChange(Math.min(98, Math.max(0, Math.round(valueAt(e) * 100) - 1)));
  const onKey = (e: KeyboardEvent) => {
    const step = { ArrowRight: 1, ArrowUp: 1, ArrowLeft: -1, ArrowDown: -1 }[e.key];
    if (step) {
      e.preventDefault();
      onChange(Math.min(98, Math.max(0, index + step)));
    }
  };

  return (
    <div className="chart" ref={box}>
      <div className="legend">
        <span><i className="swatch paid" />Paid</span>
        <span><i className="swatch defaulted" />Did not pay</span>
      </div>
      <svg ref={svg} viewBox={`0 0 ${W} ${H}`} role="slider" tabIndex={0} aria-label="Approval cut-off"
        aria-valuemin={0.01} aria-valuemax={0.99} aria-valuenow={cut} aria-valuetext={`Decline at ${pct(cut)} risk or more`}
        onKeyDown={onKey} className="draggable"
        onPointerDown={(e) => { e.currentTarget.setPointerCapture(e.pointerId); drag(e); }}
        onPointerMove={(e) => { setHover(Math.min(paid.length - 1, Math.floor(valueAt(e) * paid.length))); if (e.buttons === 1) drag(e); }}
        onPointerLeave={() => setHover(null)}>
        <rect x={x(cut)} y={PAD.top} width={W - PAD.right - x(cut)} height={inner.h} className="declined-zone" />
        {[0, 0.5, 1].map((t) => (
          <g key={t}>
            <line x1={PAD.left} x2={W - PAD.right} y1={y(t * top)} y2={y(t * top)} className="grid" />
            <text x={PAD.left - 8} y={y(t * top) + 4} textAnchor="end">{count(t * top)}</text>
          </g>
        ))}
        {paid.map((n, i) => {
          const [left, w] = [PAD.left + i * slot + 2, slot - 4];
          const d = defaulted[i];
          const paidH = y(0) - y(n);
          const dH = y(0) - y(d);
          return (
            <g key={i} opacity={hover === null || hover === i ? 1 : 0.65}>
              {n > 0 && <path d={d > 0 ? `M${left},${y(0)}V${y(n)}H${left + w}V${y(0)}Z` : column(left, y(n), w, paidH)} className="paid" />}
              {d > 0 && <path d={column(left, y(n) - dH - (n > 0 ? 2 : 0), w, dH)} className="defaulted" />}
            </g>
          );
        })}
        <line x1={x(cut)} x2={x(cut)} y1={PAD.top - 6} y2={y(0)} className="cut" />
        <circle cx={x(cut)} cy={PAD.top - 6} r={7} className="handle" />
        <text x={x(cut) + (cut > 0.7 ? -12 : 12)} y={PAD.top - 8} textAnchor={cut > 0.7 ? "end" : "start"} className="strong">Cut-off {pct(cut)}</text>
        {[0, 0.25, 0.5, 0.75, 1].map((t) => <text key={t} x={x(t)} y={H - 20} textAnchor="middle">{pct(t)}</text>)}
        <text x={x(0.5)} y={H - 4} textAnchor="middle">Predicted risk of not paying</text>
      </svg>
      {hover !== null && (
        <Tip at={(hover + 0.5) / paid.length} left={x((hover + 0.5) / paid.length)}>
          <b>Risk {pct(hover / paid.length)} to {pct((hover + 1) / paid.length)}</b>
          <span>{count(paid[hover])} paid</span><span>{count(defaulted[hover])} did not pay</span>
        </Tip>
      )}
    </div>
  );
}

/** Predicted against actual risk. A perfect model sits on the dashed line. */
export function CalibrationChart({ r }: { r: Report }) {
  const box = useRef<HTMLDivElement>(null);
  const { W, inner, x } = useScale(box);
  const [hover, setHover] = useState<number | null>(null);
  const top = Math.min(1, Math.ceil(10 * Math.max(...r.calibration.flatMap((b) => [b.predicted, b.actual])) + 0.2) / 10);
  const px = (v: number) => x(v / top);
  const py = (v: number) => PAD.top + inner.h * (1 - v / top);
  const b = hover === null ? null : r.calibration[hover];
  return (
    <div className="chart" ref={box}>
      <svg viewBox={`0 0 ${W} ${H}`} role="img" aria-label="Predicted risk against actual risk, in ten groups of customers">
        {[0, 0.5, 1].map((t) => (
          <g key={t}>
            <line x1={PAD.left} x2={W - PAD.right} y1={py(t * top)} y2={py(t * top)} className="grid" />
            <text x={PAD.left - 8} y={py(t * top) + 4} textAnchor="end">{pct(t * top)}</text>
            <text x={px(t * top)} y={H - 20} textAnchor="middle">{pct(t * top)}</text>
          </g>
        ))}
        <line x1={px(0)} y1={py(0)} x2={px(top)} y2={py(top)} className="reference" />
        <text x={px(top) - 60} y={py(top) + 14} textAnchor="end">Perfect match</text>
        <polyline points={r.calibration.map((c) => `${px(c.predicted)},${py(c.actual)}`).join(" ")} className="line" />
        {r.calibration.map((c, i) => (
          <g key={i} tabIndex={0} onPointerEnter={() => setHover(i)} onPointerLeave={() => setHover(null)} onFocus={() => setHover(i)} onBlur={() => setHover(null)}
            aria-label={`Predicted ${pct(c.predicted, 1)}, actual ${pct(c.actual, 1)}`}>
            <circle cx={px(c.predicted)} cy={py(c.actual)} r={14} fill="transparent" />
            <circle cx={px(c.predicted)} cy={py(c.actual)} r={hover === i ? 7 : 5} className="dot" />
          </g>
        ))}
        <text x={x(0.5)} y={H - 4} textAnchor="middle">Predicted risk</text>
        <text x={PAD.left - 40} y={12}>Actual share who did not pay</text>
      </svg>
      {b && (
        <Tip at={b.predicted / top} left={px(b.predicted)}>
          <b>{count(b.n)} customers</b><span>Predicted {pct(b.predicted, 1)}</span><span>Actual {pct(b.actual, 1)}</span>
        </Tip>
      )}
    </div>
  );
}

/** Horizontal bars, all on the same 0 to 100% scale. */
export function Bars({ rows }: { rows: { label: string; value: number; note: string }[] }) {
  return (
    <ul className="bars">
      {rows.map((row) => (
        <li key={row.label} title={`${row.label}: ${pct(row.value, 1)}, ${row.note}`}>
          <span className="bar-label">{row.label}<small>{row.note}</small></span>
          <span className="track"><span className="fill" style={{ width: pct(row.value, 2) }} /></span>
          <b>{pct(row.value)}</b>
        </li>
      ))}
    </ul>
  );
}
