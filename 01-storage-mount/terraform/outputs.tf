output "windows_instance_id" {
  value = aws_instance.windows.id
}

output "linux_instance_id" {
  value = aws_instance.linux.id
}

output "region" {
  value = var.aws_region
}
