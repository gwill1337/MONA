import { useEffect, useState } from "react";
import { ChevronDown, Download } from "lucide-react";
import { Link } from "react-router-dom";
import Markdown from "react-markdown";
import remarkGfm from "remark-gfm";
import { AntigravityIcon, ClaudeCodeIcon, CodexIcon, CursorAgentIcon, CustomAgentIcon, GitHubCopilotIcon, OpenCodeIcon, WebhookIcon } from "../components/AgentIcons";
import { RawSamplesDialog } from "../components/anomalyFeed";
import { providerGroup } from "../components/integrations/agents";
import { control } from "../components/integrations/styles";
import { apiFetch } from "../api";
import { dashboardDeviceUrl, parseTs } from "../helpers/helpers";
import type { AgentReport } from "../types/Types";

const icons = {
    codex: CodexIcon, "claude-code": ClaudeCodeIcon, opencode: OpenCodeIcon,
    "github-copilot": GitHubCopilotIcon, cursor: CursorAgentIcon,
    antigravity: AntigravityIcon, custom: CustomAgentIcon, webhook: WebhookIcon,
};
const date = new Intl.DateTimeFormat(undefined, {
    day: "2-digit", month: "short", year: "numeric", hour: "2-digit",
    minute: "2-digit", second: "2-digit", timeZoneName: "shortOffset",
});
const timeZone = date.resolvedOptions().timeZone;
const locationLabel = timeZone?.includes("/") && !timeZone.startsWith("Etc/")
    ? ` (${timeZone.replaceAll("_", " ")})` : "";
const action = control + " flex min-h-12 items-center justify-center gap-2 sm:px-6 text-base font-medium transition-colors hover:bg-white/10";

const markdown = [
    "device-scroll max-h-[55dvh] overflow-auto rounded-xl border border-white/10 bg-black/25 p-3.5 sm:p-5",
    "text-base leading-[1.7] wrap-anywhere text-neutral-300 [&>*+*]:mt-[1em]",
    "[&_:is(h1,h2,h3,h4,h5,h6,strong)]:font-semibold [&_:is(h1,h2,h3,h4,h5,h6,strong)]:text-white",
    "[&_:is(h1,h2)]:text-[1.3em] [&_:is(h1,h2)]:leading-[1.35] [&_h3]:text-[1.1em]",
    "[&_ol]:list-decimal [&_ul]:list-disc [&_:is(ol,ul)]:pl-[1.5em] [&_li+li]:mt-[0.35em]",
    "[&_a]:text-[#9ce5ff] [&_a]:underline",
    "[&_blockquote]:border-l-3 [&_blockquote]:border-neutral-600 [&_blockquote]:pl-4 [&_blockquote]:text-[#b6b6b6]",
    "[&_pre]:overflow-x-auto [&_pre]:rounded-lg [&_pre]:bg-[#090909] [&_pre]:p-4",
    "[&_:not(pre)>code]:rounded [&_:not(pre)>code]:bg-neutral-800 [&_:not(pre)>code]:px-1 [&_:not(pre)>code]:py-[0.1em]",
    "[&_table]:block [&_table]:overflow-x-auto [&_table]:tabular-nums max-[541px]:[&_table]:text-[0.825rem]",
    "[&_th]:bg-[#1c1c1c] [&_:is(th,td)]:border [&_:is(th,td)]:border-[#333] [&_:is(th,td)]:p-[0.4em]",
    "[&_:is(th,td)]:wrap-normal min-[541px]:[&_:is(th,td)]:px-[0.85em] min-[541px]:[&_:is(th,td)]:whitespace-nowrap",
].join(" ");

function downloadReport(report: AgentReport) {
    const link = document.createElement("a");
    link.href = URL.createObjectURL(new Blob([report.response], { type: "text/markdown;charset=utf-8" }));
    link.download = `anomaly-${report.anomaly.id}-report-${report.id}.md`;
    link.click();
    setTimeout(() => URL.revokeObjectURL(link.href), 1000);
}

