import React, { useEffect, useState } from "react";
import { apiFetch, ApiError } from "../api";
import { AlertCircle, Plus } from "lucide-react";
import { McpDocs } from "../components/McpDocs";
import { McpKeyList, type ApiKeyInfo } from "../components/McpKeyList";
import { Toggle } from "../components/Toggle";
import { Callout, CodeBlock } from "../components/docs/ui";

interface CreateKeyResponse extends ApiKeyInfo {
    apiKey: string;
}

const inputStyle =
    "h-11 w-full min-w-0 rounded-xl border border-white/10 bg-neutral-900/60 px-4 text-sm text-neutral-100 outline-none transition-colors focus-visible:border-white";

export const MCP: React.FC = () => {
    const [keyName, setKeyName] = useState<string>("Claude Desktop Key");
    const [writeAccess, setWriteAccess] = useState(false);
    const [expiresAt, setExpiresAt] = useState("");
    const [created, setCreated] = useState<CreateKeyResponse | null>(null);
    const [loading, setLoading] = useState<boolean>(false);
    const [error, setError] = useState<string | null>(null);
    const [keys, setKeys] = useState<ApiKeyInfo[] | null>(null);
    const [listError, setListError] = useState<string | null>(null);
    const [forbidden, setForbidden] = useState(false);
    const [revision, setRevision] = useState(0);
    const refresh = () => setRevision(n => n + 1);

    useEffect(() => {
        const controller = new AbortController();
        const { signal } = controller;
        let timer: number;
        apiFetch<ApiKeyInfo[]>("/mcp", { signal }).then(data => {
            if (signal.aborted) return;
            setKeys(data);
            setForbidden(false);
            setListError(null);
            setCreated(current => {
                if (!current) return null;
                const key = data.find(item => item.id === current.id);
                return key?.status === "active" ? { ...key, apiKey: current.apiKey } : null;
            });
            const nextExpiry = data.reduce((next, key) =>
                key.status === "active" && key.expires_at
                    ? Math.min(next, Date.parse(key.expires_at)) : next, Infinity);
            const untilExpiry = nextExpiry - Date.now();
            timer = window.setTimeout(refresh, untilExpiry > 0 ? Math.min(untilExpiry, 60000) : 60000);
        }).catch(err => {
            if (!signal.aborted) {
                if (err instanceof ApiError && err.status === 403) {
                    setForbidden(true);
                    setCreated(null);
                    setKeys(null);
                } else {
                    setListError("Could not load API keys.");
                }
            }
        });
        return () => {
            controller.abort();
            window.clearTimeout(timer);
        };
    }, [revision]);

    const handleGenerateKey = async () => {
        setLoading(true);
        setError(null);
        setCreated(null);
        try {
            const data = await apiFetch<CreateKeyResponse>("/mcp", {
                method: "POST",
                data: {
                    name: keyName.trim(),
                    write_access: writeAccess,
                    expires_at: expiresAt ? new Date(expiresAt).toISOString() : null,
                },
            });

            setCreated(data);
            refresh();
        } catch (err) {
            if (err instanceof ApiError) {
                setError(err.message);
            } else {
                setError("An unknown error occurred");
            }
        } finally {
            setLoading(false);
        }
    };

    if (forbidden) {
        return (
            <div className="mx-auto max-w-3xl px-6 py-10">
                <p role="alert" className="text-sm text-neutral-300">
                    Administrator access is required to manage MCP keys.
                </p>
                <McpDocs apiKey={null} />
            </div>
        );
    }

    return (
        <div className="min-h-screen bg-black text-white font-sans flex flex-col md:flex-row relative">

            <main className="flex-1 min-w-0 px-6 py-10 w-full">
                <div className="max-w-3xl mx-auto mt-5">
                    {/* ── Header ── */}
                    <header className="mb-10 w-full mt-2">
                        <h1 className="text-3xl font-bold tracking-tight text-neutral-50">
                            MCP API keys
                        </h1>
                        <p className="text-neutral-400 text-sm mt-1">
                            Generate a key for each client that connects to MONA MCP.
                        </p>
                    </header>

                    {/* ── Generator ── */}
                    <form onSubmit={event => { event.preventDefault(); void handleGenerateKey(); }}
                        className="rounded-xl border border-white/10 bg-neutral-900/30 p-5 sm:p-6">
                        <label
                            htmlFor="mcp-key-name"
                            className="block text-sm font-medium text-neutral-300 mb-2"
                        >
                            Key name
                        </label>
                        <input
                            id="mcp-key-name"
                            type="text"
                            disabled={loading}
                            value={keyName}
                            onChange={(e) => setKeyName(e.target.value)}
                            placeholder="e.g. Claude Desktop"
                            className={`${inputStyle} placeholder:text-neutral-500`}
                        />
                        <p className="text-xs text-neutral-400 mt-2">
                            Provide a descriptive name to identify this key’s purpose in the system
                        </p>

                        <label htmlFor="mcp-expiry" className="mt-5 mb-2 block text-sm font-medium text-neutral-300">
                            Expiration <span className="font-normal text-neutral-400">(optional)</span>
                        </label>
                        <input id="mcp-expiry" type="datetime-local" value={expiresAt}
                            disabled={loading} onChange={e => setExpiresAt(e.target.value)}
                            aria-describedby="mcp-expiry-help"
                            className={`${inputStyle} scheme-dark`} />
                        <p id="mcp-expiry-help" className="mt-2 text-xs text-neutral-400">
                            Use your local time. Leave blank for a key that never expires.
                        </p>

                        <div className="mt-5 flex items-start gap-4 border-t border-white/10 pt-5">
                            <div className="flex-1">
                                <label htmlFor="mcp-write" className="block cursor-pointer text-sm font-medium text-neutral-200">
                                    Allow write access
                                </label>
                                <p id="mcp-write-help" className="mt-1 text-xs leading-5 text-neutral-400">
                                    {writeAccess
                                        ? "Clients can add or remove devices, train models and change the active model. Automated agents may do this without confirmation."
                                        : "Read only. This key can inspect devices, metrics, anomalies, model status and saved agent reports."}
                                </p>
                            </div>
                            <Toggle id="mcp-write" aria-describedby="mcp-write-help" checked={writeAccess}
                                disabled={loading} onChange={e => setWriteAccess(e.target.checked)} />
                        </div>

                        <button
                            type="submit"
                            disabled={loading || !keyName.trim()}
                            className="mt-6 flex h-11 w-full sm:w-auto items-center justify-center gap-2 rounded-xl bg-white px-5 text-sm font-semibold text-neutral-950 transition-colors hover:bg-neutral-200 cursor-pointer disabled:cursor-not-allowed disabled:opacity-50 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-white"
                        >
                            {loading ? (
                                <>
                                    <div className="size-4 animate-spin rounded-full border-2 border-neutral-950/30 border-t-neutral-950" />
                                    Generating…
                                </>
                            ) : (
                                <>
                                    <Plus size={16} strokeWidth={1.5} aria-hidden="true" />
                                    Generate API key
                                </>
                            )}
                        </button>

                        {/* Error */}
                        {error && (
                            <div
                                role="alert"
                                className="mt-6 flex items-start gap-3 rounded-xl border border-red-500/20 bg-red-500/5 p-4"
                            >
                                <AlertCircle
                                    className="mt-0.5 shrink-0 text-red-400"
                                    size={16}
                                    strokeWidth={1.5}
                                    aria-hidden="true"
                                />
                                <div>
                                    <p className="text-sm font-medium text-red-400">Generation error</p>
                                    <p className="mt-0.5 text-xs text-neutral-400">{error}</p>
                                </div>
                            </div>
                        )}
                    </form>

                    {/* Generated key */}
                    {created && (
                        <div className="mt-6 flex flex-col gap-4">
                            <Callout kind="warn" title={created.write_access ? "Read and write key created" : "Read-only key created"}>
                                Copy it now. You won’t be able to see it again.
                            </Callout>
                            <CodeBlock lang="api key" title="API key" code={created.apiKey} />
                        </div>
                    )}

                    <McpKeyList keys={keys} error={listError} refresh={refresh}
                        onChange={changed => {
                            setKeys(list => list?.map(key => key.id === changed.id ? changed : key) ?? null);
                            setCreated(current => current?.id !== changed.id ? current
                                : changed.status === "active" ? { ...changed, apiKey: current.apiKey } : null);
                            refresh();
                        }} />

                    {/* ── Connection docs ── */}
                    <McpDocs apiKey={created?.apiKey ?? null} />
                </div>
            </main>
        </div>
    );
};
