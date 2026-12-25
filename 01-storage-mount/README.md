# Task 01: Windows ↔ Linux Storage Mount

Simulate a shared storage mount between a Windows host and a Linux host, make it persistent, and monitor it.

## Requirements

- [x] Simulate a storage mount between Windows and Linux
- [x] Compare and select the sharing protocol (SMB/CIFS vs NFS)
- [x] Configure a persistent mount through /etc/fstab
- [x] Verify the mount survives a reboot
- [x] Monitor disk usage and disk I/O
- [x] Monitor mount availability
- [x] Configure alerting for disk and mount failures
- [x] Justify the filesystem choice for files larger than 1 TB

## Implementation

Two temporary AWS servers in one private subnet range, created with Terraform:

| Server | Role |
|---|---|
| Windows Server 2022 (`storage-win`) | Shares `D:\media` over SMB 3.1.1 with encryption |
| Ubuntu 24.04 | Mounts the share at `/mnt/media`, runs Prometheus, Alertmanager and Grafana |

Neither server accepts connections from the internet. Administration goes through AWS Systems Manager, and only the Linux server can reach the Windows share.

| Path | Contents |
|---|---|
| `terraform/` | Network, servers, permissions, password and alert topic |
| `windows/` | Creates the data disk, the share and its dedicated account |
| `linux/` | Creates the `fstab` mount and the mount check |
| `monitoring/` | Prometheus rules, alert routing and the Grafana dashboard |
| `tests/` | Checks for the mount, reboot, outage and disk-full cases |

### Protocol: SMB

SMB is built into Windows and supported by the Linux kernel. It authenticates each user and encrypts traffic without extra services. NFS suits Linux-to-Linux sharing, but on Windows it needs an added role and identity mapping, and encryption needs Kerberos.

### Persistent mount

The `/etc/fstab` entry, on one line:

```text
//storage-win/media /mnt/media cifs credentials=/etc/smb/media.cred,vers=3.1.1,seal,uid=1000,gid=1000,file_mode=0664,dir_mode=0775,_netdev,nofail,x-systemd.automount,x-systemd.mount-timeout=30 0 0
```

`_netdev` and `nofail` stop a missing server from blocking boot. `x-systemd.automount` mounts on first access and again after an outage. The password is generated during deployment, kept in AWS Parameter Store and written to a root-only file. It is never in Git or in the Terraform state.

### Monitoring and alerts

A check reads and writes through the mount every 15 seconds, so a mount that is listed but frozen is still reported.

| Alert | Condition | Duration | Severity |
|---|---|---|---|
| `StorageMountDown` | Share does not answer | 30 s | Critical |
| `StorageMountCheckStale` | No check result for 2 minutes | 1 min | Critical |
| `StorageServerDown` | Windows metrics unreachable | 1 min | Critical |
| `StorageMountNotWritable` | Share is readable but not writable | 1 min | Warning |
| `ShareDiskAlmostFull` | Less than 15% free | 1 min | Warning |
| `LinuxDiskAlmostFull` | Less than 15% free | 5 min | Warning |
| `HighDiskLatency` | Writes average over 100 ms | 5 min | Warning |

Alertmanager publishes to an Amazon SNS topic. Set `alert_email` to receive the alerts by email.

### Filesystem for files larger than 1 TB: XFS

XFS is the choice for Linux storage that holds very large media files:

- Its file size limit is 8 EiB, against 16 TiB for ext4 with 4 KiB blocks.
- Allocation groups let several large writes run in parallel.
- Extents and delayed allocation keep large sequential files in few fragments.
- A volume can grow while mounted.

Two limits to plan for: XFS cannot practically be shrunk, and it checksums metadata but not file contents, so important files need their own checksums.

In this setup the shared disk belongs to Windows, so it uses NTFS with 64 KiB clusters, which also supports files over 1 TB. XFS applies when Linux owns the disk.

### Deploy and remove

Requires Terraform 1.11 or later, the AWS CLI and a signed-in profile named `thmanyah`. The servers cost money while they exist.

```bash
cd terraform
terraform init
terraform apply
python3 ../tests/run_tests.py
terraform destroy
```

First boot takes several minutes. Wait until the file `/opt/storage/setup-complete` exists on the Linux server before running the tests.

To open Grafana, start a tunnel with the AWS Session Manager plugin, then browse to <http://localhost:3000/d/storage>:

```bash
aws ssm start-session --profile thmanyah --region eu-central-1 \
  --target "$(terraform output -raw linux_instance_id)" \
  --document-name AWS-StartPortForwardingSession \
  --parameters portNumber=3000,localPortNumber=3000
```

## Validation

All seven tests passed on the deployed servers on 26 December 2026. The configuration also passes `terraform validate`, `shellcheck`, `promtool` (including alert rule unit tests) and `amtool`.

| Test | Proves |
|---|---|
| `verify` | Encrypted SMB mount, intact 64 MB round trip, protected password, working monitoring |
| `cross` | Files written on each side are readable on the other |
| `large-file` | XFS holds a 2 TB sparse file with data past the 1 TB point |
| `reboot` | Mount and monitoring return by themselves after a server reboot |
| `outage` | Stopping the share raises an alert, which clears on recovery |
| `disk-full` | Filling the disk to 90% raises an alert, which clears after cleanup |
| `delivery` | Alerts reach Amazon SNS |

### Evidence

| Image | Shows |
|---|---|
| [Test results](../report/screenshots/01-tests.png) | Output of the full test run, rendered as an image |
| [Mount and disk](../report/screenshots/01-mount-and-disk.png) | `fstab` entry, active mount, `df` and `iostat` output |
| [Healthy](../report/screenshots/01-dashboard-healthy.png) | Dashboard before the outage |
| [Alert firing](../report/screenshots/01-alert-firing.png) | Mount down and one alert firing |
| [Recovered](../report/screenshots/01-alert-recovered.png) | Dashboard after the share returned |
| [Full dashboard](../report/screenshots/01-dashboard-full.png) | All charts, with the alert history |

Limits: the 2 TB file is sparse, so it proves the size limit and not write speed. Alerts were delivered to the SNS topic, with no email address subscribed.
