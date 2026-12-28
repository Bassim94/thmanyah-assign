<div class="cover">
<p class="kicker">Technical report</p>
<p class="title">Infrastructure and Broadcast Engineer Assignment</p>
<p class="subtitle">Storage, containers, databases, file movement, infrastructure as code and live broadcast</p>
<p class="author">Bassim Alamer</p>
<p class="meta">December 2026</p>
<p class="meta">Code: <a href="https://github.com/Bassim94/thmanyah-assign">github.com/Bassim94/thmanyah-assign</a></p>
<p class="meta">Demo video: <a href="https://github.com/Bassim94/thmanyah-assign/tree/main/report/demo-video">10 minutes, in Arabic, in the folder report/demo-video</a></p>
</div>

<!-- toc -->

# Summary

All six technical tasks are finished, including the optional one. Each system was built and tested while running. Five of them were also broken on purpose to see how they recover. The sixth, the broadcast, was measured, corrected and repeated.

| Task | What was built | Main result |
|---|---|---|
| 1. Storage | Windows and Linux servers that share folders in both directions | Both connections return by themselves after a restart. A 2 TB file works on the shared volume. |
| 2. Docker | An application in five containers on private networks | All containers killed at once: working again in 4 seconds, nothing lost |
| 3. SQL Server (optional) | A database with automatic backups | 10,000 deleted rows restored, identical to the original |
| 4. S3 copy | A Node-RED flow that copies files between two buckets | 6.3 GB copied in 10 to 13 seconds. Files up to 48.8 TiB are supported. |
| 5. Terraform and Ansible | Three VPCs with web, app and database servers, reached through a VPN | 8 of 8 tests passed |
| 6. Broadcast | OBS to AWS Elemental MediaLive, recorded in S3 | Full HD, HEVC, 15 Mbps, 192 kbps audio, no dropped frames |

Three ideas guided the work:

- **A system is finished when it has been seen failing and recovering.** The tests stop services, fill disks, delete data and kill programs on purpose.
- **Automate, then explain.** Everything can be created again from the code in the repository. This report explains the steps and the reasons.
- **Spend as little as possible.** What could run on a normal computer ran there for free. The AWS parts were created for the tests and deleted afterwards.

## Where each requirement is answered

| Requirement | Section |
|---|---|
| 1.A Protocol and reason | 1.A |
| 1.B Connection steps | 1.B |
| 1.C Making it permanent | 1.C |
| 1.D Monitoring the connection and the disk | 1.D |
| 1.E Alerts that protect the service level | 1.E |
| 1.F Filesystem for files of 1 TB, with reasons | 1.F |
| 1.G The reverse direction, Linux to Windows | 1.B, direction 2 |
| 2.A Automation | 2.A |
| 2.B Environment variables or a secret manager | 2.B |
| 2.C Recovery from unexpected failure | 2.C |
| 2.D Dividing RAM, CPU and storage | 2.D |
| 3.A to 3.D Database, tables and data, automatic backup, restore | 3.A to 3.D |
| 4 Copy between S3 buckets, Multi-Part Upload, highest limit, logs | 4.A to 4.D |
| 5.A Three VPCs: public, apps and databases | 5.A |
| 5.B Three-tier principle | 5.B |
| 5.C Dividing the network | 5.C |
| 5.D Private access through a VPN | 5.D |
| 6.A Full HD or better | 6.A |
| 6.B Video and audio bitrate, with the BPP formula | 6.B |
| 6.C HEVC | 6.C |
| 6.D Recording in S3 as `.mxf` or `.ts` | 6.D |
| 6.E All steps in detail | 6.E |

## Overall picture

The tasks do not depend on each other. The number in each box is the task.

```mermaid
flowchart LR
    subgraph pc[Local computer]
        t2["<b>2</b> Docker application"]
        t3["<b>3</b> SQL Server, backups"]
        t4["<b>4</b> Node-RED"]
        t5["<b>5</b> VPN client, Ansible"]
        t6["<b>6</b> OBS, HEVC encoder"]
    end
    subgraph aws["AWS, Frankfurt"]
        a1["<b>1</b> Windows and<br>Linux servers"]
        a4[("<b>4</b> Two S3 buckets")]
        a5["<b>5</b> Three VPCs"]
        a6["<b>6</b> MediaLive channel"] --> r6[("<b>6</b> Recording<br>in S3")]
    end
    t3 ~~~ a1
    t4 -->|starts and checks<br>each copy| a4
    t5 -->|WireGuard VPN| a5
    t6 -->|encrypted SRT| a6
```

# Task 1: Storage between Windows and Linux

**Goal:** connect a volume from Windows to Linux with a mount, make it permanent, monitor it, protect its service level, and do the same in the opposite direction.

**What was built:** two AWS servers in one subnet, created with Terraform.

| Direction | Shared folder | Appears as |
|---|---|---|
| 1. Windows to Linux | `D:\media` on Windows Server 2022 (NTFS) | `/mnt/media` on Ubuntu 24.04 |
| 2. Linux to Windows | `/srv/media/share` on Ubuntu 24.04 (XFS) | `Z:` on Windows Server 2022 |

```mermaid
flowchart LR
    d["Windows server<br>D:\media (NTFS)"] -->|SMB 3.1.1, encrypted| m["Linux server<br>/mnt/media"]
    x["Linux server<br>/srv/media/share (XFS)"] -->|SMB 3.1.1, encrypted| z["Windows server<br>drive Z:"]
```

Neither server accepts connections from the internet. Administration goes through AWS Systems Manager. Prometheus, Alertmanager and Grafana run on the Linux server and watch both connections.

## 1.A Protocol: SMB 3.1.1

SMB is the file-sharing protocol built into Windows. Linux supports it with a kernel client (`cifs-utils`) and the Samba server. It is used in both directions.

| Criterion | SMB 3.1.1 | NFS |
|---|---|---|
| On Windows | Built in, client and server | Optional feature |
| On Linux | Client and Samba server | Built in |
| Sign-in | Each user, with a password or Kerberos | By client address and user number, unless Kerberos is added |
| Encryption | Part of the protocol | Needs Kerberos (`krb5p`), or TLS on recent systems |
| Ports | One: TCP 445 | TCP 2049, and more for version 3 |

**Why SMB:** one side is always Windows, where SMB is native. It gives a separate account for each connection and encryption, without a Kerberos domain, and it needs only one port.

**The price:** encryption uses some CPU, and Linux shows all files with one owner. Between Linux servers only, NFS would be the simpler choice.

## 1.B Connection steps, in both directions

Before starting: port 445 is open between the two servers only, and never to the internet. `<WINDOWS_IP>` and `<LINUX_IP>` are the private addresses. To copy the commands, use `01-storage-mount/CONNECTION-STEPS.md`, because a PDF breaks the long lines.

### Direction 1: Windows to Linux

**On Windows**, in PowerShell as Administrator:

```powershell
# 1. An account used only for this share, without administrator rights
$password = Read-Host 'New password for svc_media' -AsSecureString
New-LocalUser svc_media -Password $password -PasswordNeverExpires -UserMayNotChangePassword

# 2. The folder, and who may open it
New-Item -ItemType Directory -Force D:\media
icacls D:\media /inheritance:r /grant 'Administrators:(OI)(CI)F' 'SYSTEM:(OI)(CI)F' 'svc_media:(OI)(CI)M'

# 3. Share it with encryption, and turn off the old SMB 1
Set-SmbServerConfiguration -EnableSMB1Protocol $false -RejectUnencryptedAccess $true -Force
New-SmbShare -Name media -Path D:\media -ChangeAccess svc_media -EncryptData $true

# 4. Only the Linux server may connect
New-NetFirewallRule -DisplayName 'SMB from Linux' -Direction Inbound -Protocol TCP -LocalPort 445 `
  -RemoteAddress '<LINUX_IP>' -Action Allow
