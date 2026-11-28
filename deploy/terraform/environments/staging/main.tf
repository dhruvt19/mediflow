# MediFlow staging on AWS ap-south-1 (AUD-038). UNVALIDATED: written without
# access to terraform, an AWS account or provider schemas; run `terraform
# fmt -check`, `terraform validate` and a reviewed `terraform plan` first.
#
#   Internet -> ALB (TLS 1.3/1.2, ACM, WAF) -> frontend (Next.js BFF, ECS)
#            -> api (FastAPI, ECS, private DNS) -> RDS PostgreSQL 16 / EFS
#   migrate     : one-shot ECS task, owner login (run before each deploy)
#   maintenance : hourly ECS task (EventBridge Scheduler), purge job
#   identity    : Cognito user pool, MFA required (NOT yet used by the code)
#   operations  : CloudWatch logs/alarms/dashboard, SNS, AWS Backup (+ DR copy)
# Search (Elasticsearch 8.x and Qdrant) is NOT provisioned here; the API is
# pointed at it by elasticsearch_url / qdrant_url (docs/operations/PRODUCTION_DEPLOYMENT.md).

locals {
  name = "mediflow-${var.environment}"
  tags = merge(var.tags, {
    Project     = "MediFlow"
    Environment = var.environment
    ManagedBy   = "terraform"
  })

  public_origin = "https://${var.domain_name}"
  api_port      = 8000
  api_url       = "http://api.${module.cluster.namespace_name}:${local.api_port}"

  # The image users (backend/Dockerfile and frontend/Dockerfile).
  api_user      = "10001:10001"
  frontend_user = "65532:65532"

  secret = module.secrets.secret_arns

  # Settings every backend process needs to pass production validation.
  backend_base_environment = {
    APP_ENV                     = var.environment
    LOG_LEVEL                   = "INFO"
    PYTHONDONTWRITEBYTECODE     = "1"
    IDEMPOTENCY_RETENTION_HOURS = tostring(var.idempotency_retention_hours)
  }
  backend_base_secrets = {
    DATABASE_URL       = local.secret["database_url"]
    JWT_SECRET_KEY     = local.secret["jwt_secret_key"]
    TRAFFIC_KEY_SECRET = local.secret["traffic_key_secret"]
  }

  https_egress = {
    description = "HTTPS (AWS APIs, LLM provider)"
    cidr_ipv4   = "0.0.0.0/0"
    from_port   = 443
    to_port     = 443
  }
  postgres_egress = {
    description = "PostgreSQL inside the VPC"
    cidr_ipv4   = var.vpc_cidr
    from_port   = 5432
    to_port     = 5432
  }
}

module "kms" {
  source = "../../modules/kms"

  name   = local.name
  region = var.region
  tags   = local.tags
}

module "network" {
  source = "../../modules/network"

  name                    = local.name
  region                  = var.region
  cidr_block              = var.vpc_cidr
  availability_zones      = var.availability_zones
  public_subnet_cidrs     = var.public_subnet_cidrs
  app_subnet_cidrs        = var.app_subnet_cidrs
  data_subnet_cidrs       = var.data_subnet_cidrs
  single_nat_gateway      = var.single_nat_gateway
  flow_log_retention_days = var.log_retention_days
  logs_kms_key_arn        = module.kms.logs_key_arn
  tags                    = local.tags
}

# --- Images --------------------------------------------------------------------

resource "aws_ecr_repository" "this" {
  for_each = toset(["api", "frontend"])

  name                 = "${local.name}/${each.key}"
  image_tag_mutability = "IMMUTABLE"

  image_scanning_configuration {
    scan_on_push = true
  }

  encryption_configuration {
    encryption_type = "KMS"
    kms_key         = module.kms.data_key_arn
  }
}

# --- Data tier --------------------------------------------------------------------

module "secrets" {
  source = "../../modules/secrets"

  name                = "mediflow/${var.environment}"
  database_host       = module.database.address
  database_port       = module.database.port
  database_name       = module.database.database_name
  owner_username      = var.db_owner_username
  app_username        = "mediflow_app"
  secrets_kms_key_arn = module.kms.secrets_key_arn
  tags                = local.tags
}

module "database" {
  source = "../../modules/database"

  identifier            = local.name
  vpc_id                = module.network.vpc_id
  subnet_ids            = module.network.data_subnet_ids
  engine_version        = var.db_engine_version
  instance_class        = var.db_instance_class
  owner_username        = var.db_owner_username
  owner_password        = module.secrets.owner_password
  multi_az              = true
  backup_retention_days = var.db_backup_retention_days
  deletion_protection   = true
  data_kms_key_arn      = module.kms.data_key_arn
  logs_kms_key_arn      = module.kms.logs_key_arn
  log_retention_days    = var.log_retention_days
  tags                  = local.tags

