# Watching how it runs

The web service can report every run, step and question to the AI model through [OpenTelemetry](https://opentelemetry.io/). Goals, page contents and personal data are not included: only the kind of action, the result, the time, the number of tokens and the cost.

## Grafana on your computer

This needs Docker.

```
OTEL_EXPORTER_OTLP_ENDPOINT=http://grafana:4318 docker compose -f docker-compose.web.yml --profile monitoring up --build
```

In PowerShell:

```powershell
$env:OTEL_EXPORTER_OTLP_ENDPOINT = "http://grafana:4318"
docker compose -f docker-compose.web.yml --profile monitoring up --build
```

WebPilot is at http://localhost:8800 and Grafana at http://localhost:3001. The dashboard "WebPilot" shows the share of successful runs, the cost per run and how long the slowest 5% of steps take. Single runs are under *Explore*, *Tempo*.

Without Docker for WebPilot itself, start only Grafana (`docker compose -f docker-compose.web.yml --profile monitoring up grafana`) and set the variable to `http://localhost:4318` before `uv run python -m api`.

CI starts all of this, completes one form and checks that the numbers of the dashboard arrive.

## Langfuse

[Langfuse](https://langfuse.com/) shows the questions to the AI model with their tokens and cost. It accepts the same data. Set these before starting the service:

```
OTEL_EXPORTER_OTLP_TRACES_ENDPOINT=https://cloud.langfuse.com/api/public/otel/v1/traces
OTEL_EXPORTER_OTLP_TRACES_HEADERS=Authorization=Basic%20<base64 of public key:secret key>
```

This has not been tried with a Langfuse account.
