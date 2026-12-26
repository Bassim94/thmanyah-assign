# thmanyah-assign

Infrastructure and broadcast engineering assignment covering cross-platform storage, containerised services, database operations, S3 file movement, infrastructure as code, and a live broadcast pipeline on AWS.

## Progress

<!-- PROGRESS:START -->
**Overall:** `███████░░░░░░░░░░░░░` **39%** (19 of 48 requirements done)

**Demo video:** TBD

| Task | Status | Priority | Requirements done |
|---|---|---|---|
| [01 - Windows ↔ Linux Storage Mount](01-storage-mount/) | 🟢 Done | High | 10 / 10 |
| [02 - Multi-Container Docker Stack](02-docker-stack/) | 🟢 Done | High | 9 / 9 |
| [03 - MSSQL Setup, Backup and Restore](03-mssql-optional/) (optional) | ⚪ To Do | Low | 0 / 5 |
| [04 - S3 Bucket Sync with Node-RED](04-s3-nodered-sync/) | ⚪ To Do | Medium | 0 / 6 |
| [05 - Terraform and Ansible Infrastructure](05-terraform-ansible/) | ⚪ To Do | High | 0 / 7 |
| [06 - AWS Elemental Broadcast Pipeline](06-aws-elemental-broadcast/) | ⚪ To Do | High | 0 / 8 |
| [07 - Demo Video](report/demo-video/) | ⚪ To Do | Medium | 0 / 3 |
<!-- PROGRESS:END -->

Status lives in [`progress.json`](progress.json). The block above is generated from it; do not edit it by hand.

## Architecture

> Placeholder: the architecture diagram will be added to `report/diagrams/`.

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
| `docs-internal/` | Technology notes and engineering justifications |
| [`report/`](report/) | Final report, screenshots, diagrams and demo video notes |
| [`scripts/`](scripts/) | Progress sync and validation |

## Dashboard

Browsers block local file reads from pages opened directly, so serve the repository root:

```bash
python3 -m http.server 8000
```

Then open <http://localhost:8000/dashboard/>.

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
