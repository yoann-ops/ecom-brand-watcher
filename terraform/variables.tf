variable "region" {
  type        = string
  default     = "eu-west-3"
  description = "AWS region where resources will live."
}

variable "project_name" {
  type        = string
  default     = "site-brand-monitor"
  description = "Used as a name prefix for all created resources."
}

variable "alert_email" {
  type        = string
  description = "Email address that will receive the alerts. You will need to confirm the SNS subscription via a link emailed to this address after the first deploy."
}

variable "site_url" {
  type        = string
  default     = "https://www.example-site.com/brands/your-brand"
  description = "Page to monitor."
}

variable "site_base" {
  type        = string
  default     = "https://www.example-site.com"
  description = "Base URL of the site (scheme + host), used to build product links."
}

variable "schedule_expression" {
  type        = string
  default     = "rate(4 hours)"
  description = "EventBridge schedule expression. Examples: 'rate(4 hours)', 'rate(1 hour)', 'cron(0 7,11,15,19,23 * * ? *)'."
}

variable "search_app_id" {
  type        = string
  description = "Search API application ID. Visible dans l'onglet Réseau du navigateur sur la page cible."
}

variable "search_api_key" {
  type        = string
  sensitive   = true
  description = "Search API key. Visible dans l'onglet Réseau du navigateur sur la page cible."
}

variable "lambda_memory_mb" {
  type        = number
  default     = 256
  description = "Memory allocated to the Lambda."
}

variable "lambda_timeout_s" {
  type        = number
  default     = 60
  description = "Lambda timeout in seconds. Crawling ~10 pages takes ~20s, 60 gives safe headroom."
}
