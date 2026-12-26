import { useState, useEffect, useCallback, useReducer, useRef } from "react";
import { useSearchParams } from "react-router-dom";
import { apiFetch } from "../api";
import {
  Server,
  Plus,
  RefreshCw,
  Search,
  X,
} from "lucide-react";
import { AddDeviceModal } from "../components/modals/addDeviceModal";
import { ConfirmDeleteModal } from "../components/modals/confirmDeleteModal";
import { DeviceCard } from "../components/deviceCard";
import { Pagination } from "../components/pagination";
import { StatsBar } from "../components/statsBar";
import { ConfirmSwitchStatusModal } from "../components/modals/confirmSwitchStatus";

const pageSizes = [12, 24, 48, 96];
const defaultSize = 24;

export interface Device {
  id: number;
  ip: string;
  port: number;
  name: string;
  is_active: boolean;
}

interface DevicePage {
  items: Device[];
  total: number;
  filtered_total: number;
  active: number;
  inactive: number;
}

function useDevicePage() {
  const [params, setParams] = useSearchParams();
  const size = Number(params.get("size"));
  const pageSize = pageSizes.includes(size) ? size : defaultSize;
  const requestedPage = Number(params.get("page"));
  const page = Number.isInteger(requestedPage) && requestedPage > 0 && Number.isSafeInteger(requestedPage * pageSize)
    ? requestedPage : 1;
  const status = params.get("status");
  const filter = status === "online" || status === "offline" ? status : "all";
  const search = (params.get("search") ?? "").trim().slice(0, 128);

  const [draft, setDraft] = useState(search);
  const [result, setResult] = useState<(DevicePage & { query: string; synced: Date }) | null>(null);
  const [revision, refresh] = useReducer((n: number) => n + 1, 0);
  const [error, setError] = useState("");

  const updateParams = useCallback((changes: Record<string, string>, replace = false) => {
    const next = new URLSearchParams(params);
    next.delete("page");
    for (const [key, value] of Object.entries(changes)) {
      if (value) next.set(key, value);
      else next.delete(key);
    }
    setParams(next, { replace });
  }, [params, setParams]);

  useEffect(() => setDraft(search), [search]);

  useEffect(() => {
    if (draft.trim() === search) return;
    const timer = window.setTimeout(() => updateParams({ search: draft.trim() }, true), 300);
    return () => window.clearTimeout(timer);
  }, [draft, search, updateParams]);

  const request = new URLSearchParams({
    limit: String(pageSize), offset: String((page - 1) * pageSize), include_meta: "true",
  });
  if (search) request.set("search", search);
  if (filter !== "all") request.set("is_active", String(filter === "online"));
  const query = request.toString();

  useEffect(() => {
    const controller = new AbortController();
    const { signal } = controller;
    let timer: number;
    async function load() {
      try {
        const data = await apiFetch<DevicePage>(`/devices?${query}`, { signal });
        if (signal.aborted) return;
        const last = Math.max(1, Math.ceil(data.filtered_total / pageSize));
        if (page > last) {
          updateParams({ page: String(last) }, true);
          return;
        }
        setResult({ ...data, query, synced: new Date() });
        setError("");
      } catch (e) {
        if (signal.aborted) return;
        setError(e instanceof Error ? e.message : "Unable to load devices");
      }
      timer = window.setTimeout(load, 15000);
    }
    setError("");
    load();
    return () => {
      controller.abort();
      window.clearTimeout(timer);
    };
  }, [query, page, pageSize, updateParams, revision]);

  return {
    page, pageSize, filter, search, draft, setDraft, updateParams,
    result, loading: result?.query !== query, refresh, error, setError,
  };
}

