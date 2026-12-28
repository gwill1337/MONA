import { useState, useEffect, useCallback, useRef, useMemo } from "react";
import { useLocation, useSearchParams } from "react-router-dom";
import { apiFetch } from "../api";
import {
  ComposedChart, Area, Line, XAxis, YAxis, CartesianGrid,
  Tooltip, ResponsiveContainer, ReferenceDot,
} from "recharts";
import {
  Activity, AlertTriangle,
  Clock, Cpu, MemoryStick, RefreshCw,
  Server,
} from "lucide-react";
import { getDeviceColor, parseTs } from "../helpers/helpers";
import { DeviceTable, FleetChart, type DashboardView } from "../components/fleetOverview";
import type { Device } from "./DeviceAdmin";
import { ChartZoom, ZoomPlotBounds, type ZoomHistory } from "../components/chartZoom";
import type { Anomaly } from "../types/Types";
import { DeviceSelector } from "../components/deviceSelector";
import { PeriodSelector } from "../components/periodSelector";
import { StatCard } from "../components/statCard";
import { ChartTooltip } from "../helpers/toolTip";
import { ModelPanel } from "../components/modelPanel";
import { AnomalyLegend, AnomalyStrip } from "../components/anomalyStrip";
import { AnomalyFeed } from "../components/anomalyFeed";

// ─── Time helpers ─────────────────────────────────────────────────────────────
// hours === 0 means "all time"; anything above one day also shows the date
const fmtTick = (ts: number, hours: number) => {
  const d = new Date(ts);
  return hours === 0 || hours > 24
    ? d.toLocaleString("ru-RU", { day: "2-digit", month: "2-digit", hour: "2-digit", minute: "2-digit" })
    : d.toLocaleTimeString("ru-RU", { hour: "2-digit", minute: "2-digit", second: "2-digit" });
};

function ChartSkeleton({ overview }: { overview: boolean }) {
  return <div aria-hidden="true" className={`flex flex-col gap-3 py-3 motion-safe:animate-pulse ${overview ? "h-[316px]" : "h-[368px]"}`}>
    <div className="ml-7 mr-2 flex flex-1 flex-col justify-between border-b border-l border-neutral-800 py-3">
      {[0, 1, 2, 3].map(row => <div key={row} className="h-px bg-neutral-800" />)}
      <div className="mx-3 h-1/4 rounded-sm bg-neutral-800/60" />
    </div>
    <div className="ml-7 flex justify-between">{[0, 1, 2, 3].map(tick =>
      <span key={tick} className="h-2 w-10 rounded bg-neutral-800" />)}</div>
    <div className="mx-auto h-2 w-32 rounded bg-neutral-800" />
  </div>;
}

