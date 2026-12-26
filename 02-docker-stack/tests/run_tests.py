#!/usr/bin/env python3
"""Test the running stack, including how it recovers from failures.

Usage:
    python tests/run_tests.py                  Run every test
    python tests/run_tests.py verify crash     Run only the named tests

Start the stack first with: python stack.py up
The docker-restart test restarts Docker, which also stops any other containers.
Exit codes: 0 = all passed, 1 = a test failed.
"""

import argparse
import json
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from stack import DB_VOLUME, SECRETS, SECRETS_DIR, SERVICES, StackError, compose, docker, inspect, request  # noqa: E402

FREEZE_API = "import healthcheck, os, signal; os.kill(healthcheck.api_pid(), signal.SIGSTOP)"
MEMORY_TEST = ("-f", "docker-compose.yml", "-f", "tests/memory.compose.yml")


def inside(service, *command):
    """Run a command in a container. Returns its output, or None if it fails."""
    try:
        return compose("exec", "-T", service, *command)
    except StackError:
        return None


def inspect_all():
    with ThreadPoolExecutor() as pool:
        return dict(zip(SERVICES, pool.map(inspect, SERVICES)))


def answer(path):
    """The status code from the proxy, or None when nothing answers."""
    try:
        return request(path, timeout=5)[0]
    except OSError:
        return None


def wait_until(condition, what, limit=90):
    started = time.monotonic()
    while time.monotonic() - started < limit:
        if condition():
            return time.monotonic() - started
        time.sleep(0.5)
    raise AssertionError(f"timed out after {limit}s waiting for: {what}")


def ready():
    return answer("/api/health/ready") == 200


def all_healthy():
    try:
        states = [container["State"] for container in inspect_all().values()]
    except StackError:
        return False
    return all(state["Running"] and state["Health"]["Status"] == "healthy" for state in states)


def add_asset(title):
    status, text = request("/api/assets", "POST", {"title": title, "kind": "video"})
    if status != 201:
        raise OSError(f"not saved: {status}")
    return json.loads(text)["id"]


def saved_ids():
    rows = inside("db", "psql", "-U", "postgres", "-d", database_name(), "-Atc", "SELECT id FROM assets")
    return {int(line) for line in rows.split()}


def database_name():
    return inside("db", "printenv", "POSTGRES_DB").strip()


def remove_assets(prefix):
    """Remove test items by title. This includes any that were saved but never confirmed."""
    inside("db", "psql", "-U", "postgres", "-d", database_name(), "-c",
           f"DELETE FROM assets WHERE starts_with(title, '{prefix}')")


def check(name, ok):
    print(f"{'PASS' if ok else 'FAIL'}  {name}", flush=True)
    return bool(ok)


def verify():
    """The stack works, and the networks, passwords and limits are what they should be."""
    containers = inspect_all()
    config = json.loads(compose("config", "--format", "json"))
    passwords = [(SECRETS_DIR / name).read_text().strip() for name in SECRETS]
    everything = json.dumps(containers)

    limits = {name: config["services"][name] for name in SERVICES}
    with ThreadPoolExecutor() as pool:
        groups = dict(zip(SERVICES, pool.map(
            lambda name: inside(name, "cat", "/sys/fs/cgroup/memory.max", "/sys/fs/cgroup/memory.swap.max",
                                "/sys/fs/cgroup/cpu.max", "/sys/fs/cgroup/pids.max"), SERVICES)))
        users = dict(zip(SERVICES, pool.map(lambda name: inside(name, "id", "-u"), SERVICES)))
        no_route = list(pool.map(lambda name: inside(name, "sh", "-c", "ip route | grep -q default") is None,
                                 ("frontend", "db", "backup")))
        proxy_to_db = pool.submit(inside, "proxy", "nc", "-z", "-w", "2", db_address(containers), "5432")
        backend_to_db = pool.submit(inside, "backend", "python", "-c",
                                    "import socket; socket.create_connection(('db', 5432), 2)")

    def limits_applied(name):
        memory, swap, cpu, pids = groups[name].splitlines()
        quota, period = map(int, cpu.split())
        wanted = limits[name]
        return (int(memory) == int(wanted["mem_limit"]) and int(swap) == 0
                and abs(quota / period - float(wanted["cpus"])) < 0.001 and int(pids) == wanted["pids_limit"])

    title = f"check {time.time_ns()}"
    number = add_asset(title)
    listed = title in request("/api/assets")[1]
    deleted = request(f"/api/assets/{number}", "DELETE")[0] == 204

    published = {name: container["HostConfig"]["PortBindings"] for name, container in containers.items()}
    results = [
        check("web page opens through the proxy", "Media library" in request("/")[1]),
        check("an item can be added, listed and deleted", listed and deleted),
        check("only the proxy has a published port, on this computer only",
              [name for name, ports in published.items() if ports] == ["proxy"]
              and published["proxy"]["8080/tcp"][0]["HostIp"] == "127.0.0.1"),
        check("the backend reaches the database, the proxy cannot",
              backend_to_db.result() is not None and proxy_to_db.result() is None),
        check("frontend, database and backup have no route to the internet", all(no_route)),
        check("no password appears in the container settings", not any(word in everything for word in passwords)),
        check("no container runs as root", all(user and user.strip() != "0" for user in users.values())),
        check("CPU, RAM and process limits are applied by Linux", all(map(limits_applied, SERVICES))),
        check("a recent backup exists", inside("backup", "backup.sh", "check") is not None),
    ]
    assert all(results), "one or more checks failed"


