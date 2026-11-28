# EFS for state the API keeps on a filesystem (AUD-038):
#   patient-files - FILE_STORAGE_ROOT (patient attachments, PHI);
#   models        - Hugging Face cache for the embedding/reranker models,
#                   seeded once (the API runs with HF_HUB_OFFLINE=1).
# KMS-encrypted at rest, TLS enforced in transit by the file-system policy,
# mount targets in the isolated data subnets, access through access points
# that pin the POSIX identity of the image's non-root user (uid 10001).
# Backed up by the AWS Backup plan (backup module), not the EFS default plan.

resource "aws_efs_file_system" "this" {
  creation_token   = var.name
  encrypted        = true
  kms_key_id       = var.data_kms_key_arn
  performance_mode = "generalPurpose"
  throughput_mode  = "elastic"

  lifecycle_policy {
    transition_to_ia = "AFTER_30_DAYS"
  }

  lifecycle_policy {
    transition_to_primary_storage_class = "AFTER_1_ACCESS"
  }

  tags = merge(var.tags, { Name = var.name })
}

resource "aws_efs_backup_policy" "this" {
  file_system_id = aws_efs_file_system.this.id

  backup_policy {
    # The explicit AWS Backup plan covers this file system.
    status = "DISABLED"
  }
}

resource "aws_security_group" "this" {
  name_prefix = "${var.name}-efs-"
  description = "NFS from the MediFlow API tasks only"
  vpc_id      = var.vpc_id
  tags        = merge(var.tags, { Name = "${var.name}-efs" })

  lifecycle {
    create_before_destroy = true
  }
}

resource "aws_vpc_security_group_ingress_rule" "nfs" {
  for_each = var.allowed_security_groups

  security_group_id            = aws_security_group.this.id
  description                  = "NFS from an application security group"
  ip_protocol                  = "tcp"
  from_port                    = 2049
  to_port                      = 2049
  referenced_security_group_id = each.value
}

resource "aws_efs_mount_target" "this" {
  count = length(var.subnet_ids)

  file_system_id  = aws_efs_file_system.this.id
  subnet_id       = var.subnet_ids[count.index]
  security_groups = [aws_security_group.this.id]
}

resource "aws_efs_access_point" "patient_files" {
  file_system_id = aws_efs_file_system.this.id

  posix_user {
    uid = var.app_uid
    gid = var.app_gid
  }

  root_directory {
    path = "/patient-files"
    creation_info {
      owner_uid   = var.app_uid
      owner_gid   = var.app_gid
      permissions = "0750"
    }
  }

  tags = merge(var.tags, { Name = "${var.name}-patient-files" })
}

resource "aws_efs_access_point" "models" {
  file_system_id = aws_efs_file_system.this.id

  posix_user {
    uid = var.app_uid
    gid = var.app_gid
  }

  root_directory {
    path = "/models"
    creation_info {
      owner_uid   = var.app_uid
      owner_gid   = var.app_gid
      permissions = "0750"
    }
  }

  tags = merge(var.tags, { Name = "${var.name}-models" })
}

data "aws_iam_policy_document" "file_system" {
  # Encryption in transit is mandatory for every client.
  statement {
    sid       = "DenyInsecureTransport"
    effect    = "Deny"
    actions   = ["*"]
    resources = [aws_efs_file_system.this.arn]
    principals {
      type        = "AWS"
      identifiers = ["*"]
    }
    condition {
      test     = "Bool"
      variable = "aws:SecureTransport"
      values   = ["false"]
    }
  }

  # Clients must come through one of the access points above.
  statement {
    sid       = "AccessPointsOnly"
    effect    = "Deny"
    actions   = ["elasticfilesystem:ClientMount", "elasticfilesystem:ClientWrite"]
    resources = [aws_efs_file_system.this.arn]
    principals {
      type        = "AWS"
      identifiers = ["*"]
    }
    condition {
      test     = "Null"
      variable = "elasticfilesystem:AccessPointArn"
      values   = ["true"]
    }
  }
}

resource "aws_efs_file_system_policy" "this" {
  file_system_id = aws_efs_file_system.this.id
  policy         = data.aws_iam_policy_document.file_system.json
}
