# Task 01: Windows ↔ Linux Storage Mount

Connect a Windows server and a Linux server in both directions, make the connections permanent, and monitor them against a service level.

## Requirements

- [x] Simulate a storage mount between Windows and Linux
- [x] Compare and select the sharing protocol (SMB/CIFS vs NFS)
- [x] Configure a persistent mount through /etc/fstab
- [x] Verify the mount survives a reboot
- [x] Monitor disk usage and disk I/O
- [x] Monitor mount availability
- [x] Configure alerts that protect a service level target
- [x] Create a filesystem for files of 1 TB and justify the choice
- [x] Repeat the connection in reverse, from Linux to Windows
- [x] Document the connection steps for both directions

## Implementation

Two temporary AWS servers in one subnet, created with Terraform:

| Direction | Shared folder | Appears as |
|---|---|---|
| Windows to Linux | `D:\media` on Windows Server 2022 (NTFS) | `/mnt/media` on Ubuntu 24.04 |
| Linux to Windows | `/srv/media/share` on Ubuntu 24.04 (XFS) | `Z:` on Windows Server 2022 |

Neither server accepts connections from the internet. Administration goes through AWS Systems Manager, and only the two servers can reach each other's share. Prometheus, Alertmanager and Grafana run on the Linux server.

| Path | Contents |
|---|---|
| [`CONNECTION-STEPS.md`](CONNECTION-STEPS.md) | How to make both connections by hand |
| `terraform/` | Network, servers, permissions, passwords and alert topic |
| `windows/` | Windows share, the `Z:` mapping and its check |
| `linux/` | XFS volume, Linux share, the `fstab` mount and its check |
| `monitoring/` | Service level and alert rules, alert routing and the Grafana dashboard |
| `tests/` | Checks for both connections, reboot, outage, full disk and large files |

### Protocol: SMB

SMB 3.1.1 is used in both directions. It is built into Windows and supported on Linux by the kernel client and Samba. It authenticates each user and encrypts traffic without extra services. NFS suits Linux-to-Linux sharing, but on Windows it needs an added role and identity mapping, and encryption needs Kerberos.

### Permanent connections

**On Linux**, one line in `/etc/fstab`:

```text
//storage-win/media /mnt/media cifs credentials=/etc/smb/media.cred,vers=3.1.1,seal,uid=1000,gid=1000,file_mode=0664,dir_mode=0775,_netdev,nofail,x-systemd.automount,x-systemd.mount-timeout=30 0 0
```

`_netdev` and `nofail` stop a missing server from blocking boot. `x-systemd.automount` mounts on first access and again after an outage.

**On Windows**, a persistent global mapping. It belongs to the server instead of a user, so it returns after a restart without anyone signing in.

Each direction has its own account and password. The passwords are generated during deployment and kept in AWS Parameter Store. They are never in Git or in the Terraform state.

### Monitoring

Each server checks its own connection every 15 seconds by reading and writing through it, so a connection that is listed but frozen is still reported. The dashboard shows status, response time, traffic, disk throughput and latency, space used and alert history.

### Service level and alerts

**Target:** each connection is usable for 99.9% of checks over 30 days. That allows about 43 minutes of downtime, the error budget.

| Alert | Condition | Severity |
|---|---|---|
| `ServiceLevelAtRisk` | Budget used 14.4 times too fast, both in the last hour and in the last 5 min | Critical |
| `ServiceLevelDegrading` | Budget used 6 times too fast, both in the last 6 hours and in the last 30 min, for 15 min | Warning |
| `StorageMountDown` | Connection does not answer for 30 s | Critical |
| `StorageMountCheckStale` | No check result for 3 min | Critical |
| `StorageServerDown` | Windows metrics unreachable for 1 min | Critical |
| `StorageMountNotWritable` | Readable but not writable for 1 min | Warning |
| `StorageMountSlow` | Check takes over 1 s, for 5 min | Warning |
| `ShareDiskAlmostFull` | Less than 15% free for 1 min | Warning |
| `LinuxDiskAlmostFull` | System disk below 15% free for 5 min | Warning |
| `WindowsDiskSlow`, `LinuxDiskSlow` | Writes average over 100 ms for 5 min | Warning |

The first two protect the target. The others point to the cause, or warn before users notice. Alertmanager publishes to an Amazon SNS topic. Set `alert_email` to receive the alerts by email.

### Filesystem for files of 1 TB: XFS

The Linux share is stored on its own XFS volume, mounted by UUID at `/srv/media`. XFS was chosen because:

- Its file size limit is 8 EiB, against 16 TiB for ext4 with 4 KiB blocks.
- Allocation groups let several large writes run in parallel.
- Extents and delayed allocation keep large sequential files in few fragments.
- A volume can grow while mounted.

Two limits to plan for: XFS cannot practically be shrunk, and it checksums metadata but not file contents, so important files need their own checksums.

The Windows share uses NTFS with 64 KiB clusters, which also supports files over 1 TB.

### Deploy and remove

Requires Terraform 1.11 or later, the AWS CLI and a signed-in profile named `thmanyah`. The servers cost money while they exist.

```bash
cd terraform
terraform init
terraform apply
python3 ../tests/run_tests.py
terraform destroy
```

First boot takes several minutes. Before running the tests, wait until `/opt/storage/setup-complete` exists on Linux and `C:\setup\setup-complete` exists on Windows.

To open Grafana, start a tunnel with the AWS Session Manager plugin, then browse to <http://localhost:3000/d/storage>:

```bash
aws ssm start-session --profile thmanyah --region eu-central-1 \
  --target "$(terraform output -raw linux_instance_id)" \
  --document-name AWS-StartPortForwardingSession \
  --parameters portNumber=3000,localPortNumber=3000
```

## Validation

All seven tests passed in both directions on the deployed servers on 26 December 2026. The configuration also passes `terraform validate`, `shellcheck`, `promtool` (including alert rule unit tests) and `amtool`.

| Test | Proves |
|---|---|
| `verify` | Encrypted SMB, protected password, XFS volume and working monitoring on both servers |
| `cross` | In both directions, files written on each side are readable on the other |
| `large-file` | A 2 TB file on the XFS share, with data past the 1 TB point readable from Windows |
| `reboot` | Both connections and the monitoring return after both servers restart |
| `outage` | Losing either share raises the outage and service level alerts, and it recovers alone |
| `disk-full` | Filling either shared disk to 90% raises an alert, which clears after cleanup |
| `delivery` | Alerts reach Amazon SNS |

### Evidence

| Image | Shows |
|---|---|
| [Test results](../report/screenshots/01-tests.png) | Output of the full test run, rendered as an image |
| [Linux server](../report/screenshots/01-mount-and-disk.png) | `fstab` entries, active mounts, `df` and `iostat` output |
| [Windows server](../report/screenshots/01-windows-connections.png) | Mapped Linux share, encrypted connection and own share |
| [Healthy](../report/screenshots/01-dashboard-healthy.png) | Both connections up, before any outage |
| [Alert firing](../report/screenshots/01-alert-firing.png) | Both connections down, with outage and service level alerts |
| [Recovered](../report/screenshots/01-alert-recovered.png) | Both connections back, with availability still below target |
| [Full dashboard](../report/screenshots/01-dashboard-full.png) | All charts and the alert history of the test runs |

Availability on the dashboard covers only the short life of the test servers, so a planned one-minute outage lowers it far more than it would over 30 days.

Limits: the 2 TB file is sparse, so it proves the size limit and not write speed. Alerts were delivered to the SNS topic, with no email address subscribed.
