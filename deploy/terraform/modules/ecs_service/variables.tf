variable "name" {
  description = "Container, service and log-stream name, e.g. \"api\"."
  type        = string
}

variable "environment_name" {
  description = "Environment prefix for family, role and log-group names, e.g. \"staging\"."
  type        = string
}

variable "cluster_arn" {
  description = "ECS cluster the service runs in."
  type        = string
}

variable "vpc_id" {
  description = "VPC of the task security group."
  type        = string
}

variable "subnet_ids" {
  description = "Private application subnets for the tasks."
  type        = list(string)
}

variable "image" {
  description = "Container image, pinned by digest: registry/name:version@sha256:<hex>."
  type        = string

  validation {
    condition     = can(regex("@sha256:[0-9a-f]{64}$", var.image))
    error_message = "image must be pinned by digest (...@sha256:<64 hex characters>)."
  }
}

variable "cpu" {
  description = "Fargate task CPU units (256, 512, 1024, 2048, 4096...)."
  type        = number
}

variable "memory" {
  description = "Fargate task memory in MiB, valid for the chosen cpu."
  type        = number
}

variable "cpu_architecture" {
  description = "X86_64 or ARM64; must match the image."
  type        = string
  default     = "X86_64"
}

variable "container_port" {
  description = "Port the container listens on; null for jobs without one."
  type        = number
  default     = null
}

variable "command" {
  description = "Container command override; null keeps the image's."
  type        = list(string)
  default     = null
}

variable "entry_point" {
  description = "Container entrypoint override; null keeps the image's."
  type        = list(string)
  default     = null
}

variable "user" {
  description = "uid:gid the container runs as (the image's non-root user)."
  type        = string
}

variable "readonly_root_filesystem" {
  description = "Mount the container's root filesystem read-only."
  type        = bool
  default     = true
}

variable "ephemeral_mount_paths" {
  description = "Writable task-local (ephemeral) paths, e.g. [\"/tmp\"]."
  type        = list(string)
  default     = ["/tmp"]
}

variable "efs_volumes" {
  description = "EFS access points to mount (TLS and IAM authorization always on)."
  type = list(object({
    name            = string
    file_system_id  = string
    access_point_id = string
    container_path  = string
    read_only       = bool
  }))
  default = []
}

variable "environment" {
  description = "Plain environment variables. Never put a secret here."
  type        = map(string)
  default     = {}
}

variable "secrets" {
  description = "Environment variable name => Secrets Manager ARN (optionally \":json-key::\")."
  type        = map(string)
  default     = {}
}

variable "secrets_kms_key_arn" {
  description = "KMS key of the secrets (decrypt permission for the execution role)."
  type        = string
}

variable "health_check" {
  description = "Container health check; null for none."
  type = object({
    command      = list(string)
    interval     = number
    timeout      = number
    retries      = number
    start_period = number
  })
  default = null
}

variable "attach_task_role_policy" {
  description = "Attach task_role_policy_json to the task role (static, known at plan time)."
  type        = bool
  default     = false
}

variable "task_role_policy_json" {
  description = "IAM policy for the task role (least privilege); used when attach_task_role_policy is true."
  type        = string
  default     = null
}

variable "ingress_security_groups" {
  description = "Static name => security group ID allowed to reach container_port."
  type        = map(string)
  default     = {}
}

variable "egress_rules" {
  description = "Allowed outbound TCP destinations; descriptions must be unique."
  type = list(object({
    description = string
    cidr_ipv4   = string
    from_port   = number
    to_port     = number
  }))
  default = [{
    description = "HTTPS (AWS APIs via endpoints or NAT)"
    cidr_ipv4   = "0.0.0.0/0"
    from_port   = 443
    to_port     = 443
  }]
}

variable "create_service" {
  description = "Create an ECS service; false for one-shot or scheduled tasks."
  type        = bool
  default     = true
}

variable "desired_count" {
  description = "Number of tasks the service keeps running."
  type        = number
  default     = 1
}

variable "deployment_minimum_healthy_percent" {
  description = "Lower bound of running tasks during a deployment."
  type        = number
  default     = 100
}

variable "deployment_maximum_percent" {
  description = "Upper bound of running tasks during a deployment."
  type        = number
  default     = 200
}

variable "enable_load_balancer" {
  description = "Register the service in target_group_arn (static flag)."
  type        = bool
  default     = false
}

variable "target_group_arn" {
  description = "ALB target group to register in when enable_load_balancer is true."
  type        = string
  default     = null
}

variable "health_check_grace_period_seconds" {
  description = "Seconds the service ignores failing ALB health checks after a task starts."
  type        = number
  default     = 60
}

variable "enable_service_discovery" {
  description = "Register <name>.<namespace> in service_discovery_namespace_id (static flag)."
  type        = bool
  default     = false
}

variable "service_discovery_namespace_id" {
  description = "Private DNS namespace used when enable_service_discovery is true."
  type        = string
  default     = null
}

variable "logs_kms_key_arn" {
  description = "KMS key of the log group."
  type        = string
}

variable "log_retention_days" {
  description = "Retention of the container logs, in days."
  type        = number
  default     = 90
}

variable "tags" {
  description = "Tags applied to every resource."
  type        = map(string)
  default     = {}
}
