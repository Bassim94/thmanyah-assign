-- Deletes all the plays, like a mistake by a person, so the restore can be shown.
SET NOCOUNT ON;
USE Podcasts;
GO

DECLARE @Good CHAR(19) = CONVERT(CHAR(19), SYSDATETIME(), 126);

IF NOT EXISTS (SELECT * FROM msdb.dbo.backupset
               WHERE database_name = 'Podcasts' AND type = 'D' AND DATEADD(SECOND, 1, backup_finish_date) <= @Good)
    THROW 50000, 'The first full backup is not finished. Nothing was deleted. Try again in a few seconds.', 1;

SELECT COUNT(*) AS PlaysBefore, CHECKSUM_AGG(CHECKSUM(*)) AS DataCheck FROM dbo.Plays;

WAITFOR DELAY '00:00:03';
DELETE FROM dbo.Plays;

SELECT COUNT(*) AS PlaysAfter FROM dbo.Plays;
PRINT 'To return to the moment before the accident, copy this command:';
PRINT 'docker compose exec sql sqlcmd -C -b -v StopAt="' + @Good + '" -i /sql/5-restore.sql';
