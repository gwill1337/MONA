import { AgentLabel } from "./AgentLabel";
import { WebhookFields, PayloadPreview } from "./SettingsPreview";
import { Toggle } from "../Toggle";
import { ChevronDown } from "lucide-react";
import { control, field } from "./styles";
import { providerGroup, supportsChat, type AgentDraft, type Settings } from "./agents";

interface Props {
    discover: () => void;
    checking: boolean;
    draft: AgentDraft;
    permissions: Settings["permissions"][] | null;
    models: string[];
    hasCatalog: boolean;
    onChange: (next: AgentDraft) => void;
}

const outputs = [
    ["chat", "Chat"], ["markdown", ".md file"], ["both", "Both"],
] as const;

const switchLabel = "flex items-center gap-3 has-disabled:opacity-50 [&_label]:cursor-pointer";
const outputPosition = { chat: "translate-x-0", markdown: "translate-x-full", both: "translate-x-[200%]" };

export function AgentFields({ permissions, draft, models, hasCatalog, onChange, discover, checking }: Props) {
    const { settings } = draft;
    const provider = providerGroup(draft.provider);
    const webhook = provider === "webhook";
    const managed = provider !== "custom" && !webhook;
    const modes = (["restricted", "read-only", "full-access"] as const)
        .filter(mode => provider !== "cursor" || mode !== "restricted")
        .filter(mode => !managed || permissions === null || permissions.includes(mode));
    const unavailable = managed && !modes.includes(settings.permissions);
    const chat = supportsChat(draft.provider);
    const edit = (fields: Partial<AgentDraft>) => onChange({ ...draft, ...fields });
    const configure = (fields: Partial<Settings>) => edit({ settings: { ...settings, ...fields } });

    return (
        <>
            <div className="grid items-end gap-4 @min-[500px]:grid-cols-[1fr_auto]">
                <div className={field}>
                    <AgentLabel htmlFor="agent-name" text="Agent name" />
                    <input id="agent-name" required pattern=".*\S.*" className={control} value={draft.name}
                        onChange={e => edit({ name: e.target.value })} />
                </div>
                <div className={`${switchLabel} min-h-10`}>
                    <Toggle id="agent-enabled" checked={draft.enabled}
                        onChange={e => edit({ enabled: e.target.checked })} />
                    <AgentLabel htmlFor="agent-enabled" text="Enabled" />
                </div>
            </div>
            {webhook ? <WebhookFields draft={draft} edit={edit} /> :
            <div className="grid gap-x-5 gap-y-3 @min-[500px]:grid-cols-2 @min-[720px]:grid-cols-3">
                {!managed && <>
                    <div className={field}>
                        <AgentLabel htmlFor="agent-url" text="Base URL" />
                        <input id="agent-url" type="url" required={draft.enabled} className={control}
                            placeholder="http://host.docker.internal:11434/v1" value={settings.base_url ?? ""}
                            onChange={e => configure({ base_url: e.target.value || null })} />
                    </div>
                    <div className={field}>
                        <div className="flex items-center justify-between">
                            <AgentLabel htmlFor="agent-key" text="API Key" />
                            {draft.has_api_key && <button type="button" className="text-xs hover:text-white"
                                onClick={() => edit({ api_key: draft.api_key === null ? undefined : null })}>
                                {draft.api_key === null ? "Keep saved key" : "Remove saved key"}
                            </button>}
                        </div>
                        <input id="agent-key" type="password" autoComplete="new-password" className={control}
                            placeholder={draft.api_key === null ? "Key will be removed" : draft.has_api_key ? "Saved · enter to replace" : "Optional"}
                            value={draft.api_key ?? ""} onChange={e => edit({ api_key: e.target.value || undefined })} />
                    </div>
                </>}
                <div className={field}>
                    <div className="flex flex-wrap items-center justify-between gap-x-2">
                        <AgentLabel htmlFor="agent-model" text={managed ? "Model" : "Model / Agent"} />
                        {!managed ? (
                            <button type="button" className="text-xs hover:text-white" disabled={!settings.base_url} onClick={discover}>
                                {checking ? "Loading…" : "Load models"}
                            </button>
                        ) : (
                            <span className="text-xs" aria-live="polite">
                                {hasCatalog ? `${models.length} from bridge`
                                    : provider === "claude-code" || provider === "github-copilot" ? "Enter a model ID or use the CLI default"
                                    : "Start Bridge to fetch models"}
                            </span>
                        )}
                    </div>
                    <div className="relative">
                        <input id="agent-model" className={`${control} w-full pr-11!`} required={!managed && draft.enabled}
                            placeholder={managed ? "CLI default" : "Enter a model or agent ID"}
                            value={draft.model ?? ""} onChange={e => edit({ model: e.target.value || null })} />
                        {models.length > 0 && (
                            <div className="absolute inset-y-0 right-0 grid w-10 place-items-center rounded-xl focus-within:outline focus-within:outline-white">
                                <ChevronDown size={16} />
                                <select className="absolute inset-0 w-full opacity-0" aria-label="Choose model"
                                    value={draft.model ?? ""} onChange={e => edit({ model: e.target.value || null })}>
                                    <option value="">{managed ? "CLI default" : "Choose an ID"}</option>
                                    {draft.model && !models.includes(draft.model) && <option value={draft.model}>{draft.model}</option>}
                                    {models.map(id => <option key={id} value={id}>{id}</option>)}
                                </select>
                            </div>
                        )}
                    </div>
                </div>
                {managed && <>
                <div className={field}>
                    <AgentLabel htmlFor="agent-effort" text="Reasoning" />
                    <input disabled={provider === "cursor"} id="agent-effort" list="agent-reasoning" className={control} placeholder="CLI default"
                        value={settings.reasoning_effort ?? ""}
                        onChange={e => configure({ reasoning_effort: e.target.value || null })} />
                    <datalist id="agent-reasoning">
                        {["low", "medium", "high"].map(level => <option key={level} value={level} />)}
                    </datalist>
                </div>
                <fieldset className="min-w-0 @min-[500px]:col-span-2 @min-[720px]:col-span-1" aria-label="Output">
                    <legend className="mb-1.5 flex text-neutral-400 md:[@media(max-height:920px)]:mb-1"><AgentLabel text="Output" /></legend>
                    <div className="relative grid h-[42px] grid-cols-3 rounded-xl border border-white/10 bg-black/25 p-1 has-focus-visible:border-white md:[@media(max-height:1080px)]:h-[38px] md:[@media(max-height:920px)]:h-[34px]">
                        <span aria-hidden="true" className={`absolute inset-y-1 left-1 w-[calc((100%-0.5rem)/3)] rounded-lg bg-white/15 motion-safe:transition-transform duration-300 ${outputPosition[settings.output]}`} />
                        {outputs.map(([value, label]) => (
                            <label key={value} className="relative row-start-1 grid cursor-pointer place-items-center text-neutral-400 transition-colors has-checked:text-white has-disabled:cursor-not-allowed has-disabled:opacity-40">
                                <input type="radio" name="output" className="sr-only" checked={settings.output === value}
                                    disabled={!chat && value !== "markdown"}
                                    value={value} onChange={() => configure({ output: value })} />
                                {label}
                            </label>
                        ))}
                    </div>
                </fieldset>
                </>}
            </div>}
            {managed && (
                <div className="grid gap-x-5 gap-y-3 @min-[720px]:grid-cols-3">
                    <div className={field}>
                        <AgentLabel htmlFor="agent-permissions" text="Permissions" />
                        <select id="agent-permissions" className={control} value={settings.permissions}
                            onChange={e => configure({ permissions: e.target.value as Settings["permissions"] })}>
                            {unavailable && <option disabled value={settings.permissions}>{settings.permissions} (unavailable)</option>}
                            {modes.map(mode => <option key={mode} value={mode}>
                                {{ restricted: "Restricted", "read-only": "Read only", "full-access": "Full access" }[mode]}
                            </option>)}
                        </select>
                    </div>
                    <div className={field + " @min-[720px]:col-span-2"}>
                        <AgentLabel htmlFor="agent-working-directory" text="Working directory" />
                        <input id="agent-working-directory" className={control + " disabled:cursor-not-allowed disabled:opacity-50"}
                            disabled={settings.permissions === "restricted"}
                            placeholder={settings.permissions === "restricted" ? "No local workspace" : "Folder on the bridge machine"}
                            pattern=".*\S.*" value={settings.permissions === "restricted" ? "" : settings.working_directory ?? ""}
                            onChange={e => configure({ working_directory: e.target.value || null })} />
                    </div>
                    {managed && (permissions === null || unavailable) && (
                        <p role="status" className="text-xs text-neutral-400 @min-[720px]:col-span-3">
                            {permissions === null ? "Enable the agent and start Bridge to verify available permissions."
                                : modes.length ? "This mode is unavailable. Choose another mode to run this agent."
                                : "Bridge could not find a compatible CLI on this machine."}
                        </p>
                    )}
                    {settings.permissions === "full-access" && (
                        <p role="alert" className="text-amber-300 @min-[720px]:col-span-3">
                            Full access can run commands, change files outside this folder and access the network as the bridge user.
                        </p>
                    )}
                </div>
            )}
            <div className={`grid gap-x-5 gap-y-3 @min-[500px]:grid-cols-2 ${!webhook && (!managed || settings.output !== "chat") ? "@min-[720px]:grid-cols-3" : ""}`}>
                <div className={field}>
                    <AgentLabel htmlFor="agent-trigger" text="Trigger" />
                    <input id="agent-trigger" className={`${control} text-neutral-400!`} value="Anomaly detected" disabled={webhook} readOnly />
                </div>
                <div className={field}>
                    <AgentLabel htmlFor="agent-cooldown" text="Cooldown (seconds)" />
                    <input id="agent-cooldown" type="number" required min={0} step={1} className={control}
                        value={Number.isNaN(settings.cooldown_seconds) ? "" : settings.cooldown_seconds}
                        onChange={e => configure({ cooldown_seconds: e.target.valueAsNumber })} />
                </div>
                {webhook ? null : !managed ? (
                    <p className="self-end py-3 text-neutral-400">Reports are saved in MONA automatically.</p>
                ) : settings.output !== "chat" && (
                    <div className={`${field} @min-[500px]:col-span-2 @min-[720px]:col-span-1`}>
                        <AgentLabel htmlFor="agent-folder" text="Markdown folder" />
                        <input id="agent-folder" className={control} placeholder="~/MONA/reports" value={settings.output_directory ?? ""}
                            onChange={e => configure({ output_directory: e.target.value || null })} />
                    </div>
                )}
            </div>
            {managed && <div className="flex flex-wrap gap-x-8 gap-y-3 border-y border-white/10 py-3 md:[@media(max-height:780px)]:py-1">
                <div className={switchLabel}>
                    <Toggle id="agent-chat" checked={settings.output !== "markdown" && settings.open_in_chat} disabled={!chat || settings.output === "markdown"}
                        onChange={e => configure({ open_in_chat: e.target.checked })} />
                    <AgentLabel htmlFor="agent-chat" text="Open in chat" />
                </div>
                <div className={switchLabel}>
                    <Toggle id="agent-save-in-mona" checked={settings.save_in_mona}
                        onChange={e => configure({ save_in_mona: e.target.checked })} />
                    <AgentLabel htmlFor="agent-save-in-mona" text="Save in MONA" />
                </div>
                <div className={switchLabel}>
                    <Toggle disabled={provider === "cursor" && !settings.use_mona_mcp} id="agent-mcp" checked={settings.use_mona_mcp}
                        onChange={e => configure({ use_mona_mcp: e.target.checked })} />
                    <AgentLabel htmlFor="agent-mcp" text={provider === "cursor" ? "Cursor requires MCP off" : "Use MONA MCP"} />
                </div>
            </div>}
            <div className={field}>
                <AgentLabel htmlFor="agent-prompt" text={webhook ? "Prompt (optional)" : "Prompt"} />
                <textarea id="agent-prompt" rows={4} className={`${control} resize-y leading-[1.7] md:[@media(max-height:920px)]:h-16`} value={draft.prompt}
                    placeholder="Instructions for each anomaly" onChange={e => edit({ prompt: e.target.value })} />
            </div>
            {webhook && <PayloadPreview prompt={draft.prompt} />}
        </>
    );
}
