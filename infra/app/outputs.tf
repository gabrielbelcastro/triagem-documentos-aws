output "region" {
  value = var.region
}

output "bucket" {
  value = aws_s3_bucket.incoming.bucket
}

output "api_url" {
  value = aws_apigatewayv2_api.documents.api_endpoint
}

output "queue_url" {
  value = aws_sqs_queue.documents.id
}

output "dead_letter_queue_url" {
  value = aws_sqs_queue.dead_letter.id
}
