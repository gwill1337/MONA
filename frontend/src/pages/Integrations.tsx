import { useCallback, useRef, useState } from "react";
import { ArrowLeft } from "lucide-react";
import {
    AntigravityIcon, ClaudeCodeIcon, CodexIcon, CursorAgentIcon,
    CustomAgentIcon, GitHubCopilotIcon, OpenCodeIcon, WebhookIcon,
} from "../components/AgentIcons";
import { AgentSettings, type AgentPanel } from "../components/integrations/AgentSettings";
import { WebhookPreview } from "../components/integrations/SettingsPreview";
import { trackGlare } from "../components/integrations/trackGlare";
import { useIntegrationTransition } from "../components/integrations/useIntegrationTransition";
import "./Integrations.css";

const integrations = [
    { name: "Codex", provider: "codex", Icon: CodexIcon },
    { name: "Antigravity", provider: "antigravity", Icon: AntigravityIcon },
    { name: "Claude Code", provider: "claude-code", Icon: ClaudeCodeIcon },
    { name: "Webhook", provider: "webhook", Icon: WebhookIcon },
    { name: "OpenCode", provider: "opencode", Icon: OpenCodeIcon },
    { name: "GitHub Copilot", provider: "github-copilot", Icon: GitHubCopilotIcon },
    { name: "Cursor Agent", provider: "cursor", Icon: CursorAgentIcon },
    { name: "Custom Agent", provider: "custom", Icon: CustomAgentIcon },
];

export default function IntegrationsPage() {
    const [selected, setSelected] = useState<(typeof integrations)[number] | null>(null);
    const [open, setOpen] = useState(false);
    const panel = useRef<AgentPanel>(null);
    const goBack = useCallback(() => {
        if (panel.current?.canClose() !== false) setOpen(false);
    }, []);
    const { trigger, heading, back } = useIntegrationTransition(open, goBack);

    return (
        <div
            className="@container min-h-full px-4 pb-[max(1rem,env(safe-area-inset-bottom))] [&_button]:focus-visible:outline [&_button]:focus-visible:outline-white"
            onClick={(event) => {
                if (open && !(event.target as Element).closest(".integration-preview")) goBack();
            }}
        >
            <div className="mx-auto grid w-full min-w-0 items-start @min-[960px]:w-[90%]">
                <div
                    role="group"
                    aria-label="Integrations"
                    inert={open}
                    className="[&:not([inert])]:z-[1] col-start-1 row-start-1 mt-[clamp(1.5rem,14dvh,14rem)] max-md:mt-[6dvh] mx-auto grid w-full grid-cols-[minmax(0,255px)] justify-center gap-4 @min-[336px]:grid-cols-[repeat(2,minmax(0,255px))] @min-[760px]:grid-cols-4 @min-[760px]:w-[91%] @min-[960px]:gap-x-[4.55cqw] @min-[960px]:gap-y-[1.46cqw]"
                >
                    {integrations.map((item) => (
                        <button
                            key={item.name}
                            type="button"
                            data-selected={selected === item}
                            onClick={(event) => {
                                trigger.current = event.currentTarget;
                                setSelected(item);
                                setOpen(true);
                            }}
                            onPointerEnter={trackGlare}
                            onPointerMove={trackGlare}
                            className="integration-card relative grid h-[clamp(44px,3.91cqw,76px)] cursor-pointer grid-cols-[auto_1fr] items-center gap-1 rounded-xl px-2
                                text-[clamp(.875rem,1.23cqw,1.45rem)] font-medium whitespace-nowrap backdrop-blur-xl
                                bg-white/8 bg-[linear-gradient(155deg,#ffffff24,#ffffff04_55%,#ffffff12)] hover:bg-white/11
                                shadow-[inset_0_1px_1px_#ffffff38,inset_0_-2px_5px_#ffffff0d] [transition:background-color_200ms,opacity_360ms_ease-in-out]"
                        >
                            <svg className="integration-icon pointer-events-none size-[clamp(32.76px,2.58cqw,49px)] overflow-visible transition-[filter] duration-400 ease-[ease]" viewBox="0 0 24 24" aria-hidden="true">
                                <g>
                                    <item.Icon size={24} />
                                </g>
                            </svg>
                            <span className="justify-self-center">{item.name}</span>
                        </button>
                    ))}
                </div>
                {selected && (
                    <section className="integration-preview col-start-1 row-start-1 mt-4 min-w-0
                        md:mt-[clamp(1rem,100dvh-56rem,8dvh)] md:[@media(max-height:920px)]:mt-[clamp(1rem,100dvh-47rem,8dvh)]" inert={!open}>
                        <header className="flex items-center gap-2 @min-[400px]:gap-3">
                            <h1 ref={heading} className="text-[clamp(1.125rem,1.25cqw,1.55rem)] flex min-w-0 items-center gap-2 font-medium @min-[400px]:gap-3 *:origin-top-left">
                                <selected.Icon size="1.7em" className="shrink-0" aria-hidden="true" />
                                <span>{selected.name}</span>
                            </h1>
                            <button
                                ref={back}
                                type="button"
                                aria-label="Back to integrations"
                                title="Back to integrations (Esc)"
                                onClick={goBack}
                                className="ml-auto grid size-11 shrink-0 cursor-pointer place-items-center rounded-full bg-white/5 hover:bg-white/15"
                            >
                                <ArrowLeft size={20} />
                            </button>
                        </header>
                        {selected.provider === "webhook"
                            ? <WebhookPreview />
                            : <AgentSettings ref={panel} key={selected.provider} open={open}
                                provider={selected.provider} name={selected.name} />}
                    </section>
                )}
            </div>
        </div>
    );
}
