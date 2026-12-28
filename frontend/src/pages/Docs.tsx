import { useEffect, useState } from "react";
import {
  A,
  Availability,
  Callout,
  Code,
  CodeBlock,
  H3,
  P,
  RowTh,
  Section,
  Steps,
  TableWrap,
  Tabs,
  Td,
  Th,
} from "../components/docs/ui";
import { snippets } from "../components/docs/snippets";

// ─── Table of contents ───────────────────────────────────────────────────────

const SECTIONS = [
  { id: "deployment", label: "Deployment" },
  { id: "node-exporter", label: "Node exporter" },
  { id: "exporters", label: "Other exporters" },
  { id: "connect", label: "Connect a device" },
  { id: "links", label: "Links and ports" },
  { id: "ml", label: "MONA Hybrid" },
  { id: "modes", label: "Auto and Manual" },
  { id: "thresholds", label: "Detection rules and scores" },
  { id: "ops", label: "Troubleshooting" },
] as const;

const SECTION_IDS: readonly string[] = SECTIONS.map((s) => s.id);

function useActiveSection(ids: readonly string[]) {
  const [active, setActive] = useState(ids[0]);

  useEffect(() => {
    const els = ids
      .map((id) => document.getElementById(id))
      .filter((el): el is HTMLElement => el !== null);
    if (els.length === 0 || !("IntersectionObserver" in window)) return;

    const visible = new Set<string>();
    const observer = new IntersectionObserver(
      (entries) => {
        for (const entry of entries) {
          if (entry.isIntersecting) visible.add(entry.target.id);
          else visible.delete(entry.target.id);
        }
        const first = ids.find((id) => visible.has(id));
        if (first) setActive(first);
      },
      { rootMargin: "-10% 0px -70% 0px" },
    );

    els.forEach((el) => observer.observe(el));
    return () => observer.disconnect();
  }, [ids]);

  return active;
}

// ─── Links data ──────────────────────────────────────────────────────────────

interface LinkRow {
  name: string;
  note?: string;
  port: number;
  path: string;
  terraform: boolean;
  compose: boolean;
}

const LINKS: LinkRow[] = [
  { name: "Web UI", note: "Admin panel", port: 30081, path: "/", terraform: true, compose: true },
  { name: "Dashboard", note: "Metrics and anomalies", port: 30081, path: "/dashboard", terraform: true, compose: true },
  { name: "Userboard", port: 30081, path: "/userboard", terraform: true, compose: true },
  { name: "Integrations", note: "Agents and webhooks", port: 30081, path: "/integrations", terraform: true, compose: true },
  { name: "Agent Reports", note: "Saved analyses", port: 30081, path: "/integrations/reports", terraform: true, compose: true },
  { name: "MCP settings", note: "Manage API keys", port: 30081, path: "/mcp", terraform: true, compose: true },
  { name: "MCP server", note: "SSE endpoint for agents", port: 30082, path: "/sse", terraform: true, compose: true },
  { name: "Swagger", note: "Interactive API reference", port: 30080, path: "/docs", terraform: true, compose: true },
  { name: "Prometheus, devices", note: "Targets scraped by MONA", port: 30391, path: "/", terraform: true, compose: true },
  { name: "Metrics", note: "FastAPI /metrics", port: 30080, path: "/metrics", terraform: true, compose: true },
  { name: "Grafana", note: "Dashboards and Loki logs", port: 30300, path: "/", terraform: true, compose: false },
  { name: "Prometheus, cluster", note: "Infrastructure and anomaly alerts", port: 30091, path: "/", terraform: true, compose: false },
];

// ─── Exporters data ──────────────────────────────────────────────────────────

const EXPORTERS = [
  { target: "Linux, macOS, BSD", name: "node_exporter", href: "https://github.com/prometheus/node_exporter", port: "9100", note: "The default for MONA" },
  { target: "Windows", name: "windows_exporter", href: "https://github.com/prometheus-community/windows_exporter", port: "9182", note: "MSI installer, runs as a service" },
  { target: "Routers, switches, UPS, printers", name: "snmp_exporter", href: "https://github.com/prometheus/snmp_exporter", port: "9116", note: "Anything that speaks SNMP" },
  { target: "Server hardware sensors", name: "ipmi_exporter", href: "https://github.com/prometheus-community/ipmi_exporter", port: "9290", note: "iDRAC, iLO and other BMCs" },
  { target: "Docker containers", name: "cAdvisor", href: "https://github.com/google/cadvisor", port: "8080", note: "CPU and memory per container" },
  { target: "HTTP, TCP and ping checks", name: "blackbox_exporter", href: "https://github.com/prometheus/blackbox_exporter", port: "9115", note: "Probes a target, like SNMP" },
  { target: "NVIDIA GPUs", name: "dcgm-exporter", href: "https://github.com/NVIDIA/dcgm-exporter", port: "9400", note: "" },
  { target: "PostgreSQL", name: "postgres_exporter", href: "https://github.com/prometheus-community/postgres_exporter", port: "9187", note: "" },
  { target: "Redis", name: "redis_exporter", href: "https://github.com/oliver006/redis_exporter", port: "9121", note: "" },
] as const;

