output "data_key_arn" {
  description = "ARN of the data-at-rest key (RDS, EFS, OpenSearch, AWS Backup)."
  value       = aws_kms_key.data.arn
}

output "secrets_key_arn" {
  description = "ARN of the Secrets Manager key."
  value       = aws_kms_key.secrets.arn
}

output "logs_key_arn" {
  description = "ARN of the CloudWatch Logs / SNS key."
  value       = aws_kms_key.logs.arn
}
