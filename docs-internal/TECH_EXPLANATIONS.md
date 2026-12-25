# Technology Explanations

> **Purpose:** working notes on the technologies behind Tasks 01 to 06, and the reasoning for each engineering choice. They are kept apart from the deliverables as a study and interview reference, and may or may not be part of the final submission.
>
> To exclude this folder, uncomment `docs-internal/` in `.gitignore` before the first commit. If it is already tracked, also run `git rm -r --cached docs-internal`; earlier commits will still contain it.

Each section is an outline, filled in as its task is built. `TBD` marks anything not yet decided or tested.

## Contents

1. [Protocols and Filesystems](#1-protocols-and-filesystems)
2. [Monitoring and Alerting](#2-monitoring-and-alerting)
3. [Docker Networking, Secrets, Recovery and Limits](#3-docker-networking-secrets-recovery-and-limits)
4. [MSSQL Backup and Restore](#4-mssql-backup-and-restore)
5. [S3 Multi-Part Upload and Node-RED](#5-s3-multi-part-upload-and-node-red)
6. [Terraform, Networking, VPN and Ansible](#6-terraform-networking-vpn-and-ansible)
7. [Broadcast Pipeline](#7-broadcast-pipeline)

## 1. Protocols and Filesystems

*Task 01*

### SMB/CIFS vs NFS

| Criterion | SMB/CIFS | NFS |
|---|---|---|
| Windows and Linux support | TBD | TBD |
| Authentication and permissions | TBD | TBD |
| Encryption | TBD | TBD |
| Large sequential file performance | TBD | TBD |
| Behaviour when the server disappears | TBD | TBD |

### Persistent mounts

- `/etc/fstab` fields and the options used: TBD
- Boot ordering and network dependency (`_netdev`, `nofail`, automount): TBD
- Credential storage: TBD

### Filesystems for files larger than 1 TB

| Criterion | XFS | ext4 | NTFS | ReFS |
|---|---|---|---|---|
| Maximum file size | TBD | TBD | TBD | TBD |
| Large sequential writes | TBD | TBD | TBD | TBD |
| Integrity and repair | TBD | TBD | TBD | TBD |
| Grow and shrink | TBD | TBD | TBD | TBD |

**Decision and justification:** TBD

## 2. Monitoring and Alerting

*Task 01*

- `df`: capacity and inode usage: TBD
- `iostat`: throughput, latency, queue depth and utilisation: TBD
- Detecting a stale or missing mount: TBD
- Prometheus: scrape model, exporters and rules: TBD
- Grafana: data source and dashboards: TBD
- Alertmanager: grouping, routing and silencing: TBD

| Alert | Condition | Duration | Severity |
|---|---|---|---|
| Disk nearly full | TBD | TBD | TBD |
| Mount unavailable | TBD | TBD | TBD |
| High disk latency | TBD | TBD | TBD |

**Decision and justification:** TBD

## 3. Docker Networking, Secrets, Recovery and Limits

*Task 02*

- User-defined bridge networks and internal DNS: TBD
- Published ports vs internal-only services: TBD
- Reverse proxy role: TBD
- Environment variables vs mounted secrets: TBD
- Health checks, start order and restart policies: TBD
- Why an unhealthy container is not the same as a stopped one: TBD
- cgroups: how CPU and memory limits are enforced: TBD
- OOM behaviour and exit code 137: TBD

| Service | CPU | RAM | Storage | Reasoning |
|---|---|---|---|---|
| Database | TBD | TBD | TBD | TBD |
| Backend | TBD | TBD | TBD | TBD |
| Frontend | TBD | TBD | TBD | TBD |
| Reverse proxy | TBD | TBD | TBD | TBD |

**Decision and justification:** TBD

## 4. MSSQL Backup and Restore

*Task 03, optional*

- Recovery models: simple, full and bulk-logged: TBD
- Full, differential and log backups: TBD
- RPO (acceptable data loss) and RTO (acceptable recovery time): TBD
- Scheduling and retention: TBD
- `RESTORE VERIFYONLY` vs a real test restore: TBD
- Integrity checks with `DBCC CHECKDB`: TBD

**Decision and justification:** TBD

## 5. S3 Multi-Part Upload and Node-RED

*Task 04*

- Upload lifecycle: create, upload parts, complete or abort: TBD
- Part size, part count and maximum object size, from current AWS documentation: TBD
- Choosing a part size for a given file size: TBD
- Parallelism, retries and resuming: TBD
- Server-side copy vs download and re-upload: TBD
- ETags and checksums for multi-part objects: TBD
- Cleaning up incomplete uploads with a lifecycle rule: TBD
- Node-RED flow structure and error handling: TBD
- Structured log fields: TBD

**Decision and justification:** TBD

## 6. Terraform, Networking, VPN and Ansible

*Task 05*

### Network plan

| VPC | CIDR | Subnets | Internet access |
|---|---|---|---|
| Public | TBD | TBD | TBD |
| Apps | TBD | TBD | TBD |
| DBs | TBD | TBD | TBD |

- VPC peering vs Transit Gateway, including non-transitive peering: TBD
- Security groups vs network ACLs: TBD
- Allowed traffic between tiers: TBD

### VPN

| Criterion | WireGuard | OpenVPN |
|---|---|---|
| Transport and ports | TBD | TBD |
| Key and user management | TBD | TBD |
| Performance | TBD | TBD |

- Routing VPN clients to the private VPCs: TBD

### Terraform and Ansible

- Provisioning vs configuration responsibilities: TBD
- Remote state, locking and secrets in state: TBD
- Inventory generation, roles and idempotency: TBD

**Decision and justification:** TBD

## 7. Broadcast Pipeline

*Task 06*

### HEVC and bitrate

- HEVC (H.265) vs AVC (H.264): TBD
- Rate control, GOP length and frame rate: TBD

### Bits per pixel (BPP)

```text
BPP = video bitrate (bits/s) / (width × height × frames per second)
```

| Resolution | Bitrate | Frame rate | BPP |
|---|---|---|---|
| 1920 × 1080 | TBD (minimum 12 Mbps) | TBD | TBD |

- What the result says about quality for HEVC: TBD

### AWS Elemental

- Roles of MediaConnect, MediaLive, MediaPackage and MediaConvert: TBD
- Contribution protocol and its HEVC support from OBS or vMix: TBD
- Which service writes the recording to S3: TBD

### MXF vs MPEG-TS

| Criterion | MXF | MPEG-TS |
|---|---|---|
| Typical use | TBD | TBD |
| HEVC support in the chosen AWS service | TBD | TBD |
| Behaviour if recording is interrupted | TBD | TBD |
| Editing workflow support | TBD | TBD |

**Decision and justification:** TBD
