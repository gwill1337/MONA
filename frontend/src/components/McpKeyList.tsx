import { useState } from "react";
import { ChevronDown, RefreshCw } from "lucide-react";
import { ApiError, apiFetch } from "../api";
import { Toggle } from "./Toggle";

export interface ApiKeyInfo {
    id: number;
    name: string;
    write_access: boolean;
    created_at: string;
    last_used_at: string | null;
    expires_at: string | null;
    revoked_at: string | null;
    status: "active" | "expired" | "revoked";
}

interface Props {
    keys: ApiKeyInfo[] | null;
    error: string | null;
    refresh: () => void;
    onChange: (key: ApiKeyInfo) => void;
}

const dates = new Intl.DateTimeFormat(undefined, { dateStyle: "medium", timeStyle: "short" });
const statusColor = { active: "text-emerald-400", expired: "text-amber-400", revoked: "text-neutral-400" };
const button = "cursor-pointer rounded-lg px-3 py-2 text-sm enabled:hover:bg-white/5 disabled:cursor-not-allowed disabled:opacity-50";

function KeyDate({ label, value }: { label: string; value: string | null }) {
    return (
        <div>
            <dt className="text-neutral-400">{label}</dt>
            <dd className="mt-1 text-neutral-200">
                {value ? <time dateTime={value}>{dates.format(new Date(value))}</time> : "Never"}
            </dd>
        </div>
    );
}

interface KeyRowProps {
    item: ApiKeyInfo;
    busy: number | null;
    onSubmit: (item: ApiKeyInfo, action: "save" | "revoke") => void;
}

function KeyRow({ item, busy, onSubmit }: KeyRowProps) {
    const [writeAccess, setWriteAccess] = useState(item.write_access);
    const dirty = writeAccess !== item.write_access;
    const disabled = item.status !== "active" || busy !== null;
    const label = `${item.name} #${item.id}`;

    return (
        <li aria-busy={busy === item.id} className="p-5 sm:p-6">
            <div className="flex flex-wrap items-center justify-between gap-3">
                <div className="flex min-w-0 flex-wrap items-baseline gap-2">
                    <h3 className="wrap-anywhere text-sm font-semibold">{item.name}</h3>
                    <span className="text-xs text-neutral-500">#{item.id}</span>
                    <span className={`text-xs capitalize ${statusColor[item.status]}`}>{item.status}</span>
                </div>
                <div className="flex items-center gap-4">
                    <label className="flex items-center gap-2 text-sm text-neutral-300">
                        Write access
                        <Toggle checked={writeAccess} disabled={disabled}
                            aria-label={`Write access for ${label}`}
                            onChange={event => setWriteAccess(event.target.checked)} />
                    </label>
                    <button type="button" className={`${button} border border-white/10 text-red-400`}
                        disabled={disabled} aria-label={`Revoke ${label}`}
                        onClick={() => onSubmit(item, "revoke")}>Revoke</button>
                </div>
            </div>
            <dl className="mt-4 grid grid-cols-2 gap-3 text-xs sm:grid-cols-3 lg:grid-cols-4">
                <KeyDate label="Created" value={item.created_at} />
                <KeyDate label="Last used" value={item.last_used_at} />
                <KeyDate label="Expires" value={item.expires_at} />
                {item.revoked_at && <KeyDate label="Revoked" value={item.revoked_at} />}
            </dl>
            {dirty && (
                <div className="mt-4 flex flex-wrap items-center justify-end gap-2 border-t border-white/10 pt-4">
                    <span role="status" className="mr-auto text-xs text-amber-300">Unsaved changes</span>
                    <button type="button" className={`${button} text-neutral-300`} disabled={disabled}
                        onClick={() => setWriteAccess(item.write_access)}>Cancel</button>
                    <button type="button" disabled={disabled} aria-label={`Save write access for ${label}`}
                        className="cursor-pointer rounded-lg bg-white px-4 py-2 text-sm font-semibold text-neutral-950 hover:bg-neutral-200 disabled:opacity-50"
                        onClick={() => onSubmit({ ...item, write_access: writeAccess }, "save")}>
                        Save
                    </button>
                </div>
            )}
        </li>
    );
}

export function McpKeyList({ keys, error, refresh, onChange }: Props) {
    const [expanded, setExpanded] = useState(true);
    const [refreshCount, setRefreshCount] = useState(0);
    const [busy, setBusy] = useState<number | null>(null);
    const [failure, setFailure] = useState<string | null>(null);

    async function change(key: ApiKeyInfo, action: "save" | "revoke") {
        const url = `/mcp/${key.id}`;
        if (action === "revoke" && !window.confirm(
            `Revoke “${key.name}” (#${key.id})? Clients using this key will lose access immediately. This cannot be undone.`
        )) return;
        setBusy(key.id);
        setFailure(null);
        try {
            const updated = action === "revoke"
                ? await apiFetch<ApiKeyInfo>(`${url}/revoke`, { method: "POST" })
                : await apiFetch<ApiKeyInfo>(url, { method: "PATCH", data: { write_access: key.write_access } });
            onChange(updated);
        } catch (err) {
            setFailure(err instanceof ApiError ? err.message : "Could not update API key.");
            refresh();
        } finally {
            setBusy(null);
        }
    }

    return (
        <section className="mt-10" aria-labelledby="mcp-keys-title">
            <div className="flex items-center justify-between">
                <h2 id="mcp-keys-title" className="text-xl font-semibold">
                    <button type="button" aria-expanded={expanded} aria-controls="mcp-issued-keys"
                        onClick={() => setExpanded(open => !open)}
                        className="flex min-h-11 cursor-pointer items-center gap-2 rounded-lg hover:text-neutral-300">
                        Issued keys
                        <ChevronDown size={18} aria-hidden="true"
                            className={`text-neutral-400 motion-safe:transition-transform motion-safe:duration-300 ${expanded ? "" : "-rotate-90"}`} />
                    </button>
                </h2>
                <button type="button" disabled={busy !== null}
                    className={`${button} flex items-center gap-2 text-neutral-300 active:bg-white/10 motion-safe:transition motion-safe:active:scale-95 ${expanded ? "" : "invisible"}`}
                    onClick={() => {
                        setFailure(null);
                        setRefreshCount(count => count + 1);
                        refresh();
                    }}>
                    <RefreshCw key={refreshCount} size={14} aria-hidden="true"
                        className={refreshCount ? "motion-safe:animate-[spin_500ms_ease-in-out]" : ""} />
                    Refresh
                </button>
            </div>
            <div id="mcp-issued-keys" inert={!expanded}
                className={`grid motion-safe:transition-[grid-template-rows,opacity] motion-safe:duration-300 motion-safe:ease-in-out ${
                    expanded ? "grid-rows-[1fr] opacity-100" : "grid-rows-[0fr] opacity-0"
                }`}>
                <div className="min-h-0 overflow-hidden">
                    <div className="pt-4">
                        {(error || failure) && <p role="alert" className="mb-3 text-sm text-red-400">{error || failure}</p>}
                        {!error && !keys && <p role="status" className="text-sm text-neutral-400">Loading keys…</p>}
                        {keys?.length === 0 && <p className="text-sm text-neutral-400">No API keys yet.</p>}
                        {keys && keys.length > 0 && (
                            <ul className="divide-y divide-white/10 rounded-xl border border-white/10 bg-neutral-900/30">
                                {keys.map(item => (
                                    <KeyRow key={`${item.id}:${item.status}:${item.write_access}`}
                                        item={item} busy={busy} onSubmit={change} />
                                ))}
                            </ul>
                        )}
                    </div>
                </div>
            </div>
        </section>
    );
}
