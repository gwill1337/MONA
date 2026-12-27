import { control, field } from "./styles";
import { useEffect, useImperativeHandle, useState, type Ref } from "react";
import { Check, ChevronDown, Copy, Plus, Trash2, Unplug } from "lucide-react";
import { apiFetch } from "../../api";
import { API, API_VERSION } from "../../config/config";
import { copyToClipboard } from "../../helpers/clipboard";
import { AgentLabel } from "./AgentLabel";
import { AgentFields } from "./AgentFields";
import { agentsPath, changes, loadAgents, newAgent, type Agent, type AgentDraft, type Settings } from "./agents";

export interface AgentPanel {
    canClose: () => boolean;
}

interface Props {
    ref: Ref<AgentPanel>;
    provider: string;
    name: string;
    open: boolean;
}

function CopyAgentId({ id }: { id: string }) {
    const [status, setStatus] = useState<"copied" | "failed" | null>(null);
    useEffect(() => {
        if (!status) return;
        const timer = window.setTimeout(() => setStatus(null), 2500);
        return () => window.clearTimeout(timer);
    }, [status]);

    return (
        <div className="flex min-w-0 flex-wrap items-center gap-3 text-neutral-400">
            <div className="flex min-w-0 flex-auto items-center gap-3">
                <AgentLabel htmlFor="agent-uuid" text="UUID" />
                <input id="agent-uuid" readOnly className={`${control} min-w-0 flex-1 font-mono text-xs`} value={id}
                    onFocus={e => e.target.select()} aria-label="Agent UUID" />
            </div>
            <button type="button" className={`${control} flex items-center gap-2`} aria-live="polite"
                onClick={async () => setStatus(await copyToClipboard(id) ? "copied" : "failed")}>
                {status === "copied" ? <Check size={16} /> : <Copy size={16} />}
                {status === "copied" ? "Copied" : "Copy UUID"}
            </button>
            {status === "failed" && <span role="alert">Select the UUID and copy it manually.</span>}
        </div>
    );
}

