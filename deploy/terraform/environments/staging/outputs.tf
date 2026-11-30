output "public_url" {
  description = "Application URL (point DNS for domain_name at alb_dns_name)."
  value       = "https://${var.domain_name}"
}

output "alb_dns_name" {
  description = "DNS name of the ALB for the CNAME / alias record."
  value       = module.alb.dns_name
}

output "certificate_validation_records" {
  description = "DNS records that validate the ACM certificate (create them when route53_zone_id is null)."
  value       = module.alb.certificate_validation_records
}

output "ecr_repository_urls" {
  description = "Where to push the api and frontend images."
  value       = { for key, repository in aws_ecr_repository.this : key => repository.repository_url }
}

output "ecs_cluster_name" {
  description = "ECS cluster name."
  value       = module.cluster.cluster_name
}

output "migrate_task_definition_arn" {
  description = "Run this once per release, before updating the api service (see PRODUCTION_DEPLOYMENT.md)."
  value       = module.migrate.task_definition_arn
}

output "migrate_network" {
  description = "Subnets and security group for `aws ecs run-task` of the migrate task."
  value = {
    subnets         = module.network.app_subnet_ids
    security_groups = [module.migrate.security_group_id]
  }
}

output "database_address" {
  description = "RDS endpoint host (TLS required)."
  value       = module.database.address
}

output "secret_arns" {
  description = "Secrets Manager ARNs; operator-managed ones must be filled before the API starts."
  value       = module.secrets.secret_arns
}

output "cognito_issuer_url" {
  description = "OIDC issuer of the user pool (not yet consumed by the application)."
  value       = module.cognito.issuer_url
}

output "cognito_bff_client_id" {
  description = "OIDC client ID for the BFF (not yet consumed by the application)."
  value       = module.cognito.bff_client_id
}

output "alarm_topic_arn" {
  description = "SNS topic for alarms; subscribe the on-call integration here."
  value       = module.observability.alarm_topic_arn
}

output "dashboard_name" {
  description = "CloudWatch dashboard."
  value       = module.observability.dashboard_name
}

output "backup_vaults" {
  description = "Primary and DR backup vault ARNs."
  value = {
    primary = module.backup.primary_vault_arn
    dr      = module.backup.dr_vault_arn
  }
}
