# One MediFlow container on ECS Fargate (AUD-038): task definition, IAM
# roles, security group, encrypted log group and - unless create_service is
# false (one-shot and scheduled tasks) - an ECS service.
#
# Hardening applied to every container: read-only root filesystem (writable
# paths are explicit ephemeral or EFS volumes), a fixed non-root user, every
# Linux capability dropped, an init process, no ECS Exec, secrets injected by
# ECS from Secrets Manager (never in the task definition), and a task role
# with only the permissions passed in task_role_policy_json.

data "aws_caller_identity" "current" {}

data "aws_region" "current" {}

locals {
  # valueFrom may name a JSON key ("<secret-arn>:key::"); IAM wants the
  # secret ARN itself, which is always the first seven ":" fields.
  secret_arns = distinct([for arn in values(var.secrets) : join(":", slice(split(":", arn), 0, 7))])

  mount_points = concat(
    [for path in var.ephemeral_mount_paths : {
      sourceVolume  = "ephemeral-${replace(trim(path, "/"), "/", "-")}"
      containerPath = path
      readOnly      = false
    }],
    [for volume in var.efs_volumes : {
      sourceVolume  = volume.name
      containerPath = volume.container_path
      readOnly      = volume.read_only
    }],
  )

  container = {
    name                   = var.name
    image                  = var.image
    essential              = true
    readonlyRootFilesystem = var.readonly_root_filesystem
    user                   = var.user
    command                = var.command
    entryPoint             = var.entry_point
    stopTimeout            = 30
    portMappings = var.container_port == null ? [] : [{
      containerPort = var.container_port
      protocol      = "tcp"
    }]
    environment = [for key in sort(keys(var.environment)) : { name = key, value = var.environment[key] }]
    secrets     = [for key in sort(keys(var.secrets)) : { name = key, valueFrom = var.secrets[key] }]
    mountPoints = local.mount_points
    linuxParameters = {
      initProcessEnabled = true
      capabilities       = { drop = ["ALL"] }
    }
    healthCheck = var.health_check == null ? null : {
      command     = var.health_check.command
      interval    = var.health_check.interval
      timeout     = var.health_check.timeout
      retries     = var.health_check.retries
      startPeriod = var.health_check.start_period
    }
    logConfiguration = {
      logDriver = "awslogs"
      options = {
        awslogs-group         = aws_cloudwatch_log_group.this.name
        awslogs-region        = data.aws_region.current.name
        awslogs-stream-prefix = var.name
      }
    }
  }

  # Drop unset (null) keys, as RegisterTaskDefinition expects.
  container_definition = { for key, value in local.container : key => value if value != null }
}

resource "aws_cloudwatch_log_group" "this" {
  name              = "/mediflow/${var.environment_name}/${var.name}"
  retention_in_days = var.log_retention_days
  kms_key_id        = var.logs_kms_key_arn
  tags              = var.tags
}

# --- IAM -----------------------------------------------------------------------

data "aws_iam_policy_document" "assume" {
  statement {
    actions = ["sts:AssumeRole"]
    principals {
      type        = "Service"
      identifiers = ["ecs-tasks.amazonaws.com"]
    }
    condition {
      test     = "StringEquals"
      variable = "aws:SourceAccount"
      values   = [data.aws_caller_identity.current.account_id]
    }
  }
}

resource "aws_iam_role" "execution" {
  name_prefix        = "${var.environment_name}-${var.name}-exec-"
  assume_role_policy = data.aws_iam_policy_document.assume.json
  tags               = var.tags
}

resource "aws_iam_role_policy_attachment" "execution" {
  role       = aws_iam_role.execution.name
  policy_arn = "arn:aws:iam::aws:policy/service-role/AmazonECSTaskExecutionRolePolicy"
}

data "aws_iam_policy_document" "execution_secrets" {
  count = length(var.secrets) > 0 ? 1 : 0

  statement {
    sid       = "ReadThisTasksSecretsOnly"
    actions   = ["secretsmanager:GetSecretValue"]
    resources = local.secret_arns
  }

  statement {
    sid       = "DecryptThoseSecrets"
    actions   = ["kms:Decrypt"]
    resources = [var.secrets_kms_key_arn]
    condition {
      test     = "StringEquals"
      variable = "kms:ViaService"
      values   = ["secretsmanager.${data.aws_region.current.name}.amazonaws.com"]
    }
  }
}

resource "aws_iam_role_policy" "execution_secrets" {
  count = length(var.secrets) > 0 ? 1 : 0

  name   = "read-task-secrets"
  role   = aws_iam_role.execution.id
  policy = data.aws_iam_policy_document.execution_secrets[0].json
}

