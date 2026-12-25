#!/bin/bash
# Prepare a fixed-SHA snapshot, then activate it after SOP verification.
set -euo pipefail
cd "$(dirname "$0")"
root=$PWD
repo=HKUDS/nanobot

usage() {
    printf 'usage: %s [--prepare] | --activate <full-sha>\n' "$0" >&2
    exit 2
}

fail() {
    printf 'sync-upstream: %s\n' "$1" >&2
    exit 1
}

mode=prepare
sha=
case "${1-}" in
    ''|--prepare)
        [[ $# -eq 0 || ${1-} == --prepare ]] || usage
        [[ $# -le 1 ]] || usage
        ;;
    --activate)
        mode=activate
        [[ $# -eq 2 ]] || usage
        sha=$2
        [[ $sha =~ ^[0-9a-f]{40}$ ]] || fail "--activate needs a full lowercase 40-character SHA"
        ;;
    *)
        usage
        ;;
esac

[[ -L current || ! -e current ]] || fail "current must be a symlink or absent"
mkdir -p upstream
lock="$root/.sync-lock"
mkdir "$lock" 2>/dev/null || fail "another sync-upstream run holds $lock"
trap '/bin/rm -rf "$lock"' EXIT

if [[ $mode == prepare ]]; then
    sha=$(gh api "repos/$repo/commits/main" --jq .sha)
    [[ $sha =~ ^[0-9a-f]{40}$ ]] || fail "gh api did not return a full lowercase SHA"
    candidate="$root/upstream/$sha"
    [[ ! -L $candidate ]] || fail "candidate upstream/$sha must be a snapshot directory"
    if [[ ! -d $candidate ]]; then
        gh api "repos/$repo/tarball/$sha" > "$lock/source.tar.gz"
        mkdir "$lock/source"
        tar -xzf "$lock/source.tar.gz" --strip-components=1 -C "$lock/source"
        [[ -f $lock/source/pyproject.toml ]] || fail "upstream tarball is missing pyproject.toml"
        /bin/mv "$lock/source" "$candidate"
    fi
    printf '%s\n' "$sha"
    exit 0
fi

candidate="$root/upstream/$sha"
[[ -d $candidate && ! -L $candidate ]] || fail "candidate upstream/$sha must be a snapshot directory; run --prepare first"

if [[ -e current || -L current ]]; then
    if [[ ! -e current ]]; then
        fail "current is a dangling symlink; recover a bootable prior snapshot before activating an upgrade"
    fi
    [[ -d current ]] || fail "current does not resolve to a snapshot directory"
fi

[[ -f $candidate/.venv/bin/python && -x $candidate/.venv/bin/python ]] || fail "candidate is missing an executable .venv/bin/python"
"$candidate/.venv/bin/python" -c 'import sys; assert sys.version_info[:2] == (3, 13), f"expected Python 3.13, got {sys.version}"; assert getattr(sys, "_jit", None) is None, "Python JIT must be disabled"' \
    || fail "candidate .venv must use Python 3.13 without JIT"
[[ -f $candidate/.venv/bin/nanobot && -x $candidate/.venv/bin/nanobot ]] || fail "candidate is missing an executable .venv/bin/nanobot"
[[ -s $candidate/nanobot/web/dist/index.html ]] || fail "candidate is missing built WebUI nanobot/web/dist/index.html"

required=(
    nanobot/channels/zulip/dispatch.py
    nanobot/channels/zulip/runtime.py
    nanobot/channels/zulip/config.py
    nanobot/channels/zulip/kirocrew_lab.py
    nanobot/channels/zulip/manifest.py
    nanobot/channels/zulip/preflight.py
    nanobot/channels/zulip/weather_mcp.py
    nanobot/channels/zulip/tests/test_zulip.py
    nanobot/channels/zulip/tests/test_weather_mcp.py
    nanobot/webui/cloudflare_access.py
    nanobot/webui/http_utils.py
    nanobot/channels/websocket/runtime.py
    nanobot/channels/websocket/tests/test_cloudflare_access.py
)
for file in "${required[@]}"; do
    [[ -f $candidate/$file ]] || fail "candidate is missing required local integration file $file"
done

if [[ $(readlink current 2>/dev/null || true) == "upstream/$sha" ]]; then
    printf '%s\n' "$sha"
    exit 0
fi

ln -s "upstream/$sha" "$lock/current"
/bin/mv -fh "$lock/current" "$root/current"
printf '%s\n' "$sha"
