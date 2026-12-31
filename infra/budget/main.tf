# Applied first and on its own: the spending alert exists before anything that can spend,
# and `terraform destroy` on the application leaves it in place.

terraform {
  required_version = ">= 1.10"
  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 6.75"
    }
  }
}

variable "alert_email" {
  description = "Address that receives the spending alerts"
  type        = string
}

variable "monthly_limit_usd" {
  description = "Monthly budget in US dollars"
  type        = number
  default     = 5
}

provider "aws" {
  region = "us-east-1"
}

resource "aws_budgets_budget" "monthly" {
  name         = "triage-docs-monthly"
  budget_type  = "COST"
  time_unit    = "MONTHLY"
  limit_amount = tostring(var.monthly_limit_usd)
  limit_unit   = "USD"

  # Without this the free credits hide the spending: the bill stays at zero and no alert fires.
  cost_types {
    include_credit = false
    include_refund = false
  }

  notification {
    notification_type          = "ACTUAL"
    comparison_operator        = "GREATER_THAN"
    threshold                  = 20
    threshold_type             = "PERCENTAGE"
    subscriber_email_addresses = [var.alert_email]
  }

  notification {
    notification_type          = "ACTUAL"
    comparison_operator        = "GREATER_THAN"
    threshold                  = 80
    threshold_type             = "PERCENTAGE"
    subscriber_email_addresses = [var.alert_email]
  }

  notification {
    notification_type          = "FORECASTED"
    comparison_operator        = "GREATER_THAN"
    threshold                  = 100
    threshold_type             = "PERCENTAGE"
    subscriber_email_addresses = [var.alert_email]
  }
}
