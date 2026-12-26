#!/usr/bin/env python3
"""Deploy and operate the Docker stack.

Usage:
    python stack.py up                 Create passwords, build, start and check everything
    python stack.py status             Show health, restarts and resource use
    python stack.py backup             Back up the database now
    python stack.py restore            List the backups
    python stack.py restore latest     Replace the data with the newest backup (or give a name)
    python stack.py down               Stop and remove the containers. Data is kept.

Needs Docker with Compose 2.20 or later, and Python 3.9+.
"""

import argparse
import json
import os
import secrets
import shutil
import subprocess
import sys
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent
SECRETS_DIR = ROOT / "secrets"
SECRETS = ("db_admin_password", "db_app_password")
DB_VOLUME = "media-stack_db-data"
SERVICES = ("proxy", "frontend", "backend", "db", "backup")


class StackError(RuntimeError):
    pass


def docker(*args, show=False):
    """Run a docker command in the stack folder. Returns its output unless it is shown."""
    try:
        result = subprocess.run(["docker", *args], cwd=ROOT, capture_output=not show,
                                text=True, encoding="utf-8", errors="replace")
    except FileNotFoundError:
        raise StackError("The docker command was not found. Install Docker first.") from None
    if result.returncode:
        raise StackError((result.stderr or "").strip() or f"docker {args[0]} failed")
    return result.stdout or ""


def compose(*args, **options):
    return docker("compose", *args, **options)


def inspect(service):
    container = compose("ps", "--all", "--quiet", service).strip()
    if not container:
        raise StackError(f"{service} has not been created. Run: python stack.py up")
    return json.loads(docker("inspect", container))[0]


def base_url():
    return f"http://{compose('port', 'proxy', '8080').strip()}"


def request(path, method="GET", body=None, timeout=5):
    """Call the stack through the proxy. Returns the status code and the text."""
    data = None if body is None else json.dumps(body).encode()
    call = urllib.request.Request(base_url_cached() + path, data=data, method=method,
                                  headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(call, timeout=timeout) as response:
            return response.status, response.read().decode()
    except urllib.error.HTTPError as error:
        return error.code, error.read().decode()


_base_url = None


def base_url_cached():
    global _base_url
    _base_url = _base_url or base_url()
    return _base_url


def create_settings():
    if not (ROOT / ".env").exists():
        shutil.copyfile(ROOT / ".env.example", ROOT / ".env")
        print("Created .env")

    missing = [name for name in SECRETS if not (SECRETS_DIR / name).exists()]
    if not missing:
        return
    if docker("volume", "ls", "--quiet", "--filter", f"name=^{DB_VOLUME}$").strip():
        raise StackError(f"Missing from {SECRETS_DIR}: {', '.join(missing)}.\n"
                         "The database already exists and uses the old passwords, so new ones "
                         "would not work. Put the files back.")
    # Only this user can open the folder. The files are readable by all because
    # the containers run as other users and see the files, not the folder.
    SECRETS_DIR.mkdir(mode=0o700, exist_ok=True)
    for name in missing:
        handle = os.open(SECRETS_DIR / name, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o444)
        with os.fdopen(handle, "w") as file:
            file.write(secrets.token_urlsafe(32))
    print("Created random passwords in secrets/")


def up(_args):
    docker("info")
    create_settings()
    compose("up", "--build", "--detach", "--remove-orphans", "--wait", "--wait-timeout", "180", show=True)
    for path in ("/", "/app.js", "/style.css", "/api/health/ready"):
        status_code, text = request(path)
        if status_code != 200:
            raise StackError(f"The stack started but {path} does not work: {status_code} {text}")
    print(f"\nReady: {base_url()}")


def status(_args):
    containers = [inspect(service) for service in SERVICES]
    ids = [container["Id"] for container in containers]
    with ThreadPoolExecutor() as pool:
        stats_job = pool.submit(docker, "stats", "--no-stream", "--no-trunc", "--format", "json", *ids)
        disk_jobs = {
            "db": pool.submit(compose, "exec", "-T", "db", "du", "-sh", "/var/lib/postgresql"),
            "backup": pool.submit(compose, "exec", "-T", "backup", "du", "-sh", "/backups"),
        }
    stats = {line["ID"]: line for line in map(json.loads, stats_job.result().splitlines())}

    layout = "{:<10}{:<12}{:<10}{:<18}{:<22}{}"
    print(layout.format("SERVICE", "HEALTH", "RESTARTS", "CPU USED / LIMIT", "RAM USED / LIMIT", "DATA ON DISK"))
    for service, container in zip(SERVICES, containers):
        used = stats.get(container["Id"], {})
        cpus = container["HostConfig"]["NanoCpus"] / 1e9
        disk = disk_jobs[service].result().split()[0] if service in disk_jobs else "none"
        print(layout.format(service, container["State"].get("Health", {}).get("Status", "unknown"),
                            container["RestartCount"], f"{used.get('CPUPerc', '-')} / {cpus * 100:.0f}%",
                            used.get("MemUsage", "-"), disk))


def backup(_args):
    compose("exec", "-T", "backup", "backup.sh", "once", show=True)


def restore(args):
    if args.name:
        compose("exec", "-T", "backup", "backup.sh", "restore", args.name, show=True)
    else:
        compose("exec", "-T", "backup", "backup.sh", "list", show=True)


def down(_args):
    compose("down", show=True)
    print("\nStopped. The database and backups are kept. Start again with: python stack.py up")


def main():
    parser = argparse.ArgumentParser(description="Deploy and operate the Docker stack")
    commands = parser.add_subparsers(required=True, metavar="command")
    for command, text in ((up, "create passwords, build, start and check everything"),
                          (status, "show health, restarts and resource use"),
                          (backup, "back up the database now"),
                          (restore, "list the backups, or restore one"),
                          (down, "stop and remove the containers, keep the data")):
        sub = commands.add_parser(command.__name__, help=text)
        sub.set_defaults(command=command)
        if command is restore:
            sub.add_argument("name", nargs="?", help='backup name, or "latest"')
    args = parser.parse_args()
    try:
        args.command(args)
    except StackError as error:
        print(f"\n{error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
