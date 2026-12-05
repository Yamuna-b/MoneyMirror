variable "project_name" {
  description = "Resource name prefix"
  type        = string
  default     = "moneymirror"
}

variable "environment" {
  description = "Deployment environment (dev, staging, prod)"
  type        = string
  default     = "prod"
}

variable "aws_region" {
  description = "AWS region to deploy into"
  type        = string
  default     = "ap-south-1"
}

variable "vpc_cidr" {
  description = "CIDR block for the VPC"
  type        = string
  default     = "10.20.0.0/16"
}

variable "db_name" {
  description = "PostgreSQL database name"
  type        = string
  default     = "moneymirror"
}

variable "db_username" {
  description = "PostgreSQL master username"
  type        = string
  default     = "moneymirror"
}

variable "db_instance_class" {
  description = "RDS PostgreSQL instance class (supports pgvector on PG 16)"
  type        = string
  default     = "db.t4g.micro"
}

variable "db_allocated_storage" {
  description = "Initial RDS storage in GB"
  type        = number
  default     = 20
}

variable "redis_node_type" {
  description = "ElastiCache Redis node type"
  type        = string
  default     = "cache.t4g.micro"
}

variable "container_port" {
  description = "Port exposed by the MoneyMirror FastAPI container"
  type        = number
  default     = 8000
}

variable "container_cpu" {
  description = "Fargate task CPU units (256 = 0.25 vCPU, 512 = 0.5 vCPU)"
  type        = number
  default     = 512
}

variable "container_memory" {
  description = "Fargate task memory in MiB"
  type        = number
  default     = 1024
}

variable "desired_count" {
  description = "Number of ECS Fargate tasks to run"
  type        = number
  default     = 1
}

variable "image_tag" {
  description = "Docker image tag pushed to ECR"
  type        = string
  default     = "latest"
}

variable "cors_origins" {
  description = "Comma-separated CORS origins (leave empty to allow ALB DNS automatically)"
  type        = string
  default     = ""
}

variable "llm_api_key" {
  description = "Optional OpenAI-compatible API key for pgvector explainer synthesis"
  type        = string
  default     = ""
  sensitive   = true
}

variable "single_nat_gateway" {
  description = "Use one NAT gateway to save cost in dev/portfolio deployments"
  type        = bool
  default     = true
}

variable "enable_cloudfront" {
  description = "Provision CloudFront distribution (requires AWS account verification for new accounts)"
  type        = bool
  default     = false
}
