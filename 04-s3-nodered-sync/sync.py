#!/usr/bin/env python3
"""Start and operate the S3 copy.

Usage:
    python sync.py up       Start Node-RED, or renew its AWS access
    python sync.py now      Look for new files now instead of waiting a minute
    python sync.py logs     Show the last transfers as a table
    python sync.py down     Stop Node-RED. The buckets are not changed.

Create the buckets first with Terraform. Needs Docker, the AWS CLI and Python 3.9+.
"""

import argparse
import json
import os
import secrets
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent
PROFILE = os.environ.get("AWS_PROFILE", "thmanyah")
URL = "http://127.0.0.1:1880"
ENVIRONMENT = {
    **os.environ,
    # On Windows the AWS CLI cannot print Arabic file names without this.
    "AWS_CLI_OUTPUT_ENCODING": "UTF-8",
    # Without this, every build gives the image a new ID and "up" replaces the container.
    "BUILDX_NO_DEFAULT_ATTESTATIONS": "1",
}
ACCESS_SECONDS = 3600  # The most AWS allows when the sign-in itself is temporary, as with "aws login".


class SyncError(RuntimeError):
    pass


def run(*command, show=False):
    try:
        result = subprocess.run(command, cwd=ROOT, env=ENVIRONMENT, capture_output=not show, text=True,
                                encoding="utf-8", errors="replace")
    except FileNotFoundError:
        raise SyncError(f"The {command[0]} command was not found.") from None
    if result.returncode:
        raise SyncError((result.stderr or "").strip() or f"{command[0]} failed")
    return result.stdout or ""


def compose(*args, **options):
    return run("docker", "compose", *args, **options)


def terraform_outputs():
    outputs = json.loads(run("terraform", f"-chdir={ROOT / 'terraform'}", "output", "-json"))
    if "role_arn" not in outputs:
        raise SyncError("The buckets do not exist yet. Run terraform apply in the terraform folder.")
    return {name: output["value"] for name, output in outputs.items()}


def aws(region, *args):
    text = run("aws", *args, "--profile", PROFILE, "--region", region, "--output", "json")
    return json.loads(text) if text.strip() else {}


def temporary_access(outputs):
    """Keys for the limited role, valid for one hour. A new role can take some seconds to work."""
    for attempt in range(8):
        try:
            return aws(outputs["region"], "sts", "assume-role", "--role-arn", outputs["role_arn"],
                       "--role-session-name", "node-red", "--duration-seconds", str(ACCESS_SECONDS))["Credentials"]
        except SyncError as error:
            if "AccessDenied" not in str(error) or attempt == 7:
                raise
            time.sleep(4)


def write_secret(name, text):
    """Only this user can open the folder. The container reads the file itself."""
    folder = ROOT / "secrets"
    folder.mkdir(mode=0o700, exist_ok=True)
    (folder / name).write_text(text)
    (folder / name).chmod(0o644)


def up():
    outputs = terraform_outputs()
    if not (ROOT / "secrets" / "editor_password").exists():
        write_secret("editor_password", secrets.token_urlsafe(18))
    write_secret("aws_credentials", json.dumps(temporary_access(outputs)))
    (ROOT / ".env").write_text(f"AWS_REGION={outputs['region']}\n"
                               f"SOURCE_BUCKET={outputs['source_bucket']}\n"
                               f"DESTINATION_BUCKET={outputs['destination_bucket']}\n")
    compose("up", "--build", "--detach", show=True)
    wait_until_working()
    print(f"\nReady. Node-RED looks for new files every minute.\n"
          f"  Copy from:  {outputs['source_bucket']}\n"
          f"  Copy to:    {outputs['destination_bucket']}\n"
          f"  Editor:     {URL}  (user: admin, password: in secrets/editor_password)\n"
          f"AWS access lasts 1 hour. Run this command again to renew it. A running copy is not interrupted.")


def trigger():
    urllib.request.urlopen(urllib.request.Request(f"{URL}/sync", method="POST"), timeout=10).close()


def health():
    try:
        with urllib.request.urlopen(f"{URL}/health", timeout=10) as response:
            return json.load(response)
    except urllib.error.HTTPError as error:
        return json.load(error)


def wait_until_working(limit=90):
    """Wait until Node-RED has read both buckets with the access it has now."""
    started, problem = time.monotonic(), "Node-RED did not start"
    while time.monotonic() - started < limit:
        try:
            trigger()
            time.sleep(2)
            state = health()
            if state["ok"]:
                return
            problem = state["last_error"]
        except (OSError, ValueError):
            time.sleep(1)
    raise SyncError(f"Node-RED cannot read the buckets: {problem}")


def now():
    trigger()
    print("Looking for new files.")


def read_log():
    text = compose("exec", "-T", "node-red", "sh", "-c", "cat /logs/*.jsonl 2>/dev/null || true")
    return [json.loads(line) for line in text.splitlines()]


def size(number):
    for unit in ("B", "KB", "MB", "GB"):
        if number < 1000 or unit == "GB":
            return f"{number:.0f} {unit}" if unit == "B" else f"{number:.1f} {unit}"
        number /= 1000


def logs():
    layout = "{:<10}{:<10}{:>10}  {:<11}{:>6}{:>9}{:>8}  {:<11}{}"
    print(layout.format("TIME UTC", "STATUS", "SIZE", "METHOD", "PARTS", "SECONDS", "MB/S", "CHECKED BY", "FILE"))
    for entry in [entry for entry in read_log() if entry["event"] == "transfer"][-20:]:
        shown = {name: "-" if value is None else value for name, value in entry.items()}
        print(layout.format(entry["time"][11:19], entry["status"], size(entry["bytes"]), shown["method"],
                            shown["parts"], shown["seconds"], shown["mb_per_second"], shown["verified_by"],
                            entry["key"] + (f"  ({entry['error']})" if entry["error"] else "")))


def down():
    compose("down", show=True)
    print("\nStopped. The buckets still exist. To remove them, run terraform destroy in the terraform folder.")


def main():
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    commands = {command.__name__: command for command in (up, now, logs, down)}
    parser = argparse.ArgumentParser(description="Start and operate the S3 copy")
    parser.add_argument("command", choices=commands)
    try:
        commands[parser.parse_args().command]()
    except (SyncError, OSError) as error:
        print(f"\n{error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
