import { useId, useLayoutEffect, useRef, useState } from "react";
import { CircleHelp } from "lucide-react";

const hints = {
    "Endpoint URL": "Full URL for JSON POST requests. For private hosts configure WEBHOOK_URLS.",
    "Authentication": "Choose Bearer Token if the receiver requires an Authorization header.",
    "Prompt (optional)": "Sent alongside the anomaly. Leave blank to send null.",
    "Save in MONA": "Also send the final report to MONA. Sign in to Bridge as a MONA administrator. Reports may contain local data.",
    "UUID": "Use this unique ID to connect the bridge to this agent, even if you rename it.",
    "Agent name": "Give this configuration a name you’ll recognize in MONA.",
    "Enabled": "Analyze new anomalies with this agent. Turn it off to pause analysis without deleting the settings.",
    "Base URL": "OpenAI-compatible API root reachable from MONA. Use host.docker.internal for Docker Desktop. Other private hosts require CUSTOM_AGENT_URLS.",
    "API Key": "Optional bearer token. MONA encrypts saved keys. Leave blank to keep the current key.",
    "Model / Agent": "Load IDs from the server or enter one manually, for example hermes-agent or openclaw/default.",
    "Model": "Choose a model or enter its CLI identifier. Leave this blank to use the CLI’s default model.",
    "Reasoning": "Set how much effort the model spends on analysis. Higher levels can take longer and use more tokens. Support varies by CLI.",
    "Permissions": "Restricted uses only the anomaly and optional MONA MCP. Other modes require local approval in the bridge. Read only allows inspection. Full access can run commands with your account’s privileges.",
    "Working directory": "An existing folder on the bridge machine. Relative paths start at the bridge workspace root. The starting folder does not confine file access. Markdown reports have a separate destination.",
    "Trigger": "Analysis starts when MONA detects a new anomaly.",
    "Cooldown (seconds)": "Custom Agent or Webhook skips new episodes on the same device during this interval. Zero disables the wait. Bridge does not enforce cooldown yet.",
    "Output": "Save a Markdown file or show the answer in the bridge log. Chat and Both are available for Codex, Claude Code and OpenCode.",
    "Markdown folder": "Reports are saved on the bridge machine. ~ is the home folder of the user running the bridge. Relative paths start in ~/MONA/reports.",
    "Open in chat": "Open the conversation in Codex, Claude Desktop or OpenCode Desktop on the bridge machine. Requires Chat or Both and the desktop app.",
    "Cursor requires MCP off": "Cursor cannot isolate selected MCP servers. Disable MCP before running this agent.",
    "Use MONA MCP": "Connect your CLI to MONA MCP to investigate anomalies. The API key you configure in the CLI determines which tools are available.",
    "Prompt": "Instructions sent with every anomaly. Describe what to investigate and how to format the answer.",
    "Long poll URL": "The bridge waits at this address for the next anomaly. Use it to connect your own authenticated client.",
};

export function AgentLabel({ text, htmlFor }: { text: keyof typeof hints; htmlFor?: string }) {
    const id = useId();
    const [open, setOpen] = useState(false);
    const button = useRef<HTMLButtonElement>(null);
    const tooltip = useRef<HTMLSpanElement>(null);

    useLayoutEffect(() => {
        if (!open) return;
        const icon = button.current!;
        const tip = tooltip.current!;
        const panel = icon.closest(".integration-panel")!;
        function position() {
            const bounds = panel.getBoundingClientRect();
            const anchor = icon.getBoundingClientRect();
            const left = Math.max(bounds.left + 8, Math.min(anchor.left + (anchor.width - tip.offsetWidth) / 2,
                bounds.right - tip.offsetWidth - 8));
            tip.style.left = `${left - anchor.left}px`;
            tip.style.bottom = anchor.top - tip.offsetHeight > Math.max(0, bounds.top) ? "100%" : "auto";
            tip.style.top = tip.style.bottom === "auto" ? "100%" : "auto";
        }
        function dismiss(event: KeyboardEvent) {
            if (event.key !== "Escape") return;
            event.stopPropagation();
            setOpen(false);
        }
        position();
        window.addEventListener("resize", position);
        window.addEventListener("keydown", dismiss, true);
        return () => {
            window.removeEventListener("resize", position);
            window.removeEventListener("keydown", dismiss, true);
        };
    }, [open]);

    return (
        <span className="inline-flex w-fit items-center gap-1.5" onMouseEnter={() => setOpen(true)} onMouseLeave={() => setOpen(false)}>
            {htmlFor ? <label htmlFor={htmlFor}>{text}</label> : text}
            <span className="relative shrink-0">
                <button type="button" ref={button} aria-label={`Help for ${text}`} aria-describedby={id}
                    className="grid size-5 place-items-center rounded-full text-neutral-500 transition-colors hover:text-white focus-visible:text-white"
                    onFocus={() => setOpen(true)} onBlur={() => setOpen(false)} onClick={() => setOpen(true)}>
                    <CircleHelp size={14} />
                </button>
                <span ref={tooltip} role="tooltip" id={id} hidden={!open} className="absolute z-10 w-64 max-w-[calc(100cqw-3rem)] py-1.5">
                    <span className="block rounded-xl border border-white/15 bg-neutral-900 px-3 py-2 text-left text-xs leading-relaxed text-neutral-200 shadow-lg">
                        {hints[text]}
                    </span>
                </span>
            </span>
        </span>
    );
}