resource "aws_iam_role" "task" {
  name_prefix        = "${var.environment_name}-${var.name}-task-"
  assume_role_policy = data.aws_iam_policy_document.assume.json
  tags               = var.tags
}

resource "aws_iam_role_policy" "task" {
  # A static flag: the policy JSON is usually unknown until apply.
  count = var.attach_task_role_policy ? 1 : 0

  name   = "task-permissions"
  role   = aws_iam_role.task.id
  policy = var.task_role_policy_json
}

# --- Network -------------------------------------------------------------------

resource "aws_security_group" "this" {
  name_prefix = "${var.environment_name}-${var.name}-"
  description = "MediFlow ${var.name} tasks"
  vpc_id      = var.vpc_id
  tags        = merge(var.tags, { Name = "${var.environment_name}-${var.name}" })

  lifecycle {
    create_before_destroy = true
  }
}

resource "aws_vpc_security_group_ingress_rule" "this" {
  for_each = var.container_port == null ? {} : var.ingress_security_groups

  security_group_id            = aws_security_group.this.id
  description                  = "Container port from an allowed security group"
  ip_protocol                  = "tcp"
  from_port                    = var.container_port
  to_port                      = var.container_port
  referenced_security_group_id = each.value
}

resource "aws_vpc_security_group_egress_rule" "this" {
  for_each = { for rule in var.egress_rules : rule.description => rule }

  security_group_id = aws_security_group.this.id
  description       = each.value.description
  ip_protocol       = "tcp"
  from_port         = each.value.from_port
  to_port           = each.value.to_port
  cidr_ipv4         = each.value.cidr_ipv4
}

# --- Task definition and service -------------------------------------------------

resource "aws_ecs_task_definition" "this" {
  family                   = "${var.environment_name}-${var.name}"
  requires_compatibilities = ["FARGATE"]
  network_mode             = "awsvpc"
  cpu                      = var.cpu
  memory                   = var.memory
  execution_role_arn       = aws_iam_role.execution.arn
  task_role_arn            = aws_iam_role.task.arn
  container_definitions    = jsonencode([local.container_definition])

  runtime_platform {
    operating_system_family = "LINUX"
    cpu_architecture        = var.cpu_architecture
  }

  dynamic "volume" {
    for_each = toset(var.ephemeral_mount_paths)
    content {
      name = "ephemeral-${replace(trim(volume.value, "/"), "/", "-")}"
    }
  }

  dynamic "volume" {
    for_each = { for v in var.efs_volumes : v.name => v }
    content {
      name = volume.value.name
      efs_volume_configuration {
        file_system_id     = volume.value.file_system_id
        transit_encryption = "ENABLED"
        authorization_config {
          access_point_id = volume.value.access_point_id
          iam             = "ENABLED"
        }
      }
    }
  }

  tags = var.tags
}

resource "aws_service_discovery_service" "this" {
  # Static flags: count and for_each must be known at plan time, and the
  # namespace ID / target group ARN usually are not.
  count = var.create_service && var.enable_service_discovery ? 1 : 0

  name = var.name

  dns_config {
    namespace_id   = var.service_discovery_namespace_id
    routing_policy = "MULTIVALUE"
    dns_records {
      type = "A"
      ttl  = 10
    }
  }

  health_check_custom_config {
    failure_threshold = 1
  }

  tags = var.tags
}

resource "aws_ecs_service" "this" {
  count = var.create_service ? 1 : 0

  name                   = var.name
  cluster                = var.cluster_arn
  task_definition        = aws_ecs_task_definition.this.arn
  desired_count          = var.desired_count
  launch_type            = "FARGATE"
  platform_version       = "LATEST"
  enable_execute_command = false
  propagate_tags         = "SERVICE"

  deployment_minimum_healthy_percent = var.deployment_minimum_healthy_percent
  deployment_maximum_percent         = var.deployment_maximum_percent
  health_check_grace_period_seconds  = var.enable_load_balancer ? var.health_check_grace_period_seconds : null

  # A deployment whose tasks never become healthy rolls back by itself.
  deployment_circuit_breaker {
    enable   = true
    rollback = true
  }

  network_configuration {
    subnets          = var.subnet_ids
    security_groups  = [aws_security_group.this.id]
    assign_public_ip = false
  }

  dynamic "load_balancer" {
    for_each = var.enable_load_balancer ? [var.target_group_arn] : []
    content {
      target_group_arn = load_balancer.value
      container_name   = var.name
      container_port   = var.container_port
    }
  }

  dynamic "service_registries" {
    for_each = aws_service_discovery_service.this[*].arn
    content {
      registry_arn = service_registries.value
    }
  }

  tags = var.tags
}
