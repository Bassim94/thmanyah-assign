# Task 02: Multi-Container Docker Stack

Run a database, backend and frontend behind a reverse proxy on a private Docker network.

## Requirements

- [x] Create a private Docker network for the stack
- [x] Deploy the database container with persistent storage
- [x] Deploy the backend container connected to the database
- [x] Deploy the frontend container
- [x] Configure the reverse proxy as the entry point
- [x] Automate stack deployment
- [x] Manage environment variables and secrets outside version control
- [x] Implement and test failure recovery (health checks, restart policies)
- [x] Define CPU, RAM and storage allocation per container

## Implementation

A small media library: a web page that lists, adds and deletes items stored in a database. It runs as five containers.

```mermaid
flowchart LR
    browser([Browser]) -->|127.0.0.1:8080| proxy
    subgraph edge["edge"]
        proxy[Proxy<br>Nginx]
    end
    subgraph app["app (internal)"]
        frontend[Frontend<br>Nginx]
        backend[Backend<br>FastAPI]
    end
    subgraph data["data (internal)"]
        db[(Database<br>PostgreSQL)]
        backup[Backup]
    end
    proxy -->|"/"| frontend
    proxy -->|"/api/"| backend
    backend --> db
    backup --> db
```

| Path | Contents |
|---|---|
| `docker-compose.yml` | Containers, networks, limits, health checks and restart rules |
| `stack.py` | Deploy, status, backup, restore and stop |
| `db/` | Database setup and the backup script |
| `backend/`, `frontend/`, `proxy/` | One image each |
| `tests/` | Checks and failure tests |

### Private networks

| Network | Members | Internet access |
|---|---|---|
| `edge` | Proxy | Yes, needed for the published port |
| `app` | Proxy, frontend, backend | None |
| `data` | Backend, database, backup | None |

Only the proxy has a published port, and it accepts connections from this computer only. The proxy cannot reach the database, because they share no network. Containers find each other by name through Docker's DNS.

### Automation (أ)

One command does the whole deployment:

```bash
python stack.py up
```

It creates the settings and random passwords on the first run, builds the images, starts the containers in order, waits until each one is healthy, and checks the web page and the API. Running it again applies changes and keeps the data. The database creates its own tables and user on first start, and backups run on a schedule.

```bash
python stack.py status            # health, restarts, CPU, RAM and disk use
python stack.py backup            # back up now
python stack.py restore latest    # replace the data with the newest backup
python stack.py down              # stop, and keep the data
```

Requires Docker with Compose 2.20 or later, and Python 3.9 or later.

### Settings and secrets (ب)

- **Settings that are not secret** (database name, port, backup schedule) are environment variables in `.env`.
- **Passwords** are Docker Compose secrets: files in `secrets/`, mounted into only the containers that need them under `/run/secrets`. They never appear in `docker inspect`, unlike environment variables.
- Git ignores `.env` and `secrets/`. Only `.env.example` is committed.
- The backend signs in with its own limited database user, not as the administrator. It can read, add and delete items but cannot change the table.

On a production server the same files can be filled from a secret manager such as AWS Secrets Manager or Vault, with no change to the containers.

### Recovery from failure (ج)

| Failure | What happens | Measured |
|---|---|---|
| Computer restarts | Docker starts at sign-in, and `restart: always` starts every container | Working 41 s after Docker opened, with no command |
| Docker restarts | The same rule starts every container again | 5 s after Docker returned |
| Sudden power loss | PostgreSQL replays its write-ahead log, so confirmed changes are kept | 4 s, 0 of 475 items lost |
| A container uses up its RAM | Linux stops only that container (exit code 137), then Docker restarts it | 2 s, the others were not affected |
| The whole computer runs out of RAM | The limits keep the stack to 1 GB in total. The database is marked to be stopped last | Setting checked, not tested |
| An application hangs without crashing | Its health check ends the process after 20 s of silence, then Docker restarts it | 24 s |
| The database stops | The page and API stay up, report the problem and reconnect alone | 2 s after it returned |
| The database disk is lost | The newest backup is restored with one command | All items restored |

