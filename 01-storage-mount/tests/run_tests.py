#!/usr/bin/env python3
"""Run the Task 01 tests against the deployed servers through AWS SSM.

Usage:
    python3 run_tests.py                   Run every test
    python3 run_tests.py verify outage     Run only the named tests

Needs the AWS CLI, Terraform outputs in ../terraform and Python 3.9+.
Exit codes: 0 = all passed, 1 = a test failed.
"""

import argparse
import json
import os
import subprocess
import sys
import time
from pathlib import Path

TERRAFORM_DIR = Path(__file__).resolve().parent.parent / "terraform"
PROFILE = os.environ.get("AWS_PROFILE", "thmanyah")


def run(*command):
    result = subprocess.run(command, capture_output=True, text=True,
                            encoding="utf-8", errors="replace")
    if result.returncode:
        raise RuntimeError(result.stderr.strip() or f"{command[0]} failed")
    return result.stdout


class Lab:
    def __init__(self):
        out = json.loads(run("terraform", f"-chdir={TERRAFORM_DIR}", "output", "-json"))
        self.linux_id = out["linux_instance_id"]["value"]
        self.windows_id = out["windows_instance_id"]["value"]
        self.region = out["region"]["value"]

    def aws(self, *args):
        return run("aws", *args, "--profile", PROFILE, "--region", self.region, "--output", "json")

    def remote(self, instance, document, script, timeout):
        request = json.dumps({
            "InstanceIds": [instance],
            "DocumentName": document,
            "Parameters": {"commands": [script], "executionTimeout": [str(timeout)]},
        })
        sent = json.loads(self.aws("ssm", "send-command", "--cli-input-json", request))
        command_id = sent["Command"]["CommandId"]
        deadline = time.monotonic() + timeout + 30
        while time.monotonic() < deadline:
            time.sleep(2)
            try:
                result = json.loads(self.aws("ssm", "get-command-invocation",
                                             "--command-id", command_id, "--instance-id", instance))
            except RuntimeError as error:
                if "InvocationDoesNotExist" in str(error):
                    continue
                raise
            if result["Status"] not in ("Pending", "InProgress", "Delayed"):
                output = result["StandardOutputContent"].strip()
                if result["Status"] != "Success":
                    raise RuntimeError(f"{output}\n{result['StandardErrorContent'].strip()}".strip())
                return output
        raise RuntimeError("remote command timed out")

    def linux(self, script, timeout=60):
        return self.remote(self.linux_id, "AWS-RunShellScript", script, timeout)

    def windows(self, script, timeout=60):
        return self.remote(self.windows_id, "AWS-RunPowerShellScript",
                           "$ErrorActionPreference = 'Stop'\n" + script, timeout)

    def wait_alert(self, name, firing, limit=240):
        """Wait on the Linux server until Alertmanager shows or clears an alert."""
        negate = "" if firing else "! "
        self.linux(
            f"for _ in $(seq {limit // 3}); do\n"
            f"  if a=$(curl -fsS '127.0.0.1:9093/api/v2/alerts?active=true') && {negate}echo \"$a\" | grep -q '\"{name}\"'; then exit 0; fi\n"
            f"  sleep 3\ndone\necho 'timed out waiting for {name}'; exit 1", limit + 30)


def verify(lab):
    print(lab.linux("/opt/storage/tests/verify.sh", 120))


def cross(lab):
    """A file written on each side is readable on the other."""
    try:
        lab.linux("echo 'hello from Linux' > /mnt/media/from-linux.txt")
        seen = lab.windows(
            "Set-Content -Encoding ascii D:\\media\\from-windows.txt 'hello from Windows'\n"
            "Get-Content D:\\media\\from-linux.txt")
        print(f"Windows reads: {seen}")
        assert seen == "hello from Linux"
        seen = lab.linux("tr -d '\\r' < /mnt/media/from-windows.txt")
        print(f"Linux reads:   {seen}")
        assert seen == "hello from Windows"
    finally:
        lab.linux("rm -f /mnt/media/from-linux.txt /mnt/media/from-windows.txt")


