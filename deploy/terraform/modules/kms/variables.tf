variable "name" {
  description = "Name prefix for the key aliases, e.g. \"mediflow-staging\"."
  type        = string
}

variable "region" {
  description = "Region of the keys (scopes the CloudWatch Logs service principal)."
  type        = string
}

variable "deletion_window_in_days" {
  description = "Waiting period before a scheduled key deletion takes effect (7-30)."
  type        = number
  default     = 30

  validation {
    condition     = var.deletion_window_in_days >= 7 && var.deletion_window_in_days <= 30
    error_message = "deletion_window_in_days must be between 7 and 30."
  }
}

variable "tags" {
  description = "Tags applied to every key."
  type        = map(string)
  default     = {}
}
