variable "domain" {
  description = "Address of the demo, such as demo.example.org. Its DNS entry has to point to the output `address`."
  type        = string
}

variable "alarm_email" {
  description = "Gets a mail when the month is going to cost more than `budget_usd`."
  type        = string
}

variable "budget_usd" {
  type    = number
  default = 20
}

variable "image" {
  description = "Built by the workflow `Demo image`."
  type        = string
  default     = "ghcr.io/dhakshithamohanrao/webpilot:latest"
}

variable "usd_per_day" {
  description = "Most that visitors may spend on the AI model per day."
  type        = number
  default     = 1
}

variable "start" {
  description = "When the machine starts, as a cron expression in German time."
  type        = string
  default     = "cron(0 9 ? * MON-FRI *)"
}

variable "stop" {
  type    = string
  default = "cron(0 18 ? * MON-FRI *)"
}
