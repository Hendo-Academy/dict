#!/usr/bin/env bash
set -euo pipefail

destination=$1
cd "$(dirname "$0")/.."

if [[ ! -f "$destination/.htaccess" ]]; then
    echo "Expected a review directory with cPanel Directory Privacy already configured." >&2
    exit 1
fi

revision=$(git rev-parse --short HEAD)
python3 tools/dictionary.py build-review

staging=$(mktemp -d)
trap 'rm -rf "$staging"' EXIT
# A different URL for each deployed revision makes browsers reload changed assets.
sed -E "s/(styles\.css|data\.js|review\.js)\?v=[^\"]*/\1?v=$revision/g" \
    review/index.html > "$staging/index.html"

rsync -rt --delay-updates --exclude='.*' \
    review/data.js review/review.js review/styles.css review/fonts review/scans "$destination/"
rsync -t "$staging/index.html" "$destination/"