  allowed_security_groups = {
    api         = module.api.security_group_id
    migrate     = module.migrate.security_group_id
    maintenance = module.maintenance.security_group_id
  }
}

module "storage" {
  source = "../../modules/storage"

  name             = local.name
  vpc_id           = module.network.vpc_id
  subnet_ids       = module.network.data_subnet_ids
  data_kms_key_arn = module.kms.data_key_arn
  tags             = local.tags

  allowed_security_groups = {
    api = module.api.security_group_id
  }
}

module "search" {
  source = "../../modules/search"
  count  = var.enable_opensearch ? 1 : 0

  domain_name      = "${local.name}-search"
  vpc_id           = module.network.vpc_id
  subnet_ids       = module.network.data_subnet_ids
  client_role_arns = [module.api.task_role_arn]
  master_user_arn  = var.opensearch_master_user_arn
  data_kms_key_arn = module.kms.data_key_arn
  logs_kms_key_arn = module.kms.logs_key_arn
  tags             = local.tags

  allowed_security_groups = {
    api = module.api.security_group_id
  }
}

# --- Edge and identity -----------------------------------------------------------------

module "alb" {
  source = "../../modules/alb"

  name              = local.name
  domain_name       = var.domain_name
  route53_zone_id   = var.route53_zone_id
  vpc_id            = module.network.vpc_id
  vpc_cidr_block    = module.network.vpc_cidr_block
  public_subnet_ids = module.network.public_subnet_ids
  enable_waf        = var.enable_waf
  tags              = local.tags
}

module "cognito" {
  source = "../../modules/cognito"

  name          = local.name
  domain_prefix = var.cognito_domain_prefix
  # Must match the BFF route frontend/app/api/auth/oidc/callback (AUD-038).
  callback_urls = ["${local.public_origin}/api/auth/oidc/callback"]
  logout_urls   = ["${local.public_origin}/login"]
  tags          = local.tags
}

# --- Compute ------------------------------------------------------------------------------

module "cluster" {
  source = "../../modules/ecs_cluster"

  name      = local.name
  namespace = "${var.environment}.mediflow.internal"
  vpc_id    = module.network.vpc_id
  tags      = local.tags
}

module "frontend" {
  source = "../../modules/ecs_service"

  name                  = "frontend"
  environment_name      = var.environment
  cluster_arn           = module.cluster.cluster_arn
  vpc_id                = module.network.vpc_id
  subnet_ids            = module.network.app_subnet_ids
  image                 = var.frontend_image
  cpu                   = 512
  memory                = 1024
  container_port        = 3000
  user                  = local.frontend_user
  ephemeral_mount_paths = ["/tmp"]
  desired_count         = var.frontend_desired_count
  enable_load_balancer  = true
  target_group_arn      = module.alb.target_group_arn
  secrets_kms_key_arn   = module.kms.secrets_key_arn
  logs_kms_key_arn      = module.kms.logs_key_arn
  log_retention_days    = var.log_retention_days
  tags                  = local.tags

  environment = {
    NODE_ENV                 = "production"
    HOSTNAME                 = "0.0.0.0"
    PORT                     = "3000"
    NEXT_TELEMETRY_DISABLED  = "1"
    BACKEND_API_URL          = local.api_url
    MEDIFLOW_ALLOWED_ORIGINS = local.public_origin
  }

  health_check = {
    command      = ["CMD", "/usr/local/bin/node", "-e", "fetch('http://127.0.0.1:3000/login').then(r=>{if(!r.ok)process.exit(1)}).catch(()=>process.exit(1))"]
    interval     = 15
    timeout      = 5
    retries      = 3
    start_period = 30
  }

  ingress_security_groups = {
    alb = module.alb.security_group_id
  }

  egress_rules = [
    local.https_egress,
    {
      description = "API inside the VPC"
      cidr_ipv4   = var.vpc_cidr
      from_port   = local.api_port
      to_port     = local.api_port
    },
  ]
}

module "api" {
  source = "../../modules/ecs_service"

