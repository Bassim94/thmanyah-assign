# Task 01 Runbook

Two hosts share files in both directions over SMB. Linux stores its data on XFS, Windows on NTFS or ReFS, and Prometheus on the Linux host watches disks and mounts.

```text
Linux (Ubuntu 24.04)                         Windows Server 2022
/mnt/winshare            <--- SMB 445 ---    C:\Shares\winshare
/srv/media/linuxshare    --- SMB 445 --->    Z:
Prometheus, Node Exporter, Alertmanager
```

Commands are labelled with where they run: **[AWS]**, **[Workstation]**, **[Linux]** or **[Windows]** (elevated PowerShell). Replace values in `<angle brackets>`. Complete each check before moving on.

## 1. Launch the lab

**[AWS]** Region `us-east-1`.

1. Create an AWS Budget with an email alert. It reports late, so it does not replace the teardown in step 10.
2. Launch both instances in the same subnet:

   | | Linux | Windows |
   |---|---|---|
   | AMI | Ubuntu Server 24.04 LTS (x86_64) | Windows Server 2022 Base |
   | Type | `t3a.small` | `t3.medium` |
   | Extra disk | 5 GB `gp3`, **Delete on termination: Yes** | None |

3. Create one security group per host with only these inbound rules:

   | Security group | Port | Source | Purpose |
   |---|---|---|---|
   | Linux | TCP 22 | My IP | SSH |
   | Linux | TCP 445 | Windows security group | Samba share |
   | Windows | TCP 3389 | My IP | Remote Desktop |
   | Windows | TCP 445 | Linux security group | Windows share |

   Never open 445 to the internet. The monitoring ports stay closed and are reached through SSH.

4. Note both **private** IP addresses. They survive a reboot.

**[Workstation]** From the repository root, copy the files to the Linux host:

```bash
scp -i <key.pem> -r 01-storage-mount ubuntu@<LINUX_PUBLIC_IP>:~
ssh -i <key.pem> ubuntu@<LINUX_PUBLIC_IP>
```

## 2. Create the XFS volume

**[Linux]**

```bash
sudo apt-get update
sudo apt-get install -y xfsprogs cifs-utils samba smbclient sysstat iotop fio
cd ~/01-storage-mount/linux
lsblk -o NAME,SIZE,TYPE,FSTYPE,MOUNTPOINT
```

Find the empty 5 GB disk, usually `/dev/nvme1n1`. Run the preview first, then apply. Formatting is destructive, so the script refuses a disk that is mounted, partitioned or already holds data.

```bash
sudo ./create-xfs-volume.sh --device /dev/nvme1n1 --mount-point /srv/media
sudo ./create-xfs-volume.sh --device /dev/nvme1n1 --mount-point /srv/media --apply
```

**Check:** `findmnt /srv/media` shows `xfs`, and `grep /srv/media /etc/fstab` shows a `UUID=` entry. The UUID matters because NVMe device names can change between boots.

## 3. Prove files larger than 1 TB on XFS

A sparse 2 TB image behaves like a 2 TB disk but uses only the blocks written to it, so this adds no cost.

**[Linux]**

```bash
sudo truncate -s 2T /var/tmp/xfs-2t.img
sudo mkfs.xfs -l size=64m /var/tmp/xfs-2t.img
sudo mkdir -p /mnt/xfs-proof
sudo mount -o loop /var/tmp/xfs-2t.img /mnt/xfs-proof

# Create an 1100 GiB file and write real data into its last megabyte
sudo truncate -s 1100G /mnt/xfs-proof/large.bin
sudo dd if=/dev/urandom of=/mnt/xfs-proof/large.bin bs=1M count=1 seek=1126399 conv=notrunc

ls -lh /mnt/xfs-proof/large.bin    # apparent size: 1.1T
du -h /mnt/xfs-proof/large.bin     # space used: 1.0M
df -hT /mnt/xfs-proof
```

`df` shows about 40 GB used on the empty filesystem. That is space XFS reserves for its own metadata, not data on the real disk.

This proves the size limit, not throughput. Take the screenshot, then clean up:

```bash
sudo umount /mnt/xfs-proof
sudo rm /var/tmp/xfs-2t.img
```

## 4. Create the NTFS and ReFS volumes

