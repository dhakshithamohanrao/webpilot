"""Checks a running Grafana: the dashboard is there and every number in it finds data.

Used in CI after a run with OTEL_EXPORTER_OTLP_ENDPOINT set.
"""

from __future__ import annotations

import json
import sys
import time
from pathlib import Path
from typing import Any
from urllib.parse import quote
from urllib.request import Request, urlopen

DASHBOARD = Path(__file__).parents[1] / "infra" / "monitoring" / "webpilot.json"


def get(path: str) -> Any:
    request = Request(f"http://localhost:3001{path}")
    request.add_header("Authorization", "Basic YWRtaW46YWRtaW4=")  # the image's default login
    with urlopen(request, timeout=10) as answer:  # noqa: S310
        return json.load(answer)


def main() -> int:
    title = get("/api/dashboards/uid/webpilot")["dashboard"]["title"]
    print(f"dashboard: {title}")
    names = {
        "webpilot_runs_total",
        "webpilot_cost_USD_total",
        "webpilot_step_duration_seconds_bucket",
    }
    text = DASHBOARD.read_text(encoding="utf-8")
    if not all(name in text for name in names):
        print("the dashboard uses other names than this check")
        return 1
    for _ in range(30):
        missing = {
            name
            for name in names
            if not get(f"/api/datasources/proxy/uid/prometheus/api/v1/query?query={quote(name)}")[
                "data"
            ]["result"]
        }
        if not missing:
            print("all numbers arrive")
            return 0
        time.sleep(3)
    print(f"no data for: {', '.join(sorted(missing))}")
    return 1


if __name__ == "__main__":
    sys.exit(main())
