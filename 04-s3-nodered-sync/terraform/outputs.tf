output "region" {
  description = "Region of both buckets."
  value       = var.aws_region
}

output "source_bucket" {
  description = "Files placed here are copied."
  value       = aws_s3_bucket.this["source"].bucket
}

output "destination_bucket" {
  description = "Receives the copies."
  value       = aws_s3_bucket.this["destination"].bucket
}

output "role_arn" {
  description = "Role that Node-RED works with. Contains the account ID."
  value       = aws_iam_role.sync.arn
  sensitive   = true
}