function ReportCard({ report, initiallyOpen }: {
    report: AgentReport;
    initiallyOpen: boolean;
}) {
    const [open, setOpen] = useState(initiallyOpen);
    const [samplesOpen, setSamplesOpen] = useState(false);
    const { anomaly, agent_name, created_at, response } = report;
    const provider = providerGroup(report.provider);
    const Icon = icons[provider];

    return (
        <article className="min-w-0">
            <h2>
                <button type="button" aria-expanded={open} aria-controls={`report-${report.id}`} onClick={() => setOpen(!open)}
                    className="group flex w-full cursor-pointer items-center gap-2 text-left text-[clamp(1.125rem,1.25cqw,1.55rem)] @min-[400px]:gap-3">
                    <Icon size="1.7em" aria-hidden className={provider === "claude-code" ? "shrink-0 text-[#da7756]" : "shrink-0"} />
                    <span className="flex min-w-0 flex-1 flex-wrap items-baseline gap-x-7 gap-y-1">
                        <span className="font-medium wrap-anywhere">{agent_name}</span>
                        <time className="text-xs text-neutral-300 tabular-nums wrap-anywhere sm:text-sm" dateTime={created_at}>{date.format(parseTs(created_at))}{locationLabel}</time>
                    </span>
                    <span className="grid size-11 shrink-0 place-items-center rounded-full bg-white/5 group-hover:bg-white/15">
                        <ChevronDown size={20} className={`motion-safe:transition-transform motion-safe:duration-300 ease-in-out ${open ? "" : "-rotate-180"}`} />
                    </span>
                </button>
            </h2>
            <div id={`report-${report.id}`} inert={!open}
                className={`grid motion-safe:transition-[grid-template-rows,opacity] motion-safe:duration-300 ease-in-out
                    ${open ? "grid-rows-[1fr] opacity-100" : "grid-rows-[0fr] opacity-0"}`}>
                <div className="min-h-0 overflow-hidden">
                    <div className="mt-4 rounded-3xl border border-white/10 bg-linear-to-br from-white/10 to-white/5 p-5 text-sm
                        @min-[720px]:px-8 [@media(min-height:1081px)]:py-8 md:[@media(max-height:920px)]:py-3 md:[@media(max-height:920px)]:mt-2">
                        <p className="mb-1.5 text-neutral-400 wrap-anywhere">Report · Anomaly #{anomaly.id} · {anomaly.device}</p>
                        <div tabIndex={0} role="region" aria-label={`Report by ${agent_name}`} className={markdown}>
                            <Markdown remarkPlugins={[remarkGfm]} skipHtml disallowedElements={["img"]}>{response}</Markdown>
                        </div>
                        <footer className="mt-5 flex flex-wrap gap-3 md:[@media(max-height:1080px)]:mt-3 [&_button]:cursor-pointer">
                            <Link className={action} to={dashboardDeviceUrl([anomaly.device])} state={{ showDashboard: true }}>Dashboard</Link>
                            <button className={action} type="button" aria-haspopup="dialog" onClick={() => setSamplesOpen(true)}>Raw samples</button>
                            <button className={action + " sm:ml-auto"} type="button" onClick={() => downloadReport(report)}>
                                <Download size={18} /> Download .md
                            </button>
                        </footer>
                    </div>
                </div>
            </div>
            {samplesOpen && <RawSamplesDialog anomaly={anomaly} onClose={() => setSamplesOpen(false)} />}
        </article>
    );
}

export default function AgentReports() {
    const [reports, setReports] = useState<AgentReport[]>([]);
    const [status, setStatus] = useState<"loading" | "error" | "more" | "done">("loading");
    const [params, setParams] = useState<{ before_id?: number }>({});

    useEffect(() => {
        const controller = new AbortController();
        const { signal } = controller;
        apiFetch<{ items: AgentReport[]; has_more: boolean }>("/agent-analyses", { params, signal })
            .then(({ items, has_more }) => {
                if (signal.aborted) return;
                setReports(previous => [...previous, ...items]);
                setStatus(has_more ? "more" : "done");
            })
            .catch(() => {
                if (!signal.aborted) setStatus("error");
            });
        return () => controller.abort();
    }, [params]);

    function loadNextPage() {
        setStatus("loading");
        setParams({ before_id: reports.at(-1)?.id });
    }

    return (
        <section className="@container px-4 pb-8 [&_button]:focus-visible:outline [&_button]:focus-visible:outline-white">
            <h1 className="sr-only">Agent Reports</h1>
            <div className="mx-auto grid w-full gap-8 pt-4 @min-[960px]:w-[90%]
                md:pt-[clamp(1rem,100dvh-56rem,8dvh)] md:[@media(max-height:920px)]:pt-[clamp(1rem,100dvh-47rem,8dvh)]">
                {reports.map((report, index) => (
                    <ReportCard key={report.id} report={report} initiallyOpen={index < 2} />
                ))}
                {status === "loading" && <p role="status" className="text-neutral-400">Loading reports…</p>}
                {status === "done" && !reports.length && (
                    <p role="status" className="text-neutral-400">
                        No reports yet. Enable <strong>Save in MONA</strong> for an agent in{" "}
                        <Link className="text-white underline" to="/integrations">Integrations</Link> to save future reports.
                    </p>
                )}
                {status === "error" && <p role="alert">Could not load reports.</p>}
                {(status === "more" || status === "error") && (
                    <button type="button" className={action + " cursor-pointer justify-self-center"} onClick={loadNextPage}>
                        {status === "error" ? "Try again" : "Load more"}
                    </button>
                )}
            </div>
        </section>
    );
}
