#!/bin/sh
# Opens one SQLite export of the Web Scraper in sqlite-web, read-only.
# SCRAPELAB_DB names a file in /work/exports; without it the newest .sqlite file is used.
set -eu

EXPORTS=/work/exports
PORT="${SCRAPELAB_PORT:-8765}"

if [ -n "${SCRAPELAB_DB:-}" ]; then
    case "$SCRAPELAB_DB" in
        */* | *\?* | *\#* | *%*)
            echo "SCRAPELAB_DB must be a plain file name inside the exports folder, without / ? # or %, such as scrape-20261211-120000.sqlite." >&2
            exit 2
            ;;
    esac
    DB="$EXPORTS/$SCRAPELAB_DB"
    if [ ! -f "$DB" ]; then
        echo "The file $SCRAPELAB_DB is not in the exports folder of the work folder; check the name, or leave SCRAPELAB_DB empty to open the newest export." >&2
        exit 1
    fi
else
    # Newest first. A name with ?, # or % cannot be opened as a read-only SQLite URI.
    DB=$(ls -1t "$EXPORTS" 2>/dev/null \
        | grep -E '\.(sqlite|sqlite3|db)$' \
        | grep -v -e '?' -e '#' -e '%' \
        | while IFS= read -r name; do
            if [ -f "$EXPORTS/$name" ]; then
                echo "$EXPORTS/$name"
                break
            fi
        done || true)
    if [ -z "$DB" ]; then
        echo "No SQLite database was found in the exports folder of the work folder: in the Web Scraper, export your results with the SQLite button first, then start this again." >&2
        exit 1
    fi
fi

echo "Opening $DB read-only; browse it at http://127.0.0.1:$PORT/"
exec sqlite_web --read-only --no-browser --host 0.0.0.0 --port "$PORT" "$DB"
