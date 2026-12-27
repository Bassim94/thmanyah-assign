terraform {
  required_version = ">= 1.11"

  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 6.75"
    }
    http = {
      source  = "hashicorp/http"
      version = "~> 3.5"
    }
  }
}

provider "aws" {
  profile = "thmanyah"
  region  = "eu-central-1"

  default_tags {
    tags = {
      Project = "thmanyah-assign"
      Task    = "06-aws-elemental-broadcast"
    }
  }
}