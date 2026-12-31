variable "region" {
  description = "AWS region. A project-based account only accepts its own; the deployer policy names it too"
  type        = string
  default     = "us-east-2"
}

variable "name" {
  description = "Prefix of every resource. The deployer policy only allows names starting with triage-docs-"
  type        = string
  default     = "triage-docs"

  validation {
    condition     = var.name == "triage-docs" || startswith(var.name, "triage-docs-")
    error_message = "Use triage-docs or a name starting with triage-docs-, or the deployer policy will refuse it."
  }
}

variable "alert_email" {
  description = "Address that receives the CloudWatch alarms"
  type        = string
}

variable "extractor" {
  description = "rules (free) or bedrock (paid per document)"
  type        = string
  default     = "rules"

  validation {
    condition     = contains(["rules", "bedrock"], var.extractor)
    error_message = "Use rules or bedrock."
  }
}

variable "powertools_layer_version" {
  description = "Version of the public Powertools for AWS Lambda layer (published by AWS)"
  type        = number
  default     = 47
}
