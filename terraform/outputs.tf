output "lambda_function_name" {
  value       = aws_lambda_function.monitor.function_name
  description = "Use this name to invoke the Lambda manually for testing."
}

output "sns_topic_arn" {
  value       = aws_sns_topic.alerts.arn
  description = "SNS topic ARN. The email subscription is created automatically — confirm via the link in the email AWS sends to you after the first deploy."
}

output "dynamodb_table" {
  value       = aws_dynamodb_table.state.name
  description = "DynamoDB table that stores seen product ids."
}

output "log_group" {
  value       = aws_cloudwatch_log_group.lambda.name
  description = "CloudWatch log group with Lambda execution logs."
}

output "next_steps" {
  value = <<-EOT

    --------------------------------------------------------------------
    Deployment OK. Next steps:

    1. Open your inbox (${var.alert_email}). Find the email from
       AWS Notifications and click the "Confirm subscription" link.

    2. Trigger a first run manually to populate state without sending
       you an alert:

         aws lambda invoke \
           --function-name ${aws_lambda_function.monitor.function_name} \
           --region ${var.region} \
           /tmp/out.json && cat /tmp/out.json

    3. From now on the Lambda runs on schedule (${var.schedule_expression})
       and emails you only when new items appear.
    --------------------------------------------------------------------
  EOT
}
