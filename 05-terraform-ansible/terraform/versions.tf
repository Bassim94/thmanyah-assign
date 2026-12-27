terraform {
  required_version = ">= 1.11"

  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 6.75"
    }
    local = {
      source  = "hashicorp/local"
      version = "~> 2.9"
    }
  }
}

provider "aws" {
  profile = "thmanyah"
  region  = "eu-central-1"

  default_tags {
    tags = {
      Project = "thmanyah-assign"
      Task    = "05-terraform-ansible"
    }
  }
}