  name             = "api"
  environment_name = var.environment
  cluster_arn      = module.cluster.cluster_arn
  vpc_id           = module.network.vpc_id
  subnet_ids       = module.network.app_subnet_ids
  image            = var.api_image
  cpu              = 1024
  memory           = 3072
  container_port   = local.api_port
  user             = local.api_user
  # /var/lib/mediflow exists in the image owned by uid 10001; the traffic
  # store lives there, per task (usage limits are single-host, see the docs).
  ephemeral_mount_paths          = ["/tmp", "/var/lib/mediflow"]
  enable_service_discovery       = true
  service_discovery_namespace_id = module.cluster.namespace_id
  # One task: the usage-control store is a local SQLite file
  # (enforcement_scope "single_host"); more tasks would each enforce
  # their own limits until a shared store exists.
  desired_count       = 1
  secrets_kms_key_arn = module.kms.secrets_key_arn
  logs_kms_key_arn    = module.kms.logs_key_arn
  log_retention_days  = var.log_retention_days
  tags                = local.tags

  efs_volumes = [
    {
      name            = "patient-files"
      file_system_id  = module.storage.file_system_id
      access_point_id = module.storage.patient_files_access_point_id
      container_path  = "/var/lib/mediflow/patient-files"
      read_only       = false
    },
    {
      name            = "models"
      file_system_id  = module.storage.file_system_id
      access_point_id = module.storage.models_access_point_id
      container_path  = "/home/mediflow/.cache/huggingface"
      read_only       = true
    },
  ]

  environment = merge(local.backend_base_environment, {
    BACKEND_CORS_ORIGINS               = local.public_origin
    TRAFFIC_TRUSTED_PROXIES            = jsonencode(module.network.app_subnet_cidrs)
    TRAFFIC_CONTROLS_ENABLED           = "true"
    TRAFFIC_STORE_PATH                 = "/var/lib/mediflow/traffic-control.sqlite3"
    FILE_STORAGE_ROOT                  = "/var/lib/mediflow/patient-files"
    CHECKPOINT_AUTO_SETUP              = "false"
    MCP_GATEWAY_ENABLED                = "false"
    ELASTICSEARCH_URL                  = var.elasticsearch_url
    ELASTICSEARCH_USERNAME             = "mediflow_app"
    ELASTICSEARCH_INGESTION_USERNAME   = "mediflow_ingestion"
    RAG_SEPARATE_INGESTION_CREDENTIALS = "true"
    QDRANT_URL                         = var.qdrant_url
    LLM_PROVIDER                       = var.llm_provider
    LLM_BASE_URL                       = var.llm_base_url
    LLM_MODEL                          = var.llm_model
    LLM_LIVE_TESTS                     = "false"
    EVALUATION_LIVE                    = "false"
    HF_HOME                            = "/home/mediflow/.cache/huggingface"
    HF_HUB_OFFLINE                     = "1"
    TRANSFORMERS_OFFLINE               = "1"
  })

  secrets = merge(local.backend_base_secrets, {
    LLM_API_KEY                      = local.secret["llm_api_key"]
    ELASTICSEARCH_PASSWORD           = local.secret["elasticsearch_password"]
    ELASTICSEARCH_INGESTION_PASSWORD = local.secret["elasticsearch_ingestion_password"]
    QDRANT_API_KEY                   = local.secret["qdrant_query_key"]
    QDRANT_INGESTION_API_KEY         = local.secret["qdrant_ingestion_key"]
  })

  health_check = {
    command      = ["CMD", "python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/api/v1/ready', timeout=2)"]
    interval     = 15
    timeout      = 5
    retries      = 3
    start_period = 90
  }

  ingress_security_groups = {
    frontend = module.frontend.security_group_id
  }

  egress_rules = [
    local.https_egress,
    local.postgres_egress,
    {
      description = "EFS (NFS over TLS) inside the VPC"
      cidr_ipv4   = var.vpc_cidr
      from_port   = 2049
      to_port     = 2049
    },
    {
      description = "Elasticsearch inside the VPC"
      cidr_ipv4   = var.vpc_cidr
      from_port   = 9200
      to_port     = 9200
    },
    {
      description = "Qdrant inside the VPC"
      cidr_ipv4   = var.vpc_cidr
      from_port   = 6333
      to_port     = 6334
    },
  ]

  attach_task_role_policy = true
  task_role_policy_json   = data.aws_iam_policy_document.api_task.json
}

