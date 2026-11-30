output "vpc_id" {
  description = "ID of the VPC."
  value       = aws_vpc.this.id
}

output "vpc_cidr_block" {
  description = "IPv4 CIDR of the VPC."
  value       = aws_vpc.this.cidr_block
}

output "public_subnet_ids" {
  description = "Public subnet IDs (ALB)."
  value       = aws_subnet.public[*].id
}

output "app_subnet_ids" {
  description = "Private application subnet IDs (ECS tasks)."
  value       = aws_subnet.app[*].id
}

output "app_subnet_cidrs" {
  description = "CIDRs of the application subnets (trusted proxy ranges for the API)."
  value       = aws_subnet.app[*].cidr_block
}

output "data_subnet_ids" {
  description = "Isolated data subnet IDs (RDS, EFS, OpenSearch)."
  value       = aws_subnet.data[*].id
}

output "flow_log_group_name" {
  description = "CloudWatch log group receiving VPC flow logs."
  value       = aws_cloudwatch_log_group.flow_logs.name
}
