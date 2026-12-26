#!/usr/bin/env python3
"""Test the S3 copy against the real buckets.

Usage:
    python tests/run_tests.py                 Run every test
    python tests/run_tests.py small limits    Run only the named tests

Start the copy first with: python sync.py up
Test files are placed under test/ in the source bucket and removed at the end.
Exit codes: 0 = all passed, 1 = a test failed.
"""

import argparse
import json
import os
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import sync  # noqa: E402
from sync import SyncError, compose, health, read_log, trigger  # noqa: E402

MIB, GIB, TIB = 2**20, 2**30, 2**40
LARGE = "test/large.bin"
FIELDS = {"time", "event", "id", "status", "key", "source", "destination", "bytes", "method", "parts", "part_bytes",
          "seconds", "mb_per_second", "verified_by", "checksum", "attempt", "error"}


class Lab:
    def __init__(self):
        outputs = sync.terraform_outputs()
        self.region = outputs["region"]
        self.source, self.destination = outputs["source_bucket"], outputs["destination_bucket"]

    def s3(self, command, bucket, *args):
        return sync.aws(self.region, "s3api", command, "--bucket", bucket, *args)

    def put(self, key, data):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "data"
            path.write_bytes(data)
            self.s3("put-object", self.source, "--key", key, "--body", str(path),
                    "--content-type", "text/plain", "--metadata", "episode=12")

    def get(self, key):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "data"
            self.s3("get-object", self.destination, "--key", key, str(path))
            return path.read_bytes()

    def head(self, bucket, key):
        return self.s3("head-object", bucket, "--key", key, "--checksum-mode", "ENABLED")

    def delete(self, bucket, *keys):
        with ThreadPoolExecutor(8) as pool:
            list(pool.map(lambda key: self.s3("delete-object", bucket, "--key", key), keys))

    def build(self, key, pieces):
        """Create a large file inside AWS from ranges of existing files, without uploading it."""
        upload = self.s3("create-multipart-upload", self.source, "--key", key,
                         "--checksum-algorithm", "CRC64NVME", "--checksum-type", "FULL_OBJECT")["UploadId"]

        def part(numbered):
            number, (origin, first, length) = numbered
            result = self.s3("upload-part-copy", self.source, "--key", key, "--upload-id", upload,
                             "--part-number", str(number), "--copy-source", f"{self.source}/{origin}",
                             "--copy-source-range", f"bytes={first}-{first + length - 1}")["CopyPartResult"]
            return {"PartNumber": number, "ETag": result["ETag"], "ChecksumCRC64NVME": result["ChecksumCRC64NVME"]}

        with ThreadPoolExecutor(8) as pool:
            parts = list(pool.map(part, enumerate(pieces, 1)))
        self.s3("complete-multipart-upload", self.source, "--key", key, "--upload-id", upload,
                "--checksum-type", "FULL_OBJECT", "--multipart-upload", json.dumps({"Parts": parts}))


def wait_copied(key, since, limit=180):
    """Ask for a run until the log has a new entry for the file."""
    started = time.monotonic()
    while time.monotonic() - started < limit:
        try:
            trigger()
            for entry in read_log():
                if entry["event"] == "transfer" and entry["key"] == key and entry["time"] >= since:
                    return entry
        except (OSError, SyncError):
            pass  # Node-RED is restarting.
        time.sleep(1)
    raise AssertionError(f"{key} was not copied within {limit}s")


def utc_now():
    return time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime())


def in_container(script):
    """Run JavaScript inside the container. Returns the JSON it prints."""
    result = subprocess.run(["docker", "compose", "exec", "-T", "--workdir", "/app", "node-red", "node", "-"],
                            cwd=sync.ROOT, input=script, capture_output=True, text=True, encoding="utf-8")
    if result.returncode:
        raise SyncError(result.stderr.strip())
    return json.loads(result.stdout)


def check(name, ok):
    print(f"{'PASS' if ok else 'FAIL'}  {name}", flush=True)
    return bool(ok)


