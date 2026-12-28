# Issues Faced

The main problems met while building each task, and how they were solved.

## The three best examples

### 1. A health check that said "healthy" while the page was broken

*Task 02*

- **Problem:** the website showed `403 Forbidden`, but Docker reported every container as healthy.
- **Cause:** the build step locked the web page folder. The health check only asked "is the web server on?", not "does the page open?"
- **Fix:** corrected the folder permissions, and made the health check open the real page.
- **Lesson:** a health check must test what the user sees.

### 2. An alert that could never fire

*Task 01*

- **Problem:** the slow-disk alert for Windows looked correct but had no data behind it.
- **Cause:** the metric name in the rule was wrong. Prometheus gives no error for this. The rule just stays silent.
- **Fix:** corrected the name and added a test for the rule.
- **Lesson:** an alert is not finished until it has been seen firing.

### 3. A frozen application that Docker did not restart

*Task 02*

- **Problem:** Docker restarts a container that crashes, but not one that hangs.
- **Cause:** Docker only marks it as "unhealthy" and takes no action.
- **Fix:** after 20 seconds without an answer, the health check ends the frozen process. Docker then restarts the container.
- **Result:** working again 24 seconds after freezing, with no help.
- **Lesson:** "running" does not mean "working".

## Task 01: Storage mount

| Problem | Cause | Fix |
|---|---|---|
| The first version did not cover the whole brief | It connected Windows to Linux only, without the reverse direction or a permanent XFS disk | Checked every point against the original text and added what was missing |
| Monitoring did not return after a reboot | Docker treated the container as stopped by hand, because of how its settings had been reloaded | Changed the restart rule from `unless-stopped` to `always` |
| The outage alert did not fire in one test | Windows turned file sharing back on by itself after 32 seconds, before the alert was due | The test now keeps the service disabled until the alert fires |
| Proving support for 1 TB files without paying for a large disk | The test disk was only 5 GB | Used a sparse file: 2 TB in size, almost no space used. It proves the size limit, not the speed. |
| The first AWS sign-in used the root account | The browser was already signed in as root | Signed out and created a separate user for the project |

## Task 02: Docker stack

| Problem | Cause | Fix |
|---|---|---|
| The website seemed down after restarting the PC | Windows opens start-up apps one at a time, and Docker's turn came after 4 minutes | Waited. It returned alone, and the delay is now documented. A Linux server does not have it. |
| Docker's "start at sign-in" setting would not save | Docker was switched off in the Windows start-up apps list | Switched it on in Windows Settings |
| The backend could take minutes to reconnect to the database | The connection library waits longer after each failed attempt | Limited the retries to 5 seconds, so the next request connects at once. It now takes about 2 seconds. |
| A few items were saved during the crash test without the user getting a reply | The crash came after saving but before the answer was sent | Nothing was lost. A user who tries again could create a duplicate, so this is written down as a known limit. |

## Task 03: SQL Server

| Problem | Cause | Fix |
|---|---|---|
| The first restore finished without an error, but the table was still empty | The chosen moment was in the future, so the restore repeated the delete as well | Found the time of the delete in the log backup and restored to just before it. The script now refuses a future time, and the test prints the exact command to use. |
| One restore stopped with an error and left the database closed | The script chose the full backup by its start time, but that backup was not finished at the chosen moment | It now uses the finish time, checks the file before changing anything, and stops at the first error |
| The nightly backup is missed when the computer is off at 02:00 | SQL Server Agent does not catch up on missed jobs | A full backup also runs each time the server starts |

## Task 04: S3 copy

| Problem | Cause | Fix |
|---|---|---|
| AWS refused to give Node-RED access for 12 hours | The sign-in was already temporary, and AWS then allows only 1 hour (role chaining) | Use one-hour access, renewed with one command and without stopping a running copy |
| Renewing the access restarted Node-RED | Docker added a new timestamp to the image on every build, so it looked changed | Turned that timestamp off |
| A tool crashed on an Arabic file name | On Windows, the AWS command line does not print Arabic by default | Set its output to UTF-8, and kept an Arabic name in the tests |
| A normal checksum could not prove that large files are identical | The S3 ETag changes with the number of parts | Compared the CRC64NVME checksum, which covers the whole file |
| Testing a file over 5 GB without a long upload | Uploading several gigabytes for every test would take too long | Built the file inside AWS by joining copies of a small one |

## Task 05: Terraform and Ansible

| Problem | Cause | Fix |
|---|---|---|
| The VPN seemed broken: data went out and nothing came back | The new server was still installing WireGuard, which takes about 3 minutes | Read the server's start-up log in AWS, saw it was still working, and documented the wait |
| The setup finished, but the website check got "404 Not Found" | Nginx's own default page still answered on the IPv6 address | Made our site the default there too. The check goes through all three servers, so it caught this before any visitor did. |
| Building the tools container failed | The Ansible Galaxy download site was down (error 503) | Removed the need for it and used only the modules that come with Ansible |
| No admin rights on the PC to install a VPN | WireGuard for Windows needs them | Put the VPN and Ansible in a Docker container |
| The app and database servers need software but have no internet | They are private on purpose | A free private path to S3, where Amazon Linux keeps its packages |
| Scripts written on Windows do not run on Linux | Windows ends each line with an extra character | Noticed before the first run. The extra characters are now removed automatically. |
| The app saved data but never read it back | The brief asks for both, and the first version showed only the new visit | Compared the work with the brief again, and added the latest visits to the page |

## Task 06: AWS Elemental broadcast

| Problem | Cause | Fix |
|---|---|---|
| OBS could not produce HEVC | Dell has switched HEVC off in this laptop's graphics chip, and OBS has no software encoder for it | OBS sends H.264 inside the PC, and FFmpeg turns it into HEVC before it leaves for AWS |
| The first broadcast was jumpy: OBS dropped 306 pictures (7.2 %) | OBS sent 50 Mbps, too much for the encoder to unpack while it was also compressing | Repeated the same scenes with different settings. 25 Mbps and a lighter encoder setting brought it to 0. |
| About 3,200 packets were lost for good on the way to AWS | The internet line had short breaks, and one second was not always enough to send the packets again | Raised the repair time to 4 seconds. The second broadcast lost up to 4.4 % of its packets and repaired them all. |
| Terraform could not create the encrypted SRT input | Its MediaLive input has no SRT settings yet | Terraform starts a small CloudFormation template for this one item |
| AWS showed no preview picture | The preview is written to a bucket that belongs to AWS, and the role allowed only ours | Allowed writing to buckets outside the account, but still to no other bucket inside it |
| A forgotten channel costs $3.08 per hour | AWS charges while the channel is on, even without a picture | `live.py` always stops it, also after an error or Ctrl+C. Its behaviour was tested with simulated failures before going live. |

## Short answers

**What was the hardest part?**
Making the system recover without help. Starting it was easy. The real work was in the cases where something looks fine but is not: a frozen application, a health check that passes too easily, an alert that never fires.

**How were the problems found?**
By breaking things on purpose: killing containers, filling memory and disks, deleting the database volume, and restarting the servers and the PC.

**What would be different next time?**
Compare the work with the original brief before building, and write the failure tests earlier.
