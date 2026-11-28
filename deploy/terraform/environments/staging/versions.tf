terraform {
  required_version = ">= 1.6.0"

  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = ">= 5.80.0, < 6.0.0"
    }
    random = {
      source  = "hashicorp/random"
      version = ">= 3.6.0, < 4.0.0"
    }
  }

  # Partial configuration: supply bucket, key, region, kms_key_id and the
  # lock settings with `terraform init -backend-config=backend.hcl`
  # (see backend.hcl.example). State holds generated secrets: the bucket must
  # be KMS-encrypted, versioned and readable only by the deployment role.
  backend "s3" {}
}

provider "aws" {
  region = var.region

  default_tags {
    tags = local.tags
  }
}

# Disaster-recovery region for backup copies (ap-south-2, Hyderabad).
provider "aws" {
  alias  = "dr"
  region = var.dr_region

  default_tags {
    tags = local.tags
  }
}
