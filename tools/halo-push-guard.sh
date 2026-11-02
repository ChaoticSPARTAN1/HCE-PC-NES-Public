#!/usr/bin/env bash
# halo-push-guard.sh: pre-push hook and standalone checker for the Halo repos
# (HaloSNES-SuperFX and HaloCE-NES, backup and collaborator repos).
#
# It inspects every file version a push would upload (every commit in the
# pushed range, not just the tip) and blocks:
#   - local-only paths (private/, build/, src/gen/, ...) in every repo;
#   - ROM, image, audio, archive, binary and build-output file types;
#   - any binary content (NUL byte in the first 8000 bytes), whatever the name;
#   - files over the size limit (45 MB backup, 1 MB collaborator);
#   - files whose first 12 lines carry a "this output came from retail data"
#     marker (see the awk rules below), and in collaborator repos any
#     machine-made-file marker: regenerate those locally instead;
#   - secret/token patterns;
#   - personal paths and names (warning for collab, blocking for --mode public).
#
# Install as a hook (the setup scripts do this):
#   cp halo-push-guard.sh <repo>/.git/hooks/pre-push
#   git -C <repo> config remote.<name>.haloMode backup|collab|public
#   git -C <repo> config halo.role source     # in the owner's working repo only
#
# Standalone:
#   halo-push-guard.sh --all   [--mode M]   every file version in all history
#   halo-push-guard.sh --range A..B [--mode M]
#   halo-push-guard.sh --index [--mode M]   what is staged now (before a commit)
#
# Exceptions: an original, hand-made binary (say a diagram) can be allowed by
# its blob id, kept in local git config so nobody can add exceptions by commit:
#   git config --add halo.allowBlob <blob-sha>
#
# Never use `git push --no-verify` on these repos; it skips this check.

set -u

# ---- policy (edit here) -----------------------------------------------------

# Paths that never leave the owner's machine, in ANY repo, backup included.
DENY_PATHS_ALL='(^|/)(private|build|roms?|inputs|downloads|tools-local|references|captures|original|decomp|worker-results|src/gen|assets/gen)/|(^|/)__pycache__/|^src/ui/data0[67]\.s$|(^|/)(\.env[^/]*|\.claude|\.codex|\.git-credentials|\.netrc|id_(rsa|ed25519)[^/]*|[^/]*\.(pem|key|p12|pfx|jsonl)|\.credentials\.json|auth\.json)(/|$)|^tools/assets/audio_music\.py$|^tools/deploy\.local\.json$|^handoff-[^/]*\.md$|(^|/)(agents\.md|claude(-[^/]*)?\.md|memory\.md|handoff[^/]*\.md|[^/]*\.local\.[^/]*)$'
# Extra paths kept out of collaborator/public repos (backstop for the allowlist).
DENY_PATHS_COLLAB='^(evidence|docs/evidence)/|^(CLAUDE-)?HANDOFF[^/]*\.md$|^AGENTS\.md$|^CLAUDE\.md$'
# ROMs, disc images, maps, saves, binaries, objects, archives, audio, images, video.
DENY_EXT='sfc|smc|swc|fig|nes|fds|unf|unif|z64|n64|v64|gb|gbc|gba|nds|3ds|cia|iso|xiso|cso|chd|bin|chr|map|xbe|sav|srm|state|mss|exe|dll|so|dylib|o|obj|a|lib|elf|dbg|labels|pyc|pyo|class|jar|zip|7z|rar|gz|tgz|xz|bz2|tar|wav|ogg|mp3|flac|aif|aiff|brr|spc|dmc|nsf|vgm|png|jpg|jpeg|gif|bmp|tga|dds|tif|tiff|webp|psd|mp4|mkv|avi|mov|webm'
DENY_EXT="$DENY_EXT|pkl|npz|npy|dat|bak|prp|sqlite|db"
MAX_BYTES_BACKUP=45000000
MAX_BYTES_COLLAB=1000000
SECRET_RE='(gh[pousr]_[A-Za-z0-9]{36}|github_pat_[A-Za-z0-9_]{40,}|AKIA[0-9A-Z]{16}|-----BEGIN [A-Z ]*PRIVATE KEY-----|xox[baprs]-[A-Za-z0-9-]{10,}|sk-ant-[A-Za-z0-9_-]{20,}|sk-[A-Za-z0-9]{40,}|AIza[0-9A-Za-z_-]{35})'
PERSONAL_RE='[A-Za-z]:(\\\\|\\|/)+Users(\\\\|\\|/)+[A-Za-z]|/Users/[A-Za-z]|@(gmail|outlook|hotmail|yahoo|icloud)\.com|volume[ _]serial|USB[ _]serial|[A-Z]:/Assets/'
# extra personal patterns (names, handles), kept in local git config, never committed:
#   git config halo.personal 'regex'
_extra=$(git config --get halo.personal 2>/dev/null) && [ -n "$_extra" ] && PERSONAL_RE="$PERSONAL_RE|$_extra"

