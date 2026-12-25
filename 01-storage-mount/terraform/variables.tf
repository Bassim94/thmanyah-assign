variable "aws_profile" {
  description = "AWS CLI profile used for the deployment"
  type        = string
  default     = "thmanyah"
}

variable "aws_region" {
  description = "AWS region"
  type        = string
  default     = "eu-central-1"
}

variable "instance_type" {
  description = "Instance type for both servers"
  type        = string
  default     = "t3.small"
}

variable "share_volume_gb" {
  description = "Size of the Windows data volume behind the share. Small, so the disk-full alert is quick to test."
  type        = number
  default     = 5
}

variable "xfs_volume_gb" {
  description = "Size of the Linux XFS volume. The 1 TB test file is sparse, so it does not need 1 TB of disk."
  type        = number
  default     = 5
}

variable "alert_email" {
  description = "Optional address for alert emails. AWS sends a confirmation link first."
  type        = string
  default     = ""
}
