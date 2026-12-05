output "cloudfront_url" {
  description = "Primary HTTPS URL via CloudFront (empty when enable_cloudfront = false)"
  value       = var.enable_cloudfront ? "https://${aws_cloudfront_distribution.main[0].domain_name}" : ""
}

output "cloudfront_distribution_id" {
  description = "CloudFront distribution ID for cache invalidation (empty when enable_cloudfront = false)"
  value       = var.enable_cloudfront ? aws_cloudfront_distribution.main[0].id : ""
}

output "frontend_bucket_name" {
  description = "S3 bucket name hosting the static frontend"
  value       = aws_s3_bucket.frontend.id
}

output "app_url" {
  description = "Direct ALB URL of MoneyMirror backend"
  value       = "http://${aws_lb.main.dns_name}"
}

output "ecr_repository_url" {
  description = "ECR repository URL for pushing MoneyMirror Docker images"
  value       = aws_ecr_repository.app.repository_url
}

output "ecs_cluster_name" {
  description = "ECS Fargate cluster name"
  value       = aws_ecs_cluster.main.name
}

output "ecs_service_name" {
  description = "ECS Fargate service name"
  value       = aws_ecs_service.app.name
}

output "rds_endpoint" {
  description = "RDS PostgreSQL 16 endpoint (pgvector supported)"
  value       = aws_db_instance.postgres.endpoint
}

output "redis_endpoint" {
  description = "ElastiCache Redis primary node endpoint"
  value       = "${aws_elasticache_cluster.redis.cache_nodes[0].address}:${aws_elasticache_cluster.redis.cache_nodes[0].port}"
}
