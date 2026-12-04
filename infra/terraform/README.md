# MoneyMirror AWS Infrastructure (Terraform)

Provisions a production-ready AWS architecture for MoneyMirror:
- **Edge & Static Frontend**: Amazon CloudFront (HTTPS) routing `/` to a private Amazon S3 bucket (`index.html` via Origin Access Control) and `/api/*`, `/health`, `/docs*` to the ALB.
- **Networking**: VPC across 2 AZs with public subnets (ALB + NAT Gateway) and private subnets (ECS Fargate, RDS, ElastiCache).
- **Compute**: ECS Fargate service behind an Application Load Balancer (`/health` check on port 8000) with CPU target-tracking auto-scaling.
- **Database**: Amazon RDS PostgreSQL 16 (`pgvector` extension enabled automatically on app startup) in private subnets.
- **Cache & Auth Revocation**: Amazon ElastiCache Redis 7 in private subnets.
- **Secrets**: Auto-generated `MM_SECRET_KEY` and `MM_DATABASE_URL` stored in AWS Secrets Manager and injected into ECS containers.
- **Registry & Monitoring**: Amazon ECR repository, CloudWatch Log Group (`/ecs/moneymirror-prod`), ECS Container Insights, and `/metrics` OpenMetrics/Prometheus endpoint.

## Deploy Steps

1. **Configure variables**:
   ```bash
   cd infra/terraform
   cp terraform.tfvars.example terraform.tfvars
   ```

2. **Initialize & provision ECR + network + data stores first** (so ECR exists before pushing the image):
   ```bash
   terraform init
   terraform plan -out tfplan
   terraform apply tfplan
   ```

3. **Build and push the Docker image to ECR**:
   ```bash
   ECR_URL=$(terraform output -raw ecr_repository_url)
   aws ecr get-login-password --region ap-south-1 | docker login --username AWS --password-stdin "$ECR_URL"
   docker build -t "$ECR_URL:latest" ../..
   docker push "$ECR_URL:latest"
   ```

4. **Force a new ECS deployment** (after pushing the image):
   ```bash
   aws ecs update-service \
     --region ap-south-1 \
     --cluster "$(terraform output -raw ecs_cluster_name)" \
     --service "$(terraform output -raw ecs_service_name)" \
     --force-new-deployment
   ```

5. **Verify**:
   ```bash
   curl "$(terraform output -raw cloudfront_url)/health"
   ```

## Tear Down (Avoid Ongoing AWS Charges)

```bash
terraform destroy
```
