variable "name" {
  description = "Name of the load balancer (at most 32 characters)."
  type        = string

  validation {
    condition     = length(var.name) <= 32
    error_message = "ALB names are limited to 32 characters."
  }
}

variable "domain_name" {
  description = "Public host name the certificate covers and the listener serves."
  type        = string
}

variable "route53_zone_id" {
  description = "Hosted zone for automatic DNS validation; null to validate by hand."
  type        = string
  default     = null
}

variable "vpc_id" {
  description = "VPC of the load balancer."
  type        = string
}

variable "vpc_cidr_block" {
  description = "VPC CIDR (egress from the ALB to the frontend tasks)."
  type        = string
}

variable "public_subnet_ids" {
  description = "Public subnets (two or more AZs)."
  type        = list(string)
}

variable "ingress_cidrs" {
  description = "Client CIDRs allowed to reach the ALB (default: the internet)."
  type        = list(string)
  default     = ["0.0.0.0/0"]
}

variable "target_port" {
  description = "Port of the frontend container."
  type        = number
  default     = 3000
}

variable "health_check_path" {
  description = "Frontend path the target group checks."
  type        = string
  default     = "/login"
}

variable "ssl_policy" {
  description = "ALB TLS policy; the default allows TLS 1.3 and 1.2 only."
  type        = string
  default     = "ELBSecurityPolicy-TLS13-1-2-2021-06"
}

variable "idle_timeout_seconds" {
  description = "Connection idle timeout; above the BFF's 240 s mutation deadline."
  type        = number
  default     = 300
}

variable "deletion_protection" {
  description = "Refuse load-balancer deletion until turned off explicitly."
  type        = bool
  default     = true
}

variable "access_log_retention_days" {
  description = "Days ALB access logs are kept in S3."
  type        = number
  default     = 90
}

variable "enable_waf" {
  description = "Attach a WAF web ACL with AWS managed rules and a per-IP rate limit."
  type        = bool
  default     = true
}

variable "waf_rate_limit_per_5_minutes" {
  description = "Requests per client IP per 5 minutes before WAF blocks."
  type        = number
  default     = 2000
}

variable "tags" {
  description = "Tags applied to every resource."
  type        = map(string)
  default     = {}
}
