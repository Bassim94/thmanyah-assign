# Demo Video

A walkthrough of the completed tasks, 8 to 10 minutes long.

## Checklist

- [ ] Prepare the recording outline
- [ ] Record the walkthrough of the completed tasks
- [ ] Publish the video and add its link to progress.json

## Outline

Tasks 02 and 03 are shown live. The AWS parts of the others were deleted after testing, so they are shown with their reports and the evidence saved during the tests.

| Part | Time | On the screen |
|---|---|---|
| 1. Opening | 0:30 | Main page: progress and architecture |
| 2. Task 01, storage | 1:15 | Report, Windows connections, alert firing, recovered |
| 3. Task 02, Docker | 2:00 | **Live:** the application, then the `crash` and `database-down` tests |
| 4. Task 03, SQL Server | 1:30 | **Live:** the backups, all plays deleted, then restored |
| 5. Task 04, S3 copy | 1:00 | Diagram, Node-RED flow, test results |
| 6. Task 05, Terraform and Ansible | 1:15 | Diagram, website, VPN and Ansible, test results |
| 7. Task 06, broadcast | 1:30 | Diagram, OBS, MediaLive, then the recording from S3 |
| 8. Problems and closing | 1:00 | The page of issues faced |

## What to say

**1. Opening**

> Hello, my name is (your name). This is my infrastructure and broadcast assignment. There are six technical tasks, and all of them are finished and tested. Some run on this computer, and some ran on AWS. I deleted the AWS parts after testing to save cost, but the code can create them again.

**2. Task 01, storage**

> The first task connects a Windows server and a Linux server. Each one shares a folder with the other, and the traffic is encrypted.
>
> The connections return by themselves after a restart. The Linux share uses XFS, so it can hold files larger than one terabyte.
>
> Here I stopped the shares on purpose. The dashboard shows both connections down, and the alerts fire. Here they are working again, without any manual repair.

**3. Task 02, Docker (live)**

> The second task is an application made of several containers: a proxy, a web page, an API, a database and a backup service. Only the proxy can be reached from outside.
>
> Now I will break it. This test kills all five containers while data is being saved. They return in a few seconds, and nothing is lost.
>
> The second test stops only the database. The page stays up, and it connects again by itself.

**4. Task 03, SQL Server (live)**

> The third task is optional. It is a SQL Server database with automatic backups: a full backup every night, and a log backup every five minutes.
>
> There are ten thousand rows in this table. I will delete all of them, like a mistake by a person. Now the table is empty.
>
> I restore the database to the moment before the mistake. All ten thousand rows are back, and the check number is the same, so the data is identical.

**5. Task 04, S3 copy**

> The fourth task copies files from one S3 bucket to another with Node-RED. The data stays inside AWS and does not pass through my computer.
>
> Large files are copied in parts. This file is 6.3 gigabytes. It was copied in 94 parts, in about 10 seconds. Every copy is checked and written to a log.

**6. Task 05, Terraform and Ansible**

> The fifth task builds three private networks on AWS with Terraform: one for the web server, one for the application and one for the database.
>
> Visitors can reach only the website. The administrator reaches the servers only through a VPN. Ansible installs everything inside them. The app writes to the database and reads from it. All eight tests passed.

**7. Task 06, broadcast**

> The last technical task is a live broadcast. OBS sends the picture to an encoder on my computer. The encoder makes HEVC and sends it encrypted to AWS Elemental MediaLive, which records it to S3.
>
> The video is Full HD at 15 megabits per second, and the audio is 192 kilobits. No picture was dropped. This is the recording from S3.

**8. Problems and closing**

> I also wrote down the problems I faced. For example, Docker said that a page was healthy while visitors saw an error. The lesson was that a health check must test what the user really sees.
>
> Everything is in the repository: the code, the tests and the reports. Thank you for watching.

## Before recording

1. Start both applications: `python stack.py up` in `02-docker-stack`, and `docker compose up -d --wait` in `03-mssql-optional`.
2. Open one browser window with only these tabs: the main page, the six task folders, the issues page and `http://127.0.0.1:8080`.
3. Open one separate PowerShell window in the main folder of the repository, make the text larger, and run `function prompt { "PS> " }; cls` to hide the folder path.
4. Close everything else and turn on "Do not disturb" in Windows.

Commands for the live parts:

```powershell
cd 02-docker-stack
python tests\run_tests.py crash database-down

cd ..\03-mssql-optional
docker compose exec sql sqlcmd -C -b -i /sql/3-status.sql
docker compose exec sql sqlcmd -C -b -i /sql/4-accident.sql
# then copy and run the command that it prints
```

Run the tests by name, as above. Without names, the last test restarts Docker and stops both applications.

## Link

Set `demo_video_url` in `progress.json` to the published `https://` address. The README and dashboard pick it up from there. Host the video externally instead of committing the file.

Before publishing, check the recording for credentials, account IDs and IP addresses.
