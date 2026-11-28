variable "name" {
  description = "Name prefix of alarms, topic and dashboard, e.g. \"mediflow-staging\"."
  type        = string
}

variable "alarm_emails" {
  description = "Addresses subscribed to the alarm topic (each must confirm)."
  type        = list(string)
  default     = []
}

variable "logs_kms_key_arn" {
  description = "KMS key of the SNS topic."
  type        = string
}

variable "alb_arn_suffix" {
  description = "ALB ARN suffix (LoadBalancer dimension)."
  type        = string
}

variable "target_group_arn_suffix" {
  description = "Frontend target group ARN suffix (TargetGroup dimension)."
  type        = string
}

variable "ecs_cluster_name" {
  description = "ECS cluster name (ClusterName dimension)."
  type        = string
}

variable "api_service_name" {
  description = "ECS service name of the API."
  type        = string
}

variable "api_log_group_name" {
  description = "Log group of the API container (5xx metric filter)."
  type        = string
}

variable "db_instance_identifier" {
  description = "RDS instance identifier."
  type        = string
}

variable "backup_vault_name" {
  description = "Primary AWS Backup vault name."
  type        = string
}

variable "maintenance_dead_letter_queue_name" {
  description = "Dead-letter queue of the maintenance schedule."
  type        = string
}

variable "enable_search_alarms" {
  description = "Create the OpenSearch alarms (static flag; requires opensearch_domain_name)."
  type        = bool
  default     = false
}

variable "opensearch_domain_name" {
  description = "OpenSearch domain to alarm on when enable_search_alarms is true."
  type        = string
  default     = null
}

variable "error_rate_threshold_percent" {
  description = "ALB target 5xx percentage that alarms."
  type        = number
  default     = 5
}

variable "latency_p95_threshold_seconds" {
  description = "ALB p95 target response time that alarms, in seconds."
  type        = number
  default     = 2
}

variable "api_5xx_per_5_minutes" {
  description = "Logged API 5xx responses per 5 minutes that alarm."
  type        = number
  default     = 5
}

variable "db_free_storage_threshold_gb" {
  description = "Free RDS storage (GiB) below which the alarm fires."
  type        = number
  default     = 10
}

variable "db_connections_threshold" {
  description = "Database connections above which the alarm fires."
  type        = number
  default     = 80
}

variable "tags" {
  description = "Tags applied to every resource."
  type        = map(string)
  default     = {}
}
