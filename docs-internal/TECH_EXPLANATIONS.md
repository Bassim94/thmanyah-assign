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

SMB is a file-sharing protocol native to Windows. NFS is its counterpart in the Unix world. "CIFS" strictly means the old SMB 1.0 dialect, but Linux still uses the name for its client, so `mount -t cifs` with `vers=3.1.1` is modern SMB.

| Criterion | SMB 3.1.1 | NFS |
|---|---|---|
| Windows support | Built in, client and server | Optional feature, depending on edition |
| Linux support | `cifs-utils` client, Samba server | Built in |
| Authentication | Per user, with a password or Kerberos | Client address and numeric user IDs by default; Kerberos for real user authentication |
| Permissions | Windows ACLs | Unix modes and NFSv4 ACLs |
| Encryption | Built into the protocol | Kerberos `krb5p`, or TLS on recent systems |
| Ports | TCP 445 | TCP 2049 for NFSv4; NFSv3 needs more |

**Decision: SMB 3.1.1 in both directions.** One side is always Windows, where SMB is native. It gives per-user authentication and encryption without a Kerberos domain, and needs a single port.

**Tradeoff:** encryption costs CPU, and the mount presents all files as one Linux owner and group. Between Linux hosts only, NFS would be simpler and the better choice.

### Persistent mounts

| fstab option | Why it is there |
|---|---|
| `credentials=` | Keeps the password out of `/etc/fstab`, which every user can read |
| `vers=3.1.1` | Refuses fallback to an older dialect |
| `seal` | Encrypts traffic |
| `uid`, `gid`, `file_mode`, `dir_mode` | Sets the Linux owner and permissions, which the share does not carry |
| `_netdev` | Marks the mount as dependent on the network |
| `nofail` | A missing server does not block boot |
| `x-systemd.automount` | Mounts on first access, and retries later if the server was down |

The last option matters most. With `nofail` alone, if Windows starts after Linux the mount fails once and stays missing.

In the other direction, Windows uses `New-SmbGlobalMapping -Persistent`. An ordinary mapped drive belongs to one user and returns only when that user signs in. A global mapping belongs to the server.

The XFS volume is mounted by UUID, because NVMe device names can change between boots. This happened in the tests: the volume was `nvme1n1` at first and `nvme0n1` after a restart. Samba is set to start only if that volume is mounted, so Windows is never offered an empty folder from the system disk.

### Filesystems for files larger than 1 TB

All four filesystems support files over 1 TB. The choice therefore rests on behaviour, not on the limit.

| Criterion | XFS | ext4 | NTFS | ReFS |
|---|---|---|---|---|
| Maximum file size | 8 EiB | 16 TiB with 4 KB blocks | Depends on cluster size: 16 TB at 4 KB, 256 TB at 64 KB | 35 PB |
| Parallel writes | Independent allocation groups | Good, but less parallel | Good | Good |
| Integrity | Metadata checksums | Metadata checksums | Journal, no data checksums | Metadata checksums, optional for data |
| Grow online | Yes | Yes | Yes | Yes |
| Shrink | Not in practice | Offline only | Yes, within limits | No |

**XFS over ext4 on Linux**

- It divides the disk into allocation groups that work independently, which suits several large streams at once.
- It creates inodes as needed, so a large volume does not reserve a fixed number up front.
- Its file size limit is far above ext4's 16 TiB, which leaves room for growth.

**Tradeoff:** XFS cannot be shrunk in practice, so volumes should start small and grow. ext4 also handles large files well and remains a sound choice for general system disks. The benefit for this workload has not been benchmarked here.

**NTFS or ReFS on Windows**

- **NTFS** is the default: it can boot, and supports quotas, file compression and the widest range of software.
- **ReFS** suits dedicated data volumes. It can detect corruption, and can repair it when paired with redundant Storage Spaces. It cannot be used as an ordinary boot volume in Server 2022, and lacks some NTFS features.
- The share in this task is on NTFS with 64 KB clusters, which reduces allocation overhead for large files and raises the NTFS limits. Small files waste more space.

### Proving the size limit cheaply

A sparse file has a large apparent size but only uses blocks that hold data. The test creates a 2 TB sparse file on the shared 5 GB XFS volume, writes real data beyond the 1 TB point, and reads it back from Windows. This proves addressing beyond 1 TB. It does not prove performance or behaviour with 1 TB of real data. The test covers XFS only.

### Likely questions

