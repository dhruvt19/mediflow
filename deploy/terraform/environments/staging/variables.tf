variable "environment" {
  description = "Environment name; also APP_ENV of the backend (staging or production)."
  type        = string
  default     = "staging"

  validation {
    condition     = contains(["staging", "production"], var.environment)
    error_message = "environment must be staging or production (both enforce production settings validation)."
  }
}

variable "region" {
  description = "Primary AWS region (reference architecture: ap-south-1, Mumbai)."
  type        = string
  default     = "ap-south-1"
}

variable "dr_region" {
  description = "Region that receives backup copies (ap-south-2, Hyderabad)."
  type        = string
  default     = "ap-south-2"
}

variable "domain_name" {
  description = "Public host name of the application, e.g. staging.mediflow.example.org."
  type        = string
}

variable "route53_zone_id" {
  description = "Route 53 hosted zone for certificate validation; null to validate by hand."
  type        = string
  default     = null
}

# --- Network ----------------------------------------------------------------------

variable "vpc_cidr" {
  description = "IPv4 CIDR of the VPC."
  type        = string
  default     = "10.40.0.0/16"
}

variable "availability_zones" {
  description = "Availability zones used by every tier."
  type        = list(string)
  default     = ["ap-south-1a", "ap-south-1b", "ap-south-1c"]
}

variable "public_subnet_cidrs" {
  description = "Public subnets (ALB, NAT), one per AZ."
  type        = list(string)
  default     = ["10.40.0.0/24", "10.40.1.0/24", "10.40.2.0/24"]
}

variable "app_subnet_cidrs" {
  description = "Private application subnets (ECS tasks), one per AZ."
  type        = list(string)
  default     = ["10.40.16.0/20", "10.40.32.0/20", "10.40.48.0/20"]
}

variable "data_subnet_cidrs" {
  description = "Isolated data subnets (RDS, EFS, OpenSearch), one per AZ."
  type        = list(string)
  default     = ["10.40.64.0/24", "10.40.65.0/24", "10.40.66.0/24"]
}

variable "single_nat_gateway" {
  description = "One NAT gateway for all AZs (cheaper; acceptable for staging only)."
  type        = bool
  default     = true
}

# --- Images (pinned by digest) ---------------------------------------------------------

variable "api_image" {
  description = "Backend image, registry/name:version@sha256:<digest> (also used by migrate and maintenance)."
  type        = string
}

variable "frontend_image" {
  description = "Frontend image, registry/name:version@sha256:<digest>."
  type        = string
}

variable "frontend_desired_count" {
  description = "Frontend tasks (stateless; two or more for AZ redundancy)."
  type        = number
  default     = 2
}

# --- Database -------------------------------------------------------------------------------

variable "db_engine_version" {
  description = "Exact PostgreSQL 16 minor version available in the region, e.g. \"16.10\"."
  type        = string
}

variable "db_instance_class" {
  description = "RDS instance class."
  type        = string
  default     = "db.m7g.large"
}

variable "db_owner_username" {
  description = "RDS master user = MediFlow schema owner (never the API login)."
  type        = string
  default     = "mediflow_owner"
}

variable "db_backup_retention_days" {
  description = "RDS automated backup / PITR window in days."
  type        = number
  default     = 14
}

variable "enable_cross_region_backup_copy" {
  description = "Copy daily AWS Backup recovery points to the DR region."
  type        = bool
  default     = true
}

# --- Application settings ----------------------------------------------------------------------

variable "idempotency_retention_hours" {
  description = "IDEMPOTENCY_RETENTION_HOURS of the API and purge job (AUD-040)."
  type        = number
  default     = 24
}

variable "llm_provider" {
  description = "LLM_PROVIDER of the API (the key itself is the llm_api_key secret)."
  type        = string
}

variable "llm_base_url" {
  description = "LLM_BASE_URL of the API."
  type        = string
}

variable "llm_model" {
  description = "LLM_MODEL of the API."
  type        = string
}

variable "elasticsearch_url" {
  description = "URL of the Elasticsearch 8.19 tier. NOT provisioned by this configuration (see docs)."
  type        = string
}

variable "qdrant_url" {
  description = "URL of the Qdrant 1.19 tier. NOT provisioned by this configuration (see docs)."
  type        = string
}

variable "enable_opensearch" {
  description = "Create the OpenSearch domain. Not usable by the current elasticsearch-py client; see modules/search."
  type        = bool
  default     = false
}

variable "opensearch_master_user_arn" {
  description = "IAM role that administers OpenSearch fine-grained access control (when enabled)."
  type        = string
  default     = null
}

# --- Edge, identity, operations ---------------------------------------------------------------------

variable "enable_waf" {
  description = "Attach the WAF web ACL to the ALB."
  type        = bool
  default     = true
}

variable "cognito_domain_prefix" {
  description = "Globally unique prefix of the Cognito hosted domain."
  type        = string
}

variable "alarm_emails" {
  description = "Addresses subscribed to the alarm topic (each must confirm)."
  type        = list(string)
  default     = []
}

variable "log_retention_days" {
  description = "Retention of application, database and flow logs, in days."
  type        = number
  default     = 90
}

variable "tags" {
  description = "Extra tags for every resource (owner, cost centre...)."
  type        = map(string)
  default     = {}
}
