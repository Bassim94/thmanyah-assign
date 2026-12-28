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

### Networks and the reverse proxy

- **User-defined bridge network:** a private virtual switch. Containers on it find each other by service name through Docker's DNS at `127.0.0.11`. The default bridge has no such names.
- **Internal network:** a bridge with no route out. The database and backend cannot reach the internet, and nothing outside can reach them.
- **Published port:** opens a port on the computer. Only the proxy has one, bound to `127.0.0.1`. Without that address, Docker would accept connections from the whole network. `EXPOSE` in a Dockerfile only documents a port and opens nothing.
- **Reverse proxy:** one entry point that sends `/` to the frontend and `/api/` to the backend. The browser sees one address, so no CORS rules are needed. HTTPS, logging and size limits have one place.
- **DNS caching:** Nginx normally looks a name up once at startup. A container that returns with a new address would then be unreachable. Using a variable in `proxy_pass` with `resolver ... valid=5s` makes it look the name up again.

### Environment variables or mounted secrets

Environment variables suit settings. They are visible in `docker inspect`, passed to every child process and often printed in crash reports. Secrets are mounted as files under `/run/secrets`, only in the containers that list them.

**Limit:** with Compose, a secret is still a plain file on the computer. Encryption at rest needs Docker Swarm secrets or an external secret manager.

### Health checks, start order and restart policies

- **`restart: always` or `unless-stopped`:** both restart after a crash and after a reboot. `unless-stopped` stays down if someone stopped the container by hand, including with `docker kill`. `always` returns when Docker starts again.
- **Start order:** `depends_on` with `service_healthy` works only when Compose starts the stack. After a reboot Docker starts all containers together, so each one must cope with missing neighbours.
- **Unhealthy is not stopped:** Docker marks a container as unhealthy and does nothing else. Swarm and Kubernetes replace it, Compose does not. Here the health check kills the frozen process. The small init process then exits, and the restart policy takes over. A separate "autoheal" container would need the Docker socket, which gives full control of the computer.
- **Live or ready:** live means the process answers. Ready means it can also use the database. Only live decides a restart, because restarting the backend does not fix a database.
- **Reconnecting:** the connection pool doubles its delay after each failed attempt for up to 5 minutes. A limit of 5 seconds makes the next request connect at once instead.

### Running out of memory

- **Control groups (cgroups)** are the kernel feature behind the limits. `memory.max` is a hard limit. `cpu.max` pauses a container that has used its share, so it becomes slower but does not stop.
- **Out of memory in one container:** the kernel kills a process in that container with signal 9. The exit code is 137, which is 128 + 9.
- **Out of memory on the whole computer:** the kernel picks a victim by score. `oom_score_adj: -500` makes the database one of the last choices.
- **Swap** is turned off for the containers by setting `memswap_limit` equal to `mem_limit`. A container that swaps slows the disk for everyone.

### Surviving a power cut

PostgreSQL writes each change to its write-ahead log and flushes it to disk before it confirms the commit. After a crash it replays the log. This protects confirmed changes only. In the crash test a few items were saved without the client receiving the answer, so a client that retries can create duplicates.

A log cannot replace a lost disk. That needs a backup, and changes made after the newest backup are lost: up to 6 hours here. Continuous archiving of the log would reduce that to minutes or less.

### Resource allocation

| Service | CPU | RAM | Storage | Reasoning |
|---|---|---|---|---|
| Database | 1.0 | 512 MB | Volume | 128 MB shared cache, plus memory for up to 40 connections |
| Backend | 0.5 | 256 MB | None | Python uses about 65 MB idle and 110 MB under load |
| Frontend | 0.25 | 64 MB | None | Static files only |
| Reverse proxy | 0.5 | 64 MB | None | Light, but every request passes through it |
| Backup | 0.25 | 128 MB | Volume | Works briefly and has the lowest priority |

**Decision and justification:** measure first, then set each RAM limit to at least twice the highest use. In the load test the backend reached its CPU limit first, at about 190 requests per second. To serve more, raise its CPU limit or run more copies behind the proxy.

### Likely questions

- **Why not one container for everything?** Each part can fail, restart, update and be limited alone.
- **Why Nginx and not Traefik?** The routes are fixed. Traefik finds containers through the Docker socket, which is a security risk that brings no benefit here.
- **Why is the root filesystem read-only?** An attacker or a bug cannot change the program, and data can only go to a volume.
- **What is missing for production?** HTTPS, backups on another machine, monitoring as in Task 01, and more than one server.

## 4. MSSQL Backup and Restore

*Task 03, optional*

### Recovery models

| Model | What the log keeps | Can return to |
|---|---|---|
| Simple | Only what is needed right now | The moment of a full or differential backup |
| **Full (used here)** | Every change, until a log backup saves it | Any moment |
| Bulk-logged | Like full, but large imports are recorded briefly | Any moment, except during such an import |

