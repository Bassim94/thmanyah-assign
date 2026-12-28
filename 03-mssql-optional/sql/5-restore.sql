-- Returns the database to the moment given as StopAt:
-- the newest full backup finished before it, then every log backup after that.
SET NOCOUNT ON;
SET XACT_ABORT ON; -- Stop at the first error.
USE master;
GO

DECLARE @StopAt DATETIME = '$(StopAt)';
DECLARE @Stop CHAR(15) = FORMAT(@StopAt, 'yyyyMMdd_HHmmss'), @Full CHAR(15), @Log CHAR(15), @File NVARCHAR(100);

IF @StopAt > SYSDATETIME()
    THROW 50000, 'This time is in the future. Nothing was changed.', 1;

-- 1. Find the full backup and check its file, before anything is changed.
--    The names look like full_20261227_170500.bak, so they sort by time.
WHILE 1 = 1
BEGIN
    SELECT @Full = MAX(SUBSTRING(file_or_directory_name, 6, 15))
    FROM sys.dm_os_enumerate_filesystem('/backups', 'full_*.bak')
    WHERE SUBSTRING(file_or_directory_name, 6, 15) < ISNULL(@Full, @Stop);

    IF @Full IS NULL
        THROW 50000, 'No full backup was finished before this moment. Nothing was changed.', 1;

    -- LOADHISTORY reads the finish time from the file, so this also works on a new server.
    SET @File = CONCAT('/backups/full_', @Full, '.bak');
    RESTORE VERIFYONLY FROM DISK = @File WITH CHECKSUM, LOADHISTORY;

    IF EXISTS (SELECT * FROM msdb.dbo.backupset AS s
               JOIN msdb.dbo.backupmediafamily AS f ON f.media_set_id = s.media_set_id
               WHERE f.physical_device_name = @File AND DATEADD(SECOND, 1, s.backup_finish_date) <= @StopAt)
        BREAK;
END

-- 2. Disconnect everyone and save the newest changes, so nothing is lost.
IF DATABASEPROPERTYEX('Podcasts', 'Status') = 'ONLINE'
BEGIN
    ALTER DATABASE Podcasts SET SINGLE_USER WITH ROLLBACK IMMEDIATE;
    SET @File = CONCAT('/backups/log_', FORMAT(SYSDATETIME(), 'yyyyMMdd_HHmmss'), '.bak');
    BACKUP LOG Podcasts TO DISK = @File WITH CHECKSUM, COMPRESSION, NORECOVERY;
END

-- 3. The full backup.
SET @File = CONCAT('/backups/full_', @Full, '.bak');
PRINT 'Restoring ' + @File;
RESTORE DATABASE Podcasts FROM DISK = @File WITH CHECKSUM, REPLACE, NORECOVERY;

-- 4. The log backups after it, in order, until the wanted moment.
SET @Log = @Full;
WHILE @Log < @Stop
BEGIN
    SELECT @Log = MIN(SUBSTRING(file_or_directory_name, 5, 15))
    FROM sys.dm_os_enumerate_filesystem('/backups', 'log_*.bak')
    WHERE SUBSTRING(file_or_directory_name, 5, 15) > @Log;

    IF @Log IS NULL BREAK;
    SET @File = CONCAT('/backups/log_', @Log, '.bak');
    PRINT 'Restoring ' + @File;
    RESTORE LOG Podcasts FROM DISK = @File WITH CHECKSUM, NORECOVERY, STOPAT = @StopAt;
END

-- 5. Open the database again and check every page of it.
RESTORE DATABASE Podcasts WITH RECOVERY;
ALTER DATABASE Podcasts SET MULTI_USER;
DBCC CHECKDB (Podcasts) WITH NO_INFOMSGS;
GO

SELECT COUNT(*) AS PlaysRestored, CHECKSUM_AGG(CHECKSUM(*)) AS DataCheck FROM Podcasts.dbo.Plays;

-- 6. A new full backup, because a restore starts a new history.
EXEC Podcasts.dbo.MakeBackup 'full';