// ─── Main Dashboard ───────────────────────────────────────────────────────────
export default function Dashboard() {
  const [devices, setDevices] = useState<Device[]>([]);
  const [devicesReady, setDevicesReady] = useState(false);
  const [searchParams, setSearchParams] = useSearchParams();
  const location = useLocation();
  const headerRef = useRef<HTMLElement>(null);
  const deviceFilter = searchParams.get("device");
  const excluded = new Set(searchParams.get("exclude")?.split(","));
  const requestedDevices = deviceFilter?.split(",").map(name => name.trim()).filter(Boolean) ?? [];
  const validDevices = requestedDevices.filter(name => devices.some(device => device.name === name));
  const selectedDevices = deviceFilter === "" || validDevices.length > 0
    ? validDevices
    : devices.map(device => device.name).filter(name => !excluded.has(name));
  const [hours, setHours] = useState(1);
  const [customRange, setCustomRange] = useState<{ start: string; end: string } | null>(null);
  // Keep recent selections available during background refreshes and back navigation.
  const [views, setViews] = useState<{ key: string; period: string; names: string[]; view: DashboardView }[]>([]);
  const period = JSON.stringify([hours, customRange]);
  const selectionKey = JSON.stringify(selectedDevices);
  const key = period + selectionKey;
  const [zoomState, setZoomState] = useState<{ key: string; history: ZoomHistory }>({ key, history: [] });
  if (zoomState.key !== key) setZoomState({ key, history: [] });
  const zoom = {
    history: zoomState.key === key ? zoomState.history : [],
    change: (history: ZoomHistory) => setZoomState({ key, history }),
  };
  const interval = zoom.history.at(-1);
  const logKey = interval ? JSON.stringify([key, ...interval]) : null;
  const [intervalLog, setIntervalLog] = useState<{
    key: string; items: Anomaly[]; total: number; failed?: boolean;
  } | null>(null);
  // An existing comparison can stay visible while one more individual line loads.
  // Fleet summaries are only meaningful for their exact set of devices.
  const previous = views[0];
  const addingLine = selectedDevices.length <= 5 && selectedDevices.length < devices.length &&
    previous?.period === period && previous.names.length < selectedDevices.length &&
    previous.names.every(name => selectedDevices.includes(name));
  const snapshot = views.find(entry => entry.key === key) ?? (addingLine ? previous : undefined);
  const data = selectedDevices.length ? snapshot?.view : undefined;
  useEffect(() => {
    if (!interval || !logKey) return;
    const controller = new AbortController();
    apiFetch<{ total: number; items: Anomaly[] }>("/dashboard/anomaly-log", {
      method: "POST", signal: controller.signal,
      data: { devices: JSON.parse(selectionKey), start: new Date(interval[0]).toISOString(),
        end: new Date(interval[1]).toISOString() },
    }).then(result => {
      if (!controller.signal.aborted) setIntervalLog({ key: logKey, ...result });
    }).catch(() => {
      if (!controller.signal.aborted) setIntervalLog({ key: logKey, items: [], total: 0, failed: true });
    });
    return () => controller.abort();
  }, [interval, logKey, selectionKey, data]);
  const displayedDevices = data && snapshot ? snapshot.names : selectedDevices;
  const overview = displayedDevices.length > 5;
  const pending = useRef<AbortController | null>(null);
  const [error, setError] = useState(false);
  const [loading, setLoading] = useState(true);
  const showSkeleton = !data && !error && (!devicesReady || selectedDevices.length > 0);
  const [lastFetched, setLastFetched] = useState<Date | null>(null);
  useEffect(() => {
    if (location.state?.showDashboard) headerRef.current?.scrollIntoView({ block: "start" });
  }, [location]);

  // Stable color map — order determined by devices array from /devices
  const deviceColorMap: Record<string, string> = {};
  devices.forEach((d, i) => { deviceColorMap[d.name] = getDeviceColor(i); });


  // ─── Selected devices → URL sync ─────────────────────────────────────────
  const handleSetSelected = useCallback((next: string[]) => {
    const params = new URLSearchParams(searchParams);
    params.delete("exclude");
    if (next.length === devices.length && devices.length > 0) {
      params.delete("device");
    } else if (next.length > devices.length / 2) {
      const selected = new Set(next);
      params.delete("device");
      params.set("exclude", devices.filter(d => !selected.has(d.name)).map(d => d.name).join(","));
    } else {
      params.set("device", next.join(","));
    }
    setSearchParams(params, { replace: true });
  }, [devices, searchParams, setSearchParams]);

  // ─── Fetch devices list ───────────────────────────────────────────────────
  const fetchDevices = useCallback(async () => {
    try {
      const list: Device[] = [];
      for (;;) {
        const page = await apiFetch<Device[]>(`/devices?limit=1000&offset=${list.length}`);
        list.push(...page);
        if (page.length < 1000) break;
      }
      setDevices(list);
    } catch { setError(true); }
    finally { setDevicesReady(true); }
  }, []);

  // ─── Fetch dashboard data (only from /api/dashboard) ─────────────────────
  const fetchAll = useCallback(async () => {
    pending.current?.abort();
    const controller = new AbortController();
    pending.current = controller;
    try {
      const names: string[] = JSON.parse(selectionKey);
      if (!names.length) return;
      const response = await apiFetch<DashboardView>("/dashboard/view", {
        method: "POST", signal: controller.signal,
        data: { devices: names, hours, ...customRange },
      });
      if (!controller.signal.aborted) {
        setViews(previous => [{ key, period, names, view: response }, ...previous.filter(entry => entry.key !== key)].slice(0, 6));
        setError(false);
        setLastFetched(new Date());
      }
    } catch {
      if (!controller.signal.aborted) setError(true);
    } finally {
      if (!controller.signal.aborted) { setLoading(false); pending.current = null; }
    }
  }, [key, period, selectionKey, hours, customRange]);

  useEffect(() => { fetchDevices(); }, [fetchDevices]);
  useEffect(() => {
    setLoading(true);
    setError(false);
    fetchAll();
    const id = setInterval(() => { if (!pending.current) fetchAll(); }, 20000);
    return () => { clearInterval(id); pending.current?.abort(); };
  }, [fetchAll]);

  const metrics = data?.metrics;

  // Key = bucketed epoch ms (a number), NOT the formatted "HH:MM:SS" string.
  // Sorting numerically keeps the order correct across midnight and multi-day ranges.
  // Memoized so Recharts gets the same array between unrelated re-renders —
  // otherwise the line draw animation restarts/cuts off on every setState.
  const chartData = useMemo(() => {
    type ChartRow = { ts: number } & Record<string, number | [number, number]>;
    const timelineMap = new Map<number, ChartRow>();
    (metrics ?? []).forEach((m) => {
      const ts = parseTs(m.timestamp);
      const row: ChartRow = timelineMap.get(ts) ?? { ts };
      row[`${m.device}__cpu`] = m.cpu;
      row[`${m.device}__ram`] = m.ram;
      if (m.interval_seconds && m.sample_count) {
        for (const field of ["cpu", "ram"] as const) {
          const key = `${m.device}__${field}`;
          const low = m[`${field}_min`], high = m[`${field}_max`];
          if (low != null && high != null) row[key + "_range"] = [low, high];
          row[key + "_count"] = m.sample_count;
          row[key + "_seconds"] = m.interval_seconds;
        }
      }
      timelineMap.set(ts, row);
    });
    return [...timelineMap.values()].sort((a, b) => a.ts - b.ts);
  }, [metrics]);

  // Anomalies come from /api/dashboard — already have correct device field
  // Filter to selected devices only
  const anomalyIntervals = data?.anomaly_intervals ?? [];
  const zoomLog = intervalLog?.key === logKey ? intervalLog : null;
  const filteredAnomalies = interval ? zoomLog?.items ?? [] : data?.anomalies ?? [];

  const latest = data?.latest ?? [];
  const anomalyCount = Object.values(data?.counts ?? {}).reduce((n, count) => n + count, 0);
  const logCount = interval ? zoomLog?.total : anomalyCount;
  const avgCpu = latest.length ? latest.reduce((n, r) => n + r.cpu, 0) / latest.length : null;
  const avgRam = latest.length ? latest.reduce((n, r) => n + r.ram, 0) / latest.length : null;

  const periodLabel = hours === 0 ? "all time" : hours < 24 ? `${hours}h` : `${hours / 24}d`;

  // Plain function (not a nested component) so Recharts sees <ReferenceDot>
  // as direct children of <ComposedChart>.
  const renderAnomalyDots = (field: "cpu" | "ram") =>
    filteredAnomalies.map((a) => (
      <ReferenceDot
        key={`${a.id}-${field}`}
        x={parseTs(a.timestamp)}
        y={field === "cpu" ? a.cpu : a.ram}
        r={5}
        fill="#f87171"
        stroke="#450a0a"
        strokeWidth={1.5}
      />
    ));

  const hasArchive = metrics?.some(m => m.interval_seconds);
  const renderRanges = (field: "cpu" | "ram") => hasArchive && displayedDevices.map(dev => (
    <Area key={dev} dataKey={`${dev}__${field}_range`} fill={deviceColorMap[dev]}
      fillOpacity={0.15} stroke="none" isAnimationActive={false} tooltipType="none" />
  ));

  const deviceLegend = !overview && (
    <ul aria-label="Devices" className="mt-2 flex max-h-28 flex-wrap justify-center gap-x-2 gap-y-1 overflow-y-auto text-[11px]">
      <li><AnomalyLegend /></li>
      {hasArchive && <li>Shading shows min–max</li>}
      {displayedDevices.map(name => (
        <li key={name} className="flex items-center gap-1" style={{ color: deviceColorMap[name] }}>
          <span aria-hidden="true" className="h-0.5 w-3 bg-current" />{name}
        </li>
      ))}
    </ul>
  );

  // Shared numeric time axis props for both charts
  const xAxisProps = {
    dataKey: "ts",
    type: "number" as const,
    scale: "time" as const,
    domain: ["dataMin", "dataMax"] as [string, string],
    tickFormatter: (ts: number) => fmtTick(ts, hours),
    tick: { fontSize: 10, fill: "#475569" },
    tickLine: false,
    axisLine: false,
  };

  return (
    <div className="min-h-screen bg-black text-white font-sans flex flex-col md:flex-row relative">

      <main className="min-w-0 flex-1 px-4 sm:px-6 py-8 w-full">
        <div className="@container max-w-7xl mx-auto mt-5">
          {/* ── Top bar ── */}
          <header ref={headerRef} className="grid grid-cols-[auto_minmax(0,1fr)_auto] items-center gap-2 mb-8 @min-[400px]:gap-3 @min-[940px]:grid-cols-[auto_auto_minmax(0,1fr)_auto]">

            <div className="flex items-center gap-2 @min-[400px]:mr-2">
              <Activity size={17} className="hidden @min-[330px]:block" />
              <h1 className="text-base font-bold tracking-tight text-white">Monitoring</h1>
            </div>

            <DeviceSelector
              devices={devices}
              selected={selectedDevices}
              onChange={handleSetSelected}
              deviceColorMap={deviceColorMap}
            />

            <PeriodSelector
              value={hours}
              customRange={customRange}
              onChange={(newHours, newCustom) => {
                setHours(newHours);
                setCustomRange(newCustom || null);
              }} />

            <div className="flex items-center gap-3">
              {!error && (showSkeleton || (loading && data)) && <span role="status" className="sr-only">Loading measurements…</span>}
              {lastFetched && (
                <span className="hidden @min-[540px]:flex items-center gap-1.5 text-xs text-slate-500">
                  <Clock size={12} />
                  {lastFetched.toLocaleTimeString()}
                </span>
              )}
              <button
                aria-label="Reload measurements"
                onClick={() => { fetchDevices(); fetchAll(); }}
                className="cursor-pointer p-2 rounded-xl border border-slate-700/60 bg-slate-900/60 text-slate-400 hover:text-white hover:border-slate-600 transition-colors duration-300"
              >
                <RefreshCw size={14} className={loading ? "motion-safe:animate-spin" : ""} />
              </button>
            </div>
          </header>

          {/* ── Stats ── */}
          {error && <p role="alert" className="mb-4 text-amber-300">Could not refresh dashboard measurements.</p>}
          <div className="grid grid-cols-2 lg:grid-cols-4 gap-3 mb-6">
            <StatCard
              label="Avg CPU" value={avgCpu != null ? `${avgCpu.toFixed(1)}%` : "—"}
              icon={<Cpu size={15} />}
              accent={avgCpu != null && avgCpu > 80 ? "text-red-400" : avgCpu != null && avgCpu > 60 ? "text-amber-400" : "text-white"}
            />
            <StatCard
              label="Avg RAM" value={avgRam != null ? `${avgRam.toFixed(1)}%` : "—"}
              icon={<MemoryStick size={15} />}
              accent={avgRam != null && avgRam > 85 ? "text-red-400" : avgRam != null && avgRam > 70 ? "text-amber-400" : "text-white"}
            />
            <StatCard
              label="Anomalies" value={showSkeleton ? "—" : anomalyCount}
              sub={customRange ? "in selected period" : `in ${periodLabel}`}
              icon={<AlertTriangle size={15} />}
              accent={anomalyCount > 0 ? "text-red-400" : "text-white"}
            />
            <StatCard
              label="Devices" value={`${selectedDevices.length} / ${devices.length}`}
              sub="selected / total"
              icon={<Server size={15} />}
            />
          </div>

          {/* ── Main grid ── */}
          <div className="grid grid-cols-1 xl:grid-cols-[1fr_330px] gap-5">

            {/* Left: charts */}
            <div className="min-w-0 space-y-5">

              {/* CPU */}
              <div className="rounded-2xl border border-slate-700/40 bg-gray-400/5 p-5">
                <div className="flex items-center gap-2 mb-4">
                  <Cpu size={14} className="text-cyan-400" />
                  <h2 className="text-sm font-semibold text-white">CPU usage</h2>
                  {!overview && filteredAnomalies.length > 0 && (
                    <span className="ml-2 flex items-center gap-1 text-[10px] text-red-400 bg-red-500/10 border border-red-500/20 rounded-full px-2 py-0.5">
                      <span className="w-1.5 h-1.5 rounded-full bg-red-400 inline-block" />
                      {filteredAnomalies.length} anomalies marked
                    </span>
                  )}
                  <span className="text-xs text-slate-500 ml-auto">%</span>
                </div>
                {showSkeleton ? (
                  <ChartSkeleton overview={overview} />
                ) : selectedDevices.length === 0 ? (
                  <div className="flex items-center justify-center h-52 text-slate-500 text-sm font-medium">Select device</div>
                ) : overview ? (
                  <FleetChart zoom={zoom} key={period} field="cpu" intervals={data?.overview ?? []} anomalyIntervals={anomalyIntervals} total={displayedDevices.length} />
                ) : chartData.length === 0 ? (
                  <div className="flex items-center justify-center h-52 text-slate-600 text-sm">No data</div>
                ) : (
                  <ChartZoom zoom={zoom} key={period} extent={[chartData[0].ts, data?.chart_end ?? chartData[chartData.length - 1].ts]}>{domain => (
                  <ResponsiveContainer width="100%" height={340}>
                    <ComposedChart data={chartData} margin={{ top: 4, right: 4, bottom: 0, left: -22 }}>
                      <CartesianGrid strokeDasharray="3 3" stroke="rgba(148,163,184,0.05)" />
                      <ZoomPlotBounds />
                      <AnomalyStrip intervals={anomalyIntervals} domain={domain} />
                      <XAxis {...xAxisProps} domain={domain} allowDataOverflow />
                      <YAxis domain={[0, 100]} tick={{ fontSize: 10, fill: "#475569" }} tickLine={false} axisLine={false} />
                      <Tooltip content={<ChartTooltip intervals={anomalyIntervals} anomalies={filteredAnomalies} />} />
                      {renderRanges("cpu")}
                      {displayedDevices.map((dev) => (
                        <Line key={`${dev}__cpu`} type="monotone" dataKey={`${dev}__cpu`} name={`${dev}__cpu`}
                          stroke={deviceColorMap[dev]} strokeWidth={1.5} dot={chartData.length === 1} activeDot={{ r: 3 }} connectNulls />
                      ))}
                      {renderAnomalyDots("cpu")}
                    </ComposedChart>
                  </ResponsiveContainer>
                  )}</ChartZoom>
                )}
                {!overview && chartData.length > 0 && deviceLegend}
              </div>

              {/* RAM */}
              <div className="rounded-2xl border border-slate-700/40 bg-gray-400/5 p-5">
                <div className="flex items-center gap-2 mb-4">
                  <MemoryStick size={14} className="text-violet-400" />
                  <h2 className="text-sm font-semibold text-white">RAM usage</h2>
                  <span className="text-xs text-slate-500 ml-auto">%</span>
                </div>
                {showSkeleton ? (
                  <ChartSkeleton overview={overview} />
                ) : selectedDevices.length === 0 ? (
                  <div className="flex items-center justify-center h-52 text-slate-500 text-sm font-medium">Select device</div>
                ) : overview ? (
                  <FleetChart zoom={zoom} key={period} field="ram" intervals={data?.overview ?? []} anomalyIntervals={anomalyIntervals} total={displayedDevices.length} />
                ) : chartData.length === 0 ? (
                  <div className="flex items-center justify-center h-52 text-slate-600 text-sm">No data</div>
                ) : (
                  <ChartZoom zoom={zoom} key={period} extent={[chartData[0].ts, data?.chart_end ?? chartData[chartData.length - 1].ts]}>{domain => (
                  <ResponsiveContainer width="100%" height={340}>
                    <ComposedChart data={chartData} margin={{ top: 4, right: 4, bottom: 0, left: -22 }}>
                      <CartesianGrid strokeDasharray="3 3" stroke="rgba(148,163,184,0.05)" />
                      <ZoomPlotBounds />
                      <AnomalyStrip intervals={anomalyIntervals} domain={domain} />
                      <XAxis {...xAxisProps} domain={domain} allowDataOverflow />
                      <YAxis domain={[0, 100]} tick={{ fontSize: 10, fill: "#475569" }} tickLine={false} axisLine={false} />
                      <Tooltip content={<ChartTooltip intervals={anomalyIntervals} anomalies={filteredAnomalies} />} />
                      {renderRanges("ram")}
                      {displayedDevices.map((dev) => (
                        <Line key={`${dev}__ram`} type="monotone" dataKey={`${dev}__ram`} name={`${dev}__ram`}
                          stroke={deviceColorMap[dev]} strokeWidth={1.5} dot={chartData.length === 1} activeDot={{ r: 3 }} connectNulls />
                      ))}
                      {renderAnomalyDots("ram")}
                    </ComposedChart>
                  </ResponsiveContainer>
                  )}</ChartZoom>
                )}
                {!overview && chartData.length > 0 && deviceLegend}
              </div>

              {latest.length > 1 && <DeviceTable rows={latest} counts={data?.counts ?? {}} />}
            </div>

            {/* Right sidebar */}
            <div className="space-y-4 xl:self-start xl:sticky xl:top-6">
              <ModelPanel onTrained={fetchAll} />

              <div className="rounded-2xl border border-slate-700/40 bg-slate-900/50 p-5">
                <div className="flex items-center gap-2 mb-4">
                  <AlertTriangle size={14} className="text-red-400" />
                  <h2 className="text-sm font-semibold text-white">Anomaly log</h2>
                  {logCount !== undefined && (logCount > 0 || (interval && !zoomLog?.failed)) && (
                    <span className="ml-auto bg-red-500/15 text-red-400 text-xs font-semibold px-2 py-0.5 rounded-full">
                      {logCount > filteredAnomalies.length ? `Latest ${filteredAnomalies.length} of ${logCount}` : logCount}
                    </span>
                  )}
                </div>
                {interval && <p className="mb-3 text-xs tabular-nums text-slate-400">
                  {new Date(interval[0]).toLocaleString()} – {new Date(interval[1]).toLocaleString()}
                </p>}
                {interval && !zoomLog ? <p role="status" className="text-xs text-slate-400">Loading anomalies…</p>
                  : zoomLog?.failed ? <p role="alert" className="text-xs text-red-300">Could not load anomalies for this interval.</p>
                  : interval && !filteredAnomalies.length ? <p className="text-xs text-slate-400">No anomalies in this interval.</p>
                  : <AnomalyFeed anomalies={filteredAnomalies} deviceColorMap={deviceColorMap} />}
              </div>
            </div>
          </div>
        </div>
      </main>


    </div>
  );
}