In the full model, log backups are a must. Without them the log file grows until the disk is full.

### Types of backup

| Type | Contents | Used here |
|---|---|---|
| Full | The whole database | Every night |
| Differential | Everything changed since the last full backup | No. It saves time with large databases, and this one is small. |
| Log | Every change since the last log backup | Every 5 minutes |

A restore needs one full backup and **every** log backup after it, in order. This is the log chain. One missing file ends it.

### RPO and RTO

- **RPO** is how much data may be lost. Here it is 5 minutes if the whole server is lost, because that is the time between log backups.
- **RTO** is how long the recovery may take. This small database returns in seconds. A large one can take hours, so the time must be measured with real data.

### Is the backup good?

| Check | Proves |
|---|---|
| `WITH CHECKSUM` | Damage is noticed while writing and reading |
| `RESTORE VERIFYONLY` | The file is complete and readable. It does not prove that the data inside is correct. |
| `DBCC CHECKDB` | The structure of the database is sound |
| **A real restore** | The only full proof |

### Likely questions

- **Why did you save the log before the restore?** This is the tail-log backup. It holds the changes made after the last automatic backup. Without it they would be lost.
- **Why a full backup after a restore?** A restore to an earlier moment starts a new history. A new full backup gives it a clean starting point.
- **What happens if someone picks the wrong time?** The restore can be repeated with another time, because the backup files are not changed. This happened in the first test.
- **Why compare a checksum and not only the rows?** 10,000 rows could be the wrong 10,000 rows.
- **Why not a managed database such as Amazon RDS?** RDS does the backups and point-in-time restore by itself, and suits production. Here the work had to be visible, and Docker costs nothing.
- **What would improve it?** Copies outside the computer, encryption, an alert when a job fails, and a separate account for each application.

**Decision and justification:** SQL Server 2022 in Docker with the full recovery model, nightly full backups and log backups every 5 minutes. It costs nothing, needs no administrator rights, and can return to any moment since the oldest full backup kept.

## 5. S3 Multi-Part Upload and Node-RED

*Task 04*

### How Multi-Part Upload works

1. **Create** the upload. S3 returns an upload ID.
2. **Send the parts** in any order, several at once. Each part gets a number and an ETag.
3. **Complete** the upload with the list of parts. Only now does the file appear in the bucket.
4. Or **abort** it, which deletes the parts.

Unfinished parts stay in the bucket, hidden and billed, until someone aborts the upload. A lifecycle rule does it after one day, and Node-RED does it when it starts.

### Limits and part size

- One request can copy up to 5 GB. A Multi-Part Upload can have 10,000 parts of 5 MiB to 5 GiB, which gives 48.8 TiB. Older guides still give the previous limit of 5 TB.
- **Formula:** part size = the larger of 64 MiB and file size / 10,000, rounded up to a whole MiB.
- **Small or large parts:** small parts repeat less work after an error but need more requests. Each request costs money and time. 64 MiB is a compromise.

### Copying inside AWS

`UploadPartCopy` tells S3 to read a range of one file and store it as a part of another. The data never leaves AWS. Downloading and uploading again would be limited by the connection of the computer, and AWS charges for data sent out to the internet.

Several parts are copied at the same time. This made the 6.3 GB copy run at 470 to 620 MB per second.

### Is the copy identical?

- **ETag:** for a file sent in one request it is usually the MD5 of the content. For Multi-Part it is a hash of the part hashes followed by the number of parts, so the same file can have two different ETags.
- **CRC64NVME:** a checksum of the whole file that S3 calculates and stores. It does not depend on the parts, so it can be compared without downloading anything.
- **Noticing changes:** each copy stores the ETag of its source as metadata. If the source has another ETag, the file is copied again. Comparing only size and date can miss a change.

### Node-RED

- The flow shows the steps, and the code is in normal JavaScript files that can be tested and reviewed in Git.
- A **Catch** node sends every error to the same log step, so a failure is recorded like a success.
- Files are handled four at a time, with eight parts each. Without a limit, a thousand new files would start a thousand copies.

### Logs

One JSON object per line can be read by people and by tools such as CloudWatch, Loki or `jq`. The most useful fields are the status, the duration, the speed, the attempt number and the error.

### Likely questions

- **Why not S3 Replication?** It does this job natively and would be the first choice for a permanent copy of a whole bucket. The task asks for a script or Node-RED, which also allows custom rules, checks and logs.
- **Why poll every minute and not use events?** Polling is simple and also finds files missed while Node-RED was off. S3 events through a queue would react faster and suit buckets with very many files.
- **Why temporary keys?** A leaked key stops working within the hour. AWS limits it to one hour here because the sign-in itself is temporary (role chaining).
- **What would improve it?** Continuing a cut-off copy from the last finished part, and running it on a server in AWS.