export default function DeviceAdmin() {
  const {
    page, pageSize, filter, search, draft, setDraft, updateParams,
    result, loading, refresh, error, setError,
  } = useDevicePage();
  const searchInput = useRef<HTMLInputElement>(null);
  const toolbar = useRef<HTMLDivElement>(null);
  const [showAddDeviceModal, setAddDeviceShowModal] = useState(false);
  const [deviceToDelete, setDeviceToDelete] = useState<Device | null>(null);
  const [deviceToChangeStatus, setDeviceToChangeStatus] = useState<Device | null>(null);

  const handleDeleteConfirm = async () => {
    if (!deviceToDelete) return;
    try {
      await apiFetch(`/devices/${deviceToDelete.id}`, {
        method: "DELETE",
      });

      setDeviceToDelete(null);
      refresh();
    } catch (e) {
      setError(e instanceof Error ? e.message : "Unable to update device");
    }
  };

  const handleChangeDeviceStatus = async () => {
    if (!deviceToChangeStatus) return;
    try {
      await apiFetch(`/devices/${deviceToChangeStatus.id}/status`, {
        method: "PATCH",
      });

      setDeviceToChangeStatus(null);
      refresh();
    } catch (e) {
      setError(e instanceof Error ? e.message : "Unable to update device");
    }
  };

  function changePage(changes: Record<string, string>) {
    updateParams(changes);
    toolbar.current?.focus({ preventScroll: true });
    toolbar.current?.scrollIntoView({ block: "start" });
  }

  return (
    <div className="min-h-screen bg-black text-white font-sans flex flex-col md:flex-row relative">

      <main className="flex-1 px-6 py-10 w-full">
        <div className="@container max-w-5xl mx-auto mt-5">

          {/* ── Header ── */}
          <header className="mb-10 w-full mt-2">
            <div className="flex items-start justify-between gap-4 flex-wrap">
              <div>
                <h1 className="text-3xl font-bold tracking-tight text-white">
                  Admin panel
                </h1>
                <p className="text-slate-400 text-sm mt-1">
                  Manage monitored endpoints
                </p>
              </div>

              <div className="flex items-center gap-3 mt-1">
                {result && (
                  <span className="text-xs text-slate-500 hidden sm:block">
                    synced {result.synced.toLocaleTimeString()}
                  </span>
                )}
                <button
                  onClick={refresh}
                  className="p-2.5 rounded-xl border border-slate-700/60 bg-slate-900/60 text-slate-400 hover:text-white hover:border-slate-600 transition-colors cursor-pointer"
                  aria-label="Refresh"
                  title="Refresh"
                >
                  <RefreshCw size={16} />
                </button>
                <button
                  onClick={() => setAddDeviceShowModal(true)}
                  className="flex items-center gap-2 px-4 py-2.5 rounded-xl bg-white hover:bg-gray-200 text-slate-950 font-semibold text-sm transition-colors cursor-pointer"
                >
                  <Plus size={18} />
                  Add device
                </button>
              </div>
            </div>
          </header>

          {result && <StatsBar total={result.total} active={result.active} inactive={result.inactive} />}

          <div ref={toolbar} tabIndex={-1} role="group" aria-label="Device filters"
            className="mb-6 flex scroll-mt-6 flex-wrap items-center gap-3 outline-none">
            <div className="flex gap-1 p-1 bg-slate-900/60 rounded-xl border border-slate-700/40 w-fit">
              {(["all", "online", "offline"] as const).map((f) => (
                <button
                  key={f}
                  aria-pressed={filter === f}
                  onClick={() => f !== filter && updateParams({ status: f === "all" ? "" : f })}
                  className={`cursor-pointer px-4 py-1.5 rounded-lg text-sm font-medium transition-colors capitalize focus-visible:outline-white ${filter === f
                    ? "bg-slate-700 text-white shadow-sm"
                    : "text-slate-500 hover:text-slate-300"
                    }`}
                >
                  {f}
                </button>
              ))}
            </div>
            <div className={`flex h-9 w-full items-center rounded-md border bg-black focus-within:border-white @min-[520px]:w-1/2 @min-[640px]:w-80 ${
              draft ? "border-white" : "border-neutral-400/20"
            }`}>
              <Search size={16} className="ml-2.5 shrink-0 text-neutral-400" aria-hidden="true" />
              <input
                ref={searchInput}
                type="search"
                aria-label="Search by name or IP"
                placeholder="Search by name or IP"
                maxLength={128}
                value={draft}
                onChange={(event) => setDraft(event.target.value)}
                className="h-full min-w-0 flex-1 px-2 text-base placeholder:text-neutral-400 outline-none sm:text-sm [&::-webkit-search-cancel-button]:hidden"
              />
              {draft && (
                <button type="button" aria-label="Clear search"
                  onClick={() => {
                    setDraft("");
                    if (search) updateParams({ search: "" }, true);
                    searchInput.current?.focus();
                  }}
                  className="grid size-8 shrink-0 cursor-pointer place-items-center rounded-sm text-neutral-400 hover:text-white focus-visible:outline-white">
                  <X size={16} />
                </button>
              )}
            </div>
          </div>

          {error ? (
            <div role="alert" className="rounded-2xl border border-red-500/20 bg-red-500/5 p-8 text-center">
              <p className="text-red-400 text-sm font-medium mb-1">Failed to load devices</p>
              <p className="text-slate-500 text-xs font-mono">{error}</p>
              <button
                onClick={refresh}
                className="mt-4 text-xs text-red-400 hover:text-red-300 underline underline-offset-2"
              >
                Retry
              </button>
            </div>
          ) : loading || !result ? (
            <div role="status" className="flex flex-col items-center justify-center py-24 gap-4">
              <div className="w-8 h-8 border-2 border-cyan-500/30 border-t-cyan-500 rounded-full motion-safe:animate-spin" />
              <p className="text-slate-400 text-sm">Loading devices…</p>
            </div>
          ) : result.items.length === 0 ? (
            <div className="rounded-2xl border border-slate-700/40 bg-slate-900/30 p-12 text-center">
              <div className="text-slate-600 mb-3 flex justify-center">
                <Server size={32} />
              </div>
              <p role="status" className="text-slate-400 text-sm">
                {result.total === 0 ? "No devices registered yet." : "No devices match your filters."}
              </p>
              {result.total === 0 ? (
                <button
                  onClick={() => setAddDeviceShowModal(true)}
                  className="mt-4 text-sm text-cyan-400 hover:underline"
                >
                  Add your first device
                </button>
              ) : (
                <button type="button" onClick={() => {
                  setDraft("");
                  updateParams({ search: "", status: "" });
                }} className="mt-4 cursor-pointer text-sm text-cyan-400 hover:underline">
                  Clear filters
                </button>
              )}
            </div>
          ) : (
            <>
              <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-4">
                {result.items.map((d, i) => (
                  <DeviceCard key={d.id}
                    device={d}
                    index={i}
                    onDelete={(device) => setDeviceToDelete(device)}
                    onSwitchStatus={(device) => setDeviceToChangeStatus(device)}
                  />
                ))}
              </div>
              <Pagination
                page={page}
                pageSize={pageSize}
                pageSizes={pageSizes}
                total={result.filtered_total}
                onPageChange={n => changePage({ page: String(n) })}
                onSizeChange={size => changePage({ size: String(size) })}
              />
            </>
          )}
        </div>
      </main>

      {/* ── Modal ── */}
      {showAddDeviceModal && (
        <AddDeviceModal
          onClose={() => setAddDeviceShowModal(false)}
          onAdded={refresh}
        />
      )}

      {deviceToChangeStatus && (
        <ConfirmSwitchStatusModal
          device={deviceToChangeStatus}
          onClose={() => setDeviceToChangeStatus(null)}
          onConfirm={handleChangeDeviceStatus}
        />
      )}

      {deviceToDelete && (
        <ConfirmDeleteModal
          device={deviceToDelete}
          onClose={() => setDeviceToDelete(null)}
          onConfirm={handleDeleteConfirm}
        />
      )}
    </div>
  );
}
