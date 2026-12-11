# SQLite viewer for the Web Scraper

The Web Scraper can export its results to a SQLite database (the SQLite button, which
saves a `.sqlite` file in the `exports` folder of the work folder). SQLite is a single
file, not a server, so there is nothing to "run" for it. This folder builds a small
Docker image, `webscraper-sqlite`, that opens such a file in your web browser with
[sqlite-web](https://github.com/coleifer/sqlite-web), so you can look at the tables and
rows and try SQL queries.

## Start and stop

Docker Desktop must be running. Open a terminal in this `docker` folder and type:

```shell
docker compose up -d --build --wait
```

Then open <http://127.0.0.1:8765/> in your browser. Click a table on the left, then
"Content" to see its rows, or use "Query" to run a `SELECT`.

To stop it:

```shell
docker compose down
```

Run both commands from inside the `docker` folder. Building from the project folder with
`-f docker/compose.yaml` fails on Docker Desktop for Windows with "additional privileges
requested".

If the start command says `exited (1)`, type `docker compose logs` to read why. Most
often there is no SQLite export yet: export to SQLite from the app first.

## Which file it opens

By default it reads the work folder `scrapelab` in your home folder
(`C:\Users\<you>\scrapelab` on Windows, `~/scrapelab` on Linux and macOS) and opens the
newest `.sqlite` file in its `exports` folder.

To use another work folder, set `SCRAPELAB_WORK` before the start command. To open a
particular export, set `SCRAPELAB_DB` to its file name (only the name, not a path).

PowerShell:

```powershell
$env:SCRAPELAB_WORK = "D:\my-other-work-folder"
$env:SCRAPELAB_DB = "scrape-20261211-120000.sqlite"
docker compose up -d --build --wait
```

Linux or macOS:

```shell
SCRAPELAB_WORK=~/my-other-work-folder SCRAPELAB_DB=scrape-20261211-120000.sqlite docker compose up -d --build --wait
```

To switch to another file, stop it and start it again with the new setting. In
PowerShell, `Remove-Item Env:SCRAPELAB_DB` goes back to the newest file.

## What it does not do

- It never changes your files. The work folder is mounted read-only and the database is
  opened read-only, so inserts, edits and deletes in the page fail with
  "readonly database".
- It does not show the CSV, JSON or Excel exports, or the pictures in `downloads`.
- It does not switch to a newer export file by itself. Stop and start it to open the
  newest file.
- It is only reachable from your own computer (127.0.0.1), has no password, and uses a
  simple development web server. Do not publish it on a network.
