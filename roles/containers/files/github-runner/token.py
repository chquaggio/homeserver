"""Keep a fresh registration token for the CI runner in /tokens/token.

The token with the repository's Administration permission lives only in this container. The
runner reads the registration token, which can register a runner and nothing else, so the
code of a CI job, which can be root in the runner's container, never holds an
administrator's credential. A registration token lasts an hour; this renews it every 50
minutes. A failed request ends the process, and Docker restarts it.
"""

import json
import os
import time
import urllib.request
from pathlib import Path

REPO = os.environ["RUNNER_REPO"]
PAT = os.environ["GITHUB_PAT"]
TOKEN = Path("/tokens/token")

while True:
    request = urllib.request.Request(
        f"https://api.github.com/repos/{REPO}/actions/runners/registration-token",
        method="POST",
        headers={
            "Authorization": f"Bearer {PAT}",
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
        },
    )
    with urllib.request.urlopen(request, timeout=30) as response:
        token = json.load(response)["token"]
    partial = TOKEN.with_suffix(".tmp")
    partial.write_text(token)
    partial.replace(TOKEN)
    print("registration token renewed", flush=True)
    time.sleep(50 * 60)
