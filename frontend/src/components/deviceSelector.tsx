import { useEffect, useRef, useState } from "react";
import type { Device } from "../pages/DeviceAdmin";
import { CheckSquare, ChevronDown, Server, Square, Wifi, WifiOff } from "lucide-react";

export function DeviceSelector({ devices, selected, onChange, deviceColorMap }: {
  devices: Device[];
  selected: string[];
  onChange: (s: string[]) => void;
  deviceColorMap: Record<string, string>;
}) {
  const [open, setOpen] = useState(false);
  const [search, setSearch] = useState("");
  const ref = useRef<HTMLDivElement>(null);
  const trigger = useRef<HTMLButtonElement>(null);

  useEffect(() => {
    const h = (e: MouseEvent) => {
      if (ref.current && !ref.current.contains(e.target as Node)) setOpen(false);
    };
    document.addEventListener("mousedown", h);
    return () => document.removeEventListener("mousedown", h);
  }, []);

  const toggle = (name: string) => {
    if (selected.includes(name)) {
      onChange(selected.filter((d) => d !== name));
    } else {
      onChange([...selected, name]);
    }
  };

  const selection = new Set(selected);
  const allSelected = devices.length > 0 && devices.every(d => selection.has(d.name));
  const visible = devices.filter(d => d.name.toLowerCase().includes(search.trim().toLowerCase()));

  const label = allSelected
    ? "All devices"
    : selected.length === 1
    ? selected[0]
    : `${selected.length} devices`;

  return (
    <div ref={ref} className="relative w-fit min-w-0 max-w-full" onKeyDown={e => {
      if (open && e.key === "Escape") { setOpen(false); trigger.current?.focus(); }
    }}>
      <button
        ref={trigger} aria-expanded={open}
        onClick={() => setOpen((o) => !o)}
        className="flex max-w-full items-center gap-2 px-3 py-2 rounded-xl border border-slate-700/60 bg-gray-400/15 text-sm text-slate-200 hover:border-slate-600 transition-colors duration-300"
      >
        <Server size={14} className="text-white shrink-0" />
        <span className="max-w-40 truncate">{label}</span>
        <ChevronDown size={13} className={`text-slate-400 transition-transform duration-300 shrink-0 ${open ? "rotate-180" : ""}`} />
      </button>

      {open && (
        <div className="absolute top-full -left-20 @min-[400px]:left-0 mt-2 z-50 w-64 max-w-[calc(100cqw-3rem)] max-h-[50dvh] flex flex-col rounded-2xl border border-slate-700/60 bg-gray-950 shadow-2xl shadow-black/70 overflow-hidden p-2">
          <div className="shrink-0">
            <input type="search" aria-label="Search devices" placeholder="Search devices" value={search}
              onChange={e => setSearch(e.target.value)} className="w-full rounded-lg bg-slate-900 px-3 py-2 text-sm mb-2 outline-0" />
            {/* All toggle */}
            <button
              onClick={() =>
                allSelected
                  ? onChange([])
                  : onChange(devices.map((d) => d.name))
              }
              className="w-full flex items-center gap-2.5 px-3 py-2 rounded-xl text-xs text-slate-400 hover:text-white hover:bg-slate-800 transition-all mb-1"
            >
              {allSelected
                ? <CheckSquare size={14} className="text-white" />
                : <Square size={14} />}
              <span>All devices</span>
            </button>
            <div className="h-px bg-slate-800 mb-1" />
          </div>
          <div className="device-scroll overflow-y-auto overscroll-contain min-h-0">
            {!visible.length && <p className="p-2 text-sm text-slate-400">No matching devices</p>}
            {visible.map((device) => {
              const checked = selection.has(device.name);
              const color = deviceColorMap[device.name];
              return (
                <button
                  key={device.id}
                  aria-pressed={checked}
                  onClick={() => toggle(device.name)}
                  className="w-full flex items-center gap-2.5 px-3 py-2 rounded-xl text-sm hover:bg-slate-800 transition-all"
                >
                  {checked
                    ? <CheckSquare size={14} style={{ color }} />
                    : <Square size={14} className="text-slate-600" />}
                  <span
                    className="w-2 h-2 rounded-full shrink-0"
                    style={{ background: color, opacity: checked ? 1 : 0.3 }}
                  />
                  <span className={`flex-1 text-left text-xs font-mono ${checked ? "text-white" : "text-slate-500"}`}>
                    {device.name}
                  </span>
                  {device.is_active
                    ? <Wifi size={11} className="text-emerald-400" />
                    : <WifiOff size={11} className="text-slate-600" />}
                </button>
              );
            })}
          </div>
        </div>
      )}
    </div>
  );
}
