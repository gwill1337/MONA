variable "app_mode" {
  type    = string
  default = "local"
  validation {
    condition     = contains(["local", "lan", "internal"], var.app_mode)
    error_message = "Use local, lan or internal."
  }
}

variable "app_bind" {
  type    = string
  default = "127.0.0.1"
  validation {
    condition     = can(cidrnetmask("${var.app_bind}/32")) && !can(regex("^(0|22[4-9]|2[3-5][0-9])\\.", var.app_bind))
    error_message = "Set app_bind to a specific IPv4 address."
  }
}

variable "app_port" {
  type    = number
  default = 30081
  validation {
    condition     = var.app_port == floor(var.app_port) && var.app_port >= 1 && var.app_port <= 65535 && !contains([30080, 30082, 30091, 30300, 30391], var.app_port)
    error_message = "Choose a free TCP port between 1 and 65535."
  }
}

variable "https_port" {
  description = "Host HTTPS port, published only in internal mode."
  type        = number
  default     = 443
  validation {
    condition     = var.https_port == floor(var.https_port) && var.https_port >= 1 && var.https_port <= 65535 && !contains([30080, 30082, 30091, 30300, 30391], var.https_port)
    error_message = "Choose a free HTTPS port between 1 and 65535."
  }
}

variable "app_host" {
  description = "Optional local DNS name for the internal certificate. Empty uses app_bind."
  type        = string
  default     = ""
  validation {
    condition = var.app_host == "" || (
      length(var.app_host) <= 253 && can(regex("[A-Za-z]", var.app_host)) &&
      alltrue([for label in split(".", var.app_host) : can(regex("^[a-zA-Z0-9]([a-zA-Z0-9-]{0,61}[a-zA-Z0-9])?$", label))])
    )
    error_message = "Use a local DNS name without a scheme or port, or leave app_host empty to use app_bind."
  }
}

variable "secure_cookies" {
  type    = bool
  default = null
}

variable "telegram_bot_token" {
  type      = string
  sensitive = true
}

variable "telegram_chat_id" {
  type      = string
  sensitive = true
}

variable "admin_username" {
  type      = list(string)
  sensitive = true
}

variable "admin_password" {
  type      = list(string)
  sensitive = true
}

variable "user_username" {
  type      = list(string)
  sensitive = true
}
variable "user_password" {
  type      = list(string)
  sensitive = true
}

variable "postgres_user" {
  type = string
}

variable "postgres_db" {
  type = string
}

variable "postgres_port" {
  type = number
}

variable "grafana_admin_password" {
  type      = string
  sensitive = true
}

variable "LOG_LEVEL_FASTAPI" {
  type = string
}

variable "LOG_LEVEL_CELERY_BEAT" {
  type = string
}

variable "LOG_LEVEL_CELERY_WORKER" {
  type = string
}

variable "postgres_enabled" {
  type    = bool
  default = true
}

variable "external_postgres_url" {
  type    = string
  default = ""
}

variable "migration_enabled" {
  type = bool
}

variable "redis_enabled" {
  type    = bool
  default = true
}

variable "external_redis_url" {
  type    = string
  default = ""
}

variable "prometheus_enabled" {
  type    = bool
  default = true
}

variable "external_prometheus_url" {
  type    = string
  default = ""
}

variable "max_attempts" {
  type = number
}

variable "lockout_seconds" {
  type = number
}

variable "session_ttl" {
  type = number
}

variable "exporters" {
  type    = string
  default = ""
}

variable "custom_agent_urls" {
  description = "Optional exact Custom Agent API roots. An empty list blocks all."
  type        = list(string)
  default     = null
}

variable "webhook_urls" {
  description = "Optional exact webhook endpoints. An empty list blocks all."
  type        = list(string)
  default     = null
}

variable "metrics_rotation_enabled" {
  type    = bool
  default = false
}

variable "metrics_raw_days" {
  type    = number
  default = 30
}

variable "metrics_5m_days" {
  type    = number
  default = 90
}

variable "metrics_30m_days" {
  type    = number
  default = 180
}

variable "metrics_retention_days" {
  type    = number
  default = 0
}
