locals {
  buckets = toset(["source", "destination"])
}

data "aws_caller_identity" "current" {}

# Bucket names are shared by all AWS customers, so a random part is added.
resource "random_id" "suffix" {
  byte_length = 4
}

resource "aws_s3_bucket" "this" {
  for_each = local.buckets

  bucket = "thmanyah-sync-${each.key}-${random_id.suffix.hex}"
  # Lets "terraform destroy" delete the test files together with the bucket.
  force_destroy = true
}

resource "aws_s3_bucket_public_access_block" "this" {
  for_each = local.buckets

  bucket                  = aws_s3_bucket.this[each.key].id
  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}

data "aws_iam_policy_document" "https_only" {
  for_each = local.buckets

  statement {
    effect    = "Deny"
    actions   = ["s3:*"]
    resources = [aws_s3_bucket.this[each.key].arn, "${aws_s3_bucket.this[each.key].arn}/*"]

    principals {
      type        = "*"
      identifiers = ["*"]
    }

    condition {
      test     = "Bool"
      variable = "aws:SecureTransport"
      values   = ["false"]
    }
  }
}

resource "aws_s3_bucket_policy" "https_only" {
  for_each = local.buckets

  bucket     = aws_s3_bucket.this[each.key].id
  policy     = data.aws_iam_policy_document.https_only[each.key].json
  depends_on = [aws_s3_bucket_public_access_block.this]
}

# Parts of an unfinished upload are invisible in the console but still billed.
resource "aws_s3_bucket_lifecycle_configuration" "unfinished_uploads" {
  for_each = local.buckets

  bucket = aws_s3_bucket.this[each.key].id

  rule {
    id     = "remove-unfinished-uploads"
    status = "Enabled"
    filter {}

    abort_incomplete_multipart_upload {
      days_after_initiation = 1
    }
  }
}

# Node-RED works with this role. It can read the source and write the
# destination, and nothing else in the account.
data "aws_iam_policy_document" "assume" {
  statement {
    actions = ["sts:AssumeRole"]

    principals {
      type        = "AWS"
      identifiers = [data.aws_caller_identity.current.arn]
    }
  }
}

resource "aws_iam_role" "sync" {
  name               = "thmanyah-s3-sync"
  assume_role_policy = data.aws_iam_policy_document.assume.json
}

data "aws_iam_policy_document" "sync" {
  statement {
    sid       = "ListBuckets"
    actions   = ["s3:ListBucket"]
    resources = [for bucket in aws_s3_bucket.this : bucket.arn]
  }

  statement {
    sid       = "ReadSource"
    actions   = ["s3:GetObject"]
    resources = ["${aws_s3_bucket.this["source"].arn}/*"]
  }

  statement {
    sid       = "WriteDestination"
    actions   = ["s3:GetObject", "s3:PutObject", "s3:DeleteObject", "s3:AbortMultipartUpload"]
    resources = ["${aws_s3_bucket.this["destination"].arn}/*"]
  }

  statement {
    sid       = "FindUnfinishedUploads"
    actions   = ["s3:ListBucketMultipartUploads"]
    resources = [aws_s3_bucket.this["destination"].arn]
  }
}

resource "aws_iam_role_policy" "sync" {
  name   = "copy-between-buckets"
  role   = aws_iam_role.sync.id
  policy = data.aws_iam_policy_document.sync.json
}
