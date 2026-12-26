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

## Short answers

**What was the hardest part?**
Making the system recover without help. Starting it was easy. The real work was in the cases where something looks fine but is not: a frozen application, a health check that passes too easily, an alert that never fires.

**How were the problems found?**
By breaking things on purpose: killing containers, filling memory and disks, deleting the database volume, and restarting the servers and the PC.

**What would be different next time?**
Compare the work with the original brief before building, and write the failure tests earlier.