def verify(lab):
    """The buckets are private, and Node-RED can do only what it needs."""
    with ThreadPoolExecutor() as pool:
        blocks = pool.map(lambda bucket: lab.s3("get-public-access-block", bucket), (lab.source, lab.destination))
        rules = pool.map(lambda bucket: lab.s3("get-bucket-lifecycle-configuration", bucket),
                         (lab.source, lab.destination))
        private = all(all(block["PublicAccessBlockConfiguration"].values()) for block in blocks)
        cleaned = all(rule["Rules"][0]["AbortIncompleteMultipartUpload"]["DaysAfterInitiation"] == 1 for rule in rules)
    denied = in_container("""
        const s3 = require("@aws-sdk/client-s3");
        const saved = JSON.parse(require("fs").readFileSync(process.env.CREDENTIALS_FILE));
        const client = new s3.S3Client({ credentials: { accessKeyId: saved.AccessKeyId,
            secretAccessKey: saved.SecretAccessKey, sessionToken: saved.SessionToken } });
        const name = (command) => client.send(command).then(() => "allowed", (error) => error.name);
        const Bucket = process.env.SOURCE_BUCKET, Key = "test/not-allowed";
        Promise.all([name(new s3.PutObjectCommand({ Bucket, Key, Body: "x" })),
                     name(new s3.DeleteObjectCommand({ Bucket, Key })),
                     name(new s3.ListBucketsCommand({}))]).then((all) => console.log(JSON.stringify(all)));
    """)
    password = (sync.ROOT / "secrets" / "editor_password").read_text().strip()
    settings = compose("config") + sync.run("docker", "inspect", compose("ps", "-q", "node-red").strip())
    try:
        urllib.request.urlopen(f"{sync.URL}/flows", timeout=10)
        locked = False
    except urllib.error.HTTPError as error:
        locked = error.code == 401
    results = [
        check("both buckets block public access", private),
        check("unfinished uploads are removed after 1 day", cleaned),
        check("Node-RED cannot write to or delete from the source", denied[:2] == ["AccessDenied"] * 2),
        check("Node-RED cannot list other buckets", denied[2] == "AccessDenied"),
        check("the editor asks for a password", locked),
        check("no password appears in the container settings", password not in settings),
        check("the last look at both buckets worked", health()["ok"]),
    ]
    assert all(results), "one or more checks failed"


def small(lab):
    """Small files arrive unchanged, with their settings. Names can be Arabic, and files can be empty."""
    files = {"test/small.txt": os.urandom(2000), "test/حلقة 12 + ملخص.txt": "ثمانية".encode(), "test/empty.txt": b""}
    since = utc_now()
    with ThreadPoolExecutor() as pool:
        list(pool.map(lab.put, files, files.values()))
        entries = list(pool.map(lambda key: wait_copied(key, since), files))
        same = [data == files[key] for key, data in zip(files, pool.map(lab.get, files))]
    head = lab.head(lab.destination, "test/small.txt")
    print(f"{len(files)} files copied in one request each, checked by {entries[0]['verified_by']}")
    assert all(entry["status"] == "copied" and entry["method"] == "single" for entry in entries), entries
    assert all(same), "a copy is different"
    assert head["ContentType"] == "text/plain" and head["Metadata"]["episode"] == "12", "settings were lost"


def changed(lab):
    """A file replaced by another of the same size is copied again, and only once."""
    key, since = "test/changed.txt", utc_now()
    lab.put(key, b"version one")
    wait_copied(key, since)
    time.sleep(1)
    since = utc_now()
    lab.put(key, b"version two")
    wait_copied(key, since)
    trigger()
    time.sleep(4)
    copies = [entry for entry in read_log() if entry.get("key") == key and entry["time"] >= since]
    print(f"new content copied, {len(copies)} copy in the log")
    assert lab.get(key) == b"version two" and len(copies) == 1, copies


def limits(_lab):
    """The plan stays within the S3 limits for every size, and a wrong copy is refused."""
    names = {"1 KiB": 1024, "100 MiB": 100 * MIB, "6 GiB": 6 * GIB, "625 GiB": 625 * GIB, "1 TiB": TIB,
             "48.8 TiB": 50_000 * GIB, "over the limit": 50_000 * GIB + 1}
    result = in_container("""
        const { planCopy } = require("./plan"), { compare } = require("./s3-copy");
        const refused = (a, b) => { try { compare(a, b); return false; } catch { return true; } };
        const crc = (n, c) => ({ ContentLength: n, ChecksumCRC64NVME: c });
        console.log(JSON.stringify({ plans: SIZES.map(planCopy), refused: [
            refused(crc(5, "a"), crc(5, "b")), refused(crc(5, "a"), crc(4, "a")), !refused(crc(5, "a"), crc(5, "a"))] }));
    """.replace("SIZES", json.dumps(list(names.values()))))
    for (name, size), plan in zip(names.items(), result["plans"]):
        if plan["method"] == "rejected":
            print(f"{name:<16}rejected: {plan['reason']}")
            continue
        print(f"{name:<16}" + ("one request" if plan["method"] == "single" else
                               f"{plan['parts']:>6} parts of up to {plan['partSize'] // MIB} MiB"))
        assert plan["parts"] <= 10_000 and plan["parts"] * plan["partSize"] >= size, plan
        assert plan["method"] == "multipart" or size <= 5 * GIB, plan
        assert plan["method"] == "single" or 5 * MIB <= plan["partSize"] <= 5 * GIB, plan
    assert [plan["method"] for plan in result["plans"]] == ["single"] + ["multipart"] * 5 + ["rejected"]
    print("a copy with a different size or checksum is refused")
    assert all(result["refused"]), result["refused"]