Copy `windows/New-LargeVolume.ps1` to `C:\Lab` over Remote Desktop.

**[Windows]**

```powershell
Set-ExecutionPolicy -Scope Process Bypass
cd C:\Lab
.\New-LargeVolume.ps1 -VhdPath C:\Lab\ntfs.vhdx -FileSystem NTFS -DriveLetter N -WhatIf
.\New-LargeVolume.ps1 -VhdPath C:\Lab\ntfs.vhdx -FileSystem NTFS -DriveLetter N
.\New-LargeVolume.ps1 -VhdPath C:\Lab\refs.vhdx -FileSystem ReFS -DriveLetter R

# 1100 GiB file on each volume
fsutil file createnew N:\large.bin 1181116006400
fsutil file createnew R:\large.bin 1181116006400

Get-Item N:\large.bin, R:\large.bin | Select-Object FullName, Length
Get-Volume -DriveLetter N, R | Format-Table DriveLetter, FileSystem, AllocationUnitSize, Size, SizeRemaining
Get-Item C:\Lab\*.vhdx | Select-Object Name, Length
```

**Check:** both files show a length of 1181116006400, while the `.vhdx` files stay far smaller. Stop if free space on `C:` drops sharply.

Clean up after the screenshot:

```powershell
Dismount-DiskImage -ImagePath C:\Lab\ntfs.vhdx
Dismount-DiskImage -ImagePath C:\Lab\refs.vhdx
Remove-Item C:\Lab\ntfs.vhdx, C:\Lab\refs.vhdx
```

For a real blank disk, use `-DiskNumber <n>` instead of `-VhdPath`.

## 5. Windows share mounted on Linux

**[Windows]** Create a dedicated local account and an encrypted share that only this account can reach:

```powershell
$LinuxIp  = '<LINUX_PRIVATE_IP>'
$Password = Read-Host 'Password for svc-linuxmount' -AsSecureString

New-LocalUser -Name svc-linuxmount -Password $Password -PasswordNeverExpires -UserMayNotChangePassword
New-Item -ItemType Directory -Path C:\Shares\winshare -Force
icacls C:\Shares\winshare /grant 'svc-linuxmount:(OI)(CI)M'

New-SmbShare -Name winshare -Path C:\Shares\winshare -ChangeAccess "$env:COMPUTERNAME\svc-linuxmount" -EncryptData $true
New-NetFirewallRule -DisplayName 'SMB from Linux lab host' -Direction Inbound -Protocol TCP -LocalPort 445 -RemoteAddress $LinuxIp -Action Allow

Get-SmbShare winshare | Format-List Name, Path, EncryptData
Get-SmbShareAccess winshare
```

Access needs both the share permission and the NTFS permission.

**[Linux]** Check the port and the CIFS kernel module. Ubuntu cloud kernels may ship the module separately.

```bash
WINDOWS_IP=<WINDOWS_PRIVATE_IP>
nc -zv "$WINDOWS_IP" 445
modinfo cifs >/dev/null 2>&1 || sudo apt-get install -y "linux-modules-extra-$(uname -r)"
```

Store the credentials where only root can read them:

```bash
sudo groupadd -f media
sudo usermod -aG media ubuntu
sudo install -d -m 0700 /etc/samba/credentials
sudo install -m 0600 winshare.credentials.example /etc/samba/credentials/winshare
sudo nano /etc/samba/credentials/winshare      # set the real password
```

Add the persistent mount:

```bash
sudo mkdir -p /mnt/winshare
sudo cp -p /etc/fstab /etc/fstab.before-winshare
grep -q ' /mnt/winshare ' /etc/fstab ||
  sed "s/__WINDOWS_IP__/$WINDOWS_IP/" fstab.example | sudo tee -a /etc/fstab
sudo findmnt --verify
sudo systemctl daemon-reload
sudo systemctl start mnt-winshare.automount
```

**Check:** log out and back in so the `media` group applies, then:

```bash
echo "from linux" > /mnt/winshare/from-linux.txt
findmnt -t cifs                   # expect vers=3.1.1 and seal
df -hT /mnt/winshare
sudo stat -c '%a %U %n' /etc/samba/credentials/winshare   # expect 600 root
```

