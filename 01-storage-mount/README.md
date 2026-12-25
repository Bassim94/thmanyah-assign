# Task 01: Windows ↔ Linux Storage Mount

Simulate a shared storage mount between a Windows host and a Linux host, make it persistent, and monitor it.

## Requirements

- [ ] Simulate a storage mount between Windows and Linux
- [ ] Compare and select the sharing protocol (SMB/CIFS vs NFS)
- [ ] Configure a persistent mount through /etc/fstab
- [ ] Verify the mount survives a reboot
- [ ] Monitor disk usage and disk I/O
- [ ] Monitor mount availability
- [ ] Configure alerting for disk and mount failures
- [ ] Justify the filesystem choice for files larger than 1 TB

## Implementation

Follow [`RUNBOOK.md`](RUNBOOK.md) from launch to teardown.

| Path | Purpose |
|---|---|
| `linux/create-xfs-volume.sh` | Format an empty disk as XFS and mount it by UUID |
| `linux/fstab.example`, `linux/winshare.credentials.example` | Persistent mount of the Windows share |
| `linux/smb.conf` | Samba share for the Windows host |
| `linux/check-storage-mounts.*` | Mount check, run every 30 seconds by systemd |
| `windows/New-LargeVolume.ps1` | Create an NTFS or ReFS volume |
| `monitoring/` | Prometheus and Alertmanager configuration, alert rules and rule tests |

## Design

- **Protocol:** SMB 3.1.1 in both directions, encrypted, with one dedicated account per share.
- **Filesystem:** XFS on Linux for large sequential media files; NTFS as the general Windows choice, with ReFS as an alternative for dedicated data volumes.
- **Alerts:** disk usage from 85%, disk latency above 50 ms, and unavailable mounts.

## Validation

TBD: results and screenshots are added after the lab run.
