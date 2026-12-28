terraform {
  required_version = ">= 1.2.0"
  required_providers {
    kind = {
      source  = "tehcyx/kind"
      version = "0.6.0"
    }
    helm = {
      source  = "hashicorp/helm"
      version = "2.17.0"
    }
    random = {
      source  = "hashicorp/random"
      version = "3.6.0"
    }
    null = {
      source  = "hashicorp/null"
      version = ">= 3.0.0"
    }
  }
}

# ─── providers ───────────────────────────────────────────────────────────────

provider "kind" {}

locals {
  internal_https  = var.app_mode == "internal"
  https_node_port = 30443
  web_ports = merge(
    { "30081" = var.app_port },
    local.internal_https ? { (tostring(local.https_node_port)) = var.https_port } : {}
  )
}

provider "helm" {
  kubernetes {
    host                   = kind_cluster.mona_cluster.endpoint
    cluster_ca_certificate = kind_cluster.mona_cluster.cluster_ca_certificate
    client_certificate     = kind_cluster.mona_cluster.client_certificate
    client_key             = kind_cluster.mona_cluster.client_key
  }
}

# ─── Resources ───────────────────────────────────────────────────────────────

resource "random_password" "postgres_password" {
  length  = 16
  special = false
}

resource "kind_cluster" "mona_cluster" {
  name           = "mona"
  node_image     = "kindest/node:v1.31.0"
  wait_for_ready = true

  lifecycle {
    precondition {
      condition     = var.app_mode == "local" ? var.app_bind == "127.0.0.1" : split(".", var.app_bind)[0] != "127"
      error_message = "Use 127.0.0.1 for local and the host LAN IPv4 for lan or internal."
    }
    precondition {
      condition     = !local.internal_https || var.https_port != var.app_port
      error_message = "https_port must differ from app_port in internal mode."
    }
    precondition {
      condition     = !local.internal_https || var.secure_cookies != false
      error_message = "Internal HTTPS requires secure_cookies = null or true."
    }
  }

  kind_config {
    kind        = "Cluster"
    api_version = "kind.x-k8s.io/v1alpha4"

    node {
      role = "control-plane"
      # The CA lives outside the node and the Terraform state. Only mount its own directory.
      dynamic "extra_mounts" {
        for_each = local.internal_https ? [1] : []
        content {
          host_path      = abspath(pathexpand("~/.mona/kind/caddy"))
          container_path = "/var/local/mona-caddy"
        }
      }
      dynamic "extra_port_mappings" {
        for_each = concat([30080, 30081, 30082, 30091, 30300, 30391], local.internal_https ? [local.https_node_port] : [])
        iterator = port
        content {
          container_port = port.value
          host_port      = lookup(local.web_ports, tostring(port.value), port.value)
          listen_address = contains(keys(local.web_ports), tostring(port.value)) ? var.app_bind : "127.0.0.1"
        }
      }

    }
  }
}

# ─── Uploading images into Kind ────────────────────────────────────────────────

resource "null_resource" "kind_load_images" {

  triggers = {
    always_run = timestamp()
  }

  provisioner "local-exec" {
    command = "kind load docker-image mona-fastapi:local mona-celery:local mona-react:local mona-mcp:local --name ${kind_cluster.mona_cluster.name}"
  }

  depends_on = [kind_cluster.mona_cluster]
}

# ─── Helm Releases ───────────────────────────────────────────────────────────

resource "helm_release" "loki_stack" {
  name             = "loki-stack"
  repository       = "https://grafana.github.io/helm-charts"
  chart            = "loki-stack"
  version          = "2.10.2"
  namespace        = "mona"
  create_namespace = true

  set {
    name  = "loki.enabled"
    value = "true"
  }
  set {
    name  = "promtail.enabled"
    value = "true"
  }
  set {
    name  = "grafana.enabled"
    value = "false"
  }
  set {
    name  = "grafana.sidecar.datasources.enabled"
    value = "false"
  }
  set {
    name  = "loki.isDefault"
    value = "false"
  }

  depends_on = [kind_cluster.mona_cluster]
}