def db_address(containers):
    return next(network["IPAddress"] for network in containers["db"]["NetworkSettings"]["Networks"].values())


def crash():
    """Everything dies at the same moment while items are being saved, as in a power cut."""
    before = inspect_all()
    confirmed, stop, prefix = [], False, f"crash test {time.time_ns()} "

    def keep_saving(worker):
        number = 0
        while not stop:
            number += 1
            try:
                confirmed.append(add_asset(f"{prefix}{worker}-{number}"))
            except OSError:
                time.sleep(0.2)

    with ThreadPoolExecutor() as pool:
        savers = [pool.submit(keep_saving, worker) for worker in range(4)]
        try:
            time.sleep(3)
            saved_before = len(confirmed)
            # Each container's own processes are killed without warning.
            list(pool.map(lambda name: inside(name, "sh", "-c", "kill -9 -1"), SERVICES))
            time.sleep(1)
            took = wait_until(ready, "the stack to work again")
            wait_until(all_healthy, "every container to be healthy")
            time.sleep(1)
        finally:
            stop = True
        for saver in savers:
            saver.result()

    after = inspect_all()
    lost = set(confirmed) - saved_ids()
    log = compose("logs", "--no-log-prefix", "--since", before["db"]["State"]["StartedAt"], "db")
    remove_assets(prefix)
    print(f"{len(SERVICES)} containers killed, working again after about {took + 1:.0f}s without help")
    print(f"{saved_before} items saved before the crash, {len(confirmed) - saved_before} after, {len(lost)} lost")
    assert all(after[name]["RestartCount"] > before[name]["RestartCount"] for name in SERVICES), "not all restarted"
    assert "automatic recovery in progress" in log, "the database did not report a recovery"
    assert saved_before and not lost, f"lost items: {sorted(lost)}"


def database_down():
    """Without the database the page and API stay up, and they reconnect alone."""
    before = inspect_all()
    compose("stop", "db")
    try:
        page, live, assets = answer("/"), answer("/api/health/live"), answer("/api/assets")
        # Long enough for the API to give up reconnecting in the background.
        time.sleep(12)
        still_live = answer("/api/health/live")
    finally:
        started = time.monotonic()
        compose("start", "db")
    wait_until(ready, "the API to reconnect")
    took = time.monotonic() - started
    after = inspect_all()
    print(f"database stopped: page {page}, API {live}, data {assets}")
    print(f"database started: working again after {took:.0f}s")
    assert (page, live, still_live, assets) == (200, 200, 200, 503), "unexpected answers while the database was down"
    assert after["backend"]["State"]["StartedAt"] == before["backend"]["State"]["StartedAt"], "the API was restarted"