```

**On Linux:**

```bash
# 5. Install the client and give the Windows server a name
sudo apt-get update
sudo apt-get install -y cifs-utils
sudo modprobe cifs || sudo apt-get install -y "linux-modules-extra-$(uname -r)"
echo '<WINDOWS_IP> storage-win' | sudo tee -a /etc/hosts

# 6. Save the password in a file that only root can read
sudo install -d -m 0700 /etc/smb
sudo install -m 0600 /dev/null /etc/smb/media.cred
read -rsp 'Password for svc_media: ' password; echo
printf 'username=svc_media\npassword=%s\n' "$password" | sudo tee /etc/smb/media.cred >/dev/null
unset password

# 7. Add the permanent mount (the line is explained in 1.C) and check it
sudo mkdir -p /mnt/media
echo '//storage-win/media /mnt/media cifs credentials=/etc/smb/media.cred,vers=3.1.1,seal,uid=1000,gid=1000,file_mode=0664,dir_mode=0775,_netdev,nofail,x-systemd.automount,x-systemd.mount-timeout=30 0 0' | sudo tee -a /etc/fstab
sudo findmnt --verify

# 8. Start it
sudo systemctl daemon-reload
sudo systemctl start mnt-media.automount
```

**Check:** a file written in `/mnt/media` on Linux can be read in `D:\media` on Windows, and `findmnt -t cifs /mnt/media` shows `vers=3.1.1` and `seal`.

### Direction 2: Linux to Windows (the reverse)

**On Linux:**

```bash
# 1. Install the SMB server
sudo apt-get update
sudo apt-get install -y samba

# 2. An account used only for this share. It cannot sign in to Linux.
sudo useradd --system --user-group --no-create-home --shell /usr/sbin/nologin svc_share
sudo smbpasswd -a svc_share

# 3. The folder, on the XFS volume from 1.F
sudo install -d -m 2770 -o svc_share -g svc_share /srv/media/share

# 4. Keep the original settings, then write the new ones
sudo cp -n /etc/samba/smb.conf /etc/samba/smb.conf.orig
sudo tee /etc/samba/smb.conf >/dev/null <<'CONF'
[global]
   workgroup = WORKGROUP
   server role = standalone server
   server min protocol = SMB3_11
   server smb encrypt = required
   map to guest = never
   disable netbios = yes
   smb ports = 445
   hosts allow = 127.0.0.1 <WINDOWS_IP>
   hosts deny = ALL
   load printers = no
   disable spoolss = yes

[linuxmedia]
   path = /srv/media/share
   valid users = svc_share
   read only = no
   create mask = 0660
   directory mask = 2770
CONF

# 5. Check the settings, then start the server now and at every boot
testparm -s
sudo systemctl enable smbd
sudo systemctl restart smbd
```

**On Windows**, in PowerShell as Administrator:

```powershell
# 6. Give the Linux server a name and check that it answers
Add-Content C:\Windows\System32\drivers\etc\hosts "`r`n<LINUX_IP> storage-linux"
Test-NetConnection storage-linux -Port 445        # TcpTestSucceeded must be True

# 7. The permanent connection. Enter the password from step 2.
$credential = Get-Credential 'storage-linux\svc_share'
New-SmbGlobalMapping -LocalPath Z: -RemotePath \\storage-linux\linuxmedia `
  -Credential $credential -Persistent $true -RequirePrivacy $true
```

**Check:** a file written in `Z:\` on Windows can be read in `/srv/media/share` on Linux, and this command shows `3.1.1` and `True`:

```powershell
Get-SmbConnection -ServerName storage-linux | Format-List ShareName, Dialect, Encrypted
```

![The Windows server: the Linux share as drive Z:, encrypted with SMB 3.1.1, and its own share](../screenshots/01-windows-connections.png "78")

In the project these steps run automatically. The passwords are generated during deployment and kept in AWS Parameter Store, never in Git.

### The same steps, automated

```bash
cd 01-storage-mount/terraform
terraform init
terraform apply                    # two servers, set up on their first start
python ../tests/run_tests.py       # wait several minutes first
terraform destroy                  # to remove everything
```

## 1.C Making the connection permanent

**On Linux** the connection is one line in `/etc/fstab`. Each option has a reason:

| Option | Why it is there |
|---|---|
| `credentials=` | Keeps the password out of `/etc/fstab`, which every user can read |
| `vers=3.1.1` | Refuses to fall back to an older version |
| `seal` | Encrypts the traffic |
| `uid`, `gid`, `file_mode`, `dir_mode` | Set the owner and permissions, which the share does not carry |
| `_netdev`, `nofail` | Wait for the network, and never block the start of Linux if Windows is missing |
| `x-systemd.automount` | Mounts on first use, and again after an outage |

The last option matters most. With `nofail` alone, if Windows starts after Linux, the mount fails once and stays missing.

**On Windows** an ordinary mapped drive belongs to one user and returns only when that user signs in. `New-SmbGlobalMapping -Persistent` belongs to the whole server, so it returns after a restart without anyone signing in.

**Tested:** both servers were restarted at the same time. Both connections and the monitoring returned by themselves.

![The Linux server: the permanent entries in fstab, both filesystems, the space used and the disk load](../screenshots/01-mount-and-disk.png "78")

## 1.D Monitoring the connection and the disk

Alerts about a full disk cannot notice a missing mount: when it disappears, its numbers disappear too, and a rule without data never fires. A small script on each server therefore **reads and writes through the connection every 15 seconds**, with a time limit. This also catches a connection that is listed but frozen.

| Tool | Question it answers |
|---|---|
| `findmnt`, `Get-SmbConnection` | Is the connection open, with the right version and encryption? |
| `/proc/fs/cifs/Stats` | How much was read and written through the connection? |
| `df -h`, `df -i` | How full is the disk, in space and in number of files? |
| `iostat -dxs 5` | Is the disk slow, or are requests waiting? |
| `iotop` | Which program is causing it? |
| `Get-Counter` on Windows | The same for the disk and the share (command below) |
| Node Exporter and Windows Exporter | Collect these numbers all the time |
| Prometheus | Keeps the history and checks the alert rules |
| Grafana | Shows the dashboard |

```powershell
Get-Counter '\PhysicalDisk(*)\Avg. Disk sec/Write', '\SMB Client Shares(*)\Avg. sec/Data Request'
```

What to read in `iostat`. The first report is the average since the start, so read from the second:

- **`await`** is the average time of a request in milliseconds, including waiting. This is what users feel.
- **`aqu-sz`** is the length of the queue. When it rises together with `await`, the disk cannot keep up.
- **`%util`** is the time with at least one request. An SSD serves many requests at once, so 100% does not prove that it is full.

The dashboard shows both connections, their response time and traffic, the throughput and latency of the disks, the space used and the history of the alerts. Writes on the shared disk took about 1 to 3 ms during the tests, and 14 ms during a 300 MB write.

## 1.E Alerts that protect the service level

**The target:** each connection is usable in 99.9% of the checks over 30 days. The remaining 0.1% is the error budget, about 43 minutes a month.

| Alert | Condition | Severity |
|---|---|---|
| `ServiceLevelAtRisk` | Budget used 14.4 times too fast, both in the last hour and in the last 5 minutes | Critical |
| `ServiceLevelDegrading` | Budget used 6 times too fast, both in the last 6 hours and in the last 30 minutes, for 15 minutes | Warning |
| `StorageMountDown` | The connection does not answer for 30 seconds | Critical |
| `StorageMountCheckStale` | No result from the check for 3 minutes | Critical |
| `StorageServerDown` | Windows does not answer for 1 minute | Critical |
| `StorageMountNotWritable` | Readable but not writable for 1 minute | Warning |
| `StorageMountSlow` | The check takes over 1 second, for 5 minutes | Warning |
| `ShareDiskAlmostFull` | Less than 15% free for 1 minute | Warning |
| `LinuxDiskAlmostFull` | System disk below 15% free for 5 minutes | Warning |
| `WindowsDiskSlow`, `LinuxDiskSlow` | Writes take over 100 ms on average, for 5 minutes | Warning |

The first two protect the promise to the user. At 14.4 times the allowed rate, one hour uses 2% of the month's budget, which deserves an immediate alert. The long window ignores a single failed check, and the short one ends the alert soon after recovery. The others point to the cause, or warn before users notice.

```yaml
- alert: ServiceLevelAtRisk
  expr: >-
    (1 - storage:availability:ratio_1h) > 14.4 * 0.001
    and (1 - storage:availability:ratio_5m) > 14.4 * 0.001
  labels: {severity: critical}