**Decision and justification:** copy inside AWS with Multi-Part Upload and a part size that grows with the file, compare full checksums, and write one log entry per transfer. This reaches the largest file S3 allows, at the lowest cost.

## 6. Terraform, Networking, VPN and Ansible

*Task 05*

### Network plan

| VPC | CIDR | Subnets | Internet access |
|---|---|---|---|
| Public | `10.10.0.0/16` | web in two zones, vpn in one | Yes, through an internet gateway |
| Apps | `10.20.0.0/16` | app in two zones | None. Packages come through a private S3 endpoint. |
| DBs | `10.30.0.0/16` | db in two zones | None. Packages come through a private S3 endpoint. |

- **CIDR:** the number after the slash is the size. A `/16` has 65,536 addresses and a `/24` has 256, of which AWS keeps 5. The ranges must not overlap, or the VPCs cannot be connected.
- **Public or private subnet:** the only difference is the route table. A subnet is public when it has a route to an internet gateway.

### Connecting the VPCs

| | VPC peering | Transit Gateway |
|---|---|---|
| Shape | One connection for each pair | One hub for all |
| Price per hour | None | $0.06 for each VPC |
| Data | $0.01 per GB in each direction between zones, free inside a zone | An extra price per GB |
| Fits | A few VPCs | Many VPCs |

Peering is **not transitive**: if A is connected to B and B to C, A still cannot reach C. Every pair needs its own connection, and both sides need routes.

### Restricting traffic

| | Security group | Network ACL |
|---|---|---|
| Protects | A server | A whole subnet |
| Answers to allowed traffic | Allowed automatically (stateful) | Need their own rule (stateless) |
| Rules | Allow only | Allow and deny, in order |
| Can name another group | Yes, also in a connected VPC | No, only addresses |

Security groups do the work here, and routing is a second layer: web has no route to the database network at all. The network ACLs stay at their default, because a second list of the same rules adds errors more easily than safety.

### VPN

| Criterion | WireGuard | OpenVPN |
|---|---|---|
| Transport and ports | UDP only, one port | UDP or TCP. TCP 443 passes strict firewalls. |
| Key and user management | One key pair for each device, no user accounts | Certificates, and also user names and passwords |
| Performance | Fast, part of the Linux kernel | Usually slower, because it traditionally runs outside the kernel |
| Unknown visitors | No answer at all | Depends on the settings |

- **Routing:** the client sends only the three VPC ranges through the VPN (split tunnel). Normal internet traffic does not pass through AWS.
- **Masquerading:** peering drops traffic from addresses outside the VPC, such as `10.99.0.2`. The VPN server puts its own address on this traffic. The price is that server logs show the VPN server and not the person.
- **Keys:** each side keeps its private key and gives away only the public one.

### Terraform and Ansible

- **Terraform** describes what exists in AWS: networks, servers and rules. **Ansible** describes what is inside a server: packages, files and services.
- **State:** Terraform keeps a list of what it created. Here it is a local file, ignored by Git. A team would keep it in S3 with locking, so two people cannot change it at once.
- **Secrets in state:** normally everything Terraform handles is written to the state in plain text. The VPN key uses a write-only field (`value_wo`), which is sent to AWS and never saved.
- **Idempotency:** running Ansible again changes only what is different. A second run with `changed=0` proves it.
- **Handlers:** a service restarts only if its settings changed.
- **No agent:** Ansible needs only SSH and Python on the servers.

### Likely questions

- **Why three VPCs and not three subnets?** The task asks for it. It is also a stronger wall: a wrong rule inside one VPC cannot open a path to another without a route.
- **How do servers without internet install software?** Amazon Linux keeps its packages in S3, and a free S3 endpoint gives a private path to it. For other sources, a NAT gateway or a private mirror is needed.
- **Why not AWS Client VPN?** It is managed and supports company sign-in, and would suit a team. For one administrator it costs about ten times more.
- **Why is there no SSH from the internet?** Open SSH ports are attacked all the time. WireGuard does not answer unknown visitors, so there is nothing to attack or even find.
- **Why no Ansible roles?** Roles help when several projects share the same setup. Here each part is used once, and one file is easier to read.
- **What would improve it?** A load balancer and a second server for each tier, a managed database with a standby copy, HTTPS with a domain name, and Terraform state in S3.

**Decision and justification:** three VPCs joined by peering, security groups that name each tier, and WireGuard as the only way in. This follows the 3-tier model at about $0.05 per hour, without the hourly price of a Transit Gateway, NAT gateway or Client VPN.

## 7. Broadcast Pipeline

*Task 06*

### The path of the picture

