#!/usr/bin/env bash
set -euo pipefail

destination=$1
cd "$(dirname "$0")/.."

if [[ ! -f "$destination/.htaccess" ]]; then
    echo "Expected a review directory with cPanel Directory Privacy already configured." >&2
    exit 1
fi

revision=$(git rev-parse HEAD)
private_dir="${MALPAN_EDITOR_DIR:-$HOME/.malpan-editor}"
python3 tools/dictionary.py build-review

staging=$(mktemp -d)
trap 'rm -rf "$staging"' EXIT
if [[ ! -d "$private_dir" ]]; then
    mkdir -m 700 "$private_dir"
fi
python3 tools/editor.py build-index "$staging/base.json" "$revision"
# A different URL for each deployed revision makes browsers reload changed assets.
sed -E "s/(styles\.css|data\.js|review\.js|editor\.js)\?v=[^\"]*/\1?v=${revision:0:12}/g" \
    review/index.html > "$staging/index.html"

rsync -rt --delay-updates --exclude='.*' \
    review/data.js review/review.js review/editor.js review/editor.php review/styles.css review/fonts review/scans "$destination/"
# Place the index atomically inside the private directory.
install -m 600 "$staging/base.json" "$private_dir/.base-new.$$"
mv -f "$private_dir/.base-new.$$" "$private_dir/base.json"
rsync -t "$staging/index.html" "$destination/"
