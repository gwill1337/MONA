import { Activity, AlertTriangle } from "lucide-react";
import { dashboardDeviceUrl, formatDateTime, parseTs } from "../helpers/helpers";
import { Link } from "react-router-dom";
import { useEffect, useRef, useState } from "react";
import { LineChart, Line, XAxis, YAxis, ReferenceArea, ReferenceLine, ReferenceDot, ResponsiveContainer, Tooltip } from "recharts";
import { ChartZoom, ZoomPlotBounds } from "./chartZoom";
import { apiFetch } from "../api";
import type { Anomaly, MetricPoint } from "../types/Types";

type RawSample = MetricPoint & { is_anomaly: boolean };

const DEFAULT_WINDOW_MS = 30_000;
const RAW_WINDOW_MS = 5 * 60_000;

function anomalyRanges(samples: (RawSample & { ts: number })[]) {
  const intervals = samples.slice(1).map((s, i) => s.ts - samples[i].ts)
    .filter(interval => interval > 0).sort((a, b) => a - b);
  const middle = Math.floor(intervals.length / 2);
  const cadence = intervals.length ? (intervals[Math.floor((intervals.length - 1) / 2)] + intervals[middle]) / 2 : 0;
  const ranges: { start: number; end: number }[] = [];
  samples.forEach((s, i) => {
    if (!s.is_anomaly) return;
    const previous = samples[i - 1];
    if (previous?.is_anomaly && s.ts - previous.ts <= 1.5 * cadence) {
      ranges[ranges.length - 1].end = s.ts;
    } else {
      ranges.push({ start: s.ts, end: s.ts });
    }
  });
  return ranges;
}

export function SampleChart({ device, timestamp, detailed = false, windowMs = DEFAULT_WINDOW_MS }: {
  device: string;
  timestamp: string;
  detailed?: boolean;
  windowMs?: number;
}) {
  const [samples, setSamples] = useState<(RawSample & { ts: number })[] | null>(null);
  const [error, setError] = useState(false);
  const ts = parseTs(timestamp);
  useEffect(() => {
    const controller = new AbortController();
    const params = {
      device,
      start: new Date(ts - windowMs).toISOString(),
      before: new Date(ts + windowMs).toISOString(),
      limit: 5000,
    };
    apiFetch<{ items: RawSample[] }>("/db-metrics", { params, signal: controller.signal })
      .then(({ items }) => {
        if (!controller.signal.aborted) {
          setSamples(items.reverse().map(m => ({ ...m, ts: parseTs(m.timestamp) })));
        }
      })
      .catch(() => { if (!controller.signal.aborted) setError(true); });
    return () => controller.abort();
  }, [device, ts, windowMs]);

  if (error) return <p>Could not load measurements.</p>;
  if (!samples) return <p>Loading measurements…</p>;
  if (!samples.length) return <p>No measurements in this interval.</p>;
  const timeLabel = (value: number) => new Date(value).toLocaleTimeString("ru-RU");
  const eventSample = samples.find(s => s.ts === ts);
  const axisTick = { fill: "#e4e4e7", fontSize: 11 };
  const dotRadius = windowMs > 60_000 ? 1.5 : detailed ? 3.5 : 2;
  return (
    <>
    <ChartZoom extent={[ts - windowMs, ts + windowMs]} className={detailed ? "h-[clamp(16rem,48dvh,29rem)]" : "h-[180px]"}>{domain => (
    <ResponsiveContainer width="100%" height="100%">
      <LineChart data={samples} margin={{ left: 2, right: 24, top: 12, bottom: 4 }}>
        <XAxis dataKey="ts" type="number" domain={domain} allowDataOverflow tickFormatter={timeLabel}
          tick={axisTick} tickMargin={10} height={38} tickLine={false} minTickGap={24} />
        <YAxis domain={[0, 100]} unit="%" width={46} tickMargin={7} tickLine={false} tick={axisTick} />
        {detailed && anomalyRanges(samples).map(({ start, end }) => start === end
          ? <ReferenceLine key={start} x={start} stroke="#ef4444" strokeWidth={8} strokeOpacity={0.34} />
          : <ReferenceArea key={start} x1={start} x2={end} fill="#ef4444" fillOpacity={0.16} stroke="#f87171" strokeWidth={2} strokeOpacity={0.32} />)}
        <Tooltip
          labelFormatter={value => timeLabel(Number(value))}
          formatter={value => Number(value).toFixed(2)}
          separator=": "
          contentStyle={{ background: "#111827", border: "1px solid #334155", borderRadius: 6, padding: "4px 8px", fontSize: 12, lineHeight: "16px" }}
          itemStyle={{ padding: 0 }}
        />
        <ZoomPlotBounds />
        <Line dataKey="cpu" name="CPU" unit="%" stroke="#22d3ee" dot={{ r: dotRadius, fill: "#22d3ee" }} isAnimationActive={false} />
        <Line dataKey="ram" name="RAM" unit="%" stroke="#a78bfa" dot={{ r: dotRadius, fill: "#a78bfa" }} isAnimationActive={false} />
        {eventSample && <ReferenceDot x={ts} y={eventSample.cpu} r={4} fill="#22d3ee" />}
        {eventSample && <ReferenceDot x={ts} y={eventSample.ram} r={4} fill="#a78bfa" />}
      </LineChart>
    </ResponsiveContainer>
    )}</ChartZoom>
    <div className="mt-1 flex items-center justify-center gap-3 whitespace-nowrap text-xs">
      <span className="text-cyan-400">━ CPU</span><span className="text-violet-400">━ RAM</span>
      {detailed && <span className="flex items-center gap-1.5 text-red-300">
        <span aria-hidden="true" className="h-2 w-4 bg-red-500/35" />Flagged samples
      </span>}
    </div>
    {detailed && <details className="mt-5 border-t border-neutral-800 pt-3">
      <summary className="cursor-pointer py-1 text-base font-medium text-neutral-100">Measurements ({samples.length})</summary>
      <div className="device-scroll mt-2 max-h-48 overflow-auto">
        <table className="w-full text-left text-xs tabular-nums">
          <thead className="sticky top-0 bg-slate-950 text-slate-400"><tr>
            <th scope="col">Time</th><th scope="col">CPU</th><th scope="col">RAM</th>
          </tr></thead>
          <tbody>{samples.map((s, i) => <tr key={i} className={s.is_anomaly ? "bg-red-950/40 text-red-300" : "text-slate-300"}>
            <td className="py-1">{timeLabel(s.ts)}</td><td>{s.cpu.toFixed(1)}%</td><td>{s.ram.toFixed(1)}%</td>
          </tr>)}</tbody>
        </table>
      </div>
    </details>}
    </>
  );
}

