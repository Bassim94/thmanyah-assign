#!/usr/bin/env python3
"""Test the servers, the network and the VPN in AWS.

Usage:
    python tests/run_tests.py                  Run every test
    python tests/run_tests.py website tiers    Run only the named tests

Start the workstation and finish the Ansible setup first (see README.md).
The restart test restarts all four servers.
Exit codes: 0 = all passed, 1 = a test failed.
"""

import argparse
import functools
import json
import re
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
SECRETS = HERE / "secrets"
SERVERS = {"web": "10.10.1.10", "vpn": "10.10.10.10", "app": "10.20.1.10", "db": "10.30.1.10"}
COMPOSE = ["docker", "compose", "-f", str(HERE / "workstation" / "docker-compose.yml")]
PLAYBOOK = ["ansible-playbook", "-i", "inventory.yml", "site.yml"]


class TestError(Exception):
    """A command could not run."""


def run(command, limit=60, codes=(0,)):
    try:
        done = subprocess.run(command, capture_output=True, text=True, encoding="utf-8", timeout=limit)
    except subprocess.TimeoutExpired as error:
        raise TestError(f"no answer after {limit} seconds: {' '.join(command[-3:])}") from error
    if codes is not None and done.returncode not in codes:
        raise TestError((done.stderr or done.stdout).strip()[-600:])
    return done


def on(server, script, codes=(0,), limit=30):
    """Run a script on a server, through the VPN."""
    return run([*COMPOSE, "exec", "-T", "workstation", "ssh", SERVERS[server], script], limit, codes)


def together(function, items):
    items = list(items)
    with ThreadPoolExecutor(8) as pool:
        return dict(zip(items, pool.map(function, items)))


def check(name, ok):
    print(f"  {'PASS' if ok else 'FAIL'}  {name}", flush=True)
    assert ok, f"failed: {name}"


@functools.cache
def public_addresses():
    output = run(["terraform", f"-chdir={HERE / 'terraform'}", "output", "-json", "servers"]).stdout
    addresses = {name: server["public"] for name, server in json.loads(output).items()}
    addresses["vpn"] = re.search(r"Endpoint = ([\d.]+):", (SECRETS / "wg0.conf").read_text())[1]
    return addresses


def fetch(path="/", limit=10):
    """Open the website from this PC, as a visitor. Returns the status and the page."""
    try:
        with urllib.request.urlopen(f"http://{public_addresses()['web']}{path}", timeout=limit) as answer:
            return answer.status, answer.read().decode()
    except urllib.error.HTTPError as error:
        return error.code, error.read().decode()
    except OSError:
        return 0, ""


def wait_healthy(limit):
    started = time.monotonic()
    while fetch("/health", 3)[0] != 200:
        if time.monotonic() - started > limit:
            raise TestError(f"the website did not return within {limit} seconds")
        time.sleep(1)
    return time.monotonic() - started


def visit_number():
    status, page = fetch()
    assert status == 200, f"the website answered {status}"
    return int(re.search(r"Visit number (\d+)", page)[1]), page


def website():
    first, _ = visit_number()
    second, page = visit_number()
    check("a visit goes through web, app and database", all(SERVERS[name] in page for name in ("web", "app", "db")))
    check(f"each visit is written to the database ({first}, then {second})", second > first)
    latest = {int(number) for number in re.findall(r"<tr><td>(\d+)</td>", page)}
    check("the page reads the latest visits back", {first, second} <= latest)


def private():
    addresses = public_addresses()
    check("app and db have no public address", not addresses["app"] and not addresses["db"])

    def is_open(target):
        try:
            socket.create_connection(target, timeout=4).close()
            return True
        except OSError:
            return False

    ports = together(is_open, [(addresses[name], port) for name in ("web", "vpn") for port in (22, 80, 5432, 8080)])
    opened = [target for target, answer in ports.items() if answer]
    check("from the internet only the website is open, and SSH is closed", opened == [(addresses["web"], 80)])


def vpn():
    names = together(lambda name: on(name, "hostname").stdout.strip(), SERVERS)
    check("with the VPN, SSH reaches all four servers", all(name == answer for name, answer in names.items()))

    # A second workstation without the VPN connection.
    knock = ["workstation", "nc", "-z", "-w", "4", SERVERS["db"], "22"]
    inside = run([*COMPOSE, "exec", "-T", *knock], codes=None).returncode
    outside = run([*COMPOSE, "run", "--rm", "-T", *knock], codes=None).returncode
    check("the database server answers with the VPN and not without it", inside == 0 and outside != 0)