Three details make this work:

- **Docker does not restart an unhealthy container.** It only restarts one that has exited. The backend's health check therefore ends a frozen process itself.
- **Start order applies only to `stack.py up`.** After a restart the containers start together, so the backend starts without the database and keeps trying to connect.
- **The health check of the backend does not depend on the database.** Otherwise a database problem would also restart a working backend.

On Windows, Docker Desktop must be set to start at sign-in. It waits for someone to sign in, and Windows opens start-up apps one at a time: on the test computer Docker's turn came 4 minutes after sign-in. A Linux server has neither delay. There, `systemctl enable docker` starts Docker during boot.

### Dividing CPU, RAM and storage (د)

| Container | CPU limit | CPU weight | RAM limit | RAM reserved | Highest RAM under load | Storage |
|---|---|---|---|---|---|---|
| Database | 1.0 | 2048 | 512 MB | 256 MB | 108 MB | `db-data` volume |
| Backend | 0.5 | 1024 | 256 MB | 96 MB | 110 MB | None |
| Proxy | 0.5 | 1024 | 64 MB | 16 MB | 7 MB | None |
| Frontend | 0.25 | 512 | 64 MB | 16 MB | 13 MB | None |
| Backup | 0.25 | 256 | 128 MB | 16 MB | 6 MB | `backups` volume, newest 7 files |
| **Total** | **2.5** | | **1 GB** | **400 MB** | | |

The load was 20 users at once for 20 seconds: about 190 requests per second, no errors, half of them answered within 104 ms.

- **RAM** is a hard limit with swap turned off, so one container cannot slow the others down. Each limit is at least twice the highest use measured. The database gets the most because it uses RAM to cache data.
- **Reserved RAM** is what Docker tries to leave each container when the computer is short of memory.
- **CPU limit** is the most a container may use. **CPU weight** decides who goes first when the CPU is busy, and the database has the highest.
- **Storage** goes only to containers that keep data. The others have a read-only filesystem and a small temporary folder in RAM. Logs are capped at 30 MB per container.
- **To resize,** run `python stack.py status` under real load, change the limits in `docker-compose.yml`, and run `python stack.py up`. Keep the total below the RAM of the computer, with some left for the operating system.

Docker volumes have no size limit of their own. On a production server, put `db-data` on its own disk or partition so it cannot fill the system disk.

## Validation

All seven tests passed on 26 December 2026 on Docker Desktop 4.63 (Docker 29.2.1) with Windows 11. Start the stack first, then run:

```bash
python tests/run_tests.py
```

| Test | Proves |
|---|---|
| `verify` | The application works, and the networks, passwords, users and limits are correct |
| `crash` | All containers are killed while items are being saved, and nothing confirmed is lost |
| `database-down` | The page and API stay up without the database and reconnect alone |
| `freeze` | A hung backend is detected and replaced |
| `memory` | A backend that uses all its RAM is restarted, and the others are not affected |
| `lost-disk` | The database volume is deleted and its data restored from a backup |
| `docker-restart` | The stack returns alone, with its data, after Docker restarts |

`docker-restart` also stops any other containers on the computer. A full Windows restart was tested by hand on the same day: the stack returned alone. Windows had cut the database off without a clean shutdown, and it repaired itself with all its data.

### Evidence

| Image | Shows |
|---|---|
| [Test results](../report/screenshots/02-tests.png) | Output of the full test run, rendered as an image |
| [Status](../report/screenshots/02-status.png) | Health, limits, resource use and networks |
| [Application](../report/screenshots/02-app.png) | The web page with every service running |
| [Database stopped](../report/screenshots/02-database-down.png) | The page and backend still running without the database |

Limits: everything runs on one computer, so the stack is unavailable while that computer is off. Backups are on the same disk and should also be copied elsewhere in production. The proxy uses plain HTTP because it accepts only local connections. A public server would need HTTPS.