resource "helm_release" "mona_app" {
  name             = "mona"
  chart            = "${path.module}/../mona-chart"
  namespace        = "mona"
  create_namespace = true

  values = [
    file("${path.module}/../mona-chart/values.yaml"),
    yamlencode({
      web = {
        mode          = var.app_mode
        bind          = var.app_bind
        host          = var.app_host
        httpPort      = var.app_port
        httpsPort     = var.https_port
        httpsNodePort = local.https_node_port
        nodeName      = "${kind_cluster.mona_cluster.name}-control-plane"
        secureCookies = var.secure_cookies
      }
      metricsRotation = {
        enabled          = var.metrics_rotation_enabled
        rawDays          = var.metrics_raw_days
        fiveMinuteDays   = var.metrics_5m_days
        thirtyMinuteDays = var.metrics_30m_days
        retentionDays    = var.metrics_retention_days
      }
      customAgent = {
        urls        = var.custom_agent_urls
        webhookUrls = var.webhook_urls
      }
      prometheus = {
        enabled = var.prometheus_enabled
        external = {
          url = var.external_prometheus_url
        }
      }
      celeryWorker = {
        env = {
          EXPORTERS = var.exporters
        }
      }
    })
  ]

  set {
    name  = "fastapi.env.LOG_LEVEL_FASTAPI"
    value = var.LOG_LEVEL_FASTAPI
  }

  set {
    name  = "celeryBeat.env.LOG_LEVEL_CELERY_BEAT"
    value = var.LOG_LEVEL_CELERY_BEAT
  }

  set {
    name  = "celeryWorker.env.LOG_LEVEL_CELERY_WORKER"
    value = var.LOG_LEVEL_CELERY_WORKER
  }

  set {
    name  = "postgres.auth.user"
    value = var.postgres_user
  }
  set {
    name  = "postgres.auth.db"
    value = var.postgres_db
  }
  set {
    name  = "postgres.service.port"
    value = var.postgres_port
  }

  set {
    name  = "postgres.enabled"
    value = var.postgres_enabled
  }
  set_sensitive {
    name  = "postgres.external.url"
    value = var.external_postgres_url
  }
  set {
    name  = "migration.enabled"
    value = var.migration_enabled
  }
  set {
    name  = "redis.enabled"
    value = var.redis_enabled
  }
  set_sensitive {
    name  = "redis.external.url"
    value = var.external_redis_url
  }

  set {
    name  = "fastapi.env.MAX_ATTEMPTS"
    value = var.max_attempts
  }

  set {
    name  = "fastapi.env.LOCKOUT_SECONDS"
    value = var.lockout_seconds
  }

  set {
    name  = "fastapi.env.SESSION_TTL"
    value = var.session_ttl
  }

  set_sensitive {
    name  = "postgres.auth.password"
    value = random_password.postgres_password.result
  }
  set_sensitive {
    name  = "fastapi.env.ADMIN_USERNAMES"
    value = replace(join(",", var.admin_username), ",", "\\,")
  }
  set_sensitive {
    name  = "fastapi.env.ADMIN_PASSWORDS"
    value = replace(join(",", var.admin_password), ",", "\\,")
  }
  set_sensitive {
    name  = "fastapi.env.USER_USERNAMES"
    value = replace(join(",", var.user_username), ",", "\\,")
  }
  set_sensitive {
    name  = "fastapi.env.USER_PASSWORDS"
    value = replace(join(",", var.user_password), ",", "\\,")
  }

  set_sensitive {
    name  = "kube-prometheus-stack.alertmanager.config.receivers[1].telegram_configs[0].bot_token"
    value = var.telegram_bot_token
  }
  set_sensitive {
    name  = "kube-prometheus-stack.alertmanager.config.receivers[1].telegram_configs[0].chat_id"
    value = var.telegram_chat_id
  }
  set_sensitive {
    name  = "kube-prometheus-stack.grafana.adminPassword"
    value = var.grafana_admin_password
  }

  depends_on = [
    helm_release.loki_stack,
    null_resource.kind_load_images
  ]
}

# ─── Outputs ──────────────────────────────────────────────────────────────────

output "postgres_password" {
  value     = random_password.postgres_password.result
  sensitive = true
}

output "kubeconfig_path" {
  value = kind_cluster.mona_cluster.kubeconfig_path
}