**[Windows]** `Get-Content C:\Shares\winshare\from-linux.txt`

| Error | Likely cause |
|---|---|
| `mount error(13)` | Wrong password, or missing share or NTFS permission |
| `mount error(113)` or `(115)` | Security group, Windows Firewall or wrong IP |
| `mount error(2)` | Wrong share name |
| `cifs filesystem not supported` | Install the kernel module package above |

`sudo dmesg | tail` gives the detailed reason.

## 6. Linux share mounted on Windows

**[Linux]**

```bash
cd ~/01-storage-mount/linux
WINDOWS_IP=<WINDOWS_PRIVATE_IP>
sudo install -d -m 2770 -o root -g media /srv/media/linuxshare

# Samba-only account with no shell login
sudo useradd --system --no-create-home --shell /usr/sbin/nologin -G media smbwindows
sudo smbpasswd -a smbwindows

sudo cp -p /etc/samba/smb.conf /etc/samba/smb.conf.orig
sed "s/__WINDOWS_IP__/$WINDOWS_IP/" smb.conf | sudo tee /etc/samba/smb.conf >/dev/null
testparm -s
sudo systemctl enable smbd
sudo systemctl restart smbd

smbclient //127.0.0.1/linuxshare -U smbwindows -c ls
```

**[Windows]** `cmdkey` stores the password in Credential Manager so the drive reconnects after sign-in:

```powershell
$LinuxIp = '<LINUX_PRIVATE_IP>'
Test-NetConnection $LinuxIp -Port 445
cmdkey /add:$LinuxIp /user:smbwindows /pass
New-SmbMapping -LocalPath Z: -RemotePath "\\$LinuxIp\linuxshare" -Persistent $true

'from windows' | Set-Content Z:\from-windows.txt
Get-SmbMapping
Get-SmbConnection -ServerName $LinuxIp | Format-List ShareName, UserName, Dialect, Encrypted
```

**Check:** the dialect is 3.1.1 and `Encrypted` is `True`. On **[Linux]**, `cat /srv/media/linuxshare/from-windows.txt` shows the text and `sudo smbstatus` lists the session.

## 7. Reboot test

1. **[Linux]** `sudo reboot`, reconnect, then run:

   ```bash
   uptime
   ls /mnt/winshare
   findmnt -t xfs,cifs
   ```

2. **[Windows]** `Restart-Computer`, sign in, then run `Get-SmbMapping` and `Get-ChildItem Z:\`.
3. **[Linux]** After Windows is back, run `ls /mnt/winshare` again. It should recover without a manual mount.

## 8. Monitoring

**[Linux]**

```bash
sudo apt-get install -y prometheus prometheus-node-exporter prometheus-alertmanager
cd ~/01-storage-mount

sudo install -m 0755 linux/check-storage-mounts.sh /usr/local/sbin/
sudo install -m 0644 linux/check-storage-mounts.service linux/check-storage-mounts.timer /etc/systemd/system/

sudo cp -p /etc/prometheus/prometheus.yml /etc/prometheus/prometheus.yml.orig
sudo cp -p /etc/prometheus/alertmanager.yml /etc/prometheus/alertmanager.yml.orig
sudo install -d /etc/prometheus/rules
sudo install -m 0644 monitoring/storage-alerts.yml /etc/prometheus/rules/
sudo install -m 0644 monitoring/prometheus.yml monitoring/alertmanager.yml /etc/prometheus/

promtool check config /etc/prometheus/prometheus.yml
amtool check-config /etc/prometheus/alertmanager.yml
(cd monitoring && promtool test rules storage-alerts.test.yml)