data "aws_iam_policy_document" "api_task" {
  statement {
    sid       = "MountPatientFilesReadWrite"
    actions   = ["elasticfilesystem:ClientMount", "elasticfilesystem:ClientWrite"]
    resources = [module.storage.file_system_arn]
    condition {
      test     = "StringEquals"
      variable = "elasticfilesystem:AccessPointArn"
      values   = [module.storage.patient_files_access_point_arn]
    }
  }

  statement {
    sid       = "MountModelCacheReadOnly"
    actions   = ["elasticfilesystem:ClientMount"]
    resources = [module.storage.file_system_arn]
    condition {
      test     = "StringEquals"
      variable = "elasticfilesystem:AccessPointArn"
      values   = [module.storage.models_access_point_arn]
    }
  }
}

# One-shot deploy step; run it (aws ecs run-task) before every API rollout.
module "migrate" {
  source = "../../modules/ecs_service"

  name                = "migrate"
  environment_name    = var.environment
  create_service      = false
  cluster_arn         = module.cluster.cluster_arn
  vpc_id              = module.network.vpc_id
  subnet_ids          = module.network.app_subnet_ids
  image               = var.api_image
  cpu                 = 512
  memory              = 1024
  user                = local.api_user
  secrets_kms_key_arn = module.kms.secrets_key_arn
  logs_kms_key_arn    = module.kms.logs_key_arn
  log_retention_days  = var.log_retention_days
  tags                = local.tags

  # The image entrypoint validates settings, then runs this command.
  command = [
    "/bin/sh", "-c",
    "alembic upgrade head && python -m app.db.setup_checkpoints && python -m app.db.provision_roles --role mediflow_app",
  ]

  environment = local.backend_base_environment

  secrets = merge(local.backend_base_secrets, {
    MIGRATION_DATABASE_URL   = local.secret["migration_database_url"]
    MEDIFLOW_APP_DB_PASSWORD = local.secret["app_db_password"]
  })

  egress_rules = [local.https_egress, local.postgres_egress]
}

module "maintenance" {
  source = "../../modules/ecs_service"

  name                = "maintenance"
  environment_name    = var.environment
  create_service      = false
  cluster_arn         = module.cluster.cluster_arn
  vpc_id              = module.network.vpc_id
  subnet_ids          = module.network.app_subnet_ids
  image               = var.api_image
  cpu                 = 256
  memory              = 512
  user                = local.api_user
  command             = ["python", "-m", "app.jobs.purge_expired"]
  environment         = local.backend_base_environment
  secrets             = local.backend_base_secrets
  egress_rules        = [local.https_egress, local.postgres_egress]
  secrets_kms_key_arn = module.kms.secrets_key_arn
  logs_kms_key_arn    = module.kms.logs_key_arn
  log_retention_days  = var.log_retention_days
  tags                = local.tags
}

module "maintenance_schedule" {
  source = "../../modules/scheduled_task"

  name                = "${local.name}-maintenance"
  description         = "Hourly purge of expired idempotency records and revocations (app.jobs.purge_expired)"
  schedule_expression = "rate(1 hour)"
  cluster_arn         = module.cluster.cluster_arn
  task_definition_arn = module.maintenance.task_definition_arn
  task_role_arn       = module.maintenance.task_role_arn
  execution_role_arn  = module.maintenance.execution_role_arn
  subnet_ids          = module.network.app_subnet_ids
  security_group_ids  = [module.maintenance.security_group_id]
  kms_key_arn         = module.kms.data_key_arn
  tags                = local.tags
}

# --- Operations ------------------------------------------------------------------------------

module "observability" {
  source = "../../modules/observability"

  name                               = local.name
  alarm_emails                       = var.alarm_emails
  logs_kms_key_arn                   = module.kms.logs_key_arn
  alb_arn_suffix                     = module.alb.arn_suffix
  target_group_arn_suffix            = module.alb.target_group_arn_suffix
  ecs_cluster_name                   = module.cluster.cluster_name
  api_service_name                   = module.api.service_name
  api_log_group_name                 = module.api.log_group_name
  db_instance_identifier             = module.database.instance_identifier
  backup_vault_name                  = module.backup.primary_vault_name
  maintenance_dead_letter_queue_name = module.maintenance_schedule.dead_letter_queue_name
  enable_search_alarms               = var.enable_opensearch
  opensearch_domain_name             = one(module.search[*].domain_name)
  tags                               = local.tags
}

module "backup" {
  source = "../../modules/backup"

  providers = {
    aws    = aws
    aws.dr = aws.dr
  }

  name                     = local.name
  resource_arns            = [module.database.instance_arn, module.storage.file_system_arn]
  data_kms_key_arn         = module.kms.data_key_arn
  enable_cross_region_copy = var.enable_cross_region_backup_copy
  notification_topic_arn   = module.observability.alarm_topic_arn
  tags                     = local.tags
}
