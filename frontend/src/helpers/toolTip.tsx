import { AlertTriangle } from "lucide-react";
import { intervalLabel, type AnomalyInterval } from "../components/anomalyStrip";
import { parseTs } from "./helpers";
import type { Anomaly } from "../types/Types";

export function ChartTooltip({ active, payload, label, anomalies, intervals }: {
  active?: boolean; payload?: any[]; label?: number | string; anomalies: Anomaly[]; intervals: AnomalyInterval[];
}) {
  if (!active || !payload?.length) return null;

  // label is now the bucketed epoch ms from the X axis (dataKey="ts")
  const ts = Number(label);
  const interval = intervals.find(i => i.start === ts);
  const matching = interval ? anomalies.filter(a => parseTs(a.timestamp) >= ts && parseTs(a.timestamp) < interval.end) : [];

  return (
    <div className="rounded-xl border border-slate-700/60 bg-slate-900/98 p-3 shadow-2xl min-w-45">
      <p className="text-[10px] text-slate-400 mb-2 font-mono">
        {Number.isFinite(ts) ? new Date(ts).toLocaleString("ru-RU") : String(label)}
      </p>
      {payload.filter(e => typeof e.value === "number").map(e => {
        const range = e.payload[e.dataKey + "_range"];
        const seconds = e.payload[e.dataKey + "_seconds"];
        return <div key={e.dataKey}>
          <div className="flex items-center gap-2 mb-1">
            <span className="w-2 h-2 rounded-full shrink-0" style={{ background: e.color }} />
            <span className="text-xs text-slate-300 flex-1 font-mono truncate max-w-27.5">
              {String(e.name).replace(/__cpu|__ram/, "")}
            </span>
            <span className="text-xs font-mono font-semibold text-white">
              {range && "Avg "}{e.value.toFixed(1)}%
            </span>
          </div>
          {range && <div className="mb-2 text-xs text-slate-300">
            <p>Min {range[0].toFixed(1)}% · Max {range[1].toFixed(1)}%</p>
            <p>Until {new Date(ts + seconds * 1000).toLocaleString("ru-RU")} · {e.payload[e.dataKey + "_count"]} samples</p>
          </div>}
        </div>;
      })}
      {interval && <p className="text-xs text-red-300">{intervalLabel(interval)}</p>}
      {matching.length > 0 && (
        <div className="mt-2 pt-2 border-t border-slate-700/50 space-y-1">
          {matching.map((a) => (
            <div key={a.id} className="flex items-start gap-1.5">
              <AlertTriangle size={10} className="text-red-400 mt-0.5 shrink-0" />
              <div>
                <span className="text-[10px] font-mono text-red-400">{a.device}: </span>
                <span className="text-[10px] text-slate-400">{a.reason}</span>
              </div>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}