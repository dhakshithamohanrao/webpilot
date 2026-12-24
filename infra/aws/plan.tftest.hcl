# `terraform test` plans everything against a stand-in for AWS: no account, no cost.
mock_provider "aws" {
  mock_data "aws_iam_policy_document" {
    defaults = { json = "{\"Version\":\"2012-10-17\",\"Statement\":[]}" }
  }
}

variables {
  domain      = "demo.example.org"
  alarm_email = "someone@example.org"
}

run "only_the_web_can_reach_the_machine" {
  command = plan
  assert {
    condition     = toset([for rule in aws_vpc_security_group_ingress_rule.web : rule.from_port]) == toset([80, 443])
    error_message = "only ports 80 and 443 may be open"
  }
  assert {
    condition     = aws_instance.demo.metadata_options[0].http_tokens == "required" && aws_instance.demo.metadata_options[0].http_put_response_hop_limit == 1
    error_message = "containers must not reach the credentials of the machine"
  }
  assert {
    condition     = aws_instance.demo.root_block_device[0].encrypted
    error_message = "the disk has to be encrypted"
  }
}

run "it_is_switched_off_at_night_and_watched" {
  command = plan
  assert {
    condition     = endswith(aws_scheduler_schedule.hours["stop"].target[0].arn, "stopInstances")
    error_message = "there is no stop time"
  }
  assert {
    condition     = aws_budgets_budget.month.limit_amount == "20"
    error_message = "there is no cost alarm"
  }
}
