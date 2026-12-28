-- Shows the newest backups, and when each job ran and runs next.
SET NOCOUNT ON;

SELECT TOP 8
    CASE b.type WHEN 'D' THEN 'Full' WHEN 'L' THEN 'Log' END AS Kind,
    CONVERT(CHAR(19), b.backup_finish_date, 120) AS Finished,
    CAST(b.compressed_backup_size / 1024 AS INT) AS SizeKB,
    CAST(f.physical_device_name AS VARCHAR(40)) AS BackupFile
FROM msdb.dbo.backupset AS b
JOIN msdb.dbo.backupmediafamily AS f ON f.media_set_id = b.media_set_id
WHERE b.database_name = 'Podcasts'
ORDER BY b.backup_finish_date DESC;

SELECT CAST(j.name AS VARCHAR(12)) AS Job,
       CASE h.run_status WHEN 1 THEN 'Succeeded' WHEN 0 THEN 'FAILED' ELSE 'Not run yet' END AS LastResult,
       CONVERT(CHAR(19), msdb.dbo.agent_datetime(h.run_date, h.run_time), 120) AS LastRun,
       CONVERT(CHAR(19), a.next_scheduled_run_date, 120) AS NextRun
FROM msdb.dbo.sysjobs AS j
OUTER APPLY (SELECT TOP 1 * FROM msdb.dbo.sysjobhistory
             WHERE job_id = j.job_id AND step_id = 0 ORDER BY instance_id DESC) AS h
OUTER APPLY (SELECT TOP 1 * FROM msdb.dbo.sysjobactivity
             WHERE job_id = j.job_id ORDER BY session_id DESC) AS a
WHERE j.name IN ('Full backup', 'Log backup');