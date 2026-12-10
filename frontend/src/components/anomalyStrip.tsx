import { usePlotArea, useXAxisScale } from "recharts";

export interface AnomalyInterval {
  start: number;
  end: number;
  samples: number;
  devices: number;
}

export function intervalLabel(interval: AnomalyInterval) {
  const { samples, devices } = interval;
  return `${samples} flagged ${samples === 1 ? "sample" : "samples"} · ${devices} ${devices === 1 ? "device" : "devices"}`;
}

export function AnomalyStrip({ intervals, domain }: { intervals: AnomalyInterval[]; domain: [number, number] }) {
  const plot = usePlotArea();
  const scale = useXAxisScale();
  if (!plot || !scale) return null;
  return <g aria-label="Anomaly intervals">
    {intervals.map(interval => {
      if (interval.start > domain[1] || interval.end <= domain[0]) return null;
      const left = scale(Math.max(domain[0], interval.start)) ?? Infinity;
      const right = scale(Math.min(domain[1], interval.end)) ?? -Infinity;
      if (!Number.isFinite(left) || !Number.isFinite(right)) return null;
      const x = Math.min(left, plot.x + plot.width - 2);
      return <rect key={interval.start} x={x} y={plot.y + plot.height - 6}
        width={Math.max(2, right - x)} height={6} fill="#f87171" fillOpacity={0.55}>
        <title>{new Date(interval.start).toLocaleString()} · {intervalLabel(interval)}</title>
      </rect>;
    })}
  </g>;
}

export function AnomalyLegend() {
  return <span className="inline-flex items-center gap-1 text-red-300">
    <span aria-hidden="true" className="h-1.5 w-3 bg-red-400/55" />Anomalies
  </span>;
}
