# The bucket that keeps the recording. It is private by default.
resource "aws_s3_bucket" "recordings" {
  bucket_prefix = "thmanyah-broadcast-"
  force_destroy = true # terraform destroy also deletes the recording.
}

# The password of the line between this PC and AWS.
resource "aws_secretsmanager_secret" "passphrase" {
  name_prefix             = "thmanyah-broadcast-"
  recovery_window_in_days = 0
}

resource "aws_secretsmanager_secret_version" "passphrase" {
  secret_id                = aws_secretsmanager_secret.passphrase.id
  secret_string_wo         = file("${path.module}/../secrets/passphrase") # Not saved in the Terraform state.
  secret_string_wo_version = 1
}

data "aws_caller_identity" "me" {}

# In this account, MediaLive may use only this bucket and this password.
resource "aws_iam_role" "medialive" {
  name_prefix = "thmanyah-broadcast-"

  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect    = "Allow"
      Action    = "sts:AssumeRole"
      Principal = { Service = "medialive.amazonaws.com" }
    }]
  })
}

resource "aws_iam_role_policy" "medialive" {
  name = "recording-and-password"
  role = aws_iam_role.medialive.id

  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Effect   = "Allow"
        Action   = ["s3:ListBucket"]
        Resource = aws_s3_bucket.recordings.arn
      },
      {
        Effect   = "Allow"
        Action   = ["s3:PutObject", "s3:GetObject", "s3:DeleteObject"]
        Resource = "${aws_s3_bucket.recordings.arn}/*"
      },
      {
        Effect   = "Allow"
        Action   = ["secretsmanager:GetSecretValue"]
        Resource = aws_secretsmanager_secret.passphrase.arn
      },
      {
        # The preview picture in the AWS console. It goes to a bucket that belongs to AWS.
        Effect    = "Allow"
        Action    = ["s3:PutObject"]
        Resource  = "*"
        Condition = { StringNotEquals = { "s3:ResourceAccount" = data.aws_caller_identity.me.account_id } }
      },
    ]
  })
}
