#!/usr/bin/env bash
# End-to-end test of bridge.sh in a throwaway HOME: hook install, hook execution
# (what `omarchy theme set` triggers via omarchy-hook), idempotence, uninstall.
#
# This exercises the real shell script and the real theme-set hook contract
# (omarchy-hook runs `bash <hook>`); it does NOT load Service.qml.
set -uo pipefail

HERE="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)"
PLUGIN="$(dirname -- "$HERE")"
FAILS=0
CHECKS=0

pass() { CHECKS=$((CHECKS + 1)); }
fail() { CHECKS=$((CHECKS + 1)); FAILS=$((FAILS + 1)); echo "  ✗ $*"; }
expect() { if eval "$2"; then pass; else fail "$1"; fi; }

SANDBOX="$(mktemp -d)"
trap 'rm -rf "$SANDBOX"' EXIT
export HOME="$SANDBOX/home"
mkdir -p "$HOME/.config/omarchy/current" "$HOME/.config/omarchy/hooks"

THEME_DIR="$HOME/.config/omarchy/current/theme"
mkdir -p "$THEME_DIR"
cp "$HERE/fixtures/tokyo-night/colors.toml" "$THEME_DIR/colors.toml"
echo "tokyo-night" >"$HOME/.config/omarchy/current/theme.name"

echo "== bridge.sh install"
out="$(bash "$PLUGIN/bridge.sh" install 2>&1)"; rc=$?
expect "install exits 0" "[[ $rc -eq 0 ]]"
echo "$out" | sed 's/^/  /'
HOOK="$HOME/.config/omarchy/hooks/theme-set.d/50-omarchy-gtk-bridge"
expect "hook file created" "[[ -f $HOOK ]]"
expect "hook is executable" "[[ -x $HOOK ]]"
expect "gtk4 css written" "[[ -s $HOME/.config/gtk-4.0/gtk.css ]]"
expect "gtk3 css written" "[[ -s $HOME/.config/gtk-3.0/gtk.css ]]"
expect "tokyo-night applied" "grep -q 'theme: tokyo-night' '$HOME/.config/gtk-4.0/gtk.css'"
expect "no curl/wget in hook" "! grep -Eq 'curl|wget' '$HOOK'"

echo "== second install is idempotent"
sum_before="$(sha256sum "$HOME/.config/gtk-4.0/gtk.css" | cut -d' ' -f1)"
out="$(bash "$PLUGIN/bridge.sh" install 2>&1)"
expect "reports unchanged" "grep -q unchanged <<<\"\$out\""
expect "bytes unchanged" "[[ \$(sha256sum '$HOME/.config/gtk-4.0/gtk.css' | cut -d' ' -f1) == $sum_before ]]"

echo "== theme switch via the hook (as omarchy-hook would run it)"
cp "$HERE/fixtures/gruvbox/colors.toml" "$THEME_DIR/colors.toml"
echo "gruvbox" >"$HOME/.config/omarchy/current/theme.name"
bash "$HOOK" gruvbox >/dev/null 2>&1; rc=$?
expect "hook exits 0" "[[ $rc -eq 0 ]]"
expect "gruvbox applied" "grep -q 'theme: gruvbox' '$HOME/.config/gtk-4.0/gtk.css'"
expect "tokyo-night gone" "! grep -q 'theme: tokyo-night' '$HOME/.config/gtk-4.0/gtk.css'"
expect "still exactly one block" "[[ \$(grep -c 'omarchy-gtk-bridge: BEGIN' '$HOME/.config/gtk-4.0/gtk.css') -eq 1 ]]"

echo "== status"
out="$(bash "$PLUGIN/bridge.sh" status 2>&1)"
expect "status reports gruvbox" "grep -q '\"theme\": \"gruvbox\"' <<<\"\$out\""

echo "== uninstall"
out="$(bash "$PLUGIN/bridge.sh" uninstall 2>&1)"; rc=$?
expect "uninstall exits 0" "[[ $rc -eq 0 ]]"
expect "hook removed" "[[ ! -f $HOOK ]]"
expect "no managed block left" "! grep -q 'omarchy-gtk-bridge: BEGIN' '$HOME/.config/gtk-4.0/gtk.css'"

echo "== missing theme fails cleanly"
out="$(bash "$PLUGIN/bridge.sh" apply --theme-dir "$SANDBOX/nope" 2>&1)"; rc=$?
expect "missing theme exits 1" "[[ $rc -eq 1 ]]"
expect "missing theme explains" "grep -q 'not found' <<<\"\$out\""

echo
echo "$CHECKS checks, $FAILS failed"
[[ $FAILS -eq 0 ]] && echo " OK" || exit 1