// ─── ML data ─────────────────────────────────────────────────────────────────

const POINT_PATH = [
  {
    title: "Collect CPU and RAM together",
    body: "Every 30 seconds, Celery Beat schedules collection and detection through Redis. The collection worker queries Prometheus and saves a pair of readings in PostgreSQL when the target is up and both values are available.",
  },
  {
    title: "Build a timeline for each device",
    body: "The ML worker aligns readings to 30-second intervals and examines overlapping one-hour windows. A measured zero counts as data. Missing readings stay marked as gaps and cannot start an episode.",
  },
  {
    title: "Check CPU and RAM separately",
    body: "MONA Shape looks for sustained CPU pressure, gradual climbs and repeated rebounds. MONA Trend checks for lasting jumps in RAM usage and uses a built-in model to identify growth over time.",
  },
  {
    title: "Learn each device’s usual load",
    body: "After seven full days, Auto tries to train MONA Adaptive GB for each device. It trains separate gradient boosting classifiers for CPU and RAM using historical windows and copies with simulated incidents. Peaks within 45 minutes of the same time on at least three days help identify routine workloads.",
  },
  {
    title: "Compare with the device’s history",
    body: "In both Auto and Manual, MONA Hybrid checks for prolonged CPU pressure and compares recurring jobs with earlier runs that recovered. When RAM usage is usually high, it checks for critical pressure or a departure from that baseline.",
  },
  {
    title: "Record an episode",
    body: "A signal from either resource can open an episode. PostgreSQL stores the episode and a checkpoint for the device. Workers resume after a restart and rebuild affected histories after late readings. The dashboard and MCP tools can retrieve the recorded episodes.",
  },
];

const MODE_ROWS = [
  {
    label: "Training data",
    auto: "The first seven days of retained device history",
    manual: "The most recent 1.5 to 168 hours, with 24 hours selected by default",
  },
  {
    label: "When training runs",
    auto: "After seven full days. If data is sparse, MONA Shape and MONA Trend stay active while training retries daily with a new seven-day window.",
    manual: "When an admin requests training. MONA excludes five minutes on either side of recorded openings and contiguous high usage around them.",
  },
  {
    label: "Storage",
    auto: "PostgreSQL stores a profile per device in device_profiles. MONA reuses it while the first reading is retained.",
    manual: "PostgreSQL keeps the ten newest models in trained_models and retains the active model even if it is older.",
  },
  {
    label: "Coverage",
    auto: "Every device outside the active manual model",
    manual: "Only devices with enough clean data at training time",
  },
];

const MODEL_ENDPOINTS = [
  ["POST /api/v1/train?hours=24&activate=false", "Train on the last day and save the model for review."],
  ["GET /api/v1/task-status/{task_id}", "Check the task returned by the training request."],
  ["GET /api/v1/models", "List saved manual models and their IDs."],
  ["POST /api/v1/models/{model_id}/activate", "Use a saved model for the devices it covers."],
  ["GET /api/v1/model-info", "Check the active model and which devices still use Auto."],
  ["POST /api/v1/models/deactivate", "Return all devices to Auto and keep saved models."],
  ["DELETE /api/v1/models/{model_id}", "Delete one model. Deleting the active model restores Auto."],
  ["DELETE /api/v1/model", "Delete all manual models and return to Auto."],
];

const THRESHOLDS = [
  {
    key: "CPU",
    title: "MONA Shape",
    body: "Two consecutive readings must qualify. A single brief spike is insufficient. Sustained saturation, gradual climbs or repeated rebounds can trigger detection.",
  },
  {
    key: "CPU",
    title: "MONA Adaptive GB",
    body: "The device model evaluates pressure across multiple time windows. MONA checks for persistent or unusual activity and filters recurring loads such as a daily batch job.",
  },
  {
    key: "CPU",
    title: "MONA Hybrid",
    body: "Context keeps base CPU signals and can add one signal per run for a sustained jump, a long plateau or persistent readings at 100%. Similar jobs that previously recovered can delay this extra signal.",
  },
  {
    key: "RAM",
    title: "MONA Trend",
    body: "A lasting jump or sustained memory pressure must also show growth across several intervals or reach a five-minute average of at least 95.5%.",
  },
  {
    key: "RAM",
    title: "MONA Adaptive GB",
    body: "The model must flag the pattern. The base decision also requires growth across several intervals or a five-minute average of at least 98%.",
  },
  {
    key: "RAM",
    title: "MONA Hybrid",
    body: "With at least 24 prior readings and a reference mean of 84% or more, Context replaces the base RAM decision. It checks for critical pressure first. With enough history it also checks for a sustained shift, smooth growth or unusually large repeated fluctuations.",
  },
];