sudo systemctl daemon-reload
sudo systemctl enable --now check-storage-mounts.timer
sudo systemctl restart prometheus prometheus-alertmanager
```

**Check** after a minute. Expect both `up` values and both mounts to be 1:

```bash
promtool query instant http://localhost:9090 up
promtool query instant http://localhost:9090 storage_mount_up
```

**[Workstation]** Open Prometheus through SSH, then browse to <http://localhost:9090/alerts>:

```bash
ssh -i <key.pem> -L 9090:localhost:9090 ubuntu@<LINUX_PUBLIC_IP>
```

Ubuntu's Alertmanager package does not include the web interface, so use `amtool` on the host. No one is notified until a receiver such as Slack is set in `alertmanager.yml`.

### Manual checks

**[Linux]**

```bash
df -hT                    # capacity; compare Use% with the alert
df -i /srv/media          # inodes
iostat -xzm 5 3           # ignore the first report: it averages since boot
sudo iotop -b -o -n 3     # processes doing I/O now
```

In `iostat`, read `r_await` and `w_await` (latency in ms) and `aqu-sz` (queue depth) first. On SSDs, high `%util` alone does not mean the disk is saturated.

If `iotop` shows no `IO` percentage, run `sudo sysctl kernel.task_delayacct=1`.

**[Windows]** Latency in seconds:

```powershell
Get-Counter '\PhysicalDisk(*)\Avg. Disk sec/Read', '\PhysicalDisk(*)\Avg. Disk sec/Write' -SampleInterval 5 -MaxSamples 3
```

## 9. Trigger each alert

**[Linux]** Start both tests together to save time. Each alert needs about five to ten minutes to fire.

```bash
# Disk usage: fill /srv/media to 87%
size=$(df --output=size -B1 /srv/media | tail -1)
used=$(df --output=used -B1 /srv/media | tail -1)
sudo fallocate -l $((size * 87 / 100 - used)) /srv/media/fill.bin
df -h /srv/media

# Latency: queue more reads than the volume can serve
sudo fio --name=latency --filename=/srv/media/fio.bin --size=256M --rw=randread --bs=4k \
  --iodepth=256 --ioengine=libaio --direct=1 --time_based --runtime=720
```

In a second session, watch the disk and the alerts:

```bash
iostat -xz 5 3
promtool query instant http://localhost:9090 ALERTS
amtool --alertmanager.url=http://localhost:9093 alert
```

If latency stays below 50 ms, record the measured value and lower the threshold for the test. Do not present it as a real incident.

**Mount failure:**

1. **[Windows]** `Stop-Service LanmanServer -Force`
2. **[Linux]** Wait about four minutes. `StorageMountDown` fires for `/mnt/winshare`.
3. **[Windows]** `Start-Service LanmanServer`
4. **[Linux]** The alert clears without a manual mount.

Clean up: `sudo rm /srv/media/fill.bin /srv/media/fio.bin`

## 10. Evidence and teardown

Save to `report/screenshots/`. Hide account IDs, public IP addresses and passwords.

| File | Shows |
|---|---|
| `01-xfs-volume.png` | `xfs_info`, `findmnt` and the fstab entry |
| `01-xfs-1tb-file.png` | `ls -lh` and `du -h` on the 1.1 TB file |
| `01-ntfs-refs-1tb-file.png` | `Get-Volume` and the file lengths |
| `01-windows-to-linux.png` | `findmnt -t cifs` and the shared file |
| `01-linux-to-windows.png` | `Get-SmbConnection` and the shared file |
| `01-after-reboot.png` | `uptime` with both mounts present |
| `01-iostat-iotop-df.png` | Manual checks under load |
| `01-alert-disk.png` | `DiskUsageHigh` firing |
| `01-alert-latency.png` | `DiskReadLatencyHigh` firing |
| `01-alert-mount.png` | `StorageMountDown` firing |

**[AWS]** When the evidence is saved:

1. Terminate both instances. Stopping them still bills for disks.
2. Confirm under EC2 → Volumes that none are left.
3. Confirm under EC2 → Elastic IPs that none are allocated.
4. Delete the two security groups.

## Rollback without terminating

| Change | Undo |
|---|---|
| Windows share on Linux | `sudo systemctl stop mnt-winshare.automount; sudo umount /mnt/winshare`, then remove its fstab line |
| XFS volume | `sudo umount /srv/media`, then remove its fstab line |
| Samba | Restore `/etc/samba/smb.conf.orig` and restart `smbd` |
| Prometheus and Alertmanager | Restore the `.orig` files and restart both services |
| Windows share | `Remove-SmbShare winshare; Remove-LocalUser svc-linuxmount; Remove-NetFirewallRule -DisplayName 'SMB from Linux lab host'` |
| Mapped drive | `Remove-SmbMapping Z: -UpdateProfile; cmdkey /delete:<LINUX_PRIVATE_IP>` |
