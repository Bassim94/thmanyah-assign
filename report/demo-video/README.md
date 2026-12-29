# Demo Video

[`Demo-Arabic.mp4`](Demo-Arabic.mp4) is a 5-minute walkthrough of the six tasks in Arabic, in Full HD. The explanation is written on the screen and there is no voice. The only sound is the original sound of the broadcast recording, at 4:23.

GitHub does not play videos on its pages: [download the video](https://github.com/Bassim94/thmanyah-assign/raw/main/report/demo-video/Demo-Arabic.mp4) and open it.

## Checklist

- [x] Prepare the recording outline
- [x] Record the walkthrough of the completed tasks
- [x] Publish the video and add its link to progress.json

## Contents

| Time | Part | On the screen |
|---|---|---|
| 0:00 | Opening | The six tasks with their main results |
| 0:15 | Task 01, storage | Both connections, the alerts firing, then recovered |
| 0:55 | Task 02, Docker | Diagram, limits and health, then the `crash` and `database-down` tests |
| 2:04 | Task 03, SQL Server | The tables, the backups, all plays deleted, then restored |
| 2:44 | Task 04, S3 copy | Diagram, Node-RED flow, the log with a 6.3 GB file |
| 3:13 | Task 05, Terraform and Ansible | Diagram, subnets, website, VPN and Ansible |
| 3:51 | Task 06, broadcast | Diagram and measurements, BPP, OBS and MediaLive, then a part of the recording from S3 |
| 4:32 | Problems and closing | The main problems and the lesson from them |

The label at the bottom left shows which requirement of the assignment is on the screen.

## How it was made

- **Tasks 02 and 03** were run again for the video on 28 December 2026. The output, its timing and the pictures of the application come from that run. Only the typing of the commands is drawn.
- **Tasks 01, 04, 05 and 06** ran on AWS and were deleted after testing to save cost. The video shows a part of the broadcast recording, and the screenshots taken during the tests, some of them enlarged. The screenshots are also in the [report](../).

To repeat the tests from the video, start both applications (`python stack.py up` in `02-docker-stack`, and `docker compose up -d --wait` in `03-mssql-optional`), then run:

```powershell
cd 02-docker-stack
python tests\run_tests.py crash database-down

cd ..\03-mssql-optional
docker compose exec sql sqlcmd -C -b -i /sql/3-status.sql
docker compose exec sql sqlcmd -C -b -i /sql/4-accident.sql
# then copy and run the command that it prints
```

Run the tests by name, as above. Without names, the last test restarts Docker and stops both applications.

## Credit

The film in the broadcast is Big Buck Bunny, © Blender Foundation, licensed under [CC BY 3.0](https://creativecommons.org/licenses/by/3.0/).
