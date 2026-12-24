# ADR-006: A web page that waits for you, and one small machine to host it

Status: accepted, 2026-12-24. The hosting files are written and checked, but nothing is hosted.

## Context

The terminal is a poor place to watch an agent and to decide about an approval. A web page is better, but it can start runs that cost money, and it shows personal data. The plan was to host it on AWS with ECS Fargate, a load balancer, a managed Postgres database and S3, for at most about 20 EUR a month.

## Decision

1. **The service starts runs only on the practice websites.** There is no field for an address, so nobody can point it at a real website.
2. **A run belongs to the browser tab that started it.** Starting a run returns a random token. Watching live, approving and stopping need it. Everybody else only sees the masked record.
3. **No answer means no.** A question that stays open for 10 minutes ends the run and nothing is sent.
4. **One run at a time,** because each needs its own browser and about 500 MB of memory. A public demo also allows 5 starts per hour and visitor, only the ready-made goals, and 1 USD per day for the AI model. The budget counts the most that a run may cost before it starts.
5. **The built page is part of the repository,** so starting it needs no Node. CI fails if it does not match its source.
6. **Hosting: one small machine instead of Fargate.** A load balancer, a managed database and containers that are always on would cost more than the budget even without visitors. One `t4g.medium` with Docker, Caddy for https and SQLite on its disk is enough for one run at a time. It is switched off outside demo hours, and a mail warns before the month gets too expensive.
7. **Nothing goes online by itself.** The image is built only when somebody starts the workflow by hand, and `terraform apply` is typed by a person.

## Consequences

- The runs on the machine's disk are lost with the machine. For a demo with made-up people that is fine.
- The limits per visitor live in memory, so a restart resets them. The cost of today is read from the audit log and survives.
- A busy demo makes the next visitor wait.
- For real users this design would need logins, a database with backups and more than one machine.
