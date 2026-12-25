# Connection Steps

How to connect the two servers by hand, in both directions, over SMB 3.1.1 with encryption.

| Direction | Shared folder | Appears as |
|---|---|---|
| [1. Windows to Linux](#direction-1-windows-to-linux) | `D:\media` on Windows | `/mnt/media` on Linux |
| [2. Linux to Windows](#direction-2-linux-to-windows) | `/srv/media/share` on Linux | `Z:` on Windows |

These steps use the same settings as the automated setup, which passed all its tests in both directions.

**Before you start**

- Windows Server 2022, with PowerShell opened as Administrator.
- Ubuntu 24.04, with an account that can use `sudo`.
- TCP port 445 open between the two servers only. Never open it to the internet.
- Replace `<WINDOWS_IP>` and `<LINUX_IP>` with the private IP addresses.

## Direction 1: Windows to Linux

### On Windows: share the folder

1. Create an account used only for this share. It has no administrator rights.

   ```powershell
   $password = Read-Host 'New password for svc_media' -AsSecureString
   New-LocalUser svc_media -Password $password -PasswordNeverExpires -UserMayNotChangePassword
   ```

2. Create the folder and limit who can open it.

   ```powershell
   New-Item -ItemType Directory -Force D:\media
   icacls D:\media /inheritance:r /grant 'Administrators:(OI)(CI)F' 'SYSTEM:(OI)(CI)F' 'svc_media:(OI)(CI)M'
   ```

3. Share it with encryption, and turn off the old SMB 1 protocol.

   ```powershell
   Set-SmbServerConfiguration -EnableSMB1Protocol $false -RejectUnencryptedAccess $true -Force
   New-SmbShare -Name media -Path D:\media -ChangeAccess svc_media -EncryptData $true
   ```

4. Let only the Linux server connect.

   ```powershell
   New-NetFirewallRule -DisplayName 'SMB from Linux' -Direction Inbound -Protocol TCP -LocalPort 445 -RemoteAddress '<LINUX_IP>' -Action Allow
   ```

### On Linux: connect to the folder

5. Install the SMB client and give the Windows server a name.

   ```bash
   sudo apt-get update
   sudo apt-get install -y cifs-utils
   sudo modprobe cifs || sudo apt-get install -y "linux-modules-extra-$(uname -r)"
   echo '<WINDOWS_IP> storage-win' | sudo tee -a /etc/hosts
   ```

6. Save the password in a file that only root can read.

   ```bash
   sudo install -d -m 0700 /etc/smb
   sudo install -m 0600 /dev/null /etc/smb/media.cred
   read -rsp 'Password for svc_media: ' password; echo
   printf 'username=svc_media\npassword=%s\n' "$password" | sudo tee /etc/smb/media.cred >/dev/null
   unset password
   ```

7. Add the permanent connection to `/etc/fstab`.

   ```bash
   sudo mkdir -p /mnt/media
   echo '//storage-win/media /mnt/media cifs credentials=/etc/smb/media.cred,vers=3.1.1,seal,uid=1000,gid=1000,file_mode=0664,dir_mode=0775,_netdev,nofail,x-systemd.automount,x-systemd.mount-timeout=30 0 0' | sudo tee -a /etc/fstab
   sudo findmnt --verify
   ```

8. Start it.

   ```bash
   sudo systemctl daemon-reload
   sudo systemctl start mnt-media.automount
   ```

### Check direction 1

On Linux:

```bash
echo 'hello from Linux' > /mnt/media/from-linux.txt
findmnt -t cifs /mnt/media
```

On Windows:

```powershell
Get-Content D:\media\from-linux.txt
```

Expected: `findmnt` lists `//storage-win/media` with `vers=3.1.1` and `seal`, and Windows prints `hello from Linux`.

## Direction 2: Linux to Windows

### On Linux: share the folder

1. Install the SMB server.

   ```bash
   sudo apt-get update
   sudo apt-get install -y samba
   ```

2. Create an account used only for this share. It cannot sign in to Linux.

   ```bash
   sudo useradd --system --user-group --no-create-home --shell /usr/sbin/nologin svc_share
   sudo smbpasswd -a svc_share
   ```

3. Create the folder. `/srv/media` is where the XFS disk for large files is mounted.

   ```bash
   sudo install -d -m 2770 -o svc_share -g svc_share /srv/media/share
   ```

4. Keep a copy of the original configuration, then write the new one.

   ```bash
   sudo cp -n /etc/samba/smb.conf /etc/samba/smb.conf.orig
   sudo tee /etc/samba/smb.conf >/dev/null <<'EOF'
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
   EOF
   ```

5. Check the configuration, then start the server now and at every boot.

   ```bash
   testparm -s
   sudo systemctl enable smbd
   sudo systemctl restart smbd
   ```

### On Windows: connect to the folder

6. Give the Linux server a name and check that it answers.

   ```powershell
   Add-Content C:\Windows\System32\drivers\etc\hosts "`r`n<LINUX_IP> storage-linux"
   Test-NetConnection storage-linux -Port 445
   ```

   Continue when `TcpTestSucceeded` is `True`.

7. Create the permanent connection. Enter the password from step 2 when asked.

   ```powershell
   $credential = Get-Credential 'storage-linux\svc_share'
   New-SmbGlobalMapping -LocalPath Z: -RemotePath \\storage-linux\linuxmedia -Credential $credential -Persistent $true -RequirePrivacy $true
   ```

   A global mapping belongs to the whole server, so it returns after a restart without anyone signing in. An ordinary mapped drive returns only when its user signs in.

### Check direction 2

On Windows:

```powershell
Set-Content -Encoding ascii Z:\from-windows.txt 'hello from Windows'
Get-SmbGlobalMapping
Get-SmbConnection -ServerName storage-linux | Format-List ShareName, Dialect, Encrypted
```

On Linux:

```bash
sudo cat /srv/media/share/from-windows.txt
```

Expected: the dialect is `3.1.1`, `Encrypted` is `True`, and Linux prints `hello from Windows`.

## Check that both connections are permanent

Restart both servers. Then, without reconnecting anything by hand:

| Server | Command | Expected |
|---|---|---|
| Linux | `ls /mnt/media` | Lists `from-linux.txt` |
| Windows | `Get-ChildItem Z:\` | Lists `from-windows.txt` |

## If it does not connect

| Message | Likely cause |
|---|---|
| Linux: `mount error(13)` | Wrong password, or no permission on the share or folder |
| Linux: `mount error(113)` or `(115)` | Firewall, security group or wrong IP address |
| Linux: `mount error(2)` | Wrong share name |
| Windows: `The network path was not found` | Port 445 is blocked, or the server name is wrong |
| Windows: `Access is denied` | Wrong password, or the Windows address is missing from `hosts allow` |

`sudo dmesg | tail` on Linux and `sudo journalctl -u smbd` for the Samba server give more detail.
