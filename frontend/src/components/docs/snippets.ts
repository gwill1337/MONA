// All snippets use String.raw so backslashes (PowerShell, line continuations)
// survive. Shell variables are written as $VER, never with braces, because
// "${" would start a template substitution.

export const snippets = {
  // ─── Deployment ───────────────────────────────────────────────────────────
  clone: String.raw`git clone https://github.com/gwill1337/MONA.git
cd MONA`,

  deployWindows: String.raw`.\deploy.ps1 -All       # build images and deploy
.\deploy.ps1 -Build     # images only
.\deploy.ps1 -Deploy    # Terraform only`,

  deployUnix: String.raw`make all       # build images and deploy
make build     # images only
make deploy    # Terraform only`,

  composeUp: String.raw`docker compose -p mona-prod --env-file .env -f docker-compose.prod.yml up -d --build`,

  composeDown: String.raw`docker compose -p mona-prod -f docker-compose.prod.yml down`,

  // ─── Node exporter ────────────────────────────────────────────────────────
  nodeLinuxApt: String.raw`sudo apt update
sudo apt install -y prometheus-node-exporter

sudo systemctl enable --now prometheus-node-exporter`,

  nodeLinuxBinary: String.raw`VER=1.12.0
ARCH=amd64
NAME="node_exporter-$VER.linux-$ARCH"
BASE="https://github.com/prometheus/node_exporter/releases/download"

curl -fL "$BASE/v$VER/$NAME.tar.gz" -o "$NAME.tar.gz"
tar -xzf "$NAME.tar.gz"

sudo install -m 0755 "$NAME/node_exporter" /usr/local/bin/

id -u node_exporter >/dev/null 2>&1 || sudo useradd --system --no-create-home --shell /usr/sbin/nologin node_exporter`,

  nodeLinuxUnit: String.raw`[Unit]
Description=Prometheus Node Exporter
Wants=network-online.target
After=network-online.target

[Service]
User=node_exporter
ExecStart=/usr/local/bin/node_exporter
Restart=on-failure

[Install]
WantedBy=multi-user.target`,

  nodeLinuxEnable: String.raw`sudo systemctl daemon-reload
sudo systemctl enable --now node_exporter
systemctl status node_exporter --no-pager`,

  nodeWindows: String.raw`# PowerShell as Administrator, in the folder with the downloaded MSI
msiexec /i .\windows_exporter-amd64.msi /qn --% LISTEN_PORT=9182 ENABLED_COLLECTORS=cpu,cs,memory,logical_disk,net,os,system`,

  nodeWindowsFirewall: String.raw`New-NetFirewallRule -DisplayName "Exporter 9182" -Direction Inbound -Protocol TCP -LocalPort 9182 -Action Allow -RemoteAddress <allowed-cidr>`,

  nodeWindowsVerify: String.raw`curl.exe -s http://localhost:9182/metrics | Select-Object -First 5`,

  nodeMac: String.raw`brew install node_exporter
brew services start node_exporter`,

  nodeMacListen: String.raw`echo "--web.listen-address=:9100" > "$(brew --prefix)/etc/node_exporter.args"
brew services restart node_exporter`,

  nodeDocker: String.raw`docker run -d --name node-exporter --restart unless-stopped \
  --net host --pid host \
  -v /:/host:ro,rslave \
  quay.io/prometheus/node-exporter:latest \
  --path.rootfs=/host`,

  verifyMetrics: String.raw`curl -fsS http://localhost:9100/metrics | head -n 5`,

  firewallLinux: String.raw`sudo ufw allow from 192.0.2.10 to any port 9100 proto tcp`,

  firewalldLinux: String.raw`sudo firewall-cmd --permanent --add-rich-rule='rule family="ipv4" source address="192.0.2.10" port port="9100" protocol="tcp" accept'
sudo firewall-cmd --reload`,

  // ─── Other exporters ──────────────────────────────────────────────────────
  snmpRun: String.raw`docker run -d --name snmp-exporter --restart unless-stopped \
  -p 9116:9116 prom/snmp-exporter:latest`,

  snmpJob: String.raw`- job_name: snmp-switch
  metrics_path: /snmp
  params:
    module: [if_mib]
    auth: [public_v2]
  static_configs:
    - targets: ["192.168.1.1"]       # the device itself
  relabel_configs:
    - source_labels: [__address__]
      target_label: __param_target
    - source_labels: [__param_target]
      target_label: instance
    - target_label: __address__
      replacement: "<exporter-host>:9116"`,

  prometheusReload: String.raw`curl -X POST http://localhost:30391/-/reload`,

  // ─── Connect a device ─────────────────────────────────────────────────────
  terraformExporters: 'exporters = "gateway:192.168.1.1,workstation:192.168.1.5:9182"',
  exportersEnv: "EXPORTERS=gateway:192.168.1.1,workstation:192.168.1.5:9182",
  checkTargets: String.raw`curl -s http://localhost:30080/api/prometheus/targets`,

  // ─── Troubleshooting ──────────────────────────────────────────────────────
  opsKubernetes: "kubectl get pods -n mona\nkubectl logs deployment/mona-fastapi -n mona\nkubectl logs deployment/celery-worker -n mona",
  opsCompose: "docker compose -p mona-prod -f docker-compose.prod.yml logs -f api celery-collect celery-ml celery-beat",
} as const;