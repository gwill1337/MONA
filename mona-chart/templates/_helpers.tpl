{{/*
Expand the name of the chart.
*/}}
{{- define "mona-chart.name" -}}
{{- default .Chart.Name .Values.nameOverride | trunc 63 | trimSuffix "-" }}
{{- end }}

{{/*
Create a default fully qualified app name.
We truncate at 63 chars because some Kubernetes name fields are limited to this (by the DNS naming spec).
If release name contains chart name it will be used as a full name.
*/}}
{{- define "mona-chart.fullname" -}}
{{- if .Values.fullnameOverride }}
{{- .Values.fullnameOverride | trunc 63 | trimSuffix "-" }}
{{- else }}
{{- $name := default .Chart.Name .Values.nameOverride }}
{{- if contains $name .Release.Name }}
{{- .Release.Name | trunc 63 | trimSuffix "-" }}
{{- else }}
{{- printf "%s-%s" .Release.Name $name | trunc 63 | trimSuffix "-" }}
{{- end }}
{{- end }}
{{- end }}

{{/*
Create chart name and version as used by the chart label.
*/}}
{{- define "mona-chart.chart" -}}
{{- printf "%s-%s" .Chart.Name .Chart.Version | replace "+" "_" | trunc 63 | trimSuffix "-" }}
{{- end }}

{{/*
Common labels
*/}}
{{- define "mona-chart.labels" -}}
helm.sh/chart: {{ include "mona-chart.chart" . }}
{{ include "mona-chart.selectorLabels" . }}
{{- if .Chart.AppVersion }}
app.kubernetes.io/version: {{ .Chart.AppVersion | quote }}
{{- end }}
app.kubernetes.io/managed-by: {{ .Release.Service }}
{{- end }}

{{/*
Selector labels
*/}}
{{- define "mona-chart.selectorLabels" -}}
app.kubernetes.io/name: {{ include "mona-chart.name" . }}
app.kubernetes.io/instance: {{ .Release.Name }}
{{- end }}

{{/*
Create the name of the service account to use
*/}}
{{- define "mona-chart.serviceAccountName" -}}
{{- if .Values.serviceAccount.create }}
{{- default (include "mona-chart.fullname" .) .Values.serviceAccount.name }}
{{- else }}
{{- default "default" .Values.serviceAccount.name }}
{{- end }}
{{- end }}


{{- define "mona.databaseUrl" -}}
postgresql://{{ .Values.postgres.auth.user }}:{{ .Values.postgres.auth.password }}@postgres:{{ .Values.postgres.service.port }}/{{ .Values.postgres.auth.db }}
{{- end -}}

{{- define "mona.redisUrl" -}}
redis://redis:{{ .Values.redis.service.port }}/0
{{- end -}}

{{- define "mona.prometheusUrl" -}}
{{- if .Values.prometheus.enabled -}}
http://prometheus-main-metrics.{{ .Release.Namespace }}.svc:{{ .Values.prometheus.service.port }}
{{- else -}}
{{- required "Set prometheus.external.url when prometheus.enabled is false" .Values.prometheus.external.url -}}
{{- end -}}
{{- end -}}

{{- define "mona.prometheusServiceAccount" -}}
{{- printf "%s-prometheus-metrics" .Release.Name | trunc 63 | trimSuffix "-" -}}
{{- end -}}

{{- define "mona.customAgentEnv" -}}
{{- if ne .Values.customAgent.webhookUrls nil }}
- name: WEBHOOK_URLS
  value: {{ .Values.customAgent.webhookUrls | toJson | quote }}
{{- end }}
{{- if ne .Values.customAgent.urls nil }}
- name: CUSTOM_AGENT_URLS
  value: {{ .Values.customAgent.urls | toJson | quote }}
{{- end }}
{{- end -}}

{{- define "mona.customAgentVolume" -}}
- name: agent-credentials
  secret:
    secretName: {{ . | quote }}
    optional: true
    defaultMode: 0440
    items:
      - key: CUSTOM_AGENT_ENCRYPTION_KEY
        path: CUSTOM_AGENT_ENCRYPTION_KEY
{{- end -}}

{{- define "mona.customAgentMount" -}}
- name: agent-credentials
  mountPath: /run/secrets/mona
  readOnly: true
{{- end -}}

{{- define "mona.prometheusClusterRole" -}}
{{- printf "%s-%s-prometheus-discovery" .Release.Namespace .Release.Name | trunc 63 | trimSuffix "-" -}}
{{- end -}}

{{- define "mona.metricsEnv" -}}
{{- $m := .Values.metricsRotation -}}
{{- if not (and (ge (int $m.rawDays) 7) (lt (int $m.rawDays) (int $m.fiveMinuteDays)) (lt (int $m.fiveMinuteDays) (int $m.thirtyMinuteDays)) (or (eq (int $m.retentionDays) 0) (gt (int $m.retentionDays) (int $m.thirtyMinuteDays)))) }}
{{- fail "Require 7 <= rawDays < fiveMinuteDays < thirtyMinuteDays and retentionDays either zero or greater than thirtyMinuteDays" }}
{{- end }}
- name: METRICS_ROTATION_ENABLED
  value: {{ $m.enabled | quote }}
- name: METRICS_RAW_DAYS
  value: {{ $m.rawDays | quote }}
- name: METRICS_5M_DAYS
  value: {{ $m.fiveMinuteDays | quote }}
- name: METRICS_30M_DAYS
  value: {{ $m.thirtyMinuteDays | quote }}
- name: METRICS_RETENTION_DAYS
  value: {{ $m.retentionDays | quote }}
{{- end -}}
