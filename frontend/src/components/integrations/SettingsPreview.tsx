import { control, field } from "./styles";
import { AgentLabel } from "./AgentLabel";
import type { AgentDraft } from "./agents";

interface Props {
    draft: AgentDraft;
    edit: (fields: Partial<AgentDraft>) => void;
}

export function WebhookFields({ draft, edit }: Props) {
    const bearer = draft.api_key === undefined ? draft.has_api_key : draft.api_key !== null;
    return (
        <div className="grid gap-x-5 gap-y-3 @min-[500px]:grid-cols-2">
            <div className={`${field} @min-[500px]:col-span-2`}>
                <AgentLabel htmlFor="webhook-url" text="Endpoint URL" />
                <input id="webhook-url" type="url" required className={control}
                    placeholder="https://example.com/webhook/mona" value={draft.settings.base_url ?? ""}
                    onChange={e => edit({ settings: { ...draft.settings, base_url: e.target.value || null } })} />
            </div>
            <div className={field}>
                <AgentLabel htmlFor="webhook-auth" text="Authentication" />
                <select id="webhook-auth" className={control} value={bearer ? "bearer" : "none"}
                    onChange={e => edit({ api_key: e.target.value === "none"
                        ? (draft.has_api_key ? null : undefined) : (draft.has_api_key ? undefined : "") })}>
                    <option value="none">None</option>
                    <option value="bearer">Bearer Token</option>
                </select>
            </div>
            {bearer && <label className={field}>Bearer Token
                <input type="password" autoComplete="new-password" className={control} required={!draft.has_api_key}
                    placeholder={draft.has_api_key ? "Saved - enter to replace" : "Enter token"}
                    value={draft.api_key ?? ""} onChange={e => edit({
                        api_key: e.target.value.trim() || (draft.has_api_key ? undefined : ""),
                    })} />
            </label>}
        </div>
    );
}

export function PayloadPreview({ prompt }: { prompt: string }) {
    const anomaly = {
        id: 0, metric_id: 0, device: "MONA-test", cpu: 99.5, ram: 97.8,
        timestamp: "2026-01-01T00:00:00Z", detected_at: "2026-01-01T00:00:03Z",
        reason: "Test anomaly", score: 0.99,
    };
    return (
        <details className="min-w-0 border-y border-white/10 py-3">
            <summary className="cursor-pointer text-neutral-400 hover:text-white">Payload preview</summary>
            <pre className={`${control} mt-3 max-h-80 overflow-auto font-mono text-xs`}>
                {JSON.stringify({ prompt: prompt.trim() || null, anomaly }, null, 2)}
            </pre>
            <p className="mt-2 text-xs text-neutral-400">Send test posts this sample to the current URL, even when disabled.</p>
        </details>
    );
}