def tiers():
    internet = "1.1.1.1"
    allowed = [("web", "app", 8080), ("app", "db", 5432), ("web", internet, 443)]
    blocked = [("web", "db", 5432), ("web", "app", 22), ("web", "db", 22), ("app", "web", 80), ("app", "db", 22),
               ("db", "app", 8080), ("db", "web", 80), ("app", internet, 443), ("db", internet, 443)]

    def connects(path):
        start, end, port = path
        script = f"timeout 4 bash -c '</dev/tcp/{SERVERS.get(end, end)}/{port}' 2>/dev/null && echo open || echo closed"
        return on(start, script).stdout.strip() == "open"

    answers = together(connects, allowed + blocked)
    for path in allowed + blocked:
        start, end, port = path
        end = "internet" if end == internet else end
        expected = path in allowed
        check(f"{start} to {end}, port {port}: {'open' if expected else 'blocked'}", answers[path] == expected)


def secrets():
    login = ("import psycopg2; psycopg2.connect(host='10.30.1.10', dbname='thmanyah', user='app', "
             "password='wrong', connect_timeout=4)")
    answer = on("app", f'python3 -c "{login}"', codes=(1,)).stderr
    check("the database refuses a wrong password", "password authentication failed" in answer)

    hidden = [(SECRETS / name).read_text().strip()
              for name in ("vpn-server.key", "vpn-client.key", "ansible", "db-password")]
    listed = run(["git", "-C", str(HERE), "ls-files", "--cached", "--others", "--exclude-standard"]).stdout.splitlines()
    files = [HERE / name for name in listed] + list((HERE / "terraform").glob("*.tfstate*"))
    text = "\n".join(path.read_text(encoding="utf-8", errors="replace") for path in files if path.exists())
    check(f"no key or password in the {len(files)} files of Git and Terraform", not any(one in text for one in hidden))


def repeat():
    with ThreadPoolExecutor() as pool:
        ansible = pool.submit(run, [*COMPOSE, "exec", "-T", "workstation", *PLAYBOOK], 240)
        plan = pool.submit(run, ["terraform", f"-chdir={HERE / 'terraform'}", "plan", "-detailed-exitcode",
                                 "-input=false", "-lock=false", "-no-color"], 120, (0, 2))
        changed = re.findall(r"changed=(\d+)", ansible.result().stdout)
        check("Ansible again: nothing to change on four servers", changed == ["0"] * 4)
        check("Terraform again: nothing to change in AWS", plan.result().returncode == 0)


def failure():
    on("db", "sudo systemctl stop postgresql")
    try:
        status, page = fetch()
    finally:
        on("db", "sudo systemctl start postgresql")
    check("database stopped: visitors get a clear message (503)", status == 503 and "not available" in page)
    check(f"database started: the website works again after {wait_healthy(30):.0f}s", True)

    on("app", "sudo systemctl kill -s SIGKILL thmanyah-app")
    time.sleep(1)
    check(f"app killed: it returned by itself after {wait_healthy(30) + 1:.0f}s", True)


def restart():
    boot = "cat /proc/sys/kernel/random/boot_id"
    before, (last, _) = together(lambda name: on(name, boot).stdout, SERVERS), visit_number()
    started = time.monotonic()
    for name in ("db", "app", "web", "vpn"):  # The VPN goes last, because the others are reached through it.
        on(name, "sudo systemctl reboot", codes=None)

    def returned(name):
        while time.monotonic() - started < 240:
            try:
                if on(name, boot).stdout != before[name]:
                    return True
            except TestError:
                pass
            time.sleep(2)
        return False

    check("all four servers restarted, and the VPN came back", all(together(returned, SERVERS).values()))
    wait_healthy(120)
    check(f"the website returned by itself, {time.monotonic() - started:.0f}s after the restart", True)
    check("the saved visits are still there", visit_number()[0] > last)


TESTS = {"website": website, "private": private, "vpn": vpn, "tiers": tiers, "secrets": secrets,
         "repeat": repeat, "failure": failure, "restart": restart}


def main():
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description="Test the servers, the network and the VPN")
    parser.add_argument("tests", nargs="*", metavar="test", help=", ".join(TESTS))
    names = parser.parse_args().tests or list(TESTS)
    if unknown := set(names) - set(TESTS):
        parser.error(f"unknown test: {', '.join(sorted(unknown))}")

    failed = []
    for name in names:
        print(f"\n=== {name}", flush=True)
        started = time.monotonic()
        try:
            TESTS[name]()
            result = "PASSED"
        except (AssertionError, TestError, OSError) as error:
            print(error)
            failed.append(name)
            result = "FAILED"
        print(f"--- {name} {result} in {time.monotonic() - started:.0f}s", flush=True)
    print(f"\n{len(names) - len(failed)} of {len(names)} tests passed")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
