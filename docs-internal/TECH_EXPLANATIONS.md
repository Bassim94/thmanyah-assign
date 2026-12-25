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
| Windows and Linux support | Built into Windows; Linux kernel client (`cifs`) | Native on Linux; an added role on Windows Server |
| Authentication and permissions | Per user (NTLMv2 or Kerberos), Windows ACLs | Usually trusts client addresses and user IDs; Kerberos for real authentication |
| Encryption | Built into SMB 3 | Kerberos (`krb5p`) or TLS on recent kernels |
| Large sequential file performance | Good; multichannel can use several links | Good; often lighter between Linux hosts |
| Behaviour when the server disappears | `soft` by default: calls return an error after a timeout | `hard` by default: calls wait until the server returns |

### Persistent mounts

- `/etc/fstab` fields: source, mount point, type, options, dump, check order. The last two are 0 because a network share is not dumped or checked locally. Options used: `vers=3.1.1` and `seal` (encryption), plus fixed ownership and modes, because the share does not carry Linux permissions.
- Boot ordering: `_netdev` waits for the network, `nofail` lets the server boot without the share, and `x-systemd.automount` mounts on first access. The automount also restores the mount after an outage.
- Credential storage: a root-only file (mode 600) referenced from `fstab`, which every user can read. The password comes from AWS Parameter Store.

### Filesystems for files larger than 1 TB

| Criterion | XFS | ext4 | NTFS | ReFS |
|---|---|---|---|---|
| Maximum file size | 8 EiB | 16 TiB (4 KiB blocks) | 8 PB on Server 2019 and later (2 MB clusters) | 35 PB |
| Large sequential writes | Strong; parallel allocation groups | Good | Good with 64 KiB clusters | Good; copy-on-write |
| Integrity and repair | Metadata checksums, `xfs_repair` offline | Metadata checksums, `e2fsck` offline | Journal, `chkdsk` | Metadata checksums, optional data checksums |
| Grow and shrink | Grow online; no practical shrink | Grow online; shrink offline | Both online | Grow only |

**Decision and justification:** SMB 3.1.1 for the share, because one side is Windows and it brings authentication and encryption with it. XFS for Linux storage holding files over 1 TB: ext4 stops at 16 TiB per file, and XFS is built for large parallel sequential writes. The cost is that a volume cannot practically be shrunk, so start small and grow. The lab share itself is on NTFS because Windows owns that disk.

## 2. Monitoring and Alerting

*Task 01*

- `df`: `df -h` shows capacity and `df -i` shows inodes. A disk can refuse new files with space left if its inodes run out.
- `iostat -xz 1`: `rkB/s` and `wkB/s` are throughput, `r_await` and `w_await` latency, `aqu-sz` queue depth. `%util` near 100 does not mean saturated on SSDs, which serve requests in parallel, so latency is the better signal.
- Detecting a stale or missing mount: a mount can be listed but frozen, so the check reads and writes through it with a time limit. A second alert fires if the check itself stops reporting.
- Prometheus: pulls metrics from each exporter every 15 seconds and evaluates the alert rules. `for` makes a condition last before it fires, which avoids alerts on brief blips.
- Grafana: reads from Prometheus. The data source and dashboard are files, so a rebuilt server gets the same view.
- Alertmanager: groups related alerts, sends them to Amazon SNS and holds back warnings that a lost mount or server already explains. Silences mute alerts during planned work.

| Alert | Condition | Duration | Severity |
|---|---|---|---|
| Disk nearly full | Less than 15% free | 1 min (share), 5 min (Linux) | Warning |
| Mount unavailable | Read through the mount fails | 30 s | Critical |
| High disk latency | Writes average over 100 ms | 5 min | Warning |

**Decision and justification:** Prometheus, Alertmanager and Grafana on the Linux client, because the client's view of the mount is what users depend on. The limit is that this server cannot report its own failure; production would add an external check.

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
