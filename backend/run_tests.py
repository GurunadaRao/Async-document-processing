"""Run the tests, show each result as it happens and keep a log: `uv run python run_tests.py`.

Extra arguments go to pytest, for example `tests/test_push.py` or `-x`. Without any, everything but
the end-to-end tests runs (those need the Auth emulator). Passwords and hosts are masked.

The tests empty their database. It is `TEST_DATABASE_URL` if set, else `vmax_test` beside the
`vmax` database named by `VMAX_DATABASE_URL` in the root `.env`.
"""

import os
import subprocess
import sys
from datetime import datetime
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit

from app.config import Settings

BACKEND = Path(__file__).resolve().parent
LOGS = BACKEND / "test-logs"


def test_database() -> str:
    given = os.environ.get("TEST_DATABASE_URL")
    if given:
        return given
    parts = urlsplit(Settings().vmax_database_url)
    # Only this pair is assumed: guessing any other name could empty a database that matters.
    if parts.path != "/vmax":
        raise SystemExit("Set TEST_DATABASE_URL to a database the tests may empty.")
    return urlunsplit(parts._replace(path="/vmax_test"))


def main(args: list[str]) -> int:
    url = test_database()
    parts = urlsplit(url)
    secrets = [s for s in (parts.password, parts.hostname, parts.username) if s and len(s) > 4]
    env = os.environ | {
        "TEST_DATABASE_URL": url,
        "PYTHONUNBUFFERED": "1",
        "PYTHONIOENCODING": "utf-8",
    }
    command = [sys.executable, "-m", "pytest", "-v", "-ra", "--durations=10"]
    command += args or ["--ignore=tests/e2e"]

    LOGS.mkdir(exist_ok=True)
    log = LOGS / f"{datetime.now():%Y%m%d-%H%M%S}.log"
    with (
        log.open("w", encoding="utf-8") as out,
        subprocess.Popen(
            command,
            cwd=BACKEND,
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            encoding="utf-8",
            errors="replace",
        ) as run,
    ):
        assert run.stdout is not None
        for line in run.stdout:
            for secret in secrets:
                line = line.replace(secret, "***")
            print(line, end="", flush=True)
            out.write(line)
            out.flush()
    print(f"\nLog saved to {log}")
    return run.returncode


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
