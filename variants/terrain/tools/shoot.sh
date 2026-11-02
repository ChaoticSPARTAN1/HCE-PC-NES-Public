#!/bin/sh
# usage: tools/shoot.sh <rom> <outdir> "<shots>" <end> "<script>"
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
mkdir -p "$2"; rm -f "$2"/*.png
SHOT_DIR="$(cygpath -m "$2")" SHOTS="$3" END="$4" SCRIPT="$5" timeout 300 "$ROOT/tools-local/mesen/Mesen.exe" --testRunner "$(cygpath -m "$ROOT/tools/play.lua")" "$(cygpath -m "$1")" --timeout=200 >/dev/null 2>&1
ls "$2"
