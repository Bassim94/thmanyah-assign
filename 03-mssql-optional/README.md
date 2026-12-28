# Task 03: MSSQL Setup, Backup and Restore

Deploy Microsoft SQL Server with sample data, automate backups, and prove they can be restored.

> This task is optional.

## Requirements

- [x] Set up the MSSQL instance
- [x] Create the database and tables
- [x] Insert sample data
- [x] Automate database backups
- [x] Restore a backup and verify data integrity

## Implementation

SQL Server 2022 runs in Docker. Its own scheduler, SQL Server Agent, makes the backups. They are saved in a normal folder outside the database, so they survive if the server is lost.

```mermaid
flowchart LR
    subgraph sql[SQL Server in Docker]
        db[(Podcasts)]
        agent[SQL Server Agent]
    end
    agent -->|every night: full backup<br>every 5 minutes: log backup| files[/backups folder/]
    db --> agent
    files -->|restore to any moment| db
```

| File | Purpose |
|---|---|
| `docker-compose.yml` | The server and its settings |
| `sql/1-create.sql` | Creates the database, tables and data |
| `sql/2-backup.sql` | Turns on the automatic backups |
| `sql/3-status.sql` | Lists the newest backups and the state of the jobs |
| `sql/4-accident.sql` | Deletes data on purpose, to test the restore |
| `sql/5-restore.sql` | Returns the database to a chosen moment |

### Database

| Table | Rows | Contents |
|---|---|---|
| `Shows` | 3 | Podcast shows |
| `Episodes` | 6 | Episodes, each belonging to a show |
| `Plays` | 10,000 | One row for each time an episode was played |

Foreign keys stop an episode without a show, or a play without an episode. Titles can be in Arabic or English.

### Automatic backups

| Backup | When | Contents |
|---|---|---|
| Full | Every night at 02:00, and each time the server starts | The whole database |
| Log | Every 5 minutes | Only the changes since the last log backup |

- **At most 5 minutes of data** can be lost if the whole server is lost. If only the data is damaged, nothing is lost, because the restore saves the newest changes first.
- The full backup at start covers nights when the computer was off at 02:00.
- Every backup is written with checksums and read back to make sure it is complete.
- Only one backup runs at a time, so their order is always clear.
- Backups older than 7 days are deleted, but only after a new full backup succeeds.

### Restore

The script takes a moment in time and then:

1. finds the newest full backup that was finished before that moment, and checks the file
2. disconnects everyone and saves the newest changes
3. restores the full backup
4. adds each log backup in order, and stops exactly at that moment
5. opens the database and checks all of it with `DBCC CHECKDB`
6. makes a new full backup, because a restore starts a new history

It needs only the backup files, so it also works on a new server that knows nothing about them. A moment in the future or before the first backup is refused, and so is a damaged full backup. In these cases nothing is changed.

### Run

Requires Docker. The commands are for PowerShell.

```powershell
cd 03-mssql-optional
mkdir backups
"MSSQL_SA_PASSWORD=Aa1-$([guid]::NewGuid())" | Out-File .env -Encoding ascii   # a random password

docker compose up -d --wait
docker compose exec sql sqlcmd -C -b -i /sql/1-create.sql
docker compose exec sql sqlcmd -C -b -i /sql/2-backup.sql
docker compose exec sql sqlcmd -C -b -i /sql/3-status.sql
```

To test a restore, delete the data and run the command that the script prints:

```powershell
docker compose exec sql sqlcmd -C -b -i /sql/4-accident.sql
docker compose exec sql sqlcmd -C -b -v StopAt="<the printed time>" -i /sql/5-restore.sql
```

After losing the whole server, start a new one, restore to the present moment, and turn the backups on again:

```powershell
docker compose up -d --wait
docker compose exec sql sqlcmd -C -b -v StopAt="$(Get-Date -Format s)" -i /sql/5-restore.sql
docker compose exec sql sqlcmd -C -b -i /sql/2-backup.sql
```

`docker compose down` stops the server and keeps the data. Adding `-v` also deletes the database, but not the backups.

## Validation

Tested on 27 December 2026:

| Test | Result |
|---|---|
| Automatic backups | Both jobs succeeded on their own schedule |
| All 10,000 plays deleted, then restored | 10,000 rows returned, with the same checksum as before (`-1440362365`) |
| A row added after the last automatic backup, before the accident | Also restored |
| Server and database destroyed, only the backup files left | Restored on a new server with the same checksum |
| Restart | A full backup was made within seconds |
| A backup older than 7 days | Deleted by the next full backup |
| Restore to a moment when a full backup was still running | The full backup before it was used, and all rows returned |
| Restore to a future time, or to before the first backup | Refused, nothing changed |
| The newest full backup damaged on purpose | Refused, nothing changed |

The checksum is calculated from every value in the table, so it shows that the data is the same and not only the number of rows.

### Evidence

| Image | Shows |
|---|---|
| [Database](../report/screenshots/03-database.png) | The version, the tables and the data |
| [Backups](../report/screenshots/03-backups.png) | The automatic backups, and the last and next run of each job |
| [Restore](../report/screenshots/03-restore.png) | The data deleted, and restored with the same checksum |

The images are the output of the scripts, rendered as images.

Limits: the backups are on the same computer as the database. A real system would also copy them elsewhere, for example to S3 as in Task 04, and encrypt them. The Developer edition is free for testing but not for production. The scripts use the administrator account, while an application would get its own account with fewer rights.
