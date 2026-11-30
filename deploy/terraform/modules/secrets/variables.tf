variable "name" {
  description = "Secret name prefix, e.g. \"mediflow/staging\"."
  type        = string
}

variable "database_host" {
  description = "RDS endpoint host name."
  type        = string
}

variable "database_port" {
  description = "RDS port."
  type        = number
  default     = 5432
}

variable "database_name" {
  description = "Application database name."
  type        = string
}

variable "owner_username" {
  description = "Schema owner (RDS master) user name."
  type        = string
}

variable "app_username" {
  description = "Least-privilege API login created by app.db.provision_roles."
  type        = string
  default     = "mediflow_app"
}

variable "database_sslmode" {
  description = "libpq sslmode in both database URLs (require or verify-full)."
  type        = string
  default     = "require"

  validation {
    condition     = contains(["require", "verify-ca", "verify-full"], var.database_sslmode)
    error_message = "database_sslmode must be require, verify-ca or verify-full (TLS is mandatory)."
  }
}

variable "operator_managed_secrets" {
  description = "Secret names created empty for an operator to fill (never set by Terraform)."
  type        = list(string)
  default = [
    "llm_api_key",
    "elasticsearch_password",
    "elasticsearch_ingestion_password",
    "qdrant_query_key",
    "qdrant_ingestion_key",
  ]
}

variable "secrets_kms_key_arn" {
  description = "KMS key that encrypts every secret."
  type        = string
}

variable "recovery_window_in_days" {
  description = "Days a deleted secret stays recoverable (7-30)."
  type        = number
  default     = 30
}

variable "tags" {
  description = "Tags applied to every secret."
  type        = map(string)
  default     = {}
}
