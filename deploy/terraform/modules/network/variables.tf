variable "name" {
  description = "Name prefix for every network resource, e.g. \"mediflow-staging\"."
  type        = string
}

variable "region" {
  description = "AWS region the VPC lives in (used to build endpoint service names)."
  type        = string
}

variable "cidr_block" {
  description = "IPv4 CIDR of the VPC."
  type        = string

  validation {
    condition     = can(cidrhost(var.cidr_block, 0))
    error_message = "cidr_block must be a valid IPv4 CIDR."
  }
}

variable "availability_zones" {
  description = "Availability zones to spread every tier across (two or three)."
  type        = list(string)

  validation {
    condition     = length(var.availability_zones) >= 2 && length(var.availability_zones) <= 3
    error_message = "Use two or three availability zones (Multi-AZ RDS needs at least two)."
  }
}

variable "public_subnet_cidrs" {
  description = "One public subnet CIDR per availability zone (ALB and NAT only)."
  type        = list(string)
}

variable "app_subnet_cidrs" {
  description = "One private application subnet CIDR per availability zone (ECS tasks)."
  type        = list(string)
}

variable "data_subnet_cidrs" {
  description = "One isolated data subnet CIDR per availability zone (RDS, EFS, OpenSearch)."
  type        = list(string)
}

variable "single_nat_gateway" {
  description = "One shared NAT gateway (cheaper, single-AZ egress) instead of one per AZ."
  type        = bool
  default     = false
}

variable "enable_interface_endpoints" {
  description = "Create interface VPC endpoints for the AWS APIs ECS tasks use."
  type        = bool
  default     = true
}

variable "interface_endpoint_services" {
  description = "Interface endpoint service suffixes, e.g. \"ecr.api\"."
  type        = list(string)
  default     = ["ecr.api", "ecr.dkr", "logs", "secretsmanager", "kms", "sts"]
}

variable "flow_log_retention_days" {
  description = "Retention of VPC flow logs in CloudWatch, in days."
  type        = number
  default     = 90
}

variable "logs_kms_key_arn" {
  description = "KMS key ARN that encrypts the flow-log group."
  type        = string
}

variable "tags" {
  description = "Tags applied to every resource."
  type        = map(string)
  default     = {}
}
