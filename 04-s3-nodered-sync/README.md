# Task 04: S3 Bucket Sync with Node-RED

Copy files between S3 buckets using Node-RED or a script, with Multi-Part Upload and structured logs.

## Requirements

- [x] Prepare source and destination S3 buckets
- [x] Build the copy workflow (Node-RED flow or script)
- [x] Implement Multi-Part Upload for large files
- [x] Document and handle maximum upload limits
- [x] Produce structured logs for each transfer
- [x] Verify copied files against the source

## Implementation

Put a file in the source bucket, and Node-RED copies it to the destination within a minute. The data moves inside AWS and never passes through the computer that runs Node-RED.

```mermaid
flowchart LR
    source[(Source bucket)] --> find[Find new and<br>changed files]
    find --> plan{How large?}
    plan -->|under 100 MiB| single[Copy in one request]
    plan -->|up to 48.8 TiB| multi[Multi-Part copy]
    plan -->|larger| log
    single --> destination[(Destination bucket)]
    multi --> destination
    destination --> check[Compare checksums]
    check --> log[Write the log]
```

| Path | Contents |
|---|---|
| `terraform/` | Two private buckets and the role Node-RED works with |
| `node-red/flow/flows.json` | The Node-RED flow |
| `node-red/s3-copy.js`, `node-red/plan.js` | The copy functions the flow calls, and the choice of part size |
| `docker-compose.yml`, `sync.py` | Starting and operating Node-RED |
| `tests/` | Tests against the real buckets |

### Multi-Part Upload and the maximum file size

Files from 100 MiB are copied in parts, eight at a time. A failed part is sent again on its own, without starting the whole file over.

| S3 limit | Value | How it is handled |
|---|---|---|
| File copied in one request | 5 GB | Multi-Part starts long before that, at 100 MiB |
| Parts per file | 10,000 | Parts are 64 MiB, and grow for files above 625 GiB |
| Part size | 5 MiB to 5 GiB | The chosen size always stays in this range |
| **File size** | **48.8 TiB** | Supported up to this limit. A larger file is refused before copying, with a log entry. |

A fixed part size is the usual mistake. With 64 MiB parts, every copy above 625 GiB would fail at part 10,001. Here the size grows with the file, so the only limit left is that of S3 itself:

| File | Parts | Part size |
|---|---|---|
| 6 GiB | 96 | 64 MiB |
| 625 GiB | 10,000 | 64 MiB |
| 1 TiB | 9,987 | 105 MiB |
| 48.8 TiB | 10,000 | 5 GiB |

### Logs

Each transfer writes one line of JSON, to the container log and to a file for each day:

```json
{"time": "2026-12-26T08:36:38.263Z", "event": "transfer", "status": "copied", "key": "test/large.bin",
 "bytes": 6291456000, "method": "multipart", "parts": 94, "part_bytes": 67108864, "seconds": 10.131,
 "mb_per_second": 621, "verified_by": "CRC64NVME", "checksum": "amI8iyUgxpw=", "attempt": 1, "error": null}
```

The entry also has a unique ID and both bucket names. `status` is `copied`, `failed` or `rejected`. `python sync.py logs` shows the last transfers as a table, and the Node-RED sidebar shows them live.

### Checking each copy

S3 keeps a CRC64NVME checksum of the whole file, however many parts it was sent in. The two checksums are compared after every copy. A copy that differs is deleted and made again. The ETag cannot be used for this, because it depends on the number of parts.

If an older source file has no such checksum, only the size is compared, and the log says `"verified_by": "size"`.

### When something fails

| Failure | What happens |
|---|---|
| A request fails | It is tried up to 5 times |
| A copy still fails | The parts are removed, the error is logged, and the file is tried again after 1, 2, 4 minutes and so on, up to 1 hour |
| Node-RED stops during a copy | It restarts, removes the unfinished parts and copies the file again |
| The source file changes during a copy | The copy stops and the new version is copied |
| The buckets cannot be read | The container is marked unhealthy, and the reason is logged |

A rule on both buckets removes unfinished parts after one day. They are invisible in the console but still billed.

### Security

- Both buckets block public access and accept only encrypted connections.
- Node-RED uses its own role. It can read the source and write the destination, and cannot change the source or list other buckets.
- It receives temporary keys, valid for one hour. No permanent AWS key exists. On a server in AWS, it would use the role of that server, with nothing to renew.
- The editor accepts connections from this computer only and asks for a generated password.

### Deploy and remove

Requires Terraform 1.11 or later, Docker, Python 3.9 or later, the AWS CLI and a signed-in profile named `thmanyah`.

```bash
cd terraform
terraform init
terraform apply
cd ..
python sync.py up        # start, or renew the one-hour access
python sync.py logs      # last transfers
python tests/run_tests.py
```

The editor is at <http://127.0.0.1:1880>, with the user `admin` and the password in `secrets/editor_password`.

To remove everything, including the files in both buckets:

```bash
python sync.py down
terraform -chdir=terraform destroy
```

Storage costs about $0.025 per GB for a month, and looking for new files every minute about $0.02 per day.

## Validation

All seven tests passed on 26 December 2026 against the real buckets.

| Test | Proves |
|---|---|
| `verify` | The buckets are private, and Node-RED can do only what it needs |
| `small` | Small, empty and Arabic-named files arrive unchanged, with their content type and metadata |
| `changed` | A changed file is copied again, and only once |
| `limits` | The plan respects the S3 limits up to 48.8 TiB, and a wrong copy is refused |
| `large` | A 6.3 GB file, too large for one request, is copied in 94 parts and is identical |
| `crash` | Node-RED is killed during a copy, then restarts, cleans up and finishes it |
| `logs` | Every transfer has one complete entry |

Over several runs the 6.3 GB file took 10 to 13 seconds, or 470 to 620 MB per second. The test builds it inside AWS from smaller files, so nothing large is uploaded.

### Evidence

| Image | Shows |
|---|---|
| [Flow](../report/screenshots/04-flow.png) | The Node-RED flow after copying 94 of 94 parts, with the log entry |
| [Log](../report/screenshots/04-log.png) | Transfers as a table |
| [Test results](../report/screenshots/04-tests.png) | Output of the full test run, rendered as an image |

Limits: the largest file copied for real was 6.3 GB. Sizes up to 48.8 TiB were checked by calculation, because storing such files is expensive. Files deleted from the source stay in the destination. Tags and access lists are not copied. A copy that is cut off starts again from the first part.
