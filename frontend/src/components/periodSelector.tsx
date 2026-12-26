import { useEffect, useId, useRef, useState } from "react";

const PERIODS = [
  { label: "1h", value: 1 },
  { label: "6h", value: 6 },
  { label: "24h", value: 24 },
  { label: "7d", value: 168 },
  { label: "30d", value: 720 },
];

interface PeriodSelectorProps {
  value: number;
  customRange: { start: string; end: string } | null;
  onChange: (hours: number, custom?: { start: string; end: string } | null) => void;
}

export function PeriodSelector({ value, customRange, onChange }: PeriodSelectorProps) {
  const [showCustom, setShowCustom] = useState(false);
  const [startDate, setStartDate] = useState(customRange?.start || "");
  const [endDate, setEndDate] = useState(customRange?.end || "");

  const selector = useRef<HTMLDivElement>(null);
  const trigger = useRef<HTMLButtonElement>(null);
  const panelId = useId();

  useEffect(() => {
    if (!showCustom) return;
    function dismiss(event: Event) {
      if (!selector.current?.contains(event.target as Node)) setShowCustom(false);
    }
    document.addEventListener("pointerdown", dismiss);
    document.addEventListener("focusin", dismiss);
    return () => {
      document.removeEventListener("pointerdown", dismiss);
      document.removeEventListener("focusin", dismiss);
    };
  }, [showCustom]);

  function closePanel() {
    setShowCustom(false);
    trigger.current?.focus();
  }

  function applyRange() {
    const end = endDate.length === 16 ? endDate + ":59" : endDate;
    onChange(-1, {
      start: new Date(startDate).toISOString(),
      end: new Date(end).toISOString(),
    });
    closePanel();
  }

  const button = "flex-1 cursor-pointer whitespace-nowrap rounded-lg px-1 py-1.5 text-xs font-medium transition-colors duration-300 @min-[360px]:px-3 aria-pressed:bg-slate-700 aria-pressed:text-white text-slate-500 hover:text-slate-300";
  const input = "min-w-0 w-full rounded-lg border border-slate-700 bg-black/50 px-2 py-2 text-slate-200 scheme-dark transition-colors duration-300 focus:border-slate-400 focus:outline-none";

  return (
    <div className="order-last col-span-full flex min-w-0 flex-wrap items-center gap-2 @min-[940px]:order-none @min-[940px]:col-span-1">
      <div
        ref={selector}
        className="relative flex w-full min-w-0 items-center gap-1 rounded-xl border border-slate-700/40 bg-gray-400/15 p-1 @min-[540px]:w-auto"
        onKeyDown={event => {
          if (showCustom && event.key === "Escape") closePanel();
        }}
      >
        {PERIODS.map(p => (
          <button key={p.value} className={button} aria-pressed={value === p.value && !showCustom}
            onClick={() => { onChange(p.value); setShowCustom(false); }}>
            {p.label}
          </button>
        ))}
        <button
          ref={trigger}
          aria-controls={panelId}
          aria-expanded={showCustom}
          aria-pressed={value === -1}
          onClick={() => setShowCustom(open => !open)}
          className={button + " aria-expanded:bg-slate-700 aria-expanded:text-white"}
        >
          From/To
        </button>
        <form
          id={panelId}
          aria-label="Custom date range"
          inert={!showCustom}
          onSubmit={event => { event.preventDefault(); applyRange(); }}
          className={`absolute top-full right-0 z-50 mt-2 grid w-full gap-3 rounded-xl border border-slate-700/60 bg-gray-950/95 p-4 text-sm text-slate-400 shadow-2xl shadow-black/70 backdrop-blur-xl transition-[opacity,translate] duration-300 motion-reduce:transition-none ${showCustom ? "translate-y-0 opacity-100" : "pointer-events-none -translate-y-2 opacity-0"}`}
        >
          <label className="grid min-w-0 gap-1.5 @min-[540px]:grid-cols-[3rem_1fr] @min-[540px]:items-center">
            From
            <input type="datetime-local" required value={startDate} onChange={e => setStartDate(e.target.value)} className={input} />
          </label>
          <label className="grid min-w-0 gap-1.5 @min-[540px]:grid-cols-[3rem_1fr] @min-[540px]:items-center">
            To
            <input type="datetime-local" required min={startDate} value={endDate} onChange={e => setEndDate(e.target.value)} className={input} />
          </label>
          <button type="submit" className="cursor-pointer rounded-lg bg-white px-5 py-2 font-semibold text-black transition-colors duration-300 hover:bg-gray-300 @min-[540px]:justify-self-end">
            Apply
          </button>
        </form>
      </div>
      <span className="text-xs text-slate-400">
        Time zone: {Intl.DateTimeFormat().resolvedOptions().timeZone}
      </span>
    </div>
  );
}
