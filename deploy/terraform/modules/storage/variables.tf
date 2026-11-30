variable "name" {
  description = "Name of the file system, e.g. \"mediflow-staging\"."
  type        = string
}

variable "vpc_id" {
  description = "VPC of the EFS security group."
  type        = string
}

variable "subnet_ids" {
  description = "Data subnets that get a mount target (one per AZ)."
  type        = list(string)
}

variable "allowed_security_groups" {
  description = "Static name => security group ID allowed to mount over NFS (the API tasks)."
  type        = map(string)
}

variable "app_uid" {
  description = "UID of the API image's non-root user (backend/Dockerfile: 10001)."
  type        = number
  default     = 10001
}

variable "app_gid" {
  description = "GID of the API image's non-root user."
  type        = number
  default     = 10001
}

variable "data_kms_key_arn" {
  description = "KMS key that encrypts the file system."
  type        = string
}

variable "tags" {
  description = "Tags applied to every resource."
  type        = map(string)
  default     = {}
}
