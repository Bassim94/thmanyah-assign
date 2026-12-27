"""The app tier: saves each visit in the database, reads the latest ones and builds the page."""
import os
from contextlib import closing
from pathlib import Path

import psycopg2
from flask import Flask, render_template_string, request
from waitress import serve

DB_HOST = os.environ["DB_HOST"]
# systemd gives this program its own private copy of the password file.
PASSWORD = Path(os.environ["CREDENTIALS_DIRECTORY"], "db-password").read_text().strip()

PAGE = """<!doctype html>
<html lang="en">
<meta charset="utf-8">
<meta name="viewport" content="width=device-width">
<title>Thmanyah: three tiers</title>
<style>
  body { font: 18px system-ui; max-width: 760px; margin: 12vh auto; padding: 0 20px; color: #1c1c1c }
  ol { display: flex; flex-wrap: wrap; gap: 16px; padding: 0; list-style: none }
  li { flex: 1 1 180px; padding: 20px; border: 1px solid #d5d5d5; border-radius: 12px }
  b { display: block; font-size: 22px }
  small { color: #5c5c5c }
  td { padding: 4px 24px 4px 0 }
</style>
<h1>Visit number {{ visit }}</h1>
<p>This number was saved in the database just now. The request went through three servers:</p>
<ol>
  <li><b>Web</b> {{ web }}<br><small>Nginx, public network</small></li>
  <li><b>App</b> {{ app }}<br><small>Python, apps network</small></li>
  <li><b>Database</b> {{ db }}<br><small>PostgreSQL {{ version }}, dbs network</small></li>
</ol>
<h2>Latest visits, read from the database</h2>
<table>
  {% for number, time in latest %}
  <tr><td>{{ number }}</td><td>{{ time }}</td></tr>
  {% endfor %}
</table>
"""

# The database answers with the addresses it sees, so the page shows the real path.
NEW_VISIT = """
  INSERT INTO visits DEFAULT VALUES
  RETURNING id, host(inet_client_addr()), host(inet_server_addr()), current_setting('server_version')
"""
LATEST_VISITS = """
  SELECT id, to_char(seen_at AT TIME ZONE 'UTC', 'YYYY-MM-DD HH24:MI:SS "UTC"')
  FROM visits ORDER BY id DESC LIMIT 5
"""

app = Flask(__name__)


def ask(sql):
    """Run one SQL command, save any change and return the rows."""
    connection = psycopg2.connect(
        host=DB_HOST, dbname="thmanyah", user="app", password=PASSWORD, connect_timeout=3
    )
    with closing(connection), connection, connection.cursor() as cursor:
        cursor.execute(sql)
        return cursor.fetchall()


@app.route("/")
def page():
    visit, app_address, db_address, version = ask(NEW_VISIT)[0]
    return render_template_string(
        PAGE,
        visit=visit,
        web=request.headers.get("X-Web-Server"),
        app=app_address,
        db=db_address,
        version=version,
        latest=ask(LATEST_VISITS),
    )


@app.route("/health")
def health():
    ask("SELECT 1")
    return "ok\n"


@app.errorhandler(psycopg2.OperationalError)
def database_down(error):
    app.logger.error("Database problem: %s", error)
    return "The database is not available. Please try again soon.\n", 503


if __name__ == "__main__":
    serve(app, host="0.0.0.0", port=8080)