-- Creates the database, three tables and sample data.
SET NOCOUNT ON;
IF DB_ID('Podcasts') IS NOT NULL
    THROW 50000, 'The database Podcasts already exists. Nothing was changed.', 1;
GO

CREATE DATABASE Podcasts COLLATE Arabic_100_CI_AS_SC_UTF8;
GO
-- FULL keeps every change in the log, so the database can return to any moment.
ALTER DATABASE Podcasts SET RECOVERY FULL;
GO

USE Podcasts;
GO

CREATE TABLE dbo.Shows (
    ShowId INT IDENTITY PRIMARY KEY,
    Title  NVARCHAR(100) NOT NULL UNIQUE
);

CREATE TABLE dbo.Episodes (
    EpisodeId   INT IDENTITY PRIMARY KEY,
    ShowId      INT NOT NULL REFERENCES dbo.Shows (ShowId),
    Title       NVARCHAR(200) NOT NULL,
    PublishedOn DATE NOT NULL,
    Minutes     INT NOT NULL CHECK (Minutes > 0)
);

CREATE TABLE dbo.Plays (
    PlayId    INT IDENTITY PRIMARY KEY,
    EpisodeId INT NOT NULL REFERENCES dbo.Episodes (EpisodeId),
    PlayedAt  DATETIME2(0) NOT NULL
);
GO

INSERT INTO dbo.Shows (Title)
VALUES (N'Tech Talk'), (N'History Hour'), (N'قصص من السوق');

INSERT INTO dbo.Episodes (ShowId, Title, PublishedOn, Minutes)
VALUES (1, N'What is a database?',     '2026-10-04', 42),
       (1, N'Backups that really work', '2026-11-01', 51),
       (2, N'The first radio station',  '2026-10-11', 63),
       (2, N'How maps were made',       '2026-11-15', 58),
       (3, N'أول متجر',                  '2026-10-18', 47),
       (3, N'من الفكرة إلى الشركة',        '2026-12-06', 55);

-- 10,000 plays, spread over the six episodes.
INSERT INTO dbo.Plays (EpisodeId, PlayedAt)
SELECT value % 6 + 1, DATEADD(MINUTE, value * 2, '2026-12-08')
FROM GENERATE_SERIES(1, 10000);
GO

SELECT CAST(s.Title AS NVARCHAR(20)) AS Show, COUNT(DISTINCT e.EpisodeId) AS Episodes, COUNT(p.PlayId) AS Plays
FROM dbo.Shows AS s
JOIN dbo.Episodes AS e ON e.ShowId = s.ShowId
JOIN dbo.Plays AS p ON p.EpisodeId = e.EpisodeId
GROUP BY s.Title;