variable "domain_name" {
  description = "OpenSearch domain name (3-28 lower-case characters)."
  type        = string

  validation {
    condition     = can(regex("^[a-z][a-z0-9-]{2,27}$", var.domain_name))
    error_message = "domain_name must be 3-28 characters: lower-case letters, digits and hyphens, starting with a letter."
  }
}

variable "engine_version" {
  description = "OpenSearch engine version, e.g. \"OpenSearch_2.19\"."
  type        = string
  default     = "OpenSearch_2.19"
}

variable "instance_type" {
  description = "Data node instance type."
  type        = string
  default     = "r7g.large.search"
}

variable "instance_count" {
  description = "Data nodes; two or more spread across AZs."
  type        = number
  default     = 2
}

variable "volume_size_gb" {
  description = "EBS gp3 volume per data node, in GiB."
  type        = number
  default     = 50
}

variable "vpc_id" {
  description = "VPC of the domain."
  type        = string
}

variable "subnet_ids" {
  description = "Isolated data subnets for the domain's network interfaces."
  type        = list(string)
}

variable "allowed_security_groups" {
  description = "Static name => security group ID allowed to reach the domain over HTTPS."
  type        = map(string)
}

variable "client_role_arns" {
  description = "IAM roles (API task role) allowed by the domain access policy."
  type        = list(string)
}

variable "master_user_arn" {
  description = "IAM role that administers fine-grained access control."
  type        = string
}

variable "data_kms_key_arn" {
  description = "KMS key for encryption at rest."
  type        = string
}

variable "logs_kms_key_arn" {
  description = "KMS key for the domain's log groups."
  type        = string
}

variable "log_retention_days" {
  description = "Retention of the domain's logs, in days."
  type        = number
  default     = 90
}

variable "tags" {
  description = "Tags applied to every resource."
  type        = map(string)
  default     = {}
}
