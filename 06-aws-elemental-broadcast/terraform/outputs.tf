output "channel_id" {
  value = aws_medialive_channel.broadcast.id
}

output "input_id" {
  value = aws_cloudformation_stack.input.outputs["InputId"]
}

output "bucket" {
  value = aws_s3_bucket.recordings.id
}