-- Automatic backups with SQL Server Agent:
--   full backup every night at 02:00, and each time the server starts
--   log backup every 5 minutes
USE Podcasts;
GO

CREATE OR ALTER PROCEDURE dbo.MakeBackup @Kind VARCHAR(4)
AS
BEGIN
    SET NOCOUNT ON;

    -- One backup at a time, so the order of the files is always clear.
    EXEC sp_getapplock @Resource = 'Backup', @LockMode = 'Exclusive', @LockOwner = 'Session';

    DECLARE @File NVARCHAR(100) =
        CONCAT('/backups/', @Kind, '_', FORMAT(SYSDATETIME(), 'yyyyMMdd_HHmmss'), '.bak');

    IF @Kind = 'full'
        BACKUP DATABASE Podcasts TO DISK = @File WITH CHECKSUM, COMPRESSION, STATS = 100;
    ELSE
        BACKUP LOG Podcasts TO DISK = @File WITH CHECKSUM, COMPRESSION, STATS = 100;

    -- Read the new file back to make sure it is complete.
    RESTORE VERIFYONLY FROM DISK = @File WITH CHECKSUM;

    -- Delete backups older than 7 days, but only after a good full backup.
    IF @Kind = 'full'
    BEGIN
        DECLARE @Before DATETIME = DATEADD(DAY, -7, SYSDATETIME());
        EXEC master.dbo.xp_delete_file 0, N'/backups', N'bak', @Before;
    END

    WAITFOR DELAY '00:00:01'; -- Two files never get the same time in their name.
    EXEC sp_releaseapplock @Resource = 'Backup', @LockOwner = 'Session';
END;
GO

USE msdb;
GO

-- Running this file again replaces the jobs.
IF EXISTS (SELECT * FROM dbo.sysjobs WHERE name = 'Full backup') EXEC dbo.sp_delete_job @job_name = 'Full backup';
IF EXISTS (SELECT * FROM dbo.sysjobs WHERE name = 'Log backup')  EXEC dbo.sp_delete_job @job_name = 'Log backup';
GO

EXEC dbo.sp_add_job         @job_name = 'Full backup';
EXEC dbo.sp_add_jobstep     @job_name = 'Full backup', @step_name = 'Backup', @database_name = 'Podcasts',
                            @command = 'EXEC dbo.MakeBackup ''full''';
EXEC dbo.sp_add_jobschedule @job_name = 'Full backup', @name = 'Every night at 02:00',
                            @freq_type = 4, @freq_interval = 1, @active_start_time = 020000;
EXEC dbo.sp_add_jobschedule @job_name = 'Full backup', @name = 'When the server starts', @freq_type = 64;
EXEC dbo.sp_add_jobserver   @job_name = 'Full backup';

EXEC dbo.sp_add_job         @job_name = 'Log backup';
EXEC dbo.sp_add_jobstep     @job_name = 'Log backup', @step_name = 'Backup', @database_name = 'Podcasts',
                            @command = 'EXEC dbo.MakeBackup ''log''';
EXEC dbo.sp_add_jobschedule @job_name = 'Log backup', @name = 'Every 5 minutes',
                            @freq_type = 4, @freq_interval = 1, @freq_subday_type = 4, @freq_subday_interval = 5;
EXEC dbo.sp_add_jobserver   @job_name = 'Log backup';
GO

-- The first full backup. Log backups need one to start from.
EXEC dbo.sp_start_job 'Full backup';
