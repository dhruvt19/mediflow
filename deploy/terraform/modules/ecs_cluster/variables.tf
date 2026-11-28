variable "name" {
  description = "Cluster name, e.g. \"mediflow-staging\"."
  type        = string
}

variable "namespace" {
  description = "Private DNS namespace for service discovery, e.g. \"staging.mediflow.internal\"."
  type        = string
}

variable "vpc_id" {
  description = "VPC the namespace resolves in."
  type        = string
}

variable "tags" {
  description = "Tags applied to every resource."
  type        = map(string)
  default     = {}
}
