# Search tier (AUD-038): an Amazon OpenSearch Service domain, encrypted at
# rest (KMS) and in transit (node-to-node TLS, HTTPS only, TLS 1.2+ policy),
# inside the isolated data subnets, with fine-grained access control.
#
# READ BEFORE ENABLING. MediFlow's lexical retrieval uses the official
# `elasticsearch` 8.19 Python client against Elasticsearch 8.19. That client
# verifies it is talking to Elasticsearch and refuses other products, and
# the reference architecture forbids substituting OpenSearch silently
# (docs/stage-0/PRODUCTION_REFERENCE_ARCHITECTURE.md, "Retrieval"). This
# domain is therefore NOT usable by the current code. It exists so the
# encrypted, private search tier is reviewable infrastructure for the option
# "migrate the client to opensearch-py"; the staging environment creates it
# only when enable_opensearch = true. See docs/operations/NFR_CHECKLIST.md.
#
# Qdrant (vector search) is not provisioned here either: Qdrant documents
# that network file systems such as NFS are not supported for its storage,
# so "Qdrant on ECS with EFS" would risk index corruption. Options and the
# recommendation are in docs/operations/PRODUCTION_DEPLOYMENT.md, "Search tier".

data "aws_caller_identity" "current" {}

data "aws_region" "current" {}

resource "aws_security_group" "this" {
  name_prefix = "${var.domain_name}-search-"
  description = "HTTPS to OpenSearch from the MediFlow API tasks only"
  vpc_id      = var.vpc_id
  tags        = merge(var.tags, { Name = "${var.domain_name}-search" })

  lifecycle {
    create_before_destroy = true
  }
}

resource "aws_vpc_security_group_ingress_rule" "https" {
  for_each = var.allowed_security_groups

  security_group_id            = aws_security_group.this.id
  description                  = "HTTPS from an application security group"
  ip_protocol                  = "tcp"
  from_port                    = 443
  to_port                      = 443
  referenced_security_group_id = each.value
}

resource "aws_cloudwatch_log_group" "this" {
  for_each = toset(["application", "index-slow", "search-slow", "audit"])

  name              = "/mediflow/${var.domain_name}/opensearch/${each.key}"
  retention_in_days = var.log_retention_days
  kms_key_id        = var.logs_kms_key_arn
  tags              = var.tags
}

data "aws_iam_policy_document" "log_publishing" {
  statement {
    actions   = ["logs:CreateLogStream", "logs:PutLogEvents"]
    resources = [for group in aws_cloudwatch_log_group.this : "${group.arn}:*"]
    principals {
      type        = "Service"
      identifiers = ["es.amazonaws.com"]
    }
    condition {
      test     = "StringEquals"
      variable = "aws:SourceAccount"
      values   = [data.aws_caller_identity.current.account_id]
    }
  }
}

resource "aws_cloudwatch_log_resource_policy" "this" {
  policy_name     = "${var.domain_name}-opensearch-logs"
  policy_document = data.aws_iam_policy_document.log_publishing.json
}

data "aws_iam_policy_document" "access" {
  statement {
    actions   = ["es:ESHttp*"]
    resources = ["arn:aws:es:${data.aws_region.current.name}:${data.aws_caller_identity.current.account_id}:domain/${var.domain_name}/*"]
    principals {
      type        = "AWS"
      identifiers = var.client_role_arns
    }
  }
}

resource "aws_opensearch_domain" "this" {
  domain_name    = var.domain_name
  engine_version = var.engine_version

  cluster_config {
    instance_type          = var.instance_type
    instance_count         = var.instance_count
    zone_awareness_enabled = var.instance_count > 1

    dynamic "zone_awareness_config" {
      for_each = var.instance_count > 1 ? [1] : []
      content {
        availability_zone_count = min(var.instance_count, length(var.subnet_ids), 3)
      }
    }
  }

  ebs_options {
    ebs_enabled = true
    volume_type = "gp3"
    volume_size = var.volume_size_gb
  }

  encrypt_at_rest {
    enabled    = true
    kms_key_id = var.data_kms_key_arn
  }

  node_to_node_encryption {
    enabled = true
  }

  domain_endpoint_options {
    enforce_https       = true
    tls_security_policy = "Policy-Min-TLS-1-2-PFS-2023-10"
  }

  vpc_options {
    subnet_ids         = slice(var.subnet_ids, 0, min(var.instance_count, length(var.subnet_ids)))
    security_group_ids = [aws_security_group.this.id]
  }

  advanced_security_options {
    enabled                        = true
    anonymous_auth_enabled         = false
    internal_user_database_enabled = false
    master_user_options {
      master_user_arn = var.master_user_arn
    }
  }

  access_policies = data.aws_iam_policy_document.access.json

  log_publishing_options {
    log_type                 = "ES_APPLICATION_LOGS"
    cloudwatch_log_group_arn = aws_cloudwatch_log_group.this["application"].arn
  }

  log_publishing_options {
    log_type                 = "INDEX_SLOW_LOGS"
    cloudwatch_log_group_arn = aws_cloudwatch_log_group.this["index-slow"].arn
  }

  log_publishing_options {
    log_type                 = "SEARCH_SLOW_LOGS"
    cloudwatch_log_group_arn = aws_cloudwatch_log_group.this["search-slow"].arn
  }

  log_publishing_options {
    log_type                 = "AUDIT_LOGS"
    cloudwatch_log_group_arn = aws_cloudwatch_log_group.this["audit"].arn
  }

  tags = var.tags

  depends_on = [aws_cloudwatch_log_resource_policy.this]
}