```

Alertmanager groups the alerts, holds back those that a bigger failure already explains, and sends the rest to an Amazon SNS topic, which can forward them by email.

<div class="grid">

![Both shares stopped on purpose: the connections are down and the alerts fire](../screenshots/01-alert-firing.png "88")

![The shares are back, and both connections recovered by themselves](../screenshots/01-alert-recovered.png "88")

</div>

The availability in the second picture is still low because the test servers had existed for only a short time. Over 30 days, the same outage would hardly show.

## 1.F A filesystem for files of 1 TB: XFS

The Linux share is on its own XFS volume.

| Criterion | XFS | ext4 | NTFS |
|---|---|---|---|
| Largest file | 8 EiB | 16 TiB with 4 KB blocks | 16 TB with 4 KB clusters, 256 TB with 64 KB |
| Several large writes at once | Very good: independent areas of the disk | Good | Good |
| Grow while in use | Yes | Yes | Yes |
| Shrink | Not in practice | Only when offline | Yes, within limits |

All three can hold a file of 1 TB, so the choice rests on behaviour:

- **Large files written in parallel.** XFS divides the disk into allocation groups that work independently. This suits several video streams at once.
- **Few fragments.** It waits before choosing the place on the disk, so a large file stays in a few long pieces.
- **Room to grow.** Its limit is far above that of ext4, and the volume can grow while in use.

**The price:** an XFS volume cannot be shrunk in practice, so it should start small and grow. It also has checksums for its own structure but not for the contents of files, so important files need their own checksum.

```bash
sudo mkfs.xfs -L media /dev/nvme1n1            # only on an empty disk
sudo mkdir -p /srv/media
uuid=$(sudo blkid -p -s UUID -o value /dev/nvme1n1)
echo "UUID=$uuid /srv/media xfs defaults,noatime,nofail 0 0" | sudo tee -a /etc/fstab
sudo systemctl daemon-reload
sudo mount /srv/media
```

The volume is mounted by its UUID and not by its name, because the name can change. This happened in the tests: the disk was `nvme1n1` at first and `nvme0n1` after a restart.

On Windows the share uses NTFS with 64 KB clusters, which suits large files and raises the NTFS limit.

**Tested:** a file of 2 TB was created on the XFS share, with real data after the 1 TB point, and read from Windows. The file is sparse, which means that empty parts take no space. The test therefore proves the size limit, and not the speed of writing 2 TB.

### Tests and result

All seven tests passed in both directions on 26 December 2026.

| Test | Proves |
|---|---|
| `verify` | Encryption, protected password, XFS and monitoring on both servers |
| `cross` | Files written on each side can be read on the other, in both directions |
| `large-file` | A 2 TB file, with data after the 1 TB point readable from Windows |
| `reboot` | Everything returns after both servers restart |
| `outage` | Losing a share raises the alerts, and the connection recovers by itself |
| `disk-full` | Filling a disk to 90% raises an alert, which clears after cleaning |
| `delivery` | Alerts reach Amazon SNS |

> **My view.** SMB is the right choice whenever one side is Windows. In a studio with only Linux servers I would choose NFS. The mount itself was the easy part. What makes it a service is the check that really reads and writes, and an alert tied to a target that users understand.

**Limits:** no email address was subscribed to the alerts. Prometheus runs on the Linux server that it watches, so in production it should run on a separate one.

# Task 2: An application on Docker

**Goal:** a complete system in Docker, in which several applications talk over a private Docker network.

**What was built:** a small media library. A web page lists, adds and deletes items stored in a database. It runs as five containers.

```mermaid
flowchart LR
    browser(["Browser<br>127.0.0.1:8080"]) --> proxy
    subgraph edge["edge network"]
        proxy["<b>Reverse proxy</b><br>Nginx"]
    end
    subgraph app["app network (internal)"]
        frontend["<b>Frontend</b><br>Nginx"]
        backend["<b>Backend</b><br>FastAPI"]
    end
    subgraph data["data network (internal)"]
        db[("<b>Database</b><br>PostgreSQL")] -->|every<br>6 hours| backup["<b>Backup</b>"]
    end
    proxy -->|"/"| frontend
    proxy -->|"/api/"| backend
    backend --> db
```

| Network | Members | Internet access |
|---|---|---|
| `edge` | Proxy | Yes, needed for the published port |
| `app` | Proxy, frontend, backend | None |
| `data` | Backend, database, backup | None |

- **One way in.** Only the proxy has a published port, and it accepts connections from this computer only.
- **The proxy cannot reach the database,** because they share no network.
- **Names, not addresses.** Containers find each other by name through Docker's DNS.
- **Little to attack.** The containers run without root and without extra Linux rights, and their own files are read-only.

![The application with every service running](../screenshots/02-app.png "72")

## 2.A Automation

One command does the whole deployment. It needs only Docker and Python:

```bash
cd 02-docker-stack
python stack.py up               # then open http://127.0.0.1:8080
```

It creates the settings and random passwords on the first run, builds the images, starts the containers in order, waits until each one is healthy, and checks the web page and the API. Running it again applies changes and keeps the data. The database creates its own tables and user, and a backup runs every 6 hours.

```bash
python stack.py status            # health, restarts, CPU, RAM and disk use
python stack.py backup            # back up now
python stack.py restore latest    # replace the data with the newest backup
python stack.py down              # stop, and keep the data
python tests/run_tests.py         # all tests, including the failures below
```

## 2.B Settings and secrets

- **Settings that are not secret,** such as the name of the database and the port, are environment variables in `.env`.
- **Passwords** are Docker Compose secrets: files that appear under `/run/secrets`, and only in the containers that need them.

Environment variables are not a good place for passwords. They are visible in `docker inspect`, passed to every program the container starts, and often printed in error reports.

```yaml
backend:
  environment:
    DB_HOST: db
    DB_PASSWORD_FILE: /run/secrets/db_app_password   # the path, not the password
  secrets: [db_app_password]