def large_file(lab):
    print(lab.linux("/opt/storage/tests/large-file.sh"))


def reboot(lab):
    """The mount and monitoring return by themselves after a real reboot."""
    before = lab.linux("cat /proc/sys/kernel/random/boot_id")
    lab.aws("ec2", "reboot-instances", "--instance-ids", lab.linux_id)
    deadline = time.monotonic() + 300
    while True:
        time.sleep(10)
        try:
            if lab.linux("cat /proc/sys/kernel/random/boot_id", 20) != before:
                break
        except RuntimeError:
            pass
        if time.monotonic() > deadline:
            raise RuntimeError("server did not come back within 5 minutes")
    print(lab.linux("uptime -s\nfor _ in $(seq 40); do /opt/storage/tests/verify.sh >/tmp/verify.log && break; sleep 3; done\n"
                    "/opt/storage/tests/verify.sh", 240))


def outage(lab):
    """Stopping the Windows file service raises an alert that clears on recovery."""
    try:
        lab.windows("Stop-Service LanmanServer -Force")
        lab.wait_alert("StorageMountDown", firing=True)
        print("StorageMountDown fired after the share stopped")
    finally:
        lab.windows("Start-Service LanmanServer")
    lab.wait_alert("StorageMountDown", firing=False)
    print("StorageMountDown cleared after the share returned")


def disk_full(lab):
    """Filling the shared disk to 90% raises an alert that clears after cleanup."""
    try:
        lab.windows(
            "$v = Get-Volume D\n"
            "$size = [long]($v.SizeRemaining - 0.10 * $v.Size)\n"
            "fsutil file createnew D:\\media\\fill.bin $size\n"
            "if ($LASTEXITCODE) { throw 'could not create the fill file' }")
        lab.wait_alert("ShareDiskAlmostFull", firing=True)
        print("ShareDiskAlmostFull fired at 90% used")
    finally:
        lab.windows("Remove-Item D:\\media\\fill.bin -ErrorAction SilentlyContinue")
    lab.wait_alert("ShareDiskAlmostFull", firing=False)
    print("ShareDiskAlmostFull cleared after cleanup")


def delivery(lab):
    """Alertmanager handed notifications to SNS without failures."""
    print(lab.linux(
        "m=$(curl -fsS 127.0.0.1:9093/metrics)\n"
        "sent=$(echo \"$m\" | awk '/^alertmanager_notifications_total\\{.*integration=\"sns\"/ {s += $NF} END {print s + 0}')\n"
        "bad=$(echo \"$m\" | awk '/^alertmanager_notifications_failed_total\\{.*integration=\"sns\"/ {s += $NF} END {print s + 0}')\n"
        "echo \"SNS notifications: $sent sent, $bad failed\"\n"
        "[ \"$sent\" -gt 0 ] && [ \"$bad\" -eq 0 ]"))


# Order matters: delivery counts the notifications the two alert tests cause.
TESTS = {"verify": verify, "cross": cross, "large-file": large_file, "reboot": reboot,
         "outage": outage, "disk-full": disk_full, "delivery": delivery}


def main():
    parser = argparse.ArgumentParser(description="Run the Task 01 tests")
    parser.add_argument("tests", nargs="*", metavar="test", help=", ".join(TESTS))
    names = parser.parse_args().tests or list(TESTS)
    if unknown := set(names) - set(TESTS):
        parser.error(f"unknown test: {', '.join(sorted(unknown))}")

    lab, failed = Lab(), []
    for name in names:
        print(f"\n=== {name}", flush=True)
        started = time.monotonic()
        try:
            TESTS[name](lab)
            result = "PASSED"
        except (AssertionError, RuntimeError) as error:
            print(error or "unexpected result")
            failed.append(name)
            result = "FAILED"
        print(f"--- {name} {result} in {time.monotonic() - started:.0f}s", flush=True)
    print(f"\n{len(names) - len(failed)} of {len(names)} tests passed")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
