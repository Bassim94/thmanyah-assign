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
from concurrent.futures import ThreadPoolExecutor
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

    def wait_alert(self, name, direction, firing, limit=300):
        """Wait on the Linux server until Alertmanager shows or clears an alert."""
        wanted = "!=" if firing else "="
        self.linux(
            f"for _ in $(seq {limit // 3}); do\n"
            f"  a=$(curl -fsSG 127.0.0.1:9093/api/v2/alerts --data-urlencode 'active=true' \\\n"
            f"    --data-urlencode 'filter=alertname=\"{name}\"' --data-urlencode 'filter=direction=\"{direction}\"') &&\n"
            f"    [ \"$a\" {wanted} '[]' ] && exit 0\n"
            f"  sleep 3\ndone\necho 'timed out waiting for {name} {direction}'; exit 1", limit + 30)


def both(first, second):
    """Run two independent steps at once. Waits for both, then raises any error."""
    with ThreadPoolExecutor() as pool:
        futures = [pool.submit(first), pool.submit(second)]
    return [future.result() for future in futures]


WINDOWS_CHECKS = r"""
$failed = 0
function Check($Name, $Test) {
    $ok = try { [bool](& $Test) } catch { $false }
    if ($ok) { "PASS  $Name" } else { "FAIL  $Name"; $script:failed = 1 }
}
[void](Get-ChildItem Z:\ -ErrorAction SilentlyContinue)
Check 'Linux share is mapped as Z:' { (Get-SmbGlobalMapping -LocalPath Z:).RemotePath -eq '\\storage-linux\linuxmedia' }
Check 'SMB 3.1.1 with encryption' {
    $c = Get-SmbConnection -ServerName storage-linux | Where-Object ShareName -eq linuxmedia | Select-Object -First 1
    $c.Dialect -eq '3.1.1' -and $c.Encrypted
}
Check 'SMB 1 is turned off' { -not (Get-SmbServerConfiguration).EnableSMB1Protocol }
Check 'connection check is running' { (Get-ScheduledTask 'Storage mount check').State -eq 'Running' }
exit $failed
"""


def verify(lab):
    linux, windows = both(lambda: lab.linux("/opt/storage/tests/verify.sh", 120),
                          lambda: lab.windows(WINDOWS_CHECKS))
    print(f"[Linux]\n{linux}\n[Windows]\n{windows}")


def cross(lab):
    """In both directions, a file written on each side is readable on the other."""
    folders = {"Windows to Linux": ("D:\\media", "/mnt/media"),
               "Linux to Windows": ("Z:", "/srv/media/share")}
    try:
        lab.linux("".join(f"echo 'hello from Linux' > {path}/from-linux.txt\n" for _, path in folders.values()) +
                  "chown svc_share:svc_share /srv/media/share/from-linux.txt")
        on_windows = lab.windows("".join(
            f"Set-Content -Encoding ascii {path}\\from-windows.txt 'hello from Windows'\n"
            f"Get-Content {path}\\from-linux.txt\n" for path, _ in folders.values())).splitlines()
        on_linux = lab.linux("".join(
            f"tr -d '\\r' < {path}/from-windows.txt\n" for _, path in folders.values())).splitlines()
        for name, windows, linux in zip(folders, on_windows, on_linux, strict=True):
            print(f"{name}: Windows reads '{windows}', Linux reads '{linux}'")
        assert on_windows == ["hello from Linux"] * 2 and on_linux == ["hello from Windows"] * 2
    finally:
        lab.linux("rm -f /mnt/media/from-*.txt /srv/media/share/from-*.txt")