def large(lab):
    """A file over 5 GB, which S3 cannot copy in one request, is copied in parts and is identical."""
    seed = os.urandom(8 * MIB)
    lab.put("test-parts/8m", seed)
    lab.build("test-parts/128m", [("test-parts/8m", 0, 8 * MIB)] * 16)
    lab.build("test-parts/1g", [("test-parts/128m", 0, 128 * MIB)] * 8)
    since = utc_now()
    # Each part starts at a different place, so parts in the wrong order would change the checksum.
    lab.build(LARGE, [("test-parts/1g", index * MIB, 1000 * MIB) for index in range(6)])
    entry = wait_copied(LARGE, since)
    lab.delete(lab.source, "test-parts/8m", "test-parts/128m", "test-parts/1g")
    source, copy = lab.head(lab.source, LARGE), lab.head(lab.destination, LARGE)
    print(f"{entry['bytes'] / 1e9:.1f} GB copied in {entry['parts']} parts, {entry['seconds']:.0f}s, "
          f"{entry['mb_per_second']:.0f} MB/s")
    print(f"CRC64NVME source {source['ChecksumCRC64NVME']}, copy {copy['ChecksumCRC64NVME']}")
    assert entry["status"] == "copied" and entry["method"] == "multipart" and entry["bytes"] > 5 * GIB, entry
    assert source["ContentLength"] == copy["ContentLength"], "size differs"
    assert source["ChecksumCRC64NVME"] == copy["ChecksumCRC64NVME"], "checksum differs"


def crash(lab):
    """Node-RED is killed during a large copy. It starts again, cleans up and finishes the copy."""
    lab.head(lab.source, LARGE)
    since = utc_now()
    lab.delete(lab.destination, LARGE)

    def unfinished():
        return lab.s3("list-multipart-uploads", lab.destination).get("Uploads", [])

    trigger()
    deadline = time.monotonic() + 60
    while not unfinished():
        assert time.monotonic() < deadline, "the copy did not start"
        trigger()
    try:
        compose("exec", "-T", "node-red", "sh", "-c", "kill -9 -1")
    except SyncError:
        pass  # The command ends together with the container.
    left = len(unfinished())
    entry = wait_copied(LARGE, since)
    cleaned = [item for item in read_log() if item["event"] == "unfinished_upload_removed" and item["time"] >= since]
    same = lab.head(lab.source, LARGE)["ChecksumCRC64NVME"] == lab.head(lab.destination, LARGE)["ChecksumCRC64NVME"]
    print(f"killed during the copy, {left} unfinished upload left behind")
    print(f"after the restart: {len(cleaned)} removed, file copied in {entry['seconds']:.0f}s, identical: {same}")
    assert left == 1 and len(cleaned) == 1 and not unfinished(), "unfinished uploads were not cleaned up"
    assert entry["status"] == "copied" and same


def logs(_lab):
    """Every transfer has one complete JSON entry, in the file and in the container log."""
    entries = [entry for entry in read_log() if entry["event"] == "transfer"]
    printed = compose("logs", "--no-log-prefix", "node-red")
    example = entries[-1]
    print(json.dumps(example, ensure_ascii=False, indent=2).replace(example["source"], "<source bucket>")
          .replace(example["destination"], "<destination bucket>"))
    assert all(set(entry) == FIELDS for entry in entries), "an entry has missing or extra fields"
    assert len({entry["id"] for entry in entries}) == len(entries), "an id is used twice"
    assert example["id"] in printed, "the entry is not in the container log"


TESTS = {"verify": verify, "small": small, "changed": changed, "limits": limits, "large": large,
         "crash": crash, "logs": logs}


def clean(lab):
    """Remove the test files from both buckets, so that they are not billed."""
    for bucket in (lab.source, lab.destination):
        for prefix in ("test/", "test-parts/"):
            keys = [item["Key"] for item in lab.s3("list-objects-v2", bucket, "--prefix", prefix).get("Contents", [])]
            lab.delete(bucket, *keys)


def main():
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description="Test the S3 copy")
    parser.add_argument("tests", nargs="*", metavar="test", help=", ".join(TESTS))
    names = parser.parse_args().tests or list(TESTS)
    if unknown := set(names) - set(TESTS):
        parser.error(f"unknown test: {', '.join(sorted(unknown))}")

    lab, failed = Lab(), []
    try:
        for name in names:
            print(f"\n=== {name}", flush=True)
            started = time.monotonic()
            try:
                TESTS[name](lab)
                result = "PASSED"
            except (AssertionError, SyncError, OSError, KeyError) as error:
                print(repr(error) if isinstance(error, KeyError) else error or "unexpected result")
                failed.append(name)
                result = "FAILED"
            print(f"--- {name} {result} in {time.monotonic() - started:.0f}s", flush=True)
    finally:
        try:
            clean(lab)
            print("\nThe test files were removed from both buckets.")
        except SyncError as error:
            print(f"\nThe test files were not removed: {error}\nRun the tests again to remove them.")
            failed.append("clean up")
    print(f"{len(set(names) - set(failed))} of {len(names)} tests passed")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
