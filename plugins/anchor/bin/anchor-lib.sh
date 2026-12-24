# Shared by the ANCHOR launcher (anchor) and the pre-edit hook (anchor-pre-edit),
# sourced, never run: which uvx environment the marker names, and whether to
# believe it. One copy, so the hook trusts exactly what the launcher trusts.
# POSIX sh and bash 3.2; built-ins only (every program costs tens of
# milliseconds on Windows).

# The plugin's data folder in $data_dir: Claude Code's $CLAUDE_PLUGIN_DATA,
# or the same folder as $ANCHOR_PLUGIN_DATA (the launcher exports it for the
# agent's shell), or a private folder of this user. Never /tmp, where
# another user could plant a marker. Empty if there is no home either.
anchor_data_dir() {
  data_dir=${CLAUDE_PLUGIN_DATA:-${ANCHOR_PLUGIN_DATA:-}}
  if [ -z "$data_dir" ]; then
    if [ -n "${XDG_CACHE_HOME:-}" ]; then
      data_dir=$XDG_CACHE_HOME/anchor-plugin
    elif [ -n "${HOME:-}" ]; then
      data_dir=$HOME/.cache/anchor-plugin
    fi
  fi
}

# The commit pinned in <plugin root>/cli-version, in $ref (empty if missing).
pinned_ref() {
  ref=
  { read -r ref < "$1/cli-version"; } 2>/dev/null || :
  ref=${ref%"${ref##*[0-9a-f]}"}  # without a trailing \r (a CRLF checkout)
}

# $marker for this commit (needs $data_dir and $ref) and, in $recorded, what it
# says: "uvx", or an environment folder inside uv's cache. False, with
# $recorded empty, if there is no marker, it is not to be trusted, or the
# folder it names is not inside uv's cache.
read_marker() {
  recorded=
  marker="$data_dir/cli-ready-$ref"
  [ -n "$data_dir" ] && [ -n "$ref" ] && trusted_marker || return 1
  IFS= read -r recorded < "$marker" || :
  case $recorded in
    uvx) return 0 ;;
    ?*) in_uv_cache "$recorded" && return 0 ;;
  esac
  recorded=
  return 1
}

# A path with / only, a lower-case drive letter and, on Windows, Git Bash's
# /c/... spelled c:/..., so two spellings of one folder compare equal. Sets
# $canon. Only built-ins: this runs before every ANCHOR command.
canonical() {
  rest=$1
  canon=
  while :; do
    case $rest in
      *'\'*) canon=$canon${rest%%'\'*}/; rest=${rest#*'\'} ;;
      *) canon=$canon$rest; break ;;
    esac
  done
  if [ "${OS:-}" = Windows_NT ]; then
    case $canon in /[A-Za-z]/*|/[A-Za-z]) rest=${canon#/}; canon=${rest%"${rest#?}"}:/${rest#??} ;; esac
  fi
  case $canon in
    [A-Z]:*)
      letter=${canon%"${canon#?}"}
      before=${upper_letters%%"$letter"*}
      lower=$lower_letters
      while [ ${#before} -gt 0 ]; do before=${before#?}; lower=${lower#?}; done
      canon=${lower%"${lower#?}"}${canon#?}
      ;;
  esac
}
upper_letters=ABCDEFGHIJKLMNOPQRSTUVWXYZ
lower_letters=abcdefghijklmnopqrstuvwxyz

# True if folder $1 is inside uv's cache: $UV_CACHE_DIR if set, otherwise
# uv's default places (~/.cache/uv, or %LOCALAPPDATA%\uv\cache on Windows).
# No `uv cache dir` here: it would cost a program start on every command. A
# cache moved only in uv.toml fails this test, and then the launcher simply
# keeps asking uvx (slower, never wrong).
in_uv_cache() {
  canonical "$1"
  folder=$canon
  case /$folder/ in */../*|*/./*) return 1 ;; esac
  if [ -n "${UV_CACHE_DIR:-}" ]; then
    set -- "$UV_CACHE_DIR"
  else
    set -- "${XDG_CACHE_HOME:-${HOME:-/nonexistent}/.cache}/uv"
    [ -n "${LOCALAPPDATA:-}" ] && set -- "$@" "$LOCALAPPDATA/uv/cache"
  fi
  for cache in "$@"; do
    canonical "$cache"
    cache=${canon%/}
    [ -n "$cache" ] || continue
    case $folder in "$cache"/?*) return 0 ;; esac
  done
  return 1
}

# True if the marker can be believed: a plain file (not a link) of this
# user, writable by nobody else. Windows has no such owner and mode bits
# (its ACLs keep the user's profile private), so there only the link test
# applies.
trusted_marker() {
  [ -f "$marker" ] && [ ! -h "$marker" ] || return 1
  [ "${OS:-}" = Windows_NT ] && return 0
  [ -O "$marker" ] || return 1
  [ -z "$(find "$marker" -prune \( -perm -020 -o -perm -002 \) -print 2>/dev/null)" ]
}