- **Why not SMB 1.0?** It is obsolete and insecure, and modern Windows disables it by default.
- **What happens if Windows goes down?** Access to the share returns errors after a timeout, boot is unaffected, the mount alert fires, and the mount returns by itself.
- **Why does the credentials file still hold plain text?** Linux needs the password at boot. It is generated during deployment and copied from AWS Parameter Store. Root-only permissions and a dedicated low-privilege account limit the exposure. In a domain, Kerberos would remove it.

## 2. Monitoring and Alerting

*Task 01*

| Tool | Question it answers | Limitation |
|---|---|---|
| `df -h`, `df -i` | How full is it, in space and inodes? | Only this moment |
| `iostat -xz` | Is the disk slow or queueing? | First report averages since boot |
| `iotop` | Which process is causing it? | Needs root, no history |
| Node Exporter | Exposes the same data as metrics | Stores nothing |
| Prometheus | Stores history and evaluates rules | Does not notify |
| Alertmanager | Groups, silences and routes alerts | Needs a receiver to reach anyone |
| Grafana | Dashboards, provisioned from files | Shows data, stores none |

### Reading iostat

- `r_await`, `w_await`: average milliseconds per request, including time in the queue. This is what applications feel.
- `aqu-sz`: average queue depth. When it rises together with latency, the disk cannot keep up.
- `%util`: time with at least one request active. SSDs serve many requests in parallel, so 100% does not prove saturation.

### Detecting a missing mount

Disk usage alerts cannot catch this: when a mount disappears, its metrics disappear too, and a rule with no data never fires. A small script on each server therefore reports 1 or 0 for its connection every 15 seconds, after reading and writing through it with a time limit. This also catches a mount that is listed but frozen. A separate alert covers the script itself going silent.

### Service level

- **Indicator (SLI):** the share of checks in which the connection could be read. **Objective (SLO):** 99.9% over 30 days. An SLA is the promise made to a customer, usually set lower than the SLO.
- **Error budget:** the 0.1% that may fail, about 43 minutes in 30 days.
- **Burn rate:** how fast the budget is being used. At 14.4 times the allowed rate, one hour uses 2% of the month's budget, which deserves an immediate alert. At 6 times, six hours use 5%.
- **Two windows per alert:** the long one ignores a single failed check, and the short one stops the alert soon after recovery.

**Limit:** the Windows check goes silent if the whole Windows server is down, so that time is not counted against the Linux to Windows target. `StorageServerDown` covers that case.

### Alert rules

| Alert | Condition | Severity |
|---|---|---|
| `ServiceLevelAtRisk` | Budget used 14.4 times too fast over 1 hour and 5 minutes | Critical |
| `ServiceLevelDegrading` | Budget used 6 times too fast over 6 hours and 30 minutes, for 15 min | Warning |
| `StorageMountDown` | Connection does not answer for 30 s | Critical |
| `StorageMountCheckStale` | No check result for 2 minutes | Critical |
| `StorageServerDown` | Windows metrics unreachable for 1 min | Critical |
| `StorageMountNotWritable` | Readable but not writable for 1 min | Warning |
| `StorageMountSlow` | Check takes over 1 s, for 5 min | Warning |
| `ShareDiskAlmostFull` | Less than 15% free for 1 min | Warning |
| `LinuxDiskAlmostFull` | System disk below 15% free for 5 min | Warning |
| `WindowsDiskSlow`, `LinuxDiskSlow` | Writes average over 100 ms for 5 min | Warning |

- **Durations** filter out short spikes, at the cost of a slower alert.
- **15% free** leaves time to act. On a very large volume, a fixed amount of free space or a time-to-full forecast may work better.
- **100 ms** is a starting point well above the latency measured below. It should be tuned for each workload.
- **Latency formula:** the increase in time spent on I/O divided by the increase in completed requests.
- **Self-healing:** Windows starts its file-sharing service again when another program asks for it. In one test run the share returned after 32 seconds, before the outage alert was due. The outage test therefore disables the service while it runs.
- **Inhibition:** Alertmanager holds back warnings that a lost mount or server already explains.

**Tradeoff:** Prometheus runs on the Linux host it monitors, because the client's view of the mount is what users depend on. It goes down with that host. In production it would run separately, with an external check on Prometheus itself.

### Measured results

| Test | Result |
|---|---|
| Write latency on the shared disk | About 1 to 3 ms during the tests, 14 ms during a 300 MB write |
| Time from first failed check to `StorageMountDown` | About 30 s |
| Recovery after the share returned | Automatic, no manual mount |
| Restart of both servers at the same time | Both connections and the monitoring returned alone |
| 2 TB file on the XFS share | Full size and data past 1 TB visible from Windows |
| Service level alert | Fired during the outage, cleared about 5 minutes after recovery |
| Latency alert under real load | Not triggered on the servers; covered by a rule unit test |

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
