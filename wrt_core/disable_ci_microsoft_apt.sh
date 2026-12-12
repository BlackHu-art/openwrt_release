#!/usr/bin/env bash
set -euo pipefail

# The hosted runner preconfigures this source for Microsoft tools. The WRT
# build and test packages do not use it, and a 403 blocks apt's entire update.
sources_dir=${1:-/etc/apt/sources.list.d}
for source in "$sources_dir/microsoft-prod.list" "$sources_dir/microsoft-prod.sources"; do
    if [[ -f "$source" ]] && grep -Fq 'https://packages.microsoft.com/ubuntu/24.04/prod' "$source"; then
        mv -f -- "$source" "$source.disabled"
        echo "Disabled unused runner APT source: ${source##*/}"
    fi
done