| Step | Format | Why |
|---|---|---|
| OBS to FFmpeg | H.264, 25 Mbps, RTMP | Stays inside the PC, so a high bitrate costs nothing |
| FFmpeg to MediaLive | HEVC, 15 Mbps, SRT | Crosses the internet: small, encrypted and repairable |
| MediaLive to S3 | HEVC, 15 Mbps, MPEG-TS | The recording |

### HEVC and bitrate

- **HEVC (H.265) vs AVC (H.264):** HEVC needs roughly half the bitrate for the same quality, but much more processing power. H.264 plays on almost every device. HEVC support is common in newer ones.
- **CBR (constant bitrate):** the same bitrate all the time. Easy scenes waste some bits, but the line and the receiver always know what to expect. This suits live contribution. Variable bitrate suits files.
- **GOP (group of pictures):** the distance between two complete pictures. The pictures between them store only the changes. Here it is 2 seconds. A shorter GOP recovers faster after an error, and a longer one compresses better.
- **Preset:** how hard the encoder tries. `ultrafast` leaves enough processor time for a live picture, and the extra bitrate makes up for its lower efficiency.
- **Profile, level and tier:** a promise about what a player must be able to handle. Level 4 in the Main tier allows only 12 Mbps, so 15 Mbps needs level 4.1.

### Bits per pixel (BPP)

```text
BPP = video bitrate (bits/s) / (width × height × frames per second)
```

| Resolution | Bitrate | Frame rate | BPP |
|---|---|---|---|
| 1920 × 1080 | 12 Mbps (the minimum) | 30 | 0.193 |
| 1920 × 1080 | **15 Mbps (chosen)** | 30 | **0.241** |
| 1920 × 1080 | 15 Mbps | 60 | 0.121 |
| 3840 × 2160 | 15 Mbps | 30 | 0.060 |

- **What the result says:** a known rule of thumb for H.264, the Kush Gauge, gives 0.07 for calm video, 0.14 for medium and 0.28 for fast movement. HEVC needs roughly half, so 0.241 is comfortable even for fast movement.
- **What it does not say:** BPP ignores the content and the quality of the encoder. Two videos with the same BPP can look different.

### AWS Elemental

| Service | Role |
|---|---|
| MediaConnect | Moves live video reliably. It does not encode or record to S3. |
| **MediaLive** | Receives live video, encodes it and can record it to S3. **Used here.** |
| MediaPackage | Prepares streams for viewers, with rewind and copy protection |
| MediaConvert | Converts finished files, not live video |

- **Contribution protocol:** SRT, which carries HEVC, is encrypted and keeps a fixed delay. RTMP is not encrypted, and it waits for every lost packet, so its delay grows on a bad line.
- **How SRT repairs the line:** the receiver keeps a few seconds in memory and asks for missing packets again. If one arrives after this time, it is lost for good. A longer time is safer but adds delay. The rule is a small multiple of the round trip (about 110 to 160 ms here), plus the longest break to survive.
- **What was measured:** with 1 second, about 3,200 packets were lost for good. With 4 seconds, up to 4.4 % of the packets were lost each minute and all of them were repaired.
- **Which service writes the recording:** the Archive output group of MediaLive. The file appears after the channel stops, or every 15 minutes in a longer broadcast.

### MXF vs MPEG-TS

| Criterion | MXF | MPEG-TS |
|---|---|---|
| Typical use | Exchange between editing systems and TV archives | Live transmission and recording |
| HEVC support in the chosen AWS service | None. MediaLive does not write MXF, and MediaConvert writes it only with other formats. | Yes |
| Behaviour if recording is interrupted | The index may be missing, and the file may need repair | Playable up to the last packet |
| Editing workflow support | Very good: timecode, many audio tracks and metadata | Basic. Often converted first. |

### Likely questions

- **Why is there an encoder between OBS and AWS?** OBS makes HEVC only with the graphics chip, and Dell has switched HEVC off on this laptop. FFmpeg does it on the processor.
- **Could OBS send H.264 and MediaLive make the HEVC?** Yes, and the recording would still be HEVC. Here the whole path over the internet is HEVC too, which is the safer reading of the task.
- **Why was the first broadcast jumpy?** The encoder could not unpack 50 Mbps and compress at the same time, so OBS dropped frames. At 25 Mbps it has time for both.
- **What happens if the script crashes?** It stops the channel in every case it can see: errors, Ctrl+C, or OBS never connecting. If the PC itself switches off, the channel must be stopped with `python live.py stop` or in the AWS console.
- **What would improve it?** A second encoder and line, a standard channel with two pipelines, an AWS alarm for a channel left on, and a hardware HEVC encoder.

**Decision and justification:** OBS, FFmpeg and SRT into a single-pipeline MediaLive channel that records MPEG-TS. It is the shortest path that gives HEVC from the PC to S3, with a repairable and encrypted line, for about $0.51 for each broadcast of up to 10 minutes.
