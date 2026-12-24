# Putting the demo online

**Nothing here has been used yet.** The files are checked in CI with a stand-in for AWS, but no machine was ever started with them.

What it creates in Frankfurt: one small machine, a fixed address, a schedule (Monday to Friday, 9 to 18 h German time) and a mail alarm at 20 USD a month. The machine, disk and address should come to roughly 15 USD a month with these hours. That is an estimate from prices found in December 2026, so check the [AWS calculator](https://calculator.aws/) first. The AI model costs extra, at most 1 USD per day.

You need an AWS account, [Terraform](https://developer.hashicorp.com/terraform/install), the AWS command line and a domain.

1. On GitHub, start the workflow *Demo image* under *Actions*, then make the package public.
2. Optional, for runs with AI. Use a key of its own with a spending limit at the provider:

   ```
   aws ssm put-parameter --region eu-central-1 --name /webpilot/gemini-api-key --type SecureString --value YOUR_KEY
   ```

3. Create everything:

   ```
   cd infra/aws
   terraform init
   terraform apply -var domain=demo.example.org -var alarm_email=you@example.org
   ```

4. Create a DNS entry of type A for the domain with the `address` that Terraform prints. Caddy gets the https certificate within a few minutes.

A newer image is loaded each time the machine starts. `terraform destroy` with the same variables deletes everything again and ends the costs. The key from step 2 has to be deleted separately: `aws ssm delete-parameter --region eu-central-1 --name /webpilot/gemini-api-key`.

There is no shell access over the internet. Use *Session Manager* in the AWS console; the logs are in `docker logs web`.