def freeze():
    """An API that hangs without crashing is found by its health check and replaced."""
    before = inspect("backend")
    started = time.monotonic()
    assert inside("backend", "python", "-c", FREEZE_API) is not None, "could not freeze the API"
    assert answer("/api/health/live") != 200, "the API still answers"
    wait_until(lambda: inspect("backend")["RestartCount"] > before["RestartCount"], "the restart")
    wait_until(ready, "the API to answer")
    print(f"API frozen, replaced and working again after {time.monotonic() - started:.0f}s")


def memory():
    """An API that uses all its RAM is stopped by Linux. The other containers are not affected."""
    try:
        compose(*MEMORY_TEST, "up", "--detach", "--no-build", "--wait", "backend")
        wait_until(ready, "the API to answer")
        before = inspect_all()
        since = time.time()
        try:
            request("/api/test/fill-memory", "POST", {}, timeout=30)
        except OSError:
            pass
        wait_until(lambda: inspect("backend")["RestartCount"] > before["backend"]["RestartCount"], "the restart")
        took = wait_until(ready, "the API to answer")
        after = inspect_all()
        events = [json.loads(line) for line in docker(
            "events", "--since", str(int(since)), "--until", str(int(time.time()) + 1),
            "--filter", f"container={before['backend']['Id']}", "--filter", "event=oom", "--filter", "event=die",
            "--format", "json").splitlines()]
        seen = [(event["Action"], event["Actor"]["Attributes"].get("exitCode", "")) for event in events]
        limit = before["backend"]["HostConfig"]["Memory"] // 2**20
        print(f"RAM limit of {limit} MB reached, Docker events: {seen}")
        print(f"working again {took:.0f}s after the restart")
        assert ("die", "137") in seen and any(action == "oom" for action, _ in seen), "no out-of-memory event"
        others = set(SERVICES) - {"backend"}
        assert all(after[name]["State"]["StartedAt"] == before[name]["State"]["StartedAt"] for name in others), \
            "another container was affected"
        print(f"not affected: {', '.join(sorted(others))}")
    finally:
        compose("up", "--detach", "--no-build", "--wait", "backend")


def lost_disk():
    """The database volume is deleted, and the data comes back from a backup."""
    title = f"backup test {time.time_ns()}"
    marker = add_asset(title)
    before = saved_ids()
    print(inside("backup", "backup.sh", "once").strip())
    compose("rm", "--stop", "--force", "db")
    docker("volume", "rm", DB_VOLUME)
    compose("up", "--detach", "--no-build", "--wait")
    empty = saved_ids()
    restored = inside("backup", "backup.sh", "restore", "latest")
    after = saved_ids()
    wait_until(ready, "the API to answer")
    print(f"volume deleted: {len(before)} items before, only the {len(empty)} sample items in the new database")
    print(f"{(restored or 'restore failed').strip()}: {len(after)} items")
    assert marker in before and marker not in empty and after == before, "the restored data is different"
    remove_assets(title)
    inside("backup", "backup.sh", "once")  # So that the newest backup has no test item.


def docker_restart():
    """Docker itself restarts, as it does when the computer restarts."""
    before, ids = inspect_all(), saved_ids()
    if "Docker Desktop" in docker("info", "--format", "{{.OperatingSystem}}"):
        docker("desktop", "restart")
    else:
        import subprocess
        subprocess.run(["sudo", "systemctl", "restart", "docker"], check=True)
    took = wait_until(ready, "the stack to work again", 180)
    wait_until(all_healthy, "every container to be healthy", 120)
    after = inspect_all()
    print(f"Docker restarted, stack working {took:.0f}s later without a deploy command")
    assert all(after[name]["State"]["StartedAt"] != before[name]["State"]["StartedAt"] for name in SERVICES)
    assert all(after[name]["Id"] == before[name]["Id"] for name in SERVICES)
    assert saved_ids() == ids, "the data is different"


TESTS = {"verify": verify, "crash": crash, "database-down": database_down, "freeze": freeze,
         "memory": memory, "lost-disk": lost_disk, "docker-restart": docker_restart}


def main():
    parser = argparse.ArgumentParser(description="Test the running stack")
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
        except (AssertionError, StackError, OSError) as error:
            print(error or "unexpected result")
            failed.append(name)
            result = "FAILED"
        print(f"--- {name} {result} in {time.monotonic() - started:.0f}s", flush=True)
    print(f"\n{len(names) - len(failed)} of {len(names)} tests passed")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
