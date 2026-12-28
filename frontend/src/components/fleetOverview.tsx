import { useState } from "react";
import { Area, ComposedChart, CartesianGrid, Line, ReferenceDot, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { Link } from "react-router-dom";
import { dashboardDeviceUrl, formatDateTime, parseTs } from "../helpers/helpers";
import type { Anomaly, MetricPoint } from "../types/Types";
import { ChartZoom, ZoomPlotBounds, type SharedZoom } from "./chartZoom";
import { AnomalyLegend, AnomalyStrip, intervalLabel, type AnomalyInterval } from "./anomalyStrip";
import { RAW_WINDOW_MS, SampleChart } from "./anomalyFeed";

interface Distribution {
  interval_seconds?: number;
  sample_count?: number;
  minimum?: number;
  mean?: number;
  band: [number, number];
  median: number;
  peak: number;
  device: string;
  time: string;
}
interface Interval {
  timestamp: string;
  count: number;
  cpu: Distribution;
  ram: Distribution;
}
type DeviceRow = MetricPoint & { peak: number };
export interface DashboardView {
  metrics: MetricPoint[];
  latest: DeviceRow[];
  overview: Interval[];
  anomalies: Anomaly[];
  counts: Record<string, number>;
  anomaly_intervals: AnomalyInterval[];
  chart_end: number | null;
}

export function FleetChart({ field, intervals, total, anomalyIntervals, zoom }: {
  zoom: SharedZoom;
  field: "cpu" | "ram"; intervals: Interval[]; total: number; anomalyIntervals: AnomalyInterval[];
}) {
  const [detail, setDetail] = useState<Distribution | null>(null);
  const color = field === "cpu" ? "#22d3ee" : "#a78bfa";
  const points = intervals.map(i => ({ ...i[field],
    range: i[field].interval_seconds ? [i[field].minimum, i[field].peak] : undefined, ts: parseTs(i.timestamp), count: i.count }));
  if (!points.length) return <p className="py-20 text-center text-slate-400">No measurements</p>;
  const highest = points.reduce((a,b) => a.peak >= b.peak ? a : b);
  const first = points[0].ts;
  const last = points[points.length - 1].ts;
  const extent: [number, number] = first === last ? [first - 1, last + 1] : [first, last];
  return <>
    <ChartZoom zoom={zoom} extent={extent}>{domain => {
      const visible = points.filter(p => p.ts >= domain[0] && p.ts <= domain[1]);
      const stride = Math.max(1, Math.ceil(visible.length / 8));
      const ticks = visible.filter((_, i) => i % stride === 0).map(p => p.ts);
      const tickFormat: Intl.DateTimeFormatOptions = { hour: "2-digit", minute: "2-digit" };
      if (!ticks.length) tickFormat.second = "2-digit";
      if (domain[1] - domain[0] >= 86_400_000) {
        tickFormat.day = "numeric";
        tickFormat.month = "short";
      }
      return (
    <ResponsiveContainer width="100%" height={290}>
      <ComposedChart data={points} margin={{ left: -16, right: 12, top: 8 }}>
        <ZoomPlotBounds />
        <CartesianGrid stroke="#1e293b" strokeDasharray="3 4" vertical={false} />
        <XAxis dataKey="ts" type="number" domain={domain} ticks={ticks.length ? ticks : undefined} allowDataOverflow minTickGap={40}
          tickFormatter={v => new Date(v).toLocaleString(undefined, tickFormat)} tick={{fontSize:11}} />
        <YAxis domain={[0,100]} unit="%" tick={{fontSize:11}} />
        <Area dataKey="range" fill={color} fillOpacity={0.1} stroke="none" isAnimationActive={false} tooltipType="none" />
        <Line dataKey="mean" stroke={color} strokeDasharray="4 3" dot={false} isAnimationActive={false} />
        <Area dataKey="band" fill={color} fillOpacity={0.18} stroke="none" isAnimationActive={false} />
        <Line dataKey="median" stroke={color} strokeWidth={2} dot={points.length===1} isAnimationActive={false} />
        {visible.map(point => <ReferenceDot key={point.ts} x={point.ts} y={point.peak}
          r={4.5} fill="#fbbf24" stroke="none" cursor="pointer" onClick={() => setDetail(point)} />)}
        <AnomalyStrip intervals={anomalyIntervals} domain={domain} />
        <Tooltip content={({active,payload}) => {
          const p = payload?.[0]?.payload as typeof highest | undefined;
          const flagged = active && p ? anomalyIntervals.find(i => i.start === p.ts) : undefined;
          return active && p ? <div className="rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-xs leading-5">
            <p>Interval from {new Date(p.ts).toLocaleString()}</p>
            <p>Median {p.median.toFixed(1)}% · P10–P90 {p.band.map(v => v.toFixed(1)).join("–")}%</p>
            {p.interval_seconds ? <>
              <p>Until {new Date(p.ts + p.interval_seconds * 1000).toLocaleString()} · {p.sample_count} samples</p>
              <p>Avg {p.mean?.toFixed(1)}% · Min {p.minimum?.toFixed(1)}% · Max {p.peak.toFixed(1)}% ({p.device})</p>
            </> : <p>Peak {p.peak.toFixed(1)}% · {p.device} · {formatDateTime(p.time)}</p>}
            {flagged && <p className="text-red-300">{intervalLabel(flagged)}</p>}
            <p>{p.count} / {total} devices reporting</p>
          </div> : null;
        }} />
      </ComposedChart>
    </ResponsiveContainer>
    ); }}</ChartZoom>
    <div className="flex flex-wrap items-center gap-4 text-xs text-slate-300">
      <span style={{color}}>━ Median</span><span style={{color}}>▧ P10–P90</span>
      <span className="text-amber-300">● Peak</span>
      {points.some(p => p.interval_seconds) && <span>┄ Avg · shading extends to min–max</span>}
      <AnomalyLegend />
      <button className="underline cursor-pointer hover:text-white transition-colors duration-300" onClick={() => setDetail(highest)}>Inspect highest peak</button>
    </div>
    {detail && <div className="mt-4 rounded-lg bg-slate-950 p-3 text-xs">
      <button className="float-right underline cursor-pointer hover:text-red-400 transition-colors duration-300" onClick={() => setDetail(null)}>Close</button>
      {detail.interval_seconds ? <p>{detail.device} · Peak {detail.peak.toFixed(1)}% in interval starting {formatDateTime(detail.time)}. Exact time unavailable.</p> : <>
      <p>{detail.device} · {formatDateTime(detail.time)} · {detail.peak.toFixed(1)}% · ±{RAW_WINDOW_MS / 60_000} min</p>
      <SampleChart key={detail.device + detail.time} device={detail.device} timestamp={detail.time} windowMs={RAW_WINDOW_MS} />
      </>}
    </div>}
  </>;
}

const columns = {device:"Device", cpu:"Avg CPU", ram:"Avg RAM", peak:"Peak CPU", anomalies:"Anomalies"} as const;
export function DeviceTable({rows,counts}: {rows:DeviceRow[]; counts:Record<string,number>}) {
  const [query,setQuery] = useState("");
  const [sort,setSort] = useState<keyof typeof columns>("peak");
  const [ascending,setAscending] = useState(false);
  const visible = rows.filter(r => r.device.toLowerCase().includes(query.toLowerCase()))
    .map(r => ({...r, anomalies: counts[r.device] ?? 0}))
    .sort((a,b) => (ascending ? 1 : -1) * (sort === "device" ? a.device.localeCompare(b.device) : a[sort]-b[sort]));
  return <section className="rounded-2xl border border-slate-700/40 p-5">
    <div className="mb-3 flex flex-wrap items-center justify-between gap-2"><h2>Latest per device</h2>
      <input type="search" aria-label="Filter device table" placeholder="Find device" className="rounded-lg bg-slate-900 px-3 py-2 text-sm" value={query} onChange={e=>setQuery(e.target.value)} /></div>
    <div className="device-scroll max-h-[50dvh] overflow-auto"><table className="w-full text-left text-xs tabular-nums">
      <thead className="sticky top-0 bg-slate-950"><tr>{(Object.keys(columns) as (keyof typeof columns)[]).map(k =>
        <th key={k} className="p-2" aria-sort={k===sort ? ascending ? "ascending":"descending" : "none"}>
          <button onClick={()=>{setAscending(k === sort ? !ascending : k === "device");setSort(k);}}>
            {columns[k]} {k===sort && (ascending ? "↑":"↓")}
          </button></th>)}</tr></thead>
      <tbody>{visible.map(r=><tr key={r.device} className="border-t border-slate-800">
        <td className="p-2"><Link to={dashboardDeviceUrl([r.device])} state={{showDashboard:true}} className="underline">{r.device}</Link></td>
        {[r.cpu,r.ram,r.peak].map((v,i)=><td key={i} className="p-2">{v.toFixed(1)}%</td>)}<td className={r.anomalies ? "p-2 text-red-400" : "p-2"}>{r.anomalies}</td>
      </tr>)}</tbody></table>{!visible.length && <p className="p-3 text-sm">No matching devices</p>}</div>
  </section>;
}