export function AgentSettings({ ref, provider, name, open }: Props) {
    const [agents, setAgents] = useState<Agent[] | null>(null);
    const [selected, setSelected] = useState<Agent | null>(null);
    const [draft, setDraft] = useState<AgentDraft>(() => newAgent(name, provider));
    const [busy, setBusy] = useState<"save" | "delete" | "test" | null>(null);
    const [notice, setNotice] = useState("");
    const [error, setError] = useState("");
    const [reload, setReload] = useState(0);
    const [permissions, setPermissions] = useState<Settings["permissions"][] | null>(null);
    const [catalog, setCatalog] = useState<string[]>([]);
    const patch = changes(draft, selected ?? newAgent(name, provider));
    const dirty = Object.keys(patch).length > 0;
    const path = selected ? agentsPath + "/" + selected.id : agentsPath;
    const webhook = provider === "webhook";
    const custom = provider === "custom";
    const bridge = !custom && !webhook;

    function canClose() {
        return !busy && (!dirty || window.confirm("Discard unsaved changes?"));
    }
    useImperativeHandle(ref, () => ({ canClose }));

    useEffect(() => {
        setCatalog([]);
        setPermissions(null);
        if (!open || !selected || !bridge) return;
        const controller = new AbortController();
        const { signal } = controller;
        async function refresh() {
            try {
                const data = await apiFetch<{ models: string[]; permissions?: Settings["permissions"][] }>(path + "/models", { signal, timeout: 5000 });
                if (!signal.aborted) { setCatalog(data.models); setPermissions(data.permissions ?? null); }
            } catch {
                // Manual entry remains available when the bridge or cache is offline.
                if (!signal.aborted) { setCatalog([]); setPermissions(null); }
            }
        }
        void refresh();
        const timer = window.setInterval(refresh, 15000);
        return () => {
            window.clearInterval(timer);
            controller.abort();
        };
    }, [open, path, selected, bridge]);

    useEffect(() => {
        if (!open) return;
        const controller = new AbortController();
        const { signal } = controller;
        setAgents(null);
        setError("");
        setNotice("");
        loadAgents(provider, signal).then(list => {
            if (signal.aborted) return;
            setAgents(list);
            setSelected(list[0] ?? null);
            setDraft(list[0] ?? newAgent(name, provider));
        }).catch(err => {
            if (!signal.aborted) setError(err.message);
        });
        return () => controller.abort();
    }, [provider, name, open, reload]);

    useEffect(() => {
        if (!open || !dirty) return;
        const warn = (event: BeforeUnloadEvent) => event.preventDefault();
        window.addEventListener("beforeunload", warn);
        return () => window.removeEventListener("beforeunload", warn);
    }, [dirty, open]);

    function select(agent: Agent | null) {
        setSelected(agent);
        setDraft(agent ?? newAgent(name, provider));
        setNotice("");
        setError("");
    }

    async function run(action: NonNullable<typeof busy>) {
        if (!agents || busy) return;
        if (action === "delete" && !window.confirm(`Delete “${selected?.name}” and its settings?`)) return;
        setBusy(action);
        setNotice("");
        setError("");
        try {
            if (action === "test" && webhook) {
                const result = await apiFetch<{ status: number }>(agentsPath + "/webhook/test", {
                    method: "POST", timeout: 10000,
                    data: {
                        agent_id: selected?.has_api_key ? selected.id : undefined,
                        base_url: draft.settings.base_url, api_key: draft.api_key, prompt: draft.prompt,
                    },
                });
                setNotice(`Test delivered (HTTP ${result.status}).`);
            } else if (action === "test" && custom) {
                const data = await apiFetch<{ models: string[] }>(agentsPath + "/custom/models", {
                    method: "POST", timeout: 10000,
                    data: {
                        agent_id: selected?.has_api_key ? selected.id : undefined,
                        base_url: draft.settings.base_url, api_key: draft.api_key,
                    },
                });
                setCatalog(data.models);
                setNotice(data.models.length ? `Found ${data.models.length} model(s).` : "No models returned. Enter an ID manually.");
            } else if (action === "test") {
                await apiFetch(path + "/poll", { params: { timeout: 1 }, timeout: 6000 });
                setNotice("Poll endpoint reachable. Local CLI status is unknown.");
            } else if (action === "delete") {
                await apiFetch(path, { method: "DELETE" });
                const remaining = agents.filter(agent => agent.id !== selected?.id);
                setAgents(remaining);
                select(remaining[0] ?? null);
                setNotice("Agent deleted.");
            } else {
                const saved = await apiFetch<Agent>(path, {
                    method: selected ? "PATCH" : "POST", data: selected ? patch : draft,
                });
                setAgents(selected ? agents.map(a => a.id === saved.id ? saved : a) : [...agents, saved]);
                select(saved);
                setNotice(selected ? "Changes saved." : "Agent created.");
            }
        } catch (err) {
            setError(err instanceof Error ? err.message : "Request failed.");
        } finally {
            setBusy(null);
        }
    }

    if (!agents) {
        return (
            <div className="integration-panel mt-5 text-neutral-400" role="status">
                {error ? <>{error} <button className="ml-3 cursor-pointer underline" onClick={() => setReload(reload + 1)}>Retry</button></>
                    : "Loading agents…"}
            </div>
        );
    }

    const models = new Set(custom || catalog.length ? catalog : agents.flatMap(a => a.model ? [a.model] : []));
    if (provider === "codex" && !catalog.length) models.add("gpt-6-luna");

    return (
        <form onSubmit={event => { event.preventDefault(); void run("save"); }}>
            <fieldset disabled={!!busy} aria-label="Agent settings"
                className="integration-panel mt-4 grid min-w-0 gap-5 rounded-3xl border border-white/10 bg-linear-to-br from-white/10 to-white/5 p-5 text-sm scheme-dark
                    @min-[720px]:px-8 [@media(min-height:1081px)]:py-8 md:[@media(max-height:1080px)]:gap-3
                    md:[@media(max-height:920px)]:gap-2 md:[@media(max-height:920px)]:py-3 md:[@media(max-height:920px)]:mt-2
                    [&_button:disabled]:opacity-50 [&_button:enabled]:cursor-pointer [&_select]:cursor-pointer [&_option]:bg-neutral-900">
                {agents.length > 0 && (
                    <div className="flex min-w-0 items-center gap-3 border-b border-white/10 pb-3">
                        <div className="relative min-w-0 flex-1">
                            <select className={`${control} w-full appearance-none pr-10!`} aria-label="Configuration" value={selected?.id ?? ""}
                                onChange={e => {
                                    if (canClose()) select(agents.find(a => a.id === e.target.value) ?? null);
                                }}>
                                {!selected && <option value="">New configuration</option>}
                                {agents.map(a => (
                                    <option key={a.id} value={a.id}>{a.name} · {a.enabled ? "Enabled" : "Disabled"} · {a.id.slice(0, 8)}</option>
                                ))}
                            </select>
                            <ChevronDown size={14} aria-hidden="true" className="pointer-events-none absolute right-3 top-1/2 -translate-y-1/2" />
                        </div>
                        <button type="button" className={`${control} flex items-center gap-2`} disabled={!selected}
                            onClick={() => { if (canClose()) select(null); }}>
                            <Plus size={16} /> New
                        </button>
                    </div>
                )}
                {selected && bridge && <CopyAgentId key={selected.id} id={selected.id} />}
                <AgentFields permissions={selected ? permissions : null} draft={draft} models={[...models]} hasCatalog={catalog.length > 0}
                    discover={() => void run("test")} checking={busy === "test"} onChange={next => {
                    if (custom && (next.settings.base_url !== draft.settings.base_url || next.api_key !== draft.api_key)) setCatalog([]);
                    setDraft(next);
                    setError("");
                    setNotice("");
                }} />
                {selected && bridge && (
                    <div className={field}>
                        <AgentLabel htmlFor="agent-poll" text="Long poll URL" />
                        <input id="agent-poll" readOnly className={`${control} font-mono text-xs`} onFocus={e => e.target.select()}
                            value={new URL(API + API_VERSION + path + "/poll", window.location.origin).href} />
                    </div>
                )}
                {error && <p role="alert" className="text-red-300">{error}</p>}
                {notice && <p role="status" className="text-emerald-300">{notice}</p>}
                <footer className="flex flex-wrap items-center justify-end gap-3">
                    {selected && (
                        <>
                            <button type="button" className="mr-auto flex items-center gap-2 py-2 text-red-300"
                                onClick={() => void run("delete")}>
                                <Trash2 size={16} /> Delete
                            </button>
                            {bridge && <button type="button" className={`${control} flex items-center gap-2`}
                                disabled={!selected.enabled || dirty} onClick={() => void run("test")}
                                title="Check the saved agent’s MONA endpoint without running the CLI">
                                <Unplug size={16} /> {busy === "test" ? "Checking…" : "Test poll"}
                            </button>}
                        </>
                    )}
                    {webhook && <button type="button" className={`${control} flex items-center gap-2`}
                        disabled={!draft.settings.base_url || draft.api_key === ""}
                        onClick={() => void run("test")}>
                        <Unplug size={16} /> {busy === "test" ? "Sending..." : "Send test"}
                    </button>}
                    <button type="submit" disabled={!!selected && !dirty}
                        className="rounded-xl bg-white px-5 py-2.5 font-medium text-black transition-colors duration-300 enabled:hover:bg-neutral-200">
                        {busy === "save" ? "Saving…" : selected ? "Save changes" : webhook ? "Create webhook" : "Create agent"}
                    </button>
                </footer>
            </fieldset>
        </form>
    );
}
