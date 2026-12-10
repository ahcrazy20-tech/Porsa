#!/usr/bin/env bash
# Keep the SQLite database OUT of git: it lives as a file on a GitHub Release
# (tag "data-latest"), so the repo does not grow by ~12 MB on every run.
#
#   scripts/db.sh get   download data/porsa.db (used at the start of every job)
#   scripts/db.sh put   upload data/porsa.db if it changed (end of a data job)
#
# Needs GH_TOKEN (the workflow's GITHUB_TOKEN with contents: write).
set -euo pipefail
TAG="data-latest"
DB="data/porsa.db"
ASSET="porsa.db.gz"
PREV="porsa-prev.db.gz"
# One-time fallback: the last database that was committed to git (before phase 4).
BOOTSTRAP_COMMIT="d8908ce"
REPO="${GITHUB_REPOSITORY:-ahcrazy20-tech/Porsa}"
mkdir -p data /tmp/porsa-db

case "${1:-}" in
  get)
    if gh release download "$TAG" -R "$REPO" -p "$ASSET" -D /tmp/porsa-db --clobber 2>/dev/null; then
      gunzip -c "/tmp/porsa-db/$ASSET" > "$DB"
      echo "Database downloaded from release $TAG"
    elif [ -s "$DB" ]; then
      echo "No release yet: using the database from the checkout"
    else
      echo "No release yet: using the last database committed to git ($BOOTSTRAP_COMMIT)"
      curl -fsSL -o "$DB" "https://raw.githubusercontent.com/$REPO/$BOOTSTRAP_COMMIT/$DB"
    fi
    sha256sum "$DB" | cut -d' ' -f1 > /tmp/porsa-db/before.sha
    ls -la "$DB"
    ;;
  put)
    if [ -f /tmp/porsa-db/before.sha ] && [ "$(sha256sum "$DB" | cut -d' ' -f1)" = "$(cat /tmp/porsa-db/before.sha)" ]; then
      echo "Database unchanged: nothing to upload"; exit 0
    fi
    python -c "import sqlite3,sys; sys.exit(sqlite3.connect('$DB').execute('PRAGMA integrity_check').fetchone()[0] != 'ok')" \
      || { echo "Database check FAILED: not uploading"; exit 1; }
    # the copy downloaded by "get" becomes the backup
    if [ -f "/tmp/porsa-db/$ASSET" ]; then mv "/tmp/porsa-db/$ASSET" "/tmp/porsa-db/$PREV"; fi
    gzip -9 -c "$DB" > "/tmp/porsa-db/$ASSET"
    if ! gh release view "$TAG" -R "$REPO" >/dev/null 2>&1; then
      gh release create "$TAG" -R "$REPO" --title "Database (updated automatically)" --prerelease \
        --notes "SQLite database used by the GitHub Actions jobs. porsa.db.gz = latest, porsa-prev.db.gz = the one before the last run. Do not delete."
    fi
    if [ -f "/tmp/porsa-db/$PREV" ]; then
      gh release upload "$TAG" -R "$REPO" "/tmp/porsa-db/$PREV" --clobber   # keep one backup
    fi
    gh release upload "$TAG" -R "$REPO" "/tmp/porsa-db/$ASSET" --clobber
    echo "Database uploaded to release $TAG ($(du -h "/tmp/porsa-db/$ASSET" | cut -f1))"
    ;;
  *)
    echo "usage: scripts/db.sh get|put"; exit 2 ;;
esac
