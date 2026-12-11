# A small image that shows a SQLite export of the Web Scraper in the browser,
# using sqlite-web (https://github.com/coleifer/sqlite-web). Built by compose.yaml.
FROM python:3.13.18-slim-trixie

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    SCRAPELAB_PORT=8765

# sqlite-web and every package it needs, at fixed versions.
RUN pip install \
        sqlite-web==0.8.2 \
        Flask==3.1.3 \
        Werkzeug==3.1.9 \
        Jinja2==3.1.6 \
        MarkupSafe==3.0.4 \
        itsdangerous==2.2.0 \
        click==8.5.1 \
        blinker==1.9.0 \
        peewee==4.5.3 \
        Pygments==2.21.0

# The server runs as a plain user, never as root.
RUN useradd --create-home --uid 10001 viewer

COPY --chmod=0755 entrypoint.sh /usr/local/bin/entrypoint.sh

USER viewer
WORKDIR /home/viewer
EXPOSE 8765

HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --start-interval=1s --retries=3 \
    CMD python -c "import os, urllib.request; urllib.request.urlopen('http://127.0.0.1:%s/' % os.environ['SCRAPELAB_PORT'], timeout=4)"

ENTRYPOINT ["/usr/local/bin/entrypoint.sh"]
