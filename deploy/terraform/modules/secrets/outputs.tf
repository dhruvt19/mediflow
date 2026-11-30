output "owner_password" {
  description = "Generated schema-owner password (passed to the database module)."
  value       = random_password.owner.result
  sensitive   = true
}

output "secret_arns" {
  description = "Map of secret name to ARN, generated and operator-managed."
  value = merge(
    { for key, secret in aws_secretsmanager_secret.generated : key => secret.arn },
    { for key, secret in aws_secretsmanager_secret.operator_managed : key => secret.arn },
  )
}
