variable "name" {
  description = "Schedule name, e.g. \"mediflow-staging-maintenance\"."
  type        = string
}

variable "description" {
  description = "What the schedule runs."
  type        = string
}

variable "schedule_expression" {
  description = "EventBridge Scheduler expression, e.g. \"rate(1 hour)\"."
  type        = string
}

variable "enabled" {
  description = "Whether the schedule fires."
  type        = bool
  default     = true
}

variable "cluster_arn" {
  description = "ECS cluster to run the task in."
  type        = string
}

variable "task_definition_arn" {
  description = "Task definition revision to run."
  type        = string
}

variable "task_role_arn" {
  description = "Task role the scheduler may pass."
  type        = string
}

variable "execution_role_arn" {
  description = "Execution role the scheduler may pass."
  type        = string
}

variable "subnet_ids" {
  description = "Private subnets for the task."
  type        = list(string)
}

variable "security_group_ids" {
  description = "Security groups of the task."
  type        = list(string)
}

variable "kms_key_arn" {
  description = "KMS key encrypting the dead-letter queue."
  type        = string
}

variable "tags" {
  description = "Tags applied to every resource."
  type        = map(string)
  default     = {}
}
