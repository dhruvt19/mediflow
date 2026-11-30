variable "name" {
  description = "Name prefix of the vaults and plan, e.g. \"mediflow-staging\"."
  type        = string
}

variable "resource_arns" {
  description = "ARNs to protect: the RDS instance and the EFS file system."
  type        = list(string)
}

variable "data_kms_key_arn" {
  description = "KMS key of the primary vault."
  type        = string
}

variable "daily_schedule" {
  description = "Cron (UTC) of the daily rule; default 21:30 UTC = 03:00 IST."
  type        = string
  default     = "cron(30 21 * * ? *)"
}

variable "weekly_schedule" {
  description = "Cron (UTC) of the weekly rule; default Saturday 22:30 UTC = Sunday 04:00 IST."
  type        = string
  default     = "cron(30 22 ? * SAT *)"
}

variable "backup_retention_days" {
  description = "Days daily recovery points are kept."
  type        = number
  default     = 35
}

variable "weekly_retention_days" {
  description = "Days weekly recovery points are kept."
  type        = number
  default     = 90
}

variable "enable_cross_region_copy" {
  description = "Copy each daily recovery point to a vault in the DR region (provider aws.dr)."
  type        = bool
  default     = true
}

variable "dr_copy_retention_days" {
  description = "Days DR-region copies are kept."
  type        = number
  default     = 35
}

variable "enable_vault_lock" {
  description = "Lock the primary vault so recovery points cannot be deleted early."
  type        = bool
  default     = false
}

variable "vault_lock_min_retention_days" {
  description = "Minimum retention the vault lock enforces."
  type        = number
  default     = 7
}

variable "vault_lock_max_retention_days" {
  description = "Maximum retention the vault lock allows."
  type        = number
  default     = 365
}

variable "vault_lock_changeable_for_days" {
  description = "Null = governance mode (removable with permission); a number starts the compliance-mode grace period - irreversible afterwards."
  type        = number
  default     = null
}

variable "notification_topic_arn" {
  description = "SNS topic for vault events (its policy must allow backup.amazonaws.com)."
  type        = string
}

variable "tags" {
  description = "Tags applied to every resource."
  type        = map(string)
  default     = {}
}
