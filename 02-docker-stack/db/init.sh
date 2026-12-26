#!/bin/sh
# Runs once, when the database volume is empty.
set -eu
psql -v ON_ERROR_STOP=1 -v app_user="$APP_USER" --username postgres --dbname "$POSTGRES_DB" <<'SQL'
\set app_password `cat /run/secrets/db_app_password`

CREATE TABLE assets (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    title text NOT NULL CHECK (length(title) BETWEEN 1 AND 200),
    kind text NOT NULL CHECK (kind IN ('video', 'audio', 'image')),
    created_at timestamptz NOT NULL DEFAULT now()
);

-- The backend can use the table but cannot change its structure.
CREATE ROLE :"app_user" LOGIN PASSWORD :'app_password';
GRANT SELECT, INSERT, DELETE ON assets TO :"app_user";

INSERT INTO assets (title, kind) VALUES
    ('Morning interview', 'video'),
    ('Episode 12 master', 'audio'),
    ('Studio cover photo', 'image');
SQL
