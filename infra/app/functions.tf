data "archive_file" "code" {
  type        = "zip"
  source_dir  = "${path.module}/../../src"
  output_path = "${path.module}/build/triage.zip"
  excludes    = ["**/__pycache__/**"]
}

data "aws_iam_policy_document" "assume_lambda" {
  statement {
    actions = ["sts:AssumeRole"]

    principals {
      type        = "Service"
      identifiers = ["lambda.amazonaws.com"]
    }
  }
}

locals {
  powertools_layer = "arn:aws:lambda:${var.region}:017000801446:layer:AWSLambdaPowertoolsPythonV3-python313-arm64:${var.powertools_layer_version}"
  bedrock_model    = "anthropic.claude-haiku-5-5"
}

# Created here, not by Lambda on first use, so the retention is set and destroy removes them.
resource "aws_cloudwatch_log_group" "consumer" {
  name              = "/aws/lambda/${var.name}-consumer"
  retention_in_days = 7
}

resource "aws_cloudwatch_log_group" "api" {
  name              = "/aws/lambda/${var.name}-api"
  retention_in_days = 7
}

# --- consumer: queue -> table -------------------------------------------------------------------

resource "aws_iam_role" "consumer" {
  name               = "${var.name}-consumer"
  assume_role_policy = data.aws_iam_policy_document.assume_lambda.json
}

data "aws_iam_policy_document" "consumer" {
  statement {
    sid       = "ReadUploads"
    actions   = ["s3:GetObject"]
    resources = ["${aws_s3_bucket.incoming.arn}/incoming/*"]
  }

  statement {
    sid       = "ConsumeQueue"
    actions   = ["sqs:ReceiveMessage", "sqs:DeleteMessage", "sqs:GetQueueAttributes"]
    resources = [aws_sqs_queue.documents.arn]
  }

  statement {
    sid       = "StoreResult"
    actions   = ["dynamodb:GetItem", "dynamodb:PutItem"]
    resources = [aws_dynamodb_table.documents.arn]
  }

  statement {
    sid       = "WriteLogs"
    actions   = ["logs:CreateLogStream", "logs:PutLogEvents"]
    resources = ["${aws_cloudwatch_log_group.consumer.arn}:*"]
  }

  # The global inference profile routes to the model in any region, so both ARNs are needed.
  dynamic "statement" {
    for_each = var.extractor == "bedrock" ? [1] : []

    content {
      sid     = "CallModel"
      actions = ["bedrock:InvokeModel"]
      resources = [
        "arn:aws:bedrock:${var.region}:${local.account_id}:inference-profile/global.${local.bedrock_model}",
        "arn:aws:bedrock:*::foundation-model/${local.bedrock_model}",
      ]
    }
  }
}

resource "aws_iam_role_policy" "consumer" {
  name   = "consumer"
  role   = aws_iam_role.consumer.id
  policy = data.aws_iam_policy_document.consumer.json
}

resource "aws_lambda_function" "consumer" {
  function_name    = "${var.name}-consumer"
  role             = aws_iam_role.consumer.arn
  handler          = "triage.consumer.handler"
  runtime          = "python3.13"
  architectures    = ["arm64"]
  memory_size      = 256
  timeout          = 30
  filename         = data.archive_file.code.output_path
  source_code_hash = data.archive_file.code.output_base64sha256
  layers           = [local.powertools_layer]

  environment {
    variables = {
      TABLE_NAME       = aws_dynamodb_table.documents.name
      EXTRACTOR        = var.extractor
      BEDROCK_MODEL_ID = "global.${local.bedrock_model}"
    }
  }

  depends_on = [aws_cloudwatch_log_group.consumer, aws_iam_role_policy.consumer]
}

resource "aws_lambda_event_source_mapping" "documents" {
  event_source_arn = aws_sqs_queue.documents.arn
  function_name    = aws_lambda_function.consumer.arn
  # A model call takes seconds, not milliseconds: ten in a row would not fit in the timeout.
  batch_size = var.extractor == "bedrock" ? 1 : 10

  # Only the messages that failed go back to the queue, not the whole batch.
  function_response_types = ["ReportBatchItemFailures"]

  # Ceiling on parallel runs, so a flood of files becomes a longer queue, not a bigger bill.
  scaling_config {
    maximum_concurrency = 2
  }
}

# --- api: table -> HTTP -------------------------------------------------------------------------

resource "aws_iam_role" "api" {
  name               = "${var.name}-api"
  assume_role_policy = data.aws_iam_policy_document.assume_lambda.json
}

data "aws_iam_policy_document" "api" {
  statement {
    sid       = "ReadTable"
    actions   = ["dynamodb:GetItem"]
    resources = [aws_dynamodb_table.documents.arn]
  }

  statement {
    sid       = "QueryIndex"
    actions   = ["dynamodb:Query"]
    resources = ["${aws_dynamodb_table.documents.arn}/index/*"]
  }

  statement {
    sid       = "WriteLogs"
    actions   = ["logs:CreateLogStream", "logs:PutLogEvents"]
    resources = ["${aws_cloudwatch_log_group.api.arn}:*"]
  }
}

resource "aws_iam_role_policy" "api" {
  name   = "api"
  role   = aws_iam_role.api.id
  policy = data.aws_iam_policy_document.api.json
}

resource "aws_lambda_function" "api" {
  function_name    = "${var.name}-api"
  role             = aws_iam_role.api.arn
  handler          = "triage.api.handler"
  runtime          = "python3.13"
  architectures    = ["arm64"]
  memory_size      = 256
  timeout          = 10
  filename         = data.archive_file.code.output_path
  source_code_hash = data.archive_file.code.output_base64sha256
  layers           = [local.powertools_layer]

  environment {
    variables = {
      TABLE_NAME = aws_dynamodb_table.documents.name
    }
  }

  depends_on = [aws_cloudwatch_log_group.api, aws_iam_role_policy.api]
}
