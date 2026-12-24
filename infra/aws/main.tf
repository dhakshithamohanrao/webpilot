# The public demo: one small machine that is switched off outside demo hours.
# Why not Fargate, a load balancer and a managed database: docs/adr/ADR-006-web-page-and-hosting.md

data "aws_caller_identity" "me" {}

data "aws_ssm_parameter" "system" {
  name = "/aws/service/ami-amazon-linux-latest/al2023-ami-kernel-default-arm64"
}

# --- Network: open for the web, closed for everything else ---------------------------------

resource "aws_vpc" "demo" {
  cidr_block = "10.20.0.0/24"
}

resource "aws_subnet" "demo" {
  vpc_id     = aws_vpc.demo.id
  cidr_block = "10.20.0.0/26"
}

resource "aws_internet_gateway" "demo" {
  vpc_id = aws_vpc.demo.id
}

resource "aws_route_table" "demo" {
  vpc_id = aws_vpc.demo.id
  route {
    cidr_block = "0.0.0.0/0"
    gateway_id = aws_internet_gateway.demo.id
  }
}

resource "aws_route_table_association" "demo" {
  subnet_id      = aws_subnet.demo.id
  route_table_id = aws_route_table.demo.id
}

resource "aws_security_group" "demo" {
  name        = "webpilot-demo"
  description = "Web traffic only. Administration goes through AWS Systems Manager."
  vpc_id      = aws_vpc.demo.id
}

resource "aws_vpc_security_group_ingress_rule" "web" {
  for_each          = toset(["80", "443"]) # 80 only redirects and proves the domain
  security_group_id = aws_security_group.demo.id
  cidr_ipv4         = "0.0.0.0/0"
  ip_protocol       = "tcp"
  from_port         = tonumber(each.key)
  to_port           = tonumber(each.key)
}

resource "aws_vpc_security_group_egress_rule" "all" {
  security_group_id = aws_security_group.demo.id
  cidr_ipv4         = "0.0.0.0/0"
  ip_protocol       = "-1"
}

# --- The machine -----------------------------------------------------------------------------

data "aws_iam_policy_document" "machine_trust" {
  statement {
    actions = ["sts:AssumeRole"]
    principals {
      type        = "Service"
      identifiers = ["ec2.amazonaws.com"]
    }
  }
}

data "aws_iam_policy_document" "read_key" {
  statement {
    actions   = ["ssm:GetParameter"]
    resources = ["arn:aws:ssm:eu-central-1:${data.aws_caller_identity.me.account_id}:parameter/webpilot/gemini-api-key"]
  }
}

resource "aws_iam_role" "machine" {
  name               = "webpilot-demo"
  assume_role_policy = data.aws_iam_policy_document.machine_trust.json
}

resource "aws_iam_role_policy" "read_key" {
  name   = "read-key"
  role   = aws_iam_role.machine.id
  policy = data.aws_iam_policy_document.read_key.json
}

resource "aws_iam_role_policy_attachment" "administration" {
  role       = aws_iam_role.machine.name
  policy_arn = "arn:aws:iam::aws:policy/AmazonSSMManagedInstanceCore"
}

resource "aws_iam_instance_profile" "machine" {
  name = "webpilot-demo"
  role = aws_iam_role.machine.name
}

resource "aws_instance" "demo" {
  ami                    = data.aws_ssm_parameter.system.insecure_value
  instance_type          = "t4g.medium"
  subnet_id              = aws_subnet.demo.id
  vpc_security_group_ids = [aws_security_group.demo.id]
  iam_instance_profile   = aws_iam_instance_profile.machine.name

  user_data_replace_on_change = true
  user_data = templatefile("${path.module}/machine.sh.tftpl", {
    domain      = var.domain
    image       = var.image
    usd_per_day = var.usd_per_day
  })

  metadata_options {
    http_tokens                 = "required"
    http_put_response_hop_limit = 1 # the containers cannot reach the machine's credentials
  }
  credit_specification {
    cpu_credits = "standard" # slower under load instead of more expensive
  }
  root_block_device {
    volume_type = "gp3"
    volume_size = 20
    encrypted   = true
  }
  tags = { Name = "webpilot-demo" }
  lifecycle {
    ignore_changes = [ami] # a newer system image must not replace the machine by surprise
  }
}

resource "aws_eip" "demo" {
  instance   = aws_instance.demo.id
  depends_on = [aws_internet_gateway.demo]
}

# --- Cost: demo hours and an alarm --------------------------------------------------------------

data "aws_iam_policy_document" "clock_trust" {
  statement {
    actions = ["sts:AssumeRole"]
    principals {
      type        = "Service"
      identifiers = ["scheduler.amazonaws.com"]
    }
  }
}

data "aws_iam_policy_document" "clock" {
  statement {
    actions   = ["ec2:StartInstances", "ec2:StopInstances"]
    resources = [aws_instance.demo.arn]
  }
}

resource "aws_iam_role" "clock" {
  name               = "webpilot-demo-hours"
  assume_role_policy = data.aws_iam_policy_document.clock_trust.json
}

resource "aws_iam_role_policy" "clock" {
  name   = "start-and-stop"
  role   = aws_iam_role.clock.id
  policy = data.aws_iam_policy_document.clock.json
}

resource "aws_scheduler_schedule" "hours" {
  for_each                     = { start = var.start, stop = var.stop }
  name                         = "webpilot-demo-${each.key}"
  schedule_expression          = each.value
  schedule_expression_timezone = "Europe/Berlin"
  flexible_time_window {
    mode = "OFF"
  }
  target {
    arn      = "arn:aws:scheduler:::aws-sdk:ec2:${each.key}Instances"
    role_arn = aws_iam_role.clock.arn
    input    = jsonencode({ InstanceIds = [aws_instance.demo.id] })
  }
}

resource "aws_budgets_budget" "month" {
  name         = "webpilot"
  budget_type  = "COST"
  limit_amount = tostring(var.budget_usd)
  limit_unit   = "USD"
  time_unit    = "MONTHLY"
  notification {
    comparison_operator        = "GREATER_THAN"
    threshold                  = 100
    threshold_type             = "PERCENTAGE"
    notification_type          = "FORECASTED"
    subscriber_email_addresses = [var.alarm_email]
  }
}

output "address" {
  description = "Create a DNS entry of type A for the domain with this address."
  value       = aws_eip.demo.public_ip
}

output "machine" {
  value = aws_instance.demo.id
}
