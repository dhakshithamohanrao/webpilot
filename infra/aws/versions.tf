terraform {
  required_version = ">= 1.10"
  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 6.75"
    }
  }
  # The state stays on the computer that runs Terraform. It holds no secrets, but it is needed
  # to delete everything again, so keep it.
}

provider "aws" {
  region = "eu-central-1"
  default_tags {
    tags = { project = "webpilot" }
  }
}
