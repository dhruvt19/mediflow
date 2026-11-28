# AWS Backup for MediFlow state (AUD-038): the RDS instance and the EFS file
# system (patient attachments).
#
# - Daily snapshot rule, kept backup_retention_days, with an optional copy to
#   a vault in the DR region (ap-south-2, Hyderabad, by default) encrypted
#   with a DR-region key;
# - weekly snapshot rule kept longer;
# - optional vault lock (governance mode by default) against deletion;
# - vault notifications to the alarm SNS topic.
# Restores are NOT automated: see docs/operations/DISASTER_RECOVERY.md.

data "aws_caller_identity" "current" {}

resource "aws_backup_vault" "primary" {
  name          = "${var.name}-primary"
  kms_key_arn   = var.data_kms_key_arn
  force_destroy = false
  tags          = var.tags
}

resource "aws_backup_vault_lock_configuration" "primary" {
  count = var.enable_vault_lock ? 1 : 0

  backup_vault_name   = aws_backup_vault.primary.name
  min_retention_days  = var.vault_lock_min_retention_days
  max_retention_days  = var.vault_lock_max_retention_days
  changeable_for_days = var.vault_lock_changeable_for_days
}

# --- DR region copy target -----------------------------------------------------

data "aws_iam_policy_document" "dr_key" {
  count = var.enable_cross_region_copy ? 1 : 0

  statement {
    sid       = "AccountAdministration"
    actions   = ["kms:*"]
    resources = ["*"]
    principals {
      type        = "AWS"
      identifiers = ["arn:aws:iam::${data.aws_caller_identity.current.account_id}:root"]
    }
  }
}

resource "aws_kms_key" "dr" {
  count    = var.enable_cross_region_copy ? 1 : 0
  provider = aws.dr

  description             = "${var.name} backup copies in the DR region"
  enable_key_rotation     = true
  deletion_window_in_days = 30
  policy                  = data.aws_iam_policy_document.dr_key[0].json
  tags                    = var.tags
}

resource "aws_backup_vault" "dr" {
  count    = var.enable_cross_region_copy ? 1 : 0
  provider = aws.dr

  name          = "${var.name}-dr"
  kms_key_arn   = aws_kms_key.dr[0].arn
  force_destroy = false
  tags          = var.tags
}

# --- Plan ------------------------------------------------------------------------
# RDS point-in-time recovery stays with the instance's own automated backups
# (database module, backup_retention_days). AWS Backup continuous backup is
# deliberately not enabled: it would take over that retention setting and
# fight Terraform. This plan adds independent daily/weekly snapshots and the
# cross-region copies.

resource "aws_backup_plan" "this" {
  name = var.name

  rule {
    rule_name         = "daily"
    target_vault_name = aws_backup_vault.primary.name
    schedule          = var.daily_schedule
    start_window      = 60
    completion_window = 360

    lifecycle {
      delete_after = var.backup_retention_days
    }

    dynamic "copy_action" {
      for_each = var.enable_cross_region_copy ? [1] : []
      content {
        destination_vault_arn = aws_backup_vault.dr[0].arn
        lifecycle {
          delete_after = var.dr_copy_retention_days
        }
      }
    }

    recovery_point_tags = merge(var.tags, { BackupRule = "daily" })
  }

  rule {
    rule_name         = "weekly"
    target_vault_name = aws_backup_vault.primary.name
    schedule          = var.weekly_schedule
    start_window      = 60
    completion_window = 720

    lifecycle {
      delete_after = var.weekly_retention_days
    }

    recovery_point_tags = merge(var.tags, { BackupRule = "weekly" })
  }

  tags = var.tags
}

data "aws_iam_policy_document" "assume" {
  statement {
    actions = ["sts:AssumeRole"]
    principals {
      type        = "Service"
      identifiers = ["backup.amazonaws.com"]
    }
  }
}

resource "aws_iam_role" "this" {
  name_prefix        = "${var.name}-backup-"
  assume_role_policy = data.aws_iam_policy_document.assume.json
  tags               = var.tags
}

resource "aws_iam_role_policy_attachment" "backup" {
  role       = aws_iam_role.this.name
  policy_arn = "arn:aws:iam::aws:policy/service-role/AWSBackupServiceRolePolicyForBackup"
}

resource "aws_iam_role_policy_attachment" "restore" {
  role       = aws_iam_role.this.name
  policy_arn = "arn:aws:iam::aws:policy/service-role/AWSBackupServiceRolePolicyForRestores"
}

resource "aws_backup_selection" "this" {
  name         = "${var.name}-state"
  plan_id      = aws_backup_plan.this.id
  iam_role_arn = aws_iam_role.this.arn
  resources    = var.resource_arns
}

resource "aws_backup_vault_notifications" "primary" {
  backup_vault_name = aws_backup_vault.primary.name
  sns_topic_arn     = var.notification_topic_arn
  backup_vault_events = [
    "BACKUP_JOB_FAILED",
    "BACKUP_JOB_EXPIRED",
    "COPY_JOB_FAILED",
    "RESTORE_JOB_COMPLETED",
    "RESTORE_JOB_FAILED",
    "S3_BACKUP_OBJECT_FAILED",
  ]
}
