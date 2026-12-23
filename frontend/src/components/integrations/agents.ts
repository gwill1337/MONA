import { apiFetch } from "../../api";

export type Settings = {
    base_url?: string | null;
    reasoning_effort: string | null;
    cooldown_seconds: number;
    output: "chat" | "markdown" | "both";
    output_directory: string | null;
    open_in_chat: boolean;
    save_in_mona: boolean;
    use_mona_mcp: boolean;
    permissions: "restricted" | "read-only" | "full-access";
    working_directory: string | null;
};

export type AgentDraft = {
    api_key?: string | null;
    has_api_key?: boolean;
    name: string;
    provider: string;
    model: string | null;
    prompt: string;
    enabled: boolean;
    settings: Settings;
};

export type Agent = AgentDraft & { id: string; created_at: string; updated_at: string };
export const agentsPath = "/integrations/agents";

export function newAgent(name: string, provider: string): AgentDraft {
    const chat = supportsChat(provider);
    const cursor = providerGroup(provider) === "cursor";
    return {
        name, provider, model: null, enabled: true,
        prompt: provider === "webhook" ? "" : "Summarize CPU and RAM trends, compare similar incidents and suggest the next check.",
        settings: {
            reasoning_effort: null, cooldown_seconds: provider === "webhook" ? 0 : 300, output: chat ? "chat" : "markdown",
            output_directory: null, open_in_chat: chat, save_in_mona: false, use_mona_mcp: !cursor,
            permissions: cursor ? "read-only" : "restricted", working_directory: null,
        },
    };
}

// Providers are free-form in the API. Keep the original identifier when editing.
export function providerGroup(value: string) {
    switch (value.toLowerCase().replace(/[\s_-]/g, "")) {
        case "webhook": return "webhook";
        case "codex": return "codex";
        case "antigravity": return "antigravity";
        case "claude": case "claudecode": return "claude-code";
        case "opencode": return "opencode";
        case "copilot": case "githubcopilot": return "github-copilot";
        case "cursor": case "cursoragent": return "cursor";
        default: return "custom";
    }
}

export function supportsChat(provider: string) {
    return ["codex", "claude-code", "opencode"].includes(providerGroup(provider));
}

export async function loadAgents(provider: string, signal: AbortSignal) {
    const agents: Agent[] = [];
    const limit = 1000;
    for (let offset = 0; ; offset += limit) {
        const page = await apiFetch<Agent[]>(agentsPath, { signal, params: { limit, offset } });
        agents.push(...page.filter(agent => provider === "custom"
            ? agent.provider.toLowerCase() === "custom" : providerGroup(agent.provider) === provider));
        if (page.length < limit) return agents;
    }
}

// PATCH only edited fields, including individual keys inside the JSONB settings.
export function changes(draft: AgentDraft, original: AgentDraft) {
    const { settings, name, prompt, model, enabled } = draft;
    const fields = { name, prompt, model, enabled, api_key: draft.api_key };
    const patch = Object.fromEntries(Object.entries(fields).filter(
        ([key, value]) => original[key as keyof typeof fields] !== value,
    ));
    const options = Object.entries(settings).filter(
        ([key, value]) => original.settings[key as keyof Settings] !== value,
    );
    return options.length ? { ...patch, settings: Object.fromEntries(options) } : patch;
}
