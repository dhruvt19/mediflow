output "primary_vault_name" {
  description = "Name of the primary backup vault (CloudWatch BackupVaultName dimension)."
  value       = aws_backup_vault.primary.name
}

output "primary_vault_arn" {
  description = "ARN of the primary backup vault."
  value       = aws_backup_vault.primary.arn
}

output "dr_vault_arn" {
  description = "ARN of the DR-region vault, or null."
  value       = one(aws_backup_vault.dr[*].arn)
}

output "plan_id" {
  description = "ID of the backup plan."
  value       = aws_backup_plan.this.id
}