```

Git ignores `.env` and `secrets/`. The backend signs in with its own limited database user: it can read, add and delete items, but cannot change the table. In production, the same files can be filled from AWS Secrets Manager or Vault without changing the containers.

## 2.C Recovery from unexpected failure

| Failure | What happens | Measured |
|---|---|---|
| The computer restarts | Docker starts at sign-in, and `restart: always` starts every container | Working 41 s after Docker opened, with no command |
| Docker restarts | The same rule starts every container again | 5 s after Docker returned |
| Sudden power loss | PostgreSQL replays its log, so confirmed changes are kept | 4 s, 0 of 475 items lost |
| A container fills its RAM | Linux stops only that container (exit code 137), then Docker restarts it | 2 s, the others were not affected |
| The whole computer runs out of RAM | The limits keep the stack to 1 GB in total, and the database is stopped last | Setting checked, not tested |
| An application hangs without crashing | Its health check ends it after 20 s of silence, then Docker restarts it | 24 s |
| The database stops | The page and API stay up, report the problem and reconnect by themselves | 2 s after it returned |
| The disk of the database is lost | The newest backup is restored with one command | All items restored |

Four details make this work:

- **PostgreSQL writes each change to a log on disk before it confirms it.** After a power cut it reads the log again.
- **Docker does not restart an unhealthy container.** It restarts only one that has exited. The health check therefore ends a frozen process itself.
- **The start order counts only for `stack.py up`.** After a restart all containers start together, so the backend must cope without the database and keep trying.
- **The health check of the backend ignores the database.** Otherwise a database problem would also restart a healthy backend.

![The database was stopped on purpose: the page and the backend keep running and report the problem](../screenshots/02-database-down.png "72")

## 2.D Dividing RAM, CPU and storage

| Container | CPU limit | CPU weight | RAM limit | RAM reserved | Highest RAM under load | Storage |
|---|---|---|---|---|---|---|
| Database | 1.0 | 2048 | 512 MB | 256 MB | 108 MB | `db-data` volume |
| Backend | 0.5 | 1024 | 256 MB | 96 MB | 110 MB | None |
| Proxy | 0.5 | 1024 | 64 MB | 16 MB | 7 MB | None |
| Frontend | 0.25 | 512 | 64 MB | 16 MB | 13 MB | None |
| Backup | 0.25 | 256 | 128 MB | 16 MB | 6 MB | `backups` volume, newest 7 files |
| **Total** | **2.5** | | **1 GB** | **400 MB** | | |

The limits are a few lines for each container in `docker-compose.yml`. For the database:

```yaml
db:
  cpus: 1.0                # the most it may use
  cpu_shares: 2048         # its weight when the CPU is busy
  mem_limit: 512m          # above this, only this container is stopped
  memswap_limit: 512m      # the same value, so it cannot use swap
  mem_reservation: 256m    # what it can count on when RAM is short
  oom_score_adj: -500      # stopped last if the whole computer runs out of RAM
  volumes:
    - db-data:/var/lib/postgresql
```

The load was 20 users at once for 20 seconds: about 190 requests per second, no errors, and half of them answered within 104 ms.

- **Measure first, then set the limit.** Each RAM limit is at least twice the highest use measured. The database gets the most, because it uses RAM to cache data.
- **RAM is a hard limit,** with swap turned off, so one container cannot slow the others down.
- **CPU limit and weight.** The limit is the most a container may use. The weight decides who goes first when the CPU is busy, and the database has the highest.
- **Storage** goes only to the containers that keep data. Logs are capped at 30 MB for each container.
- **To serve more users,** raise the CPU limit of the backend first, or run more copies of it behind the proxy. It was the first part to reach its limit.

![Health, limits, use of resources and members of each network](../screenshots/02-status.png "82")

### Tests and result

All seven tests passed on 26 December 2026.

| Test | Proves |
|---|---|
| `verify` | The application works, and the networks, passwords, users and limits are correct |
| `crash` | All containers are killed while items are being saved, and nothing confirmed is lost |
| `database-down` | The page and API stay up without the database and reconnect by themselves |
| `freeze` | A frozen backend is noticed and replaced |
| `memory` | A backend that uses all its RAM is restarted, and the others are not affected |
| `lost-disk` | The database volume is deleted and its data restored from a backup |
| `docker-restart` | The system returns by itself, with its data, after Docker restarts |

> **My view.** "Running" does not mean "working". The most useful hours went into the health checks, because Docker reported everything as healthy while the page was broken. For one server, Docker Compose is enough and easy to understand. With several servers I would move to Kubernetes, which replaces a sick container by itself.

**Limits:** everything runs on one computer, and the backups are on the same disk. In production, the backups belong on another machine, and the proxy needs HTTPS.

# Task 3: SQL Server, backup and restore (optional)

**Goal:** a managed or unmanaged MSSQL database with tables and data, automatic backups, and a restore from a backup.

**What was built:** SQL Server 2022 in Docker. Its own scheduler, SQL Server Agent, makes the backups. They are saved in a normal folder outside the database, so they survive if the server is lost.

```mermaid
flowchart LR
    subgraph sql[SQL Server in Docker]
        db[("<b>Podcasts</b>")] --> agent["<b>SQL Server Agent</b>"]
    end
    agent -->|"every night: full backup<br>every 5 minutes: log backup"| files[/Backups folder/]
    files -->|restore to any moment| db
```

## 3.A The database

The database is called `Podcasts`. It uses the **full recovery model**, which keeps every change in the log until a log backup saves it. This is what makes it possible to return to any moment, and not only to the time of a backup.

```powershell
cd 03-mssql-optional
mkdir backups
"MSSQL_SA_PASSWORD=Aa1-$([guid]::NewGuid())" | Out-File .env -Encoding ascii   # a random password

docker compose up -d --wait
docker compose exec sql sqlcmd -C -b -i /sql/1-create.sql
```

These lines of `1-create.sql` create it. The collation sorts and compares Arabic text correctly.

```sql
CREATE DATABASE Podcasts COLLATE Arabic_100_CI_AS_SC_UTF8;
ALTER DATABASE Podcasts SET RECOVERY FULL;
```

## 3.B Tables and data

| Table | Rows | Contents |
|---|---|---|
| `Shows` | 3 | Podcast shows |
| `Episodes` | 6 | Episodes, each belonging to a show |
| `Plays` | 10,000 | One row for each time an episode was played |

Foreign keys stop an episode without a show, or a play without an episode. Titles can be in Arabic or English. The same file creates and fills the tables. For example:

```sql
CREATE TABLE dbo.Episodes (
    EpisodeId   INT IDENTITY PRIMARY KEY,
    ShowId      INT NOT NULL REFERENCES dbo.Shows (ShowId),
    Title       NVARCHAR(200) NOT NULL,
    PublishedOn DATE NOT NULL,
    Minutes     INT NOT NULL CHECK (Minutes > 0)
);

INSERT INTO dbo.Plays (EpisodeId, PlayedAt)
SELECT value % 6 + 1, DATEADD(MINUTE, value * 2, '2026-12-08')
FROM GENERATE_SERIES(1, 10000);
```

![The version, the tables with their number of rows, and the episodes](../screenshots/03-database.png "52")

## 3.C Automatic backup

```powershell
docker compose exec sql sqlcmd -C -b -i /sql/2-backup.sql     # turns the backups on
docker compose exec sql sqlcmd -C -b -i /sql/3-status.sql     # shows them
```

| Backup | When | Contents |
|---|---|---|
| Full | Every night at 02:00, and each time the server starts | The whole database |
| Log | Every 5 minutes | Only the changes since the last log backup |

- **At most 5 minutes of data** can be lost if the whole server is lost. This is the RPO, the recovery point objective.
- **The full backup at start** covers nights when the computer was off at 02:00.
- **Every backup is checked.** It is written with checksums and read back with `RESTORE VERIFYONLY`.
- **Old backups** are deleted after 7 days, but only after a new full backup succeeds.
- **One backup at a time,** so the order of the files is always clear.

The main commands of `2-backup.sql`, shortened:

```sql
BACKUP DATABASE Podcasts TO DISK = @File WITH CHECKSUM, COMPRESSION;    -- full
BACKUP LOG Podcasts TO DISK = @File WITH CHECKSUM, COMPRESSION;         -- log
RESTORE VERIFYONLY FROM DISK = @File WITH CHECKSUM;                     -- read it back

