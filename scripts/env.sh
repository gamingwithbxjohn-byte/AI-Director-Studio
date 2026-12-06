#!/usr/bin/env bash
# Source from the project root before using the optional browser engines.
export npm_config_cache="$PWD/.cache/npm" npm_config_update_notifier=false
export PIP_CACHE_DIR="$PWD/.cache/pip" PIP_DISABLE_PIP_VERSION_CHECK=1
export XDG_CACHE_HOME="$PWD/.cache/xdg" XDG_CONFIG_HOME="$PWD/.cache/xdg-config"
export STUDIO_CHROMIUM="${STUDIO_CHROMIUM:-/usr/bin/chromium}"
export HYPERFRAMES_BROWSER_PATH="$STUDIO_CHROMIUM"
export HYPERFRAMES_CACHE_DIR="$PWD/.cache/hyperframes" PUPPETEER_CACHE_DIR="$PWD/.cache/puppeteer"
export DO_NOT_TRACK=1
