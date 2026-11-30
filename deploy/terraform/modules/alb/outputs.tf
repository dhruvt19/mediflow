output "dns_name" {
  description = "DNS name of the ALB (target of the public CNAME/alias record)."
  value       = aws_lb.this.dns_name
}

output "zone_id" {
  description = "Route 53 zone of the ALB (for an alias record)."
  value       = aws_lb.this.zone_id
}

output "arn_suffix" {
  description = "ALB ARN suffix (CloudWatch LoadBalancer dimension)."
  value       = aws_lb.this.arn_suffix
}

output "target_group_arn" {
  description = "Frontend target group ARN (ECS service load_balancer block)."
  value       = aws_lb_target_group.frontend.arn
}

output "target_group_arn_suffix" {
  description = "Frontend target group ARN suffix (CloudWatch TargetGroup dimension)."
  value       = aws_lb_target_group.frontend.arn_suffix
}

output "security_group_id" {
  description = "Security group of the ALB (source for the frontend ingress rule)."
  value       = aws_security_group.this.id
}

output "certificate_arn" {
  description = "ARN of the validated ACM certificate."
  value       = aws_acm_certificate_validation.this.certificate_arn
}

output "certificate_validation_records" {
  description = "DNS records to create by hand when route53_zone_id is null."
  value = [
    for option in aws_acm_certificate.this.domain_validation_options : {
      name  = option.resource_record_name
      type  = option.resource_record_type
      value = option.resource_record_value
    }
  ]
}