# ---- plumbing ---------------------------------------------------------------

die() { echo "halo-push-guard: $*" >&2; exit 2; }
TMP=$(mktemp -d 2>/dev/null) || die "mktemp failed"
trap 'rm -rf "$TMP"' EXIT
: > "$TMP/commits"; : > "$TMP/list"

MODE=""; HOOK=0; REMOTE=""; URL=""; WHAT=""; RANGE=""
case "${1:-}" in
  --all)   WHAT=all; shift ;;
  --range) WHAT=range; RANGE=${2:?--range needs A..B}; shift 2 ;;
  --index) WHAT=index; shift ;;
  -h|--help) sed -n '2,32p' "$0"; exit 0 ;;
  *)       HOOK=1; WHAT=hook; REMOTE=${1:-}; URL=${2:-}; shift $(( $# >= 2 ? 2 : $# )) ;;
esac
if [ "${1:-}" = "--mode" ]; then MODE=${2:?--mode needs backup|collab|public}; fi

if [ -z "$MODE" ]; then
  if [ "$HOOK" = 1 ]; then
    MODE=$(git config --get "remote.$REMOTE.haloMode" 2>/dev/null) || MODE=""
    if [ -z "$MODE" ]; then
      case "$URL" in
        *-Private*|*-private*) MODE=backup ;;
        *) MODE=collab ;;   # unknown remotes get the strict rules
      esac
    fi
  else
    MODE=collab
  fi
fi
case "$MODE" in backup|collab|public) ;; *) die "unknown mode '$MODE'";; esac
MAX=$MAX_BYTES_COLLAB; [ "$MODE" = backup ] && MAX=$MAX_BYTES_BACKUP

# the owner's working repo may only push to backup remotes. The collaborator repo
# gets a separate, exported history (scripts/export-collab.ps1).
if [ "$HOOK" = 1 ] && [ "$(git config --get halo.role 2>/dev/null)" = source ] && [ "$MODE" != backup ]; then
  echo "halo-push-guard: BLOCKED. This is the owner's working repo (halo.role=source) and" >&2
  echo "  remote '$REMOTE' ($URL) is mode '$MODE'. Its history must never be mirrored" >&2
  echo "  to a collaborator repo. Use scripts/export-collab.ps1 instead." >&2
  exit 1
fi

# ---- collect (blob, path) pairs ---------------------------------------------

case "$WHAT" in
  hook)
    while read -r lref lsha rref rsha; do
      [ -z "${lsha:-}" ] && continue
      case "$lsha" in *[!0]*) ;; *) continue ;; esac          # branch delete
      if case "$rsha" in *[!0]*) true ;; *) false ;; esac && git cat-file -e "$rsha^{commit}" 2>/dev/null; then
        git rev-list "$rsha..$lsha" >> "$TMP/commits"
      else
        git rev-list "$lsha" --not --remotes="$REMOTE" >> "$TMP/commits"
      fi
    done ;;
  all)   git rev-list --all > "$TMP/commits" ;;
  range) git rev-list "$RANGE" > "$TMP/commits" || die "bad range $RANGE" ;;
  index)
    git ls-files -s -z | while IFS= read -r -d '' rec; do
      meta=${rec%%$'\t'*}; path=${rec#*$'\t'}
      set -- $meta
      [ "$1" = 160000 ] && continue
      printf '%s\t%s\n' "$2" "$path"
    done > "$TMP/list" ;;
esac

if [ "$WHAT" != index ]; then
  sort -u "$TMP/commits" | while read -r c; do
    git diff-tree -r -m --root --no-commit-id -z --diff-filter=AMT "$c" |
      while IFS= read -r -d '' meta && IFS= read -r -d '' path; do
        set -- $meta
        [ "$2" = 160000 ] && continue
        printf '%s\t%s\n' "$4" "$path"
      done
  done > "$TMP/list"
fi
sort -u "$TMP/list" -o "$TMP/list"

# ---- check ------------------------------------------------------------------

declare -A SIZE
while read -r sha _type size; do SIZE[$sha]=${size:-}; done < <(cut -f1 "$TMP/list" | sort -u |
  git cat-file --batch-check='%(objectname) %(objecttype) %(objectsize)')
ALLOW=" $(git config --get-all halo.allowBlob 2>/dev/null | tr '\n' ' ') "

fails=0; warns=0; n=0
fail() { echo "  BLOCK  $2  ($1)"; fails=$((fails+1)); }
warn() { echo "  warn   $2  ($1)"; warns=$((warns+1)); }
echo "halo-push-guard: mode=$MODE target=${REMOTE:-$WHAT} max=$MAX bytes"

# Pass 1: path, type and size rules (no subprocesses).
: > "$TMP/survivors"
while IFS=$'\t' read -r sha path; do
  n=$((n+1))
  case "$ALLOW" in *" $sha "*) echo "  allow  $path ($sha via halo.allowBlob)"; continue ;; esac
  lower=${path,,}
  if [[ ${path,,} =~ $DENY_PATHS_ALL ]]; then fail "local-only path" "$path"; continue; fi
  if [ "$MODE" != backup ] && [[ $path =~ $DENY_PATHS_COLLAB ]]; then fail "not for collaborator repos" "$path"; continue; fi
  if [[ $lower =~ \.($DENY_EXT)$ ]]; then fail "blocked file type" "$path"; continue; fi
  size=${SIZE[$sha]:-}
  if [ -z "$size" ]; then fail "blob $sha missing locally" "$path"; continue; fi
  if [ "$size" -gt "$MAX" ]; then fail "$size bytes > $MAX" "$path"; continue; fi
  [ "$size" -eq 0 ] && continue
  printf '%s\t%s\n' "$sha" "$path" >> "$TMP/survivors"
