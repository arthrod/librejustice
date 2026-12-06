"""Verify native hybrid search from the stable edge before switching generations."""
import json
import subprocess
import sys
import time


def wait_for_search(fetch, attempts=12, sleep=time.sleep):
    for attempt in range(attempts):
        try:
            response = json.loads(fetch())
            if isinstance(response, dict) and isinstance(response.get("hits"), list):
                return
            raise ValueError("expected a native search result")
        except (ValueError, RuntimeError, subprocess.SubprocessError) as error:
            if attempt + 1 == attempts:
                raise RuntimeError("candidate law search unavailable") from error
            sleep(2)


def probe(command, alias):
    url = f"http://{alias}:8300/internal/search-textes?query=vigencia"
    wait_for_search(lambda: subprocess.check_output([*command, "wget", "-T", "12", "-qO-", url], timeout=15))


if __name__ == "__main__":
    probe(sys.argv[2:], sys.argv[1])
