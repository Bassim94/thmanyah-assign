# thmanyah-assign

Infrastructure and broadcast engineering assignment covering cross-platform storage, containerised services, database operations, S3 file movement, infrastructure as code, and a live broadcast pipeline on AWS.

## Report

The full report covers every task: the steps, the reasons, diagrams, evidence, and the problems met.

- [Arabic (PDF)](report/Report-Arabic.pdf)
- [English (PDF)](report/Report-English.pdf)

## Progress

<!-- PROGRESS:START -->
**Overall:** `██████████████████░░` **93%** (45 of 48 requirements done)

**Demo video:** TBD

| Task | Status | Priority | Requirements done |
|---|---|---|---|
| [01 - Windows ↔ Linux Storage Mount](01-storage-mount/) | 🟢 Done | High | 10 / 10 |
| [02 - Multi-Container Docker Stack](02-docker-stack/) | 🟢 Done | High | 9 / 9 |
| [03 - MSSQL Setup, Backup and Restore](03-mssql-optional/) (optional) | 🟢 Done | Low | 5 / 5 |
| [04 - S3 Bucket Sync with Node-RED](04-s3-nodered-sync/) | 🟢 Done | Medium | 6 / 6 |
| [05 - Terraform and Ansible Infrastructure](05-terraform-ansible/) | 🟢 Done | High | 7 / 7 |
| [06 - AWS Elemental Broadcast Pipeline](06-aws-elemental-broadcast/) | 🟢 Done | High | 8 / 8 |
| [07 - Demo Video](report/demo-video/) (optional) | 🔵 In Progress | Medium | 0 / 3 |
<!-- PROGRESS:END -->

Status lives in [`progress.json`](progress.json). The block above is generated from it; do not edit it by hand.

## Architecture

Each task works on its own. The number in each box is the task.

```mermaid
flowchart LR
    subgraph pc[This computer]
        t2[02 Docker stack<br>proxy, web page, API, database]
        t3[03 SQL Server<br>with automatic backups]
        t4[04 Node-RED]
        t5[05 VPN client and Ansible]
        t6[06 OBS and HEVC encoder]
    end
    subgraph aws[AWS, Frankfurt]
        a1[01 Windows and Linux servers<br>shared folders and monitoring]
        a4[(04 Two S3 buckets)]
        a5[05 Three VPCs<br>web, app and database]
        a6[06 MediaLive] --> r6[(06 Recording in S3)]
    end
    t4 -->|starts and checks each copy| a4
    t5 -->|WireGuard VPN| a5
    t6 -->|encrypted SRT| a6
```

The AWS parts were deleted after testing to avoid costs. Tasks 01, 04, 05 and 06 can be created again from the code in their folders.

## Demo Video

The link and status appear under [Progress](#progress). Recording notes are in [`report/demo-video/`](report/demo-video/).

## Directory Map

| Path | Contents |
|---|---|
| [`01-storage-mount/`](01-storage-mount/) | Windows ↔ Linux mount, persistence, monitoring and alerting |
| [`02-docker-stack/`](02-docker-stack/) | Database, backend, frontend and reverse proxy on a private network |
| [`03-mssql-optional/`](03-mssql-optional/) | MSSQL setup, automated backup and restore verification (optional) |
| [`04-s3-nodered-sync/`](04-s3-nodered-sync/) | S3 bucket-to-bucket copy with Multi-Part Upload |
| [`05-terraform-ansible/`](05-terraform-ansible/) | Three VPCs, 3-tier network, VPN and server configuration |
| [`06-aws-elemental-broadcast/`](06-aws-elemental-broadcast/) | OBS/vMix to AWS Elemental, recorded to S3 |
| [`dashboard/`](dashboard/) | Progress dashboard |
| [`issues-faced/`](issues-faced/) | Main problems met in each task and how they were solved |
| [`report/`](report/) | Final report in Arabic and English, its source, screenshots and demo video notes |
| [`scripts/`](scripts/) | Progress sync and validation |

## Dashboard

Browsers block local file reads from pages opened directly, so run a small web server in the repository root:

```bash
python3 -m http.server 8000 --bind 127.0.0.1
```

Then open <http://localhost:8000/dashboard/>. If it answers "404", the server was started in another folder. `--bind 127.0.0.1` keeps other computers out, because the folder can also hold local `.env` files and secrets.

## Updating Progress

1. Set `status` in `progress.json` to `todo`, `in_progress`, `testing` or `done`, for the sub-task and its parent task.
2. Tick the matching item in the task folder's `README.md`.
3. Check that everything agrees:

   ```bash
   python3 scripts/sync-dashboard.py
   python3 scripts/validate-progress.py
   ```

Pushing a change to `progress.json` also refreshes the progress block through GitHub Actions. Run `git pull` afterwards to pick up that commit.

## Configuration

Copy `.env.example` to `.env` and fill in local values. Never commit `.env`, keys, state files or `*.tfvars`.