// ─── Page ────────────────────────────────────────────────────────────────────

export default function Docs() {
  const active = useActiveSection(SECTION_IDS);
  const onHost = ["localhost", "127.0.0.1", "[::1]"].includes(window.location.hostname);

  return (
    <div className="relative flex min-h-screen flex-col bg-black font-sans text-white md:flex-row">

      <main className="w-full min-w-0 flex-1 px-6 py-10">
        <div className="mx-auto mt-5 max-w-6xl">
          {/* ── Header ── */}
          <header className="mb-10 mt-2">
            <h1 className="text-3xl font-bold tracking-tight text-white">
              Documentation
            </h1>
            <p className="mt-1 text-sm text-slate-400">
              Deployment, connecting devices and how anomaly detection works
            </p>
          </header>

          {/* ── Mobile contents ── */}
          <nav
            aria-label="Contents"
            className="-mx-6 mb-10 flex gap-2 overflow-x-auto px-6 pb-1 lg:hidden"
          >
            {SECTIONS.map((s) => (
              <a
                key={s.id}
                href={`#${s.id}`}
                className="inline-flex h-9 shrink-0 items-center rounded-lg border border-slate-700/60 bg-slate-900/60 px-3 text-sm text-slate-300 transition-colors hover:text-white focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-cyan-500"
              >
                {s.label}
              </a>
            ))}
          </nav>

          <div className="flex items-start gap-12">
            {/* ── Content ── */}
            <div className="flex min-w-0 max-w-3xl flex-1 flex-col gap-16">
              {/* 1 ─ Deployment */}
              <Section
                id="deployment"
                title="Deployment"
                lead="MONA runs in two ways. Both give you the same API, Celery workers and web UI. They differ in the monitoring stack around them."
              >
                <TableWrap>
                  <thead>
                    <tr>
                      <Th />
                      <Th>Terraform and Helm</Th>
                      <Th>Docker Compose</Th>
                    </tr>
                  </thead>
                  <tbody>
                    <tr>
                      <RowTh>Best for</RowTh>
                      <Td>Full setup with cluster monitoring and alerts</Td>
                      <Td>A quick local run or a single host</Td>
                    </tr>
                    <tr>
                      <RowTh>Includes</RowTh>
                      <Td>
                        Everything in Compose, plus Grafana, Loki, Alertmanager
                        and the cluster Prometheus
                      </Td>
                      <Td>
                        FastAPI, Celery, PostgreSQL, Redis, React UI, MCP server and
                        Prometheus for devices
                      </Td>
                    </tr>
                    <tr>
                      <RowTh>Needs</RowTh>
                      <Td>Docker Desktop, kind, helm, Terraform</Td>
                      <Td>Docker Desktop</Td>
                    </tr>
                    <tr>
                      <RowTh>Config</RowTh>
                      <Td>
                        <Code>terraform.tfvars</Code>,{" "}
                        <Code>mona-chart/values.yaml</Code>
                      </Td>
                      <Td>
                        <Code>.env</Code>
                      </Td>
                    </tr>
                  </tbody>
                </TableWrap>

                <Tabs
                  label="Deployment method"
                  items={[
                    {
                      id: "terraform",
                      label: "Terraform",
                      content: (
                        <div className="space-y-6">
                          <Steps>
                            <li>
                              Install Docker Desktop, kind, helm and Terraform.
                            </li>
                            <li>
                              Run an exporter on every device you want to
                              monitor (see <A href="#node-exporter" external={false}>Node exporter</A>).
                            </li>
                            <li>Clone the repository.</li>
                            <li>
                              Copy <Code>terraform/terraform.tfvars.example</Code>{" "}
                              to <Code>terraform/terraform.tfvars</Code> and fill
                              in the admin and user accounts, PostgreSQL
                              settings, the Grafana password and, for alerts, the
                              Telegram bot token and chat ID.
                            </li>
                            <li>
                              Set <Code>exporters</Code> in <Code>terraform.tfvars</Code>{" "}
                              or add devices later in the Admin panel.
                            </li>
                            <li>Deploy.</li>
                          </Steps>
                          <CodeBlock lang="bash" code={snippets.clone} />
                          <CodeBlock lang="powershell" title="Windows" code={snippets.deployWindows} />
                          <CodeBlock lang="bash" title="Linux and macOS" code={snippets.deployUnix} />
                          <Callout title="After changing code">
                            Images are built locally as <Code>mona-*:local</Code>{" "}
                            and loaded into the kind cluster on every apply. Run
                            build first, then deploy.
                          </Callout>
                        </div>
                      ),
                    },
                    {
                      id: "compose",
                      label: "Docker Compose",
                      content: (
                        <div className="space-y-6">
                          <Steps>
                            <li>Install Docker Desktop.</li>
                            <li>
                              Run an exporter on every device you want to
                              monitor (see <A href="#node-exporter" external={false}>Node exporter</A>).
                            </li>
                            <li>Clone the repository.</li>
                            <li>
                              Copy <Code>env.example</Code> to <Code>.env</Code>{" "}
                              and set <Code>POSTGRES_USER</Code>,{" "}
                              <Code>POSTGRES_PASSWORD</Code>,{" "}
                              <Code>POSTGRES_DB</Code> and{" "}
                              <Code>ADMIN_PASSWORDS</Code>.
                            </li>
                            <li>
                              Start the stack, then open the web UI on port{" "}
                              <Code>30081</Code>.
                            </li>
                          </Steps>
                          <CodeBlock lang="bash" code={snippets.clone} />
                          <CodeBlock lang="bash" title="Start" code={snippets.composeUp} />
                          <CodeBlock lang="bash" title="Stop" code={snippets.composeDown} />
                          <H3>Access from another device</H3>
                          <P>
                            By default only the MONA host can open the UI. For HTTPS on
                            your network, set <Code>APP_MODE=internal</Code> and set{" "}
                            <Code>APP_BIND</Code> to the host’s LAN IPv4 address in{" "}
                            <Code>.env</Code>. Run the start command again. Export the
                            public root from Caddy, verify its fingerprint and trust it
                            on each device before opening the HTTPS address.
                          </P>
                          <CodeBlock lang="bash" title="Export the public root on the MONA host"
                            code="docker compose -p mona-prod --env-file .env -f docker-compose.prod.yml cp react:/data/caddy/pki/authorities/local/root.crt ./mona-root.crt" />
                          <Callout kind="warn" title="LAN HTTP is unencrypted">
                            Use <Code>APP_MODE=lan</Code> only for brief tests on a trusted
                            network. Anyone who can observe the traffic can read credentials
                            and session cookies. To return to local access, remove{" "}
                            <Code>APP_BIND</Code>, set <Code>APP_MODE=local</Code> and restart
                            with the start command.
                          </Callout>
                          <Callout title="No Grafana in Compose">
                            Compose has no Grafana, Loki, Alertmanager or cluster
                            Prometheus. Device monitoring and anomaly detection
                            work the same.
                          </Callout>
                        </div>
                      ),
                    },
                  ]}
                />
              </Section>

              {/* 2 ─ Node exporter */}
              <Section
                id="node-exporter"
                title="Node exporter"
                lead="Prometheus scrapes CPU and memory metrics from each machine. Register the exporter port in MONA. The defaults are 9100 for Node Exporter and 9182 for windows_exporter."
              >
                <Tabs
                  label="Operating system"
                  items={[
                    {
                      id: "linux",
                      label: "Linux",
                      content: (
                        <>
                          <H3>Package manager (Debian, Ubuntu)</H3>
                          <p className="text-sm text-zinc-400">
                            The package includes the service. Skip to verification after installation.
                          </p>
                          <CodeBlock lang="bash" code={snippets.nodeLinuxApt} />
                          <H3>Manual installation with systemd</H3>
                          <p className="text-sm text-zinc-400">
                            Install the binary and create a service account. Use <Code>arm64</Code> for ARM64 hosts.
                          </p>
                          <CodeBlock lang="bash" code={snippets.nodeLinuxBinary} />
                          <p className="text-sm text-zinc-400">
                            Save this configuration at the path below so systemd can run Node Exporter.
                          </p>
                          <CodeBlock
                            lang="ini"
                            title="/etc/systemd/system/node_exporter.service"
                            code={snippets.nodeLinuxUnit}
                          />
                          <p className="text-sm text-zinc-400">
                            Reload systemd, start the service and enable it at boot.
                          </p>
                          <CodeBlock lang="bash" code={snippets.nodeLinuxEnable} />
                          <H3>Verification</H3>
                          <p className="text-sm text-zinc-400">
                            Check that the exporter returns metrics on port 9100.
                          </p>
                          <CodeBlock lang="bash" code={snippets.verifyMetrics} />
                          <H3>Firewall</H3>
                          <p className="text-sm text-zinc-400">
                            If needed, replace <Code>192.0.2.10</Code> with the Prometheus server’s IP.
                          </p>
                          <CodeBlock lang="bash" title="UFW" code={snippets.firewallLinux} />
                          <CodeBlock lang="bash" title="firewalld" code={snippets.firewalldLinux} />
                        </>
                      ),
                    },
                    {
                      id: "windows",
                      label: "Windows",
                      content: (
                        <>
                          <P>
                            Download the <Code>.msi</Code> from the{" "}
                            <A href="https://github.com/prometheus-community/windows_exporter/releases">
                              windows_exporter releases
                            </A>
                            . The installer registers a Windows service.
                          </P>
                          <CodeBlock lang="powershell" code={snippets.nodeWindows} />
                          <Callout title="Exporter port">
                            This command uses port 9182. Enter the same port in the Admin panel.
                          </Callout>
                          <H3>Firewall and check</H3>
                          <P>
                            The installer may already open the port. To limit it
                            to your MONA host or subnet, add a scoped rule:
                          </P>
                          <CodeBlock lang="powershell" code={snippets.nodeWindowsFirewall} />
                          <p className="text-sm text-zinc-400">
                            Run this command in PowerShell to verify that windows_exporter returns metrics on port 9182.
                          </p>
                          <CodeBlock lang="powershell" code={snippets.nodeWindowsVerify} />
                        </>
                      ),
                    },
                    {
                      id: "macos",
                      label: "macOS",
                      content: (
                        <>
                          <CodeBlock lang="bash" code={snippets.nodeMac} />
                          <Callout title="Reachable from other machines">
                            The Homebrew service may bind to{" "}
                            <Code>127.0.0.1</Code> only. Set the listen address
                            explicitly so Prometheus can reach it:
                          </Callout>
                          <CodeBlock lang="bash" code={snippets.nodeMacListen} />
                          <CodeBlock lang="bash" title="Check Node Exporter on port 9100" code={snippets.verifyMetrics} />
                        </>
                      ),
                    },
                    {
                      id: "docker",
                      label: "Docker",
                      content: (
                        <>
                          <CodeBlock lang="bash" code={snippets.nodeDocker} />
                          <p className="text-sm text-zinc-400">
                            Run this command on the Docker host to verify that Node Exporter returns metrics on port 9100.
                          </p>
                          <CodeBlock lang="bash" code={snippets.verifyMetrics} />
                          <Callout kind="warn" title="Linux hosts only">
                            Docker Desktop on Windows and macOS runs containers in
                            a VM, so this reports the VM, not your machine. Use
                            the native install there.
                          </Callout>
                        </>
                      ),
                    },
                  ]}
                />

                <Callout kind="warn" title="No authentication">
                  Exporters serve metrics to anyone who can reach them. Never
                  expose exporter ports to the internet, and allow only your MONA host
                  or LAN subnet.
                </Callout>
              </Section>

              {/* 3 ─ Other exporters */}
              <Section
                id="exporters"
                title="Other exporters"
                lead="Prometheus scrapes anything that serves metrics over HTTP. Servers, network gear and services plug in the same way: run an exporter, then register its host and port."
              >
                <TableWrap minWidth="min-w-[640px]">
                  <thead>
                    <tr>
                      <Th>Target</Th>
                      <Th>Exporter</Th>
                      <Th>Port</Th>
                      <Th>Notes</Th>
                    </tr>
                  </thead>
                  <tbody>
                    {EXPORTERS.map((e) => (
                      <tr key={e.name}>
                        <RowTh>{e.target}</RowTh>
                        <Td>
                          <A href={e.href}>{e.name}</A>
                        </Td>
                        <Td>
                          <span className="font-mono tabular-nums">{e.port}</span>
                        </Td>
                        <Td>{e.note}</Td>
                      </tr>
                    ))}
                  </tbody>
                </TableWrap>

                <Callout title="What feeds anomaly detection">
                  Anomaly detection works on CPU and RAM. Data from other
                  exporters is visible in Prometheus and, with the Terraform
                  setup, in Grafana through the <Code>Prometheus-PC</Code> data
                  source.
                </Callout>

                <H3>Example: a network device over SNMP</H3>
                <P>
                  Run snmp_exporter once, then add one scrape job per device. The
                  job passes the device address to the exporter as a parameter.
                </P>
                <CodeBlock lang="bash" code={snippets.snmpRun} />
                <CodeBlock
                  lang="yaml"
                  title="scrape_configs"
                  code={snippets.snmpJob}
                />
                <P>
                  Add the job to <Code>prometheus/prometheus.yml</Code> for Docker
                  Compose, or to <Code>prometheus-configmap.yaml</Code> in the
                  Helm chart, then reload Prometheus without a restart:
                </P>
                <CodeBlock lang="bash" code={snippets.prometheusReload} />
              </Section>

              {/* 4 ─ Connect a device */}
              <Section
                id="connect"
                title="Connect a device"
                lead="Register a device in any of three ways. Each one ends up as a Prometheus target."
              >
                <Tabs
                  label="Registration method"
                  items={[
                    {
                      id: "admin",
                      label: "Admin panel",
                      content: (
                        <div className="space-y-4">
                          <Steps>
                            <li>Open the Admin panel and choose Add device.</li>
                            <li>Enter a name and the device IP.</li>
                            <li>
                              Set the exporter port. The bundled Prometheus
                              refreshes its target list every 30 seconds.
                            </li>
                          </Steps>
                          <P>
                            Use the Admin panel to manage devices between deployments.
                          </P>
                        </div>
                      ),
                    },
                    {
                      id: "tfvars",
                      label: "Terraform",
                      content: (
                        <div className="space-y-4">
                          <P>
                            Set <Code>exporters</Code> to a comma-separated list of
                            devices. The port defaults to 9100.
                          </P>
                          <CodeBlock
                            lang="hcl"
                            title="terraform/terraform.tfvars"
                            code={snippets.terraformExporters}
                          />
                          <P>Run the deploy again to apply it.</P>
                        </div>
                      ),
                    },
                    {
                      id: "env",
                      label: "Compose .env",
                      content: (
                        <div className="space-y-4">
                          <P>
                            Optional list of <Code>name:ip[:port]</Code> pairs
                            separated by commas. Leave it empty if you manage
                            devices in the Admin panel.
                          </P>
                          <CodeBlock lang="bash" title=".env" code={snippets.exportersEnv} />
                        </div>
                      ),
                    },
                  ]}
                />

                <H3>Using an external Prometheus server</H3>
                <P>
                  For Terraform, set <Code>prometheus_enabled = false</Code> and
                  supply <Code>external_prometheus_url</Code>. For Compose, set{" "}
                  <Code>prometheus_url</Code> in <Code>.env</Code> and add{" "}
                  <Code>--scale prometheus=0</Code> to the start command.
                </P>
                <P>
                  Copy the <Code>dynamic-exporters</Code> job from{" "}
                  <Code>prometheus/prometheus.yml</Code> to your Prometheus
                  configuration. From the MONA host use{" "}
                  <Code>http://127.0.0.1:30080/api/prometheus/targets</Code>.
                  A remote scraper needs a private connection to this endpoint.
                  The web UI does not expose it.
                  Keep <Code>physical_pc=&quot;true&quot;</Code> and use the registered
                  device name as the <Code>job</Code> label.
                </P>

                <Callout kind="warn" title="Reachability">
                  The address must be reachable from the Prometheus pod or
                  container, not only from your laptop. Check routing and
                  firewalls between MONA and the device.
                </Callout>

                <H3>Check that the device is scraped</H3>
                <P>
                  Open Prometheus for devices, then Status and Targets. The
                  device should be <Code>UP</Code>. You can also read the list
                  MONA serves to Prometheus (no login needed):
                </P>
                <CodeBlock lang="bash" code={snippets.checkTargets} />
              </Section>

              {/* 5 ─ Links and ports */}
              <Section
                id="links"
                title="Links and ports"
                lead="Web links use your current address. Other services use their default ports on the MONA host. Open those addresses on that computer."
              >
                <TableWrap minWidth="min-w-[640px]">
                  <thead>
                    <tr>
                      <Th>Service</Th>
                      <Th>Address</Th>
                      <Th>Terraform</Th>
                      <Th>Compose</Th>
                    </tr>
                  </thead>
                  <tbody>
                    {LINKS.map((l) => {
                      const web = l.port === 30081;
                      const url = new URL(l.path, web ? window.location.origin : `http://localhost:${l.port}`);
                      const label = <span className="font-mono text-[13px]">{url.href}</span>;
                      return (
                        <tr key={l.name}>
                          <RowTh>
                            {l.name}
                            {l.note && (
                              <span className="mt-0.5 block text-xs font-normal text-slate-400">
                                {l.note}
                              </span>
                            )}
                          </RowTh>
                          <Td>
                            {web || onHost ? <A href={url.href}>{label}</A> : label}
                          </Td>
                          <Td>
                            <Availability yes={l.terraform} />
                          </Td>
                          <Td>
                            <Availability yes={l.compose} />
                          </Td>
                        </tr>
                      );
                    })}
                  </tbody>
                </TableWrap>

                <P>
                  The device Prometheus server supplies CPU and RAM metrics.
                  The Terraform deployment also runs a separate Prometheus
                  instance that monitors infrastructure and reads anomaly
                  metrics from <Code>/metrics</Code> every 15 seconds.
                </P>
                <Callout title="Grafana access">
                  Sign in as <Code>admin</Code> using the{" "}
                  <Code>grafana_admin_password</Code> from <Code>terraform.tfvars</Code>.
                </Callout>
              </Section>

              {/* 6 ─ MONA Hybrid */}
              <Section
                id="ml"
                title="MONA Hybrid"
                lead="MONA Hybrid starts with MONA Shape for CPU and MONA Trend for RAM. When a trained profile applies to a device, MONA Adaptive GB evaluates both resources. Training and detection run locally on Celery workers."
              >
                <Callout title="Upgrading from MONA v1">
                  Stop the old workers and scheduler, back up PostgreSQL and run{" "}
                  <Code>alembic upgrade head</Code> before starting the new workers.
                  The migration archives v1 manual models. Existing anomalies
                  remain available. Retrain manual models with the new detector.
                </Callout>
                <H3>The path of a data point</H3>
                <ol className="relative ml-1 border-l border-white/10 space-y-6">
                  {POINT_PATH.map((step, i) => {
                    const last = i === POINT_PATH.length - 1;
                    return (
                      <li key={step.title} className="relative pl-6">
                        <span
                          aria-hidden="true"
                          className={`absolute top-1.5 left-[-5.5px] size-2.5 rounded-full border ${last
                              ? "border-white bg-white"
                              : "border-slate-500 bg-black"
                            }`}
                        />
                        <p className="text-[15px] font-medium text-white">
                          <span className="mr-2 font-mono text-xs text-slate-500">
                            0{i + 1}
                          </span>
                          {step.title}
                        </p>
                        <p className="mt-1 text-[15px] leading-7 text-slate-400">
                          {step.body}
                        </p>
                      </li>
                    );
                  })}
                </ol>
              </Section>

              {/* 7 ─ Auto and Manual */}
              <Section
                id="modes"
                title="Auto and Manual"
                lead="Auto learns from each device’s first week. Manual lets you choose how much recent history to use and when to activate the resulting model."
              >
                <TableWrap minWidth="min-w-[640px]">
                  <thead>
                    <tr>
                      <Th />
                      <Th>Auto</Th>
                      <Th>Manual</Th>
                    </tr>
                  </thead>
                  <tbody>
                    {MODE_ROWS.map((r) => (
                      <tr key={r.label}>
                        <RowTh>{r.label}</RowTh>
                        <Td>{r.auto}</Td>
                        <Td>{r.manual}</Td>
                      </tr>
                    ))}
                  </tbody>
                </TableWrap>

                <H3>Training a model manually</H3>
                <P>
                  Choose a recent period that represents normal usage. Each device
                  needs at least 179 valid readings after exclusions and 60
                  overlapping one-hour windows with at least 108 of 120 readings
                  each. MONA skips devices that fall short. If none qualify, the
                  task returns an error.
                </P>
                <P>
                  In Swagger, sign in as an admin with <Code>POST /api/v1/auth/login</Code>{" "}
                  and submit the training request.
                  Celery runs it in the background. The default is{" "}
                  <Code>activate=true</Code>, so use <Code>activate=false</Code>{" "}
                  to review the saved model before switching.
                </P>
                <ul className="space-y-2">
                  {MODEL_ENDPOINTS.map(([endpoint, description]) => (
                    <li key={endpoint} className="rounded-lg border border-white/10 bg-white/2 p-3">
                      <code className="block text-xs text-slate-200 [overflow-wrap:anywhere]">{endpoint}</code>
                      <p className="mt-1 text-sm text-slate-400">{description}</p>
                    </li>
                  ))}
                </ul>
              </Section>

              {/* 8 ─ Thresholds */}
              <Section
                id="thresholds"
                title="Detection rules and scores"
                lead="MONA evaluates CPU and RAM separately. The percentage thresholds below apply to individual checks. Context runs before and after a device profile becomes available."
              >
                <dl className="divide-y divide-white/10 rounded-xl border border-white/10 bg-white/1">
                  {THRESHOLDS.map((t) => (
                    <div
                      key={`${t.key}-${t.title}`}
                      className="grid gap-2 p-5 sm:grid-cols-[14rem_1fr] sm:gap-6"
                    >
                      <dt>
                        <code className="font-mono text-[13px] text-white">
                          {t.key}
                        </code>
                        <span className="mt-1 block text-xs text-slate-400">
                          {t.title}
                        </span>
                      </dt>
                      <dd className="text-[15px] leading-7 text-slate-300">
                        {t.body}
                      </dd>
                    </div>
                  ))}
                </dl>

                <H3>Reading an episode</H3>
                <P>
                  Signals on the same device up to 7.5 minutes apart belong to
                  one episode. Each new signal updates <Code>last_hit_at</Code>.
                  MONA adds distinct reasons and their five-minute averages to
                  the episode.
                </P>
                <P>
                  The opening score is the highest five-minute average among
                  the resources that triggered detection, divided by 100. If
                  CPU triggers at 96% and RAM at 98%, the score is 0.98. It
                  measures resource pressure at opening. Later signals leave
                  that score unchanged.
                </P>
                <Callout title="Investigating an episode">
                  Compare the reasons with the device’s CPU and RAM charts
                  around the opening time. Check for scheduled jobs, deployments
                  or a workload change that could explain the pressure.
                </Callout>
                <H3>Reading older metrics</H3>
                <P>
                  Metric rotation is off by default. When enabled with the
                  default settings, MONA keeps raw readings for today and the
                  previous 30 full UTC days. Older points summarize 5, 30 or
                  60 minutes. The chart shows the average, range and number
                  of readings in each interval.
                </P>
                <P>
                  MONA keeps the original reading that opened each anomaly.
                  Nearby readings may already be grouped. An interval timestamp
                  marks its start, so the exact time of a peak may be unknown.
                </P>
                <H3>Anomaly alerts</H3>
                <P>
                  Cluster Prometheus groups alerts by device. A new detection
                  stays visible for three minutes and a confirmation for eight
                  minutes. Either can keep the alert active. Nearby episodes
                  can share one alert. Its description includes the reasons and
                  their five-minute averages when available.
                </P>
                <P>
                  Telegram displays <Code>ALERT CLOSED</Code> when the alert ends.
                  Check fresh CPU and RAM readings to confirm recovery. An
                  interruption in monitoring can also end the alert.
                </P>
              </Section>

              {/* 9 ─ Troubleshooting */}
              <Section
                id="ops"
                title="Troubleshooting"
                lead="Common problems first, then the commands you will reach for."
              >
                <TableWrap minWidth="min-w-[640px]">
                  <thead>
                    <tr>
                      <Th>Symptom</Th>
                      <Th>What to check</Th>
                    </tr>
                  </thead>
                  <tbody>
                    <tr>
                      <RowTh>Target is DOWN in Prometheus</RowTh>
                      <Td>
                        Open <Code>http://&lt;device-ip&gt;:9100/metrics</Code>{" "}
                        from the MONA host. Check the firewall and that the
                        exporter listens on all interfaces, not only{" "}
                        <Code>127.0.0.1</Code>.
                      </Td>
                    </tr>
                    <tr>
                      <RowTh>Device added, no data</RowTh>
                      <Td>
                        Verify that the target is UP, the job name matches the
                        registered device and both CPU and RAM queries return
                        values. Check Celery Beat and the collection worker logs.
                      </Td>
                    </tr>
                    <tr>
                      <RowTh>Windows device not found</RowTh>
                      <Td>
                        Check the configured exporter port (9182 by default)
                        and verify that the CPU, CS and memory collectors expose
                        the required metrics.
                      </Td>
                    </tr>
                    <tr>
                      <RowTh>No anomalies</RowTh>
                      <Td>
                        Check the ML worker logs and confirm that fresh CPU and RAM
                        readings arrive together. Brief spikes may end before
                        they meet the detection rules.
                      </Td>
                    </tr>
                    <tr>
                      <RowTh>Episode recorded but no alert</RowTh>
                      <Td>
                        Check the FastAPI target in cluster Prometheus and query{" "}
                        <Code>mona_anomaly_collection_success</Code>. A value of
                        1 means the database query succeeded. Check the{" "}
                        <Code>MonaAnomalyDetected</Code> rule and Alertmanager
                        receiver. Compose requires separate alerting services.
                      </Td>
                    </tr>
                    <tr>
                      <RowTh>Training skips a device</RowTh>
                      <Td>
                        Try a longer period with fewer gaps or recorded anomalies.
                        Check <Code>GET /api/v1/model-info</Code> after activation
                        to see which devices still use Auto.
                      </Td>
                    </tr>
                    <tr>
                      <RowTh>401 or 403</RowTh>
                      <Td>
                        401 means the session expired (it lasts 12 hours). 403
                        means the account is a user: users are read-only, and
                        adding devices or training needs an admin.
                      </Td>
                    </tr>
                    <tr>
                      <RowTh>Code changes do not show up</RowTh>
                      <Td>
                        With Terraform, rebuild the images, then deploy again. With
                        Compose, start with <Code>--build</Code>.
                      </Td>
                    </tr>
                  </tbody>
                </TableWrap>

                <Tabs
                  label="Runtime"
                  items={[
                    {
                      id: "k8s",
                      label: "Kubernetes",
                      content: (
                        <CodeBlock lang="bash" code={snippets.opsKubernetes} />
                      ),
                    },
                    {
                      id: "compose-ops",
                      label: "Docker Compose",
                      content: (
                        <CodeBlock lang="bash" code={snippets.opsCompose} />
                      ),
                    },
                  ]}
                />
              </Section>
            </div>

            {/* ── Desktop contents ── */}
            <nav
              aria-label="Contents"
              className="sticky top-10 hidden w-52 shrink-0 self-start lg:block"
            >
              <p className="mb-3 text-xs font-medium text-slate-400">
                On this page
              </p>
              <ul className="flex flex-col border-l border-slate-800">
                {SECTIONS.map((s) => {
                  const isActive = active === s.id;
                  return (
                    <li key={s.id}>
                      <a
                        href={`#${s.id}`}
                        aria-current={isActive ? "location" : undefined}
                        className={`-ml-px block border-l py-1.5 pl-4 text-sm transition-colors focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-cyan-500 ${
                          isActive
                            ? "border-white text-white"
                            : "border-transparent text-slate-400 hover:text-slate-200"
                        }`}
                      >
                        {s.label}
                      </a>
                    </li>
                  );
                })}
              </ul>
            </nav>
          </div>
        </div>
      </main>
    </div>
  );
}