EXEC dbo.sp_add_jobschedule @job_name = 'Log backup', @name = 'Every 5 minutes',
     @freq_type = 4, @freq_interval = 1, @freq_subday_type = 4, @freq_subday_interval = 5;
```

![The automatic backups, and the last and next run of each job](../screenshots/03-backups.png "58")

## 3.D Restore from a backup

To prove the restore, a script deletes all 10,000 plays like a mistake by a person, and prints the command that brings them back:

```powershell
docker compose exec sql sqlcmd -C -b -i /sql/4-accident.sql
docker compose exec sql sqlcmd -C -b -v StopAt="<the printed time>" -i /sql/5-restore.sql
```

The restore takes a moment in time and then:

1. finds the newest full backup that was finished before that moment, and checks the file
2. disconnects everyone and saves the newest changes, so nothing is lost
3. restores the full backup
4. adds each log backup in order, and stops exactly at that moment
5. opens the database and checks all of it with `DBCC CHECKDB`
6. makes a new full backup, because a restore starts a new history

The main commands of `5-restore.sql`:

```sql
BACKUP LOG Podcasts TO DISK = @File WITH CHECKSUM, COMPRESSION, NORECOVERY;            -- step 2
RESTORE DATABASE Podcasts FROM DISK = @File WITH CHECKSUM, REPLACE, NORECOVERY;        -- step 3
RESTORE LOG Podcasts FROM DISK = @File WITH CHECKSUM, NORECOVERY, STOPAT = @StopAt;    -- step 4
RESTORE DATABASE Podcasts WITH RECOVERY;                                               -- step 5
DBCC CHECKDB (Podcasts) WITH NO_INFOMSGS;
```

![All plays deleted, then restored with the same checksum as before](../screenshots/03-restore.png "61")

### Tests and result

| Test | Result |
|---|---|
| All 10,000 plays deleted, then restored | 10,000 rows returned, with the same checksum (`-1440362365`) |
| A row added after the last automatic backup | Also restored |
| Server and database destroyed, only the backup files left | Restored on a new server, identical |
| A backup older than 7 days | Deleted by the next full backup |
| A moment in the future, or before the first backup | Refused, nothing changed |
| The newest full backup damaged on purpose | Refused, nothing changed |

The checksum is calculated from every value in the table. It shows that the data is the same, and not only the number of rows.

> **My view.** A backup that has never been restored is only a hope. For production I would choose a managed service such as Amazon RDS, which does the backups and the restore to any moment by itself. I ran the database myself here because the task is about showing that work, and it costs nothing.

**Limits:** the backups are on the same computer. A real system would copy them elsewhere, for example to S3 as in Task 4, and encrypt them. The Developer edition is free for tests but not for production.

# Task 4: Copying between S3 buckets with Node-RED

**Goal:** a script, preferably on Node-RED, that copies a file from one S3 bucket to another, uses Multi-Part Upload, raises the size limit as far as possible, and writes suitable logs.

**What was built:** put a file in the source bucket, and Node-RED copies it to the destination within a minute.

```mermaid
flowchart LR
    source[(Source<br>bucket)] --> find["Find new and<br>changed files"]
    find -->|under 100 MiB| single["Copy in<br>one request"]
    find -->|up to 48.8 TiB| multi["Copy in parts<br>(Multi-Part)"]
    find -->|larger: refuse| log
    single --> destination[(Destination<br>bucket)]
    multi --> destination
    destination --> check["Compare<br>checksums"]
    check --> log["Write<br>the log"]
```

**The data never passes through the computer.** Node-RED asks S3 to read a part of one file and store it as a part of another (`UploadPartCopy`). Downloading and uploading again would be limited by the internet line, and AWS charges for data that leaves it.

![The Node-RED flow after copying 94 of 94 parts, with the log entry on the right](../screenshots/04-flow.png "100")

## 4.A Multi-Part Upload

1. **Create** the upload. S3 returns an upload ID.
2. **Copy the parts** in any order, eight at a time. Each part has up to 5 tries, so one failure does not start the whole file over.
3. **Complete** the upload with the list of parts. Only now does the file appear in the bucket.
4. If something goes wrong, **abort** it, which deletes the parts.

Unfinished parts are hidden but still billed. Node-RED removes them when it starts, and a rule on both buckets removes them after one day.

## 4.B The highest size limit

| Limit of S3 | Value | How it is handled |
|---|---|---|
| File copied in one request | 5 GB | Multi-Part starts long before that, at 100 MiB |
| Parts for each file | 10,000 | The parts grow for files above 625 GiB |
| Size of a part | 5 MiB to 5 GiB | The chosen size always stays in this range |
| **Size of a file** | **48.8 TiB** | Supported up to this limit. A larger file is refused before copying, with a log entry. |

A fixed part size is the usual mistake. With parts of 64 MiB, every copy above 625 GiB would fail at part 10,001. Here the size grows with the file:

```text
part size = the larger of 64 MiB and (file size / 10,000), rounded up to a whole MiB
```

| File | Parts | Part size |
|---|---|---|
| 6 GiB | 96 | 64 MiB |
| 625 GiB | 10,000 | 64 MiB |
| 1 TiB | 9,987 | 105 MiB |
| 48.8 TiB | 10,000 | 5 GiB |

```javascript
const needed = Math.ceil(size / LIMITS.parts / MiB) * MiB;
const partSize = Math.min(Math.max(PART_SIZE, needed), LIMITS.maxPart);
return { method: "multipart", parts: Math.ceil(size / partSize), partSize };
```

## 4.C Logs

Each transfer writes one line of JSON, to the container log and to a file for each day. People can read it, and so can tools such as CloudWatch or Loki.

```json
{"time": "2026-12-26T08:36:38.263Z", "event": "transfer", "status": "copied",
 "key": "test/large.bin", "bytes": 6291456000, "method": "multipart", "parts": 94,
 "part_bytes": 67108864, "seconds": 10.131, "mb_per_second": 621,
 "verified_by": "CRC64NVME", "checksum": "amI8iyUgxpw=", "attempt": 1, "error": null}
```

The full line also holds an ID and the names of both buckets. `status` is `copied`, `failed` or `rejected`. Every error goes to the same step as a success, so nothing fails silently.

![The last transfers as a table, including an Arabic file name and a file of 6.3 GB](../screenshots/04-log.png "88")

## 4.D Checking and recovery

**Is the copy identical?** S3 keeps a checksum of the whole file (CRC64NVME), however many parts it was sent in. The two checksums are compared after every copy, and a copy that differs is deleted and made again. The ETag cannot be used for this, because it depends on the number of parts.

| Failure | What happens |
|---|---|
| A request fails | It is tried up to 5 times |
| A copy still fails | The parts are removed, the error is logged, and the file is tried again after 1, 2, 4 minutes and so on, up to 1 hour |
| Node-RED stops during a copy | It restarts, removes the unfinished parts and copies the file again |
| The source changes during a copy | The copy stops and the new version is copied |

**Security:** both buckets are private and accept only encrypted connections. Node-RED has its own role, which can read the source and write the destination and nothing else. Its keys are valid for one hour. No permanent AWS key exists.

### Steps

```bash
cd 04-s3-nodered-sync/terraform
terraform init
terraform apply                 # two buckets and the role
cd ..
python sync.py up               # starts Node-RED, or renews its access
python sync.py logs             # the last transfers
python tests/run_tests.py