function RawSamplesDialog({ anomaly, onClose }: { anomaly: Anomaly; onClose: () => void }) {
  const ref = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    const dialog = ref.current!;
    dialog.showModal();
    return () => dialog.close();
  }, []);

  return <dialog ref={ref} aria-labelledby="raw-samples-title"
    onClose={e => { if (!e.currentTarget.open) onClose(); }}
    onClick={e => { if (e.target === e.currentTarget) e.currentTarget.close(); }}
    className="device-scroll fixed inset-0 m-auto max-h-[94dvh] w-[min(68rem,96vw)] overflow-auto rounded-md border border-neutral-700 bg-black text-neutral-100 backdrop:bg-black/80">
    <div className="p-4 sm:p-6">
      <header className="flex items-start justify-between gap-4 border-b border-neutral-800 pb-3">
        <div><h2 id="raw-samples-title" className="text-lg font-semibold">Raw samples · {anomaly.device}</h2>
          <p className="mt-1 text-xs text-slate-400">{formatDateTime(anomaly.timestamp)} · ±{RAW_WINDOW_MS / 60_000} min</p></div>
        <button type="button" autoFocus className="cursor-pointer rounded-sm border border-neutral-700 px-3 py-1.5 text-sm hover:bg-neutral-900"
          onClick={() => ref.current?.close()}>Close</button>
      </header>
      <p className="mt-4 text-sm">{anomaly.reason}</p>
      <p className="mb-5 mt-1 text-xs text-slate-400">CPU {anomaly.cpu.toFixed(1)}% · RAM {anomaly.ram.toFixed(1)}% · Score {anomaly.score.toFixed(4)}</p>
      <SampleChart device={anomaly.device} timestamp={anomaly.timestamp} detailed windowMs={RAW_WINDOW_MS} />
    </div>
  </dialog>;
}

export function AnomalyFeed({ anomalies, deviceColorMap }: {
  anomalies: Anomaly[];
  deviceColorMap: Record<string, string>;
}) {
  const [detail, setDetail] = useState<Anomaly | null>(null);

  if (anomalies.length === 0 && !detail) {
    return (
      <div className="flex flex-col items-center justify-center py-10 gap-2 text-slate-600">
        <Activity size={20} />
        <p className="text-xs">No anomalies detected</p>
      </div>
    );
  }

  // Already sorted newest-first from API (order_by desc), but reverse just in case
  const sorted = [...anomalies].sort(
    (a, b) => new Date(b.timestamp).getTime() - new Date(a.timestamp).getTime()
  );

  return (
    <>
    <div className="anomaly-scroll space-y-2 max-h-96 overflow-y-auto overscroll-contain pr-2">
      {sorted.map((a) => {
        const color = deviceColorMap[a.device] ?? "#94a3b8";
        const severity = a.score < -0.15 ? "high" : a.score < -0.05 ? "mid" : "low";
        const sevColor = severity === "high" ? "#f87171" : severity === "mid" ? "#fb923c" : "#facc15";
        return (
          <div
            key={a.id}
            className="rounded-xl border bg-slate-900/60 p-3 hover:bg-slate-800/60 transition-all"
            style={{ borderColor: `${color}22` }}
          >
            <div className="flex items-start gap-2.5">
              <AlertTriangle size={13} className="shrink-0 mt-0.5" style={{ color: sevColor }} />
              <div className="flex-1 min-w-0">
                <div className="flex items-center gap-2 mb-0.5 flex-wrap">
                  <Link to={dashboardDeviceUrl([a.device])} state={{ showDashboard: true }}
                    className="text-xs font-semibold font-mono cursor-pointer underline" style={{ color }}>
                    {a.device}
                  </Link>
                  <span className="text-[10px] text-slate-500 font-mono">{formatDateTime(a.timestamp)}</span>
                </div>
                <p className="text-xs text-slate-300">{a.reason}</p>
                <div className="flex items-center gap-3 mt-1.5 flex-wrap">
                  <span className="text-[10px] text-slate-500 font-mono">CPU {a.cpu.toFixed(1)}%</span>
                  <span className="text-[10px] text-slate-500 font-mono">RAM {a.ram.toFixed(1)}%</span>
                  <span className="text-[10px] font-mono ml-auto" style={{ color: sevColor }}>
                    score {a.score.toFixed(4)}
                  </span>
                </div>
                <button type="button" className="mt-2 cursor-pointer text-xs text-cyan-400 hover:underline" aria-haspopup="dialog"
                  onClick={() => setDetail(a)}>
                  Show raw samples
                </button>
              </div>
            </div>
          </div>
        );
      })}
    </div>
    {detail && <RawSamplesDialog anomaly={detail} onClose={() => setDetail(null)} />}
    </>
  );
}