def large_file(lab):
    """A 2 TB file on XFS is complete on Linux and readable from Windows."""
    try:
        print(lab.linux("/opt/storage/tests/large-file.sh create"))
        seen = lab.windows(
            "$f = [IO.File]::Open('Z:\\large-file.bin', 'Open', 'Read')\n"
            "try {\n"
            "  [void]$f.Seek(1500000 * 1MB, 'Begin')\n"
            "  $b = New-Object byte[] 14; $n = $f.Read($b, 0, 14)\n"
            "  \"$($f.Length / 1TB) TB, $([Text.Encoding]::ASCII.GetString($b, 0, $n))\"\n"
            "} finally { $f.Dispose() }")
        print(f"Windows sees:   {seen}")
        assert seen == "2 TB, data past 1 TB"
    finally:
        lab.linux("/opt/storage/tests/large-file.sh remove")


def reboot(lab):
    """Both connections and the monitoring return after both servers restart."""
    boot_id = {
        "Linux": lambda: lab.linux("cat /proc/sys/kernel/random/boot_id", 20),
        "Windows": lambda: lab.windows("(Get-CimInstance Win32_OperatingSystem).LastBootUpTime.Ticks", 20),
    }
    before = dict(zip(boot_id, both(*boot_id.values())))
    lab.aws("ec2", "reboot-instances", "--instance-ids", lab.linux_id, lab.windows_id)
    deadline = time.monotonic() + 600

    def wait_for(name):
        while time.monotonic() < deadline:
            time.sleep(10)
            try:
                if boot_id[name]() != before[name]:
                    print(f"{name} has restarted", flush=True)
                    return
            except RuntimeError:
                pass
        raise RuntimeError(f"{name} did not come back within 10 minutes")

    both(lambda: wait_for("Linux"), lambda: wait_for("Windows"))
    while True:
        try:
            return verify(lab)
        except RuntimeError:
            if time.monotonic() > deadline:
                raise
            time.sleep(5)


def outage(lab):
    """Losing either share raises alerts, and both connections recover alone."""
    def one(direction, stop, start):
        try:
            stop()
            lab.wait_alert("StorageMountDown", direction, firing=True)
            lab.wait_alert("ServiceLevelAtRisk", direction, firing=True)
        finally:
            start()
        lab.wait_alert("StorageMountDown", direction, firing=False)
        print(f"{direction}: StorageMountDown and ServiceLevelAtRisk fired, connection recovered", flush=True)

    both(lambda: one("windows-to-linux",
                     # Disabled as well as stopped: Windows starts this service
                     # again by itself when another program asks for it.
                     lambda: lab.windows("Set-Service LanmanServer -StartupType Disabled\n"
                                         "Stop-Service LanmanServer -Force"),
                     lambda: lab.windows("Set-Service LanmanServer -StartupType Automatic\n"
                                         "Start-Service LanmanServer")),
         lambda: one("linux-to-windows",
                     lambda: lab.linux("systemctl stop smbd"),
                     lambda: lab.linux("systemctl start smbd")))


def disk_full(lab):
    """Filling either shared disk to 90% raises an alert that clears after cleanup."""
    def one(direction, fill, clean):
        try:
            fill()
            lab.wait_alert("ShareDiskAlmostFull", direction, firing=True)
        finally:
            clean()
        lab.wait_alert("ShareDiskAlmostFull", direction, firing=False)
        print(f"{direction}: ShareDiskAlmostFull fired at 90% used, cleared after cleanup", flush=True)

    both(lambda: one("windows-to-linux",
                     lambda: lab.windows(
                         "$v = Get-Volume D\n"
                         "$size = [long]($v.SizeRemaining - 0.10 * $v.Size)\n"
                         "fsutil file createnew D:\\media\\fill.bin $size\n"
                         "if ($LASTEXITCODE) { throw 'could not create the fill file' }"),
                     lambda: lab.windows("Remove-Item D:\\media\\fill.bin -ErrorAction SilentlyContinue")),
         lambda: one("linux-to-windows",
                     lambda: lab.linux(
                         "set -- $(df -B1 --output=size,avail /srv/media | tail -n 1)\n"
                         "fallocate -l $(($2 - $1 / 10)) /srv/media/fill.bin"),
                     lambda: lab.linux("rm -f /srv/media/fill.bin")))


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