python sync.py down             # to remove everything
terraform -chdir=terraform destroy
```

### Tests and result

All seven tests passed on 26 December 2026 against real buckets.

| Test | Proves |
|---|---|
| `verify` | The buckets are private, and Node-RED can do only what it needs |
| `small` | Small, empty and Arabic-named files arrive unchanged |
| `changed` | A changed file is copied again, and only once |
| `limits` | The plan respects the S3 limits up to 48.8 TiB, and a wrong copy is refused |
| `large` | A file of 6.3 GB, too large for one request, is copied in 94 parts and is identical |
| `crash` | Node-RED is killed during a copy, then restarts, cleans up and finishes it |
| `logs` | Every transfer has one complete entry |

The file of 6.3 GB took 10 to 13 seconds, which is 470 to 620 MB per second.

> **My view.** To keep a whole bucket copied for years, I would start with S3 Replication, which does it without a server. Node-RED is better when there are rules: which files, in what order, with which checks and which logs. Its flow can also be read by people who do not write code.

**Limits:** the largest file copied for real was 6.3 GB. Larger sizes were checked by calculation, because storing such files is expensive. A copy that is cut off starts again from the first part.

# Task 5: Infrastructure with Terraform and Ansible

**Goal:** build suitable infrastructure with Terraform or a similar tool, and automate the configuration with Ansible.

**What was built:** three networks with a web server, an app server and a database server. **Terraform** creates what exists in AWS. **Ansible** sets up what is inside the servers, and works through the VPN.

```mermaid
%%{init: {"flowchart": {"subGraphTitleMargin": {"top": 3, "bottom": 28}}}}%%
flowchart LR
    visitor([Visitor]) -->|HTTP 80| web
    admin([Administrator]) -->|"WireGuard<br>UDP 51820"| vpn
    subgraph public["Public VPC<br>10.10.0.0/16"]
        web["<b>web</b><br>Nginx reverse proxy"]
        vpn["<b>vpn</b><br>WireGuard server"]
    end
    subgraph apps["Apps VPC<br>10.20.0.0/16"]
        app["<b>app</b><br>Python service"]
    end
    subgraph dbs["DBs VPC<br>10.30.0.0/16"]
        db[("<b>db</b><br>PostgreSQL")]
    end
    web -->|8080| app
    app -->|5432| db
    vpn -.->|SSH| app
    vpn -.->|SSH| db
```

The administrator reaches `web` by SSH through the same VPN.

## 5.A Three VPCs

| VPC | Server | Job |
|---|---|---|
| Public | `web`, Nginx | Receives visitors and passes each request to the app |
| Apps | `app`, Python | Saves each visit in the database and reads the latest ones back |
| DBs | `db`, PostgreSQL 17 | Keeps the data |

The VPCs are joined by three peering connections, which have no price per hour. A Transit Gateway would cost $0.06 per hour for each VPC. It is worth it with many networks, not with three.

![The website: the request went through three servers, and the visits were read from the database](../screenshots/05-website.png "56")

## 5.B The three-tier principle

Each tier talks only to the next one. The rules are written as a short plan in Terraform. Everything else is blocked, apart from HTTPS for downloading packages:

```hcl
allowed = {
  web-to-app = { from = "web", to = "app", port = 8080 }
  app-to-db  = { from = "app", to = "db", port = 5432 }
  vpn-to-web = { from = "vpn", to = "web", port = 22 }
  vpn-to-app = { from = "vpn", to = "app", port = 22 }
  vpn-to-db  = { from = "vpn", to = "db", port = 22 }
}

open_to_internet = {
  web = { protocol = "tcp", port = 80 }
  vpn = { protocol = "udp", port = 51820 }
}
```

The rules name the tier and not an address, so a new server in a tier needs no new rule. The database is protected three times: by routing, by the firewall, and by PostgreSQL itself, which accepts only the app server with a password.

## 5.C Dividing the network

| VPC | Range | Subnets | Zones | Internet |
|---|---|---|---|---|
| Public | `10.10.0.0/16` | web `10.10.1.0/24` and `10.10.2.0/24`, vpn `10.10.10.0/24` | a, b | Yes |
| Apps | `10.20.0.0/16` | app `10.20.1.0/24` and `10.20.2.0/24` | a, b | None |
| DBs | `10.30.0.0/16` | db `10.30.1.0/24` and `10.30.2.0/24` | a, b | None |

- **The ranges do not overlap,** because connected VPCs must have different addresses.
- **The address explains itself.** The second number shows the VPC, and the third shows the tier and zone, with space for more.
- **Ready for a second server.** Each tier has a subnet in another zone.
- **Each tier has its own route table.** There is no route at all from web to the database.
- **Software without internet.** Amazon Linux keeps its packages in S3, so the private servers install them through a free private S3 endpoint. This replaces a NAT gateway, which has a price per hour.

![Subnets and routes, read from AWS](../screenshots/05-network.png "60")

## 5.D Private access through a VPN

SSH is not open to the internet. The only way to the servers is a WireGuard VPN, which uses one UDP port and does not answer unknown visitors at all.

| Criterion | WireGuard | OpenVPN | AWS Client VPN |
|---|---|---|---|
| Keys and users | One key pair for each device | Certificates, also user names | Company sign-in |
| Speed | Fast, inside the Linux kernel | Usually slower | Managed by AWS |
| Price | About $0.015 per hour (a small server) | Similar | About $0.15 per hour with one person |

- **Only traffic for the three VPCs** goes through the VPN. Normal internet traffic does not.
- **Peering refuses addresses from outside the VPC,** so the VPN server replaces the address of the client with its own (masquerading).
- **No installation on the computer.** The VPN client and Ansible run in a container.

![The VPN connection, SSH to each server, and a second Ansible run with no changes](../screenshots/05-vpn-ansible.png "68")

## 5.E What Ansible does

| Server | Setup |
|---|---|
| All | Name, and SSH with a key only |
| `db` | PostgreSQL 17, accepting only the app server, with one user and one database |
| `app` | The Python service, running as a temporary user without rights to change the system |
| `web` | Nginx as a reverse proxy |

In these two examples, Ansible fills in the address of the app server. The first lets only the app server into PostgreSQL:

```yaml
- name: Let only the app server in, with a password
  ansible.builtin.lineinfile:
    path: /var/lib/pgsql/data/pg_hba.conf
    line: "host thmanyah app {{ hostvars.app.ansible_host }}/32 scram-sha-256"
  notify: Restart PostgreSQL
```

The second is the reverse proxy, which passes every request to the app:

```nginx
location / {
    proxy_pass http://{{ hostvars.app.ansible_host }}:8080;
    proxy_set_header Host $host;
    proxy_set_header X-Web-Server $server_addr;
    proxy_connect_timeout 3s;
}
```

At the end, the playbook sends a request through all three tiers. Running it again changes nothing (`changed=0`), so it is safe to repeat.

**Secrets:** the SSH key, the VPN keys and the database password are generated into a folder that Git ignores. No private key or password is in the Terraform state. The VPN server gets its key from Parameter Store.

### Steps

```bash
cd 05-terraform-ansible
mkdir secrets
ssh-keygen -t ed25519 -C ansible -f secrets/ansible  # leave the passphrase empty

cd workstation
docker compose up -d --build                         # tools container, creates the VPN keys

