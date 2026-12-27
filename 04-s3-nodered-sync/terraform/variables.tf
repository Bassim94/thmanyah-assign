variable "aws_profile" {
  description = "AWS CLI profile used to create the resources."
  type        = string
  default     = "thmanyah"
}

variable "aws_region" {
  description = "Region of both buckets."
  type        = string
  default     = "eu-central-1"
}
