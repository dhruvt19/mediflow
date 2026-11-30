# ECS cluster for the MediFlow Fargate services (AUD-038), with Container
# Insights (per-service CPU, memory and running-task metrics for the alarms)
# and a private DNS namespace so the BFF reaches the API directly at
# http://api.<namespace>:8000 - the API then sees the frontend task's own
# address as the peer, which is what TRAFFIC_TRUSTED_PROXIES trusts.

resource "aws_ecs_cluster" "this" {
  name = var.name

  setting {
    name  = "containerInsights"
    value = "enabled"
  }

  tags = var.tags
}

resource "aws_ecs_cluster_capacity_providers" "this" {
  cluster_name       = aws_ecs_cluster.this.name
  capacity_providers = ["FARGATE"]

  default_capacity_provider_strategy {
    capacity_provider = "FARGATE"
    weight            = 1
  }
}

resource "aws_service_discovery_private_dns_namespace" "this" {
  name        = var.namespace
  description = "Private service names for ${var.name}"
  vpc         = var.vpc_id
  tags        = var.tags
}