terraform -chdir=../terraform init
terraform -chdir=../terraform apply                  # then wait about 3 minutes

docker compose up -d --force-recreate                # connects the VPN
docker compose exec workstation wg show              # must show "latest handshake"
docker compose exec workstation ansible-playbook -i inventory.yml site.yml

python ../tests/run_tests.py

docker compose down                                  # to remove everything
terraform -chdir=../terraform destroy
```

### Tests and result

All eight tests passed on 27 December 2026 against the real servers.

| Test | Proves |
|---|---|
| `website` | A visit goes through all three tiers, is written to the database and is read back |
| `private` | The app and database servers have no public address, and SSH is closed from outside |
| `vpn` | SSH reaches all four servers through the VPN. Without it, the database server does not answer. |
| `tiers` | Only the planned paths work. Seven others, and the internet from app and db, are blocked. |
| `secrets` | A wrong password is refused, and no secret is in Git or in the Terraform state |
| `repeat` | Running Ansible and Terraform again changes nothing |
| `failure` | With the database stopped, visitors get a clear message. If the app is killed, it returns by itself. |
| `restart` | After all servers restart, the VPN and the website return with the data |

> **My view.** Three VPCs are a stronger wall than three subnets, because a wrong rule inside one network cannot open a path to another without a route. For a small system, one VPC with three tiers would be enough and simpler. The first thing I would add for production is a second server in each tier behind a load balancer.

**Limits:** each tier has one server, so its failure stops the site. The website uses HTTP, because a certificate needs a domain name. The Terraform state is a local file. A team would keep it in S3 with locking.

# Task 6: Live broadcast to AWS Elemental

**Goal:** broadcast from OBS or vMix to AWS Elemental, in Full HD or better, with at least 12 Mbps of video and 192 kbps of audio, in HEVC, and record it in S3.

```mermaid
flowchart LR
    subgraph pc[Local computer]
        obs["<b>OBS</b><br>1080p30"] -->|"H.264<br>25 Mbps<br>RTMP"| enc["<b>FFmpeg</b><br>in Docker<br>makes HEVC"]
    end
    subgraph aws["AWS, Frankfurt"]
        ch["<b>MediaLive</b><br>SRT input and<br>HEVC channel"] -->|.ts file| s3[(S3<br>bucket)]
    end
    enc -->|"HEVC 15 Mbps<br>AAC 192 kbps<br>encrypted SRT"| ch
```

| Requirement | Asked for | Measured in the recording |
|---|---|---|
| Picture | Full HD or better | 1920 × 1080, 30 frames per second |
| Video bitrate | At least 12 Mbps | 15.00 Mbps |
| Audio bitrate | 192 kbps | 192 kbps, AAC stereo |
| Video format | HEVC | HEVC, Main profile |
| Recording | `.mxf` or `.ts` in S3 | `.ts`, 213 seconds, 449 MB |

## 6.A Picture quality

The picture is Full HD, 1920 × 1080, at 30 frames per second, from OBS to the recording. The test video is the open film Big Buck Bunny, which has the same size and frame rate, so nothing is enlarged and no frame is invented.

## 6.B Bitrate, with the BPP formula

Bits per pixel (BPP) is the number of bits available for each pixel of each frame. It allows different sizes and frame rates to be compared.

```text
BPP = video bitrate / (width × height × frames per second)
    = 15,000,000 / (1920 × 1080 × 30)
    = 0.241
```

| Picture | Bitrate | Frames per second | BPP | |
|---|---|---|---|---|
| 1920 × 1080 | 12 Mbps | 30 | 0.193 | The minimum of the task |
| **1920 × 1080** | **15 Mbps** | **30** | **0.241** | **Chosen** |
| 1920 × 1080 | 15 Mbps | 60 | 0.121 | Half the bits for each frame |
| 3840 × 2160 | 15 Mbps | 30 | 0.060 | Too few bits for each pixel |

**Is 0.241 enough?** A known rule for H.264, the Kush Gauge, gives 0.07 for calm video, 0.14 for medium and 0.28 for fast movement. HEVC needs roughly half of that, so 0.241 is comfortable even for fast movement.

**Why 15 Mbps and not 12:**

- **Always above the minimum.** A setting of exactly 12 can measure slightly below 12.
- **The live encoder needs it.** A fast encoder compresses less efficiently, so it needs more bits for the same quality.
- **The video is encoded again in AWS.** A better source loses less in the second step.
- **The price is the same.** AWS charges one price for inputs between 10 and 20 Mbps.

**What BPP does not say:** it ignores the content and the quality of the encoder. Two videos with the same BPP can look different.

## 6.C HEVC

HEVC (H.265) needs roughly half the bitrate of H.264 for the same quality, but much more processing power.

OBS can make HEVC only with the graphics chip, and the manufacturer has switched this off in the laptop that was used. OBS therefore sends high-quality H.264 inside the computer, and **FFmpeg turns it into HEVC** with the x265 encoder. Only HEVC crosses the internet. The command, shortened:

```bash
ffmpeg -listen 1 -i rtmp://0.0.0.0:1935/live/obs \
  -c:v libx265 -preset ultrafast -pix_fmt yuv420p -s 1920x1080 -r 30 \
  -b:v 15M -maxrate 15M -bufsize 15M \
  -c:a copy -f mpegts "srt://..."
```

**The way to AWS is SRT.** It repairs lost packets within a fixed delay and encrypts the stream with AES-256. RTMP is not encrypted, and on a bad line it falls further and further behind, so it is used only inside the computer.

## 6.D Recording in S3

| Service of AWS Elemental | Job |
|---|---|
| MediaConnect | Moves live video. It does not encode or record. |
| **MediaLive** | **Receives live video, encodes it and records it to S3. Used here.** |
| MediaPackage | Prepares streams for viewers |
| MediaConvert | Converts finished files, not live video |

| | MPEG-TS (`.ts`), chosen | MXF (`.mxf`) |
|---|---|---|
| HEVC in this service | Yes | No. MediaLive does not write MXF, and MediaConvert writes it only with other formats. |
| If the recording is cut off | Playable up to the last packet | May need repair |
| Typical use | Live transmission and recording | Exchange between editing systems and archives |

![The recording in S3, and its measurements](../screenshots/06-recording.png "76")

## 6.E All the steps

**1. Install OBS.** The portable version needs no administrator rights.

```powershell
mkdir $HOME\OBS
cd $HOME\OBS
curl.exe -L -o obs.zip https://github.com/obsproject/obs-studio/releases/download/33.0.3/OBS-Studio-33.0.3-Windows-x64.zip
curl.exe -L -o film.zip https://download.blender.org/demo/movies/BBB/bbb_sunflower_1080p_30fps_normal.mp4.zip
tar -xf obs.zip
tar -xf film.zip
New-Item portable_mode.txt
cd bin\64bit
.\obs64.exe
```

**2. Configure OBS.**

| Page in Settings | Setting | Value |
|---|---|---|
| Stream | Service, server | Custom, `rtmp://127.0.0.1:1935/live` |
| Stream | Stream key | `obs` |
| Output, Streaming | Mode, encoder | Advanced, QuickSync H.264 |
| Output, Streaming | Rate control, bitrate | CBR, 25000 Kbps |
| Output, Streaming | Keyframe interval | 1 second |
| Output, Audio | Track 1 | 192 Kbps |
| Audio | Desktop audio and microphones | Disabled |
| Video | Base and output resolution | 1920x1080 |
| Video | Frames per second | 30 |

Then add the film: **Sources**, **+**, **Media Source**, choose the file and tick **Loop**.