done < "$TMP/list"

# Pass 2: content rules. Dump each surviving blob once (git cat-file --batch,
# split by perl, which ships with Git for Windows), then grep them in bulk.
mkdir -p "$TMP/b"
cut -f1 "$TMP/survivors" | sort -u | git cat-file --batch | perl -e '
  binmode STDIN; my $dir = shift;
  while (my $h = <STDIN>) {
    my ($s, $t, $z) = split " ", $h; next if !defined $z;
    my $d = ""; read(STDIN, $d, $z); my $nl; read(STDIN, $nl, 1);
    open(my $f, ">", "$dir/$s") or die; binmode $f; print $f $d; close $f;
  }' "$TMP/b"
scan() { ( cd "$TMP/b" && find . -type f -print0 | LC_ALL=C xargs -0 -r "$@" 2>/dev/null ) | sed 's|^\./||' | sort -u; }
declare -A TEXT SECRET PERSONAL RETAIL GENERATED
for s in $(scan grep -lI ''); do TEXT[$s]=1; done
for s in $(scan grep -lE "$SECRET_RE"); do SECRET[$s]=1; done
for s in $(scan grep -lE "$PERSONAL_RE"); do PERSONAL[$s]=1; done
for s in $(scan awk 'FNR<=12 { l=tolower($0); if (l ~ /generated/ && l ~ /retail-derived/) { print FILENAME; nextfile } }'); do RETAIL[$s]=1; done
for s in $(scan awk 'FNR<=12 { l=tolower($0); if (l ~ /auto-?generated|generated by|do not edit/) { print FILENAME; nextfile } }'); do GENERATED[$s]=1; done

while IFS=$'\t' read -r sha path; do
  lower=${path,,}
  if [ -z "${TEXT[$sha]:-}" ]; then fail "binary content" "$path"; continue; fi
  if [ -n "${SECRET[$sha]:-}" ]; then fail "possible secret/token" "$path"; continue; fi
  case "$lower" in
    *.md|*.txt) ;;
    *)
      if [ -n "${RETAIL[$sha]:-}" ]; then fail "header says generated + retail-derived" "$path"; continue; fi
      if [ "$MODE" != backup ] && [ -n "${GENERATED[$sha]:-}" ]; then
        fail "generated file (regenerate locally; allow by blob id if hand-checked)" "$path"; continue
      fi ;;
  esac
  if [ "$MODE" != backup ] && [ -n "${PERSONAL[$sha]:-}" ]; then
    if [ "$MODE" = public ]; then fail "personal path/name" "$path"; else warn "personal path/name" "$path"; fi
  fi
done < "$TMP/survivors"

echo "halo-push-guard: checked $n file versions, $fails blocked, $warns warnings"
[ "$fails" -eq 0 ] || { echo "halo-push-guard: push refused." >&2; exit 1; }
exit 0
