import { useEffect, useState } from "react";
import { Check, ChevronDown, Copy, Terminal } from "lucide-react";
import { API } from "../../config/config";
import { copyToClipboard } from "../../helpers/clipboard";

const instance = new URL(API, window.location.origin);
const needsHttps = instance.protocol !== "https:" && !["localhost", "127.0.0.1", "[::1]"].includes(instance.hostname);
const runners = { uv: "uv run", "Python 3": navigator.userAgent.includes("Windows") ? "py -3" : "python3" };

function CopyCommand({ command }: { command: string }) {
    const [status, setStatus] = useState<"Copy command" | "Copied" | "Copy failed">("Copy command");
    useEffect(() => {
        if (status === "Copy command") return;
        const timer = window.setTimeout(() => setStatus("Copy command"), 2000);
        return () => window.clearTimeout(timer);
    }, [status]);

    return (
        <button type="button" title={status} onClick={async () => setStatus(await copyToClipboard(command) ? "Copied" : "Copy failed")}
            className="flex shrink-0 cursor-pointer items-center gap-1 rounded-lg p-2 text-zinc-400 transition-colors duration-300 hover:bg-white/10 hover:text-white">
            {status === "Copied" ? <Check className="text-emerald-300" size={17} /> : <Copy size={17} />}
            <span aria-live="polite" className={status === "Copy failed" ? "text-xs text-red-300" : "sr-only"}>{status}</span>
        </button>
    );
}

export function AgentSetup({ provider }: { provider: string }) {
    const [expanded, setExpanded] = useState(false);
    const [runner, setRunner] = useState<keyof typeof runners>("uv");
    const webhook = provider === "webhook";
    const bridge = !webhook && provider !== "custom";
    const command = `${runners[runner]} -m bridge ${instance.href.replace(/\/$/, "")}`;


    return (
        <div className="integration-panel mt-3 rounded-2xl border border-white/10 bg-white/5 px-3 py-2 text-start text-sm">
            <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
                <button type="button" aria-expanded={expanded} aria-controls="setup-steps" onClick={() => setExpanded(!expanded)}
                    className="flex cursor-pointer items-center gap-2 rounded-lg px-2 py-2 font-medium transition-colors duration-300 hover:bg-white/10">
                    {bridge && <Terminal size={16} />}
                    {bridge ? "Bridge" : webhook ? "Webhook" : "Custom Agent"} Setup
                    <ChevronDown size={16} className={`transition-transform duration-300 motion-reduce:transition-none ${expanded ? "rotate-180" : ""}`} />
                </button>
                {bridge && <>
                    <div role="group" aria-label="Command runner" className="flex rounded-lg bg-black/25 p-1">
                        {(["uv", "Python 3"] as const).map(label => (
                            <button key={label} type="button" aria-pressed={runner === label} onClick={() => setRunner(label)}
                                className="cursor-pointer rounded-md px-3 py-1 text-xs text-zinc-400 transition-colors duration-300 hover:text-white aria-pressed:bg-white/15 aria-pressed:text-white">
                                {label}
                            </button>
                        ))}
                    </div>
                    <div className="flex min-w-0 flex-[1_1_22rem] items-center gap-2 rounded-xl bg-black/25 py-1 pr-1 pl-3">
                        <code className="flex-1 select-all text-xs text-zinc-200 [overflow-wrap:anywhere]">{command}</code>
                        <CopyCommand key={command} command={command} />
                    </div>
                </>}
            </div>
            {bridge && needsHttps && <p className="px-2 py-1 text-xs text-amber-200">Bridge requires HTTPS for this host. Replace the HTTP address with your MONA HTTPS URL before running.</p>}
            <div id="setup-steps" inert={!expanded} className={`grid transition-[grid-template-rows,opacity] duration-300 motion-reduce:transition-none ${expanded ? "grid-rows-[1fr] opacity-100" : "grid-rows-[0fr] opacity-0"}`}>
                <div className="overflow-hidden">
                    <ol className="mt-2 list-decimal space-y-1 border-t border-white/10 pt-3 pb-2 pl-7 leading-relaxed text-zinc-300 marker:text-zinc-500">
                        {bridge ? <>
                            <li>Install the agent’s CLI and sign in on your machine.</li>
                            {runner === "Python 3" && (
                                <li>
                                    With Python 3.13 or later, run{" "}
                                    <code className="select-all text-xs text-zinc-200 [overflow-wrap:anywhere]">
                                        {`${runners[runner]} -m pip install "httpx2>=2.12.0"`}
                                    </code>.
                                </li>
                            )}
                            <li>
                                From the MONA project directory, run the command above.
                                {runner === "uv" && <> <code>uv</code> installs <code>httpx2</code> automatically.</>}
                            </li>
                            <li>Sign in using your MONA credentials.</li>
                            <li>Configure and enable your agent below. Bridge will connect automatically.</li>
                            <li>Keep Bridge running to receive and analyze new anomalies.</li>
                        </> : webhook ? <>
                            <li>Enter the endpoint URL and a bearer token if required. No Bridge is needed.</li>
                            <li>Click Send test and check that your endpoint receives the request.</li>
                            <li>Enable and save the webhook.</li>
                        </> : <>
                            <li>Enter your OpenAI-compatible base URL and API key if required. No Bridge is needed.</li>
                            <li>Click Load models and select a model, or enter its ID manually.</li>
                            <li>Enable and save the agent.</li>
                        </>}
                    </ol>
                </div>
            </div>
        </div>
    );
}