<div class="grid">

![Stream](../screenshots/06-obs-stream.png "88")

![Output](../screenshots/06-obs-output.png "88")

![Audio](../screenshots/06-obs-audio.png "88")

![Video](../screenshots/06-obs-video.png "88")

</div>

**3. Start the encoder and test it without AWS.**

```powershell
cd 06-aws-elemental-broadcast
mkdir recordings, secrets
cd encoder
docker compose up -d --build
```

In OBS, click **Start Streaming**, wait a minute, and click **Stop Streaming**. Then check the result, which must show `hevc (Main)`, `1920x1080`, `30 fps` and `aac`:

```powershell
docker compose run --rm encoder ffprobe -hide_banner /recordings/test.ts
```

**4. Create the AWS part.**

```powershell
cd ..\terraform
terraform init
terraform apply
```

This creates the S3 bucket, the password, a role with its permissions, the list of allowed addresses, the SRT input and the channel. The channel is created switched off. Terraform cannot create an SRT input yet, so it starts a small CloudFormation template for it.

| Part | Settings in `terraform/` |
|---|---|
| Input | SRT listener on port 5050, AES-256, open to one address only |
| Channel | One pipeline (`SINGLE_PIPELINE`), the cheaper class |
| Video | HEVC, 1920 × 1080, 30 frames per second, 15 Mbps constant (CBR), a full picture every 2 seconds |
| HEVC level | Main profile, level 4.1, because level 4 allows only 12 Mbps |
| Audio | AAC, stereo, 48 kHz, 192 kbps |
| Recording | Archive output to S3, MPEG-TS (`.ts`). The file appears when the channel stops, or every 15 minutes. |

**5. Go live.**

```powershell
cd ..
python live.py
```

The script turns the channel on, starts the encoder with the address of AWS, and asks for **Start Streaming** in OBS. It counts down five minutes and shows any alert from AWS. It then stops the channel, also after an error or Ctrl+C, and waits until AWS confirms it.

<div class="grid">

![OBS during the broadcast, with 0 dropped frames](../screenshots/06-obs-live.png "84")

![MediaLive at the same time: running without alerts, with a preview of the picture](../screenshots/06-aws-live.png "100")

</div>

**6. Check the recording.** The command downloads the file from S3 and measures it.

```powershell
python live.py check
```

**7. Delete everything.**

```powershell
cd terraform
terraform destroy
```

**Cost:** the channel costs $3.08 per hour while it is on, and at least 10 minutes are charged for each start ($0.51). The two broadcasts cost about $1 in total.

### Tests and result

The first broadcast met every setting, but it was jumpy. It was measured, corrected and repeated:

| Check | First broadcast | Final broadcast |
|---|---|---|
| Frames dropped by OBS | 306 when checked (7.2%) | **0** |
| Packets lost on the internet line, each minute | 4 to 15% | 1 to 4% |
| Packets that could not be repaired | About 3,200 | **0** |
| Gaps that AWS had to fill | About 13 seconds | **0** |

- **Too much for the encoder.** OBS was sending 50 Mbps, which FFmpeg had to unpack while it was also compressing. 25 Mbps and a lighter preset solved it.
- **Too little time for repair.** The line had short breaks, and one second was not enough to send the packets again. The final broadcast used 4 seconds.

> **My view.** 15 Mbps at 30 frames per second is a good balance for HEVC in Full HD. The lesson was that correct settings do not prove a good broadcast. The picture must be watched and the lost packets counted. For a real event I would use a hardware HEVC encoder, two internet lines, and a standard channel, which runs two pipelines in different zones.

**Limits:** one computer, one line and a single pipeline, so a failure of any of them stops the broadcast. The 4 seconds for repair also add 4 seconds of delay.

<p class="note">The images show frames from Big Buck Bunny, © Blender Foundation, licensed under CC BY 3.0.</p>

# Problems faced and what they taught

| Task | Problem | Cause | Solution |
|---|---|---|---|
| 1 | The alert for a slow Windows disk could never fire | A wrong metric name. Prometheus gives no error for this. | Corrected it, and added a test for the rule |
| 1 | Monitoring did not return after a restart | Docker treated the container as stopped by hand | Changed `unless-stopped` to `always` |
| 2 | The page showed "403 Forbidden" while Docker said "healthy" | The health check asked only if the web server was on | The check now opens the real page |
| 2 | A frozen application was not restarted | Docker marks it as unhealthy and does nothing else | The health check ends the frozen process |
| 3 | A restore finished without an error, but the table was still empty | The chosen moment was in the future, so the delete was repeated too | The script now refuses a future time and prints the exact command |
| 3 | A restore stopped and left the database closed | The chosen full backup was not finished at that moment | It uses the finish time, and checks the file before changing anything |
| 4 | A normal checksum could not prove that large files are identical | The ETag changes with the number of parts | Compared the CRC64NVME checksum of the whole file |
| 5 | The VPN seemed broken | The new server was still installing it, which takes about 3 minutes | Read its start-up log in AWS, and documented the wait |
| 5 | The private servers need software but have no internet | They are private on purpose | A free private path to S3, where the packages are kept |
| 6 | The first broadcast was jumpy | Too high a bitrate from OBS, and too little time for repair | 25 Mbps, a lighter preset and 4 seconds |

The hardest part was making the systems recover without help. Starting them was easy. The real work was in the cases where something looks fine but is not.

# Security, cost and next steps

## Security

- **No secret is in Git.** Passwords and keys are generated during deployment, and kept in ignored folders or in AWS Parameter Store and Secrets Manager.
- **Least rights.** Each service has its own account or role, with only what it needs.
- **Closed by default.** Only what must be public is open: the website and the VPN in Task 5, and the broadcast input for one address in Task 6.
- **Encrypted on the way:** SMB, the VPN, S3 and SRT. The two web pages use HTTP, as mentioned in their limits.

## Cost

| Task | Price while it runs |
|---|---|
| 1. Storage | About $0.08 per hour |
| 2. Docker, 3. SQL Server | Free, on the local computer |
| 4. S3 copy | About $0.025 per GB for a month, and $0.02 per day for looking for new files |
| 5. Terraform and Ansible | About $0.05 per hour for all four servers |
| 6. Broadcast | $3.08 per hour, about $1 for both broadcasts |

Everything on AWS was deleted after the tests, and can be created again from the code.

## What I would add for production

1. **No single point of failure:** two servers in each tier, a managed database with a standby copy, and two lines for the broadcast.
2. **Backups in another place,** encrypted, with a restore tested on a schedule.
3. **HTTPS** with a domain name for every web page.
4. **One monitoring system** for all tasks, on its own server, that sends alerts to a person.
5. **Terraform state in S3** with locking, and every change checked by a second person.

# The repository

| Folder | Contents |
|---|---|
| `01-storage-mount` | Servers, both shares, monitoring, alerts and tests |
| `02-docker-stack` | The five containers, `stack.py` and the failure tests |
| `03-mssql-optional` | SQL Server and the five SQL scripts |
| `04-s3-nodered-sync` | The Node-RED flow, the copy functions, the buckets and tests |
| `05-terraform-ansible` | Networks, servers, VPN, the playbook and tests |
| `06-aws-elemental-broadcast` | The encoder, the MediaLive channel and `live.py` |
| `issues-faced` | The main problems of each task, with causes and solutions |
| `report` | This report, all screenshots and the demo video in Arabic |

Each task folder has a `README.md` with its requirements, commands and evidence. The full output of the tests is in `report/screenshots`, in the files that end with `-tests.png`.
