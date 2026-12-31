# The console login of a project-based AWS account is an administrator. Applied once with that login,
# this creates the narrower role that deploys the application.

terraform {
  required_version = ">= 1.10"
  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 6.75"
    }
  }
}

provider "aws" {
  region = "us-east-2"
}

data "aws_caller_identity" "current" {}

data "aws_iam_policy_document" "trust" {
  statement {
    actions = ["sts:AssumeRole"]
    principals {
      type        = "AWS"
      identifiers = [data.aws_caller_identity.current.account_id]
    }
  }
}

# The name stays outside the triage-docs prefix on purpose: the role can edit roles with that prefix,
# and must not be able to edit itself.
resource "aws_iam_role" "deployer" {
  name               = "deployer-triage-docs"
  description        = "Deploys and destroys the document triage, nothing else"
  assume_role_policy = data.aws_iam_policy_document.trust.json
}

resource "aws_iam_role_policy" "deployer" {
  name   = "triage-docs-only"
  role   = aws_iam_role.deployer.name
  policy = file("${path.module}/../deployer-policy.json")
}

output "role_arn" {
  value = aws_iam_role.deployer.arn
}
