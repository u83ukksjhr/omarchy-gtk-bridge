#!/usr/bin/env bash
# omarchy-gtk-bridge — entry point shared by the QML service and the theme-set hook.
#
#   install    install the theme-set hook (if missing) and apply the current theme
#   apply      regenerate GTK3/GTK4 CSS from the current (or given) theme
#   status     print the last applied theme record as JSON
#   uninstall  remove our managed CSS block and the theme-set hook
#
# No sudo, no network, no downloads: it only reads ~/.config/omarchy/current/theme
# and writes ~/.config/gtk-{3,4}.0/gtk.css plus ~/.cache/omarchy-gtk-bridge/.

set -euo pipefail

PLUGIN_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)"
GENERATOR="$PLUGIN_DIR/lib/gtk_bridge.py"
HOOK_DIR="$HOME/.config/omarchy/hooks/theme-set.d"
HOOK_FILE="$HOOK_DIR/50-omarchy-gtk-bridge"

usage() {
  printf 'usage: %s {install|apply|status|uninstall} [--theme-dir DIR]\n' "$(basename "$0")" >&2
  exit 2
}

require_python() {
  if ! command -v python3 >/dev/null 2>&1; then
    echo "omarchy-gtk-bridge: python3 is required (>= 3.11 for tomllib)" >&2
    exit 1
  fi
}

install_hook() {
  mkdir -p "$HOOK_DIR"
  local tmp
  tmp="$(mktemp "$HOOK_DIR/.50-omarchy-gtk-bridge.XXXXXX")"
  {
    echo '#!/usr/bin/env bash'
    echo '# installed by omarchy-gtk-bridge (plugin io.github.u83ukksjhr.gtk-bridge)'
    echo '# remove with: omarchy-gtk-bridge uninstall'
    printf 'exec python3 %q apply --quiet\n' "$GENERATOR"
  } >"$tmp"
  chmod 0755 "$tmp"
  mv -f "$tmp" "$HOOK_FILE"
  echo "omarchy-gtk-bridge: theme-set hook installed at $HOOK_FILE"
}

remove_hook() {
  if [[ -f $HOOK_FILE ]]; then
    rm -f "$HOOK_FILE"
    echo "omarchy-gtk-bridge: removed theme-set hook"
  fi
}

command="${1:-apply}"
[[ $# -gt 0 ]] && shift

case "$command" in
  install)
    require_python
    install_hook
    python3 "$GENERATOR" apply "$@"
    ;;
  apply)
    require_python
    python3 "$GENERATOR" apply "$@"
    ;;
  status)
    require_python
    python3 "$GENERATOR" status "$@"
    ;;
  uninstall)
    remove_hook
    require_python
    python3 "$GENERATOR" uninstall "$@"
    ;;
  -h|--help|help)
    usage
    ;;
  *)
    usage
    ;;
esac
