"""Does what the web page does, without a browser: start a form, approve it, wait for the end."""

from __future__ import annotations

import argparse
import json
import sys
import time
from typing import Any
from urllib.error import URLError
from urllib.request import Request, urlopen

from websockets.sync.client import connect


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--task", default="kfz_06")
    parser.add_argument("--port", type=int, default=8800)
    args = parser.parse_args()
    server = f"localhost:{args.port}"

    def post(path: str, body: dict[str, str], token: str = "") -> Any:
        headers = {"Content-Type": "application/json", "X-Run-Token": token}
        request = Request(f"http://{server}{path}", json.dumps(body).encode(), headers)
        with urlopen(request, timeout=30) as answer:  # noqa: S310
            return json.load(answer)

    for attempt in range(60):
        try:
            run = post("/runs", {"task": args.task})
            break
        except (URLError, ConnectionError):
            if attempt == 59:
                raise
            time.sleep(1)
    with connect(f"ws://{server}/runs/{run['id']}/stream", max_size=None) as socket:
        socket.send(run["token"])
        for message in socket:
            event = json.loads(message)
            if event["type"] == "step":
                print(f"{event['number']:>3} {event['kind']} {event['target']}", flush=True)
            if event["type"] == "approval":
                print(f"--- approving: {event['request']['target']}")
                body = {"question_id": event["question_id"]}
                post(f"/runs/{run['id']}/approve", body, run["token"])
            if event["type"] == "done":
                print(f"{event['status']}: {event['message']}")
                return 0 if event.get("record_right") else 1
    return 1


if __name__ == "__main__":
    sys.exit(main())
