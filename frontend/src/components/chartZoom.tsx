import { useRef, useState, type PointerEvent, type ReactNode } from "react";
import { usePlotArea } from "recharts";

type Range = [number, number];
export type ZoomHistory = Range[];
export interface SharedZoom {
  history: ZoomHistory;
  change: (history: ZoomHistory) => void;
}
type Selection = { start: number; end: number; top: number; height: number; menuY: number };

// Read the actual plotting rectangle after Recharts has laid out its axes.
export function ZoomPlotBounds() {
  const plot = usePlotArea();
  return plot && <rect data-zoom-bounds="" {...plot} fill="none" pointerEvents="none" />;
}

export function ChartZoom({ extent, children, className, zoom }: {
  extent: Range; children: (domain: Range) => ReactNode; className?: string; zoom?: SharedZoom;
}) {
  const [localHistory, setLocalHistory] = useState<ZoomHistory>([]);
  const history = zoom?.history ?? localHistory;
  const setHistory = zoom?.change ?? setLocalHistory;
  const [selection, setSelection] = useState<Selection | null>(null);
  const [range, setRange] = useState<Range | null>(null);
  const drag = useRef<{ id: number; left: number; width: number; domain: Range; start: number } | null>(null);
  const suppressClick = useRef(false);
  const box = useRef<HTMLDivElement>(null);
  const domain = history.at(-1) ?? extent;

  function down(e: PointerEvent<HTMLDivElement>) {
    if (e.button !== 0 || !e.isPrimary || (e.target as Element).closest("button")) return;
    suppressClick.current = false;
    setRange(null);
    setSelection(null);
    const plot = e.currentTarget.querySelector("[data-zoom-bounds]")?.getBoundingClientRect();
    if (!plot || !plot.width || domain[1] <= domain[0] || e.clientX < plot.left || e.clientX > plot.right ||
        e.clientY < plot.top || e.clientY > plot.bottom) return;
    const rect = e.currentTarget.getBoundingClientRect();
    const start = e.clientX - rect.left;
    drag.current = { id: e.pointerId, left: plot.left - rect.left, width: plot.width, domain, start };
    setSelection({ start, end: start, top: plot.top - rect.top, height: plot.height, menuY: e.clientY - rect.top });
  }
  function update(e: PointerEvent<HTMLDivElement>, finish: boolean) {
    const d = drag.current;
    if (!d || d.id !== e.pointerId) return;
    const rect = e.currentTarget.getBoundingClientRect();
    const end = Math.max(d.left, Math.min(d.left + d.width, e.clientX - rect.left));
    if (Math.abs(end - d.start) >= 5) {
      suppressClick.current = true;
      if (!finish && !e.currentTarget.hasPointerCapture(e.pointerId)) e.currentTarget.setPointerCapture(e.pointerId);
    }
    setSelection(previous => previous && ({ ...previous, end, menuY: e.clientY - rect.top }));
    if (!finish) return;
    drag.current = null;
    if (Math.abs(end - d.start) < 5) { setSelection(null); return; }
    const time = (x: number) => d.domain[0] + (x - d.left) / d.width * (d.domain[1] - d.domain[0]);
    setRange([time(Math.min(d.start,end)), time(Math.max(d.start,end))]);
  }
  function dismiss() { drag.current = null; setRange(null); setSelection(null); }
  function zoomOut() { setHistory(history.slice(0,-1)); dismiss(); }
  const button = "cursor-pointer rounded px-2 py-1 hover:bg-neutral-800 disabled:cursor-default disabled:text-neutral-600";
  return <div ref={box} className={`relative select-none touch-pan-y ${className ?? ""}`}
    onPointerDown={down} onPointerMove={e => update(e,false)} onPointerUp={e => update(e,true)}
    onPointerLeave={() => { if (drag.current && !suppressClick.current) dismiss(); }}
    onPointerCancel={dismiss} onKeyDown={e => { if (e.key === "Escape" && selection) { e.preventDefault(); dismiss(); } }}
    onClickCapture={e => { if (suppressClick.current && !(e.target as Element).closest("button")) { e.stopPropagation(); suppressClick.current = false; } }}>
    {children(domain)}
    {selection && selection.start !== selection.end && <div aria-hidden="true" className="pointer-events-none absolute border-x border-neutral-300/60 bg-neutral-300/15"
      style={{left: Math.min(selection.start,selection.end), width: Math.abs(selection.start-selection.end), top: selection.top, height: selection.height}} />}
    {range && selection ? <div className="absolute z-20 flex whitespace-nowrap rounded border border-neutral-700 bg-black p-1 text-xs text-white shadow-lg"
      style={{left: Math.max(0, Math.min(selection.end+8, (box.current?.clientWidth ?? 0)-142)),
        top: Math.max(0, Math.min(selection.menuY+8, (box.current?.clientHeight ?? 0)-36))}}>
      <button className={button} onClick={() => { setHistory([...history,range]); dismiss(); }}>Zoom in</button>
      <button className={button} disabled={!history.length} onClick={zoomOut}>Zoom out</button>
    </div> : history.length > 0 && <button className={`absolute right-2 top-0 z-10 border border-neutral-700 bg-black text-xs ${button}`}
      onClick={zoomOut}>Zoom out</button>}
  </div>;
}
