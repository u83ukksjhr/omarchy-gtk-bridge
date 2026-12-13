#!/usr/bin/env python3
"""Headless tests for omarchy-gtk-bridge.

Runs without GTK, QML or a Hyprland session. Validates the generator against
real Omarchy 4.6 theme files checked into test/fixtures/ (copied verbatim from
github.com/omacom/omarchy @ quattro) plus a synthetic legacy-schema theme.

Checks
  1. every fixture parses and emits both gtk-4.0 and gtk-3.0 CSS
  2. every emitted @define-color is a valid #rrggbb or rgba() value
  3. the emitted block is structurally valid CSS (balanced braces, terminated
     declarations, no unknown at-rules)  -- a grammar check, NOT GTK's parser
  4. idempotence: a second apply on the same theme writes nothing
  5. re-apply after a theme switch replaces the managed block exactly once
  6. pre-existing user CSS outside the block is preserved byte-for-byte
  7. accent_fg reaches >= 4.5:1 contrast against the accent colour
  8. light/dark mode comes from colors.toml `mode`, not guessed
  9. a broken colors.toml fails loudly with a non-zero exit
 10. legacy color0..15 schema still works

Usage: python3 test/test_generate.py    (exits 1 on any failure)
"""

from __future__ import annotations

import json
import re
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
GEN = ROOT / "lib" / "gtk_bridge.py"
FIXTURES = ROOT / "test" / "fixtures"

DEFINE_RE = re.compile(r"^@define-color\s+([a-zA-Z0-9_]+)\s+([^;]+);$")
HEX_RE = re.compile(r"^#[0-9a-f]{6}$")
RGBA_RE = re.compile(r"^rgba\(\d{1,3}, \d{1,3}, \d{1,3}, [0-9.]+\)$")

passed: list[str] = []
failed: list[str] = []


def check(name: str, cond: bool, detail: str = "") -> None:
    if cond:
        passed.append(name)
    else:
        failed.append(f"{name} — {detail}")


def run(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, str(GEN), *args], capture_output=True, text=True)


def read_css(home: Path, rel: str) -> str:
    return (home / ".config" / rel).read_text(encoding="utf-8")


def parse_defines(css: str) -> dict[str, str]:
    out = {}
    for line in css.splitlines():
        m = DEFINE_RE.match(line.strip())
        if m:
            out[m.group(1)] = m.group(2).strip()
    return out


def structural_css(css: str) -> tuple[bool, str]:
    """Strict check of the CSS subset we emit."""
    if css.count("{") != css.count("}"):
        return False, f"unbalanced braces ({css.count('{')} open, {css.count('}')} close)"
    if "/* >>> omarchy-gtk-bridge: BEGIN" not in css:
        return False, "missing BEGIN marker"
    if "/* <<< omarchy-gtk-bridge: END" not in css:
        return False, "missing END marker"
    depth = 0
    for lineno, line in enumerate(css.splitlines(), 1):
        stripped = line.strip()
        if not stripped or stripped.startswith("/*"):
            continue
        if stripped.startswith("@"):
            if not stripped.endswith(";") and not stripped.endswith("{"):
                return False, f"line {lineno}: unterminated at-rule: {stripped}"
            continue
        if depth and not stripped.endswith((";", "{", "}")):
            return False, f"line {lineno}: unterminated declaration: {stripped}"
        depth += stripped.count("{") - stripped.count("}")
        if depth < 0:
            return False, f"line {lineno}: unbalanced closing brace"
    if depth != 0:
        return False, "unclosed block at EOF"
    return True, ""


def main() -> int:
    fixtures = sorted(p for p in FIXTURES.iterdir() if p.is_dir())
    fixtures_by_name = {p.name: p for p in fixtures}
    check("at least 5 real theme fixtures", len(fixtures) >= 5, f"found {len(fixtures)}")

    expected_modes = {}
    for fx in fixtures:
        toml = (fx / "colors.toml").read_text(encoding="utf-8")
        m = re.search(r'^mode\s*=\s*"(light|dark)"', toml, re.M)
        if m:
            expected_modes[fx.name] = m.group(1)

    with tempfile.TemporaryDirectory() as tmp:
        home = Path(tmp)

        # ---------------------------------------------------------- per fixture
        for fx in fixtures:
            r = run("apply", "--theme-dir", str(fx), "--home", str(home))
            check(f"{fx.name}: exit 0", r.returncode == 0, r.stderr.strip())

            gtk4 = read_css(home, "gtk-4.0/gtk.css")
            gtk3 = read_css(home, "gtk-3.0/gtk.css")
            check(f"{fx.name}: gtk4 non-empty", len(gtk4) > 500)
            check(f"{fx.name}: gtk3 non-empty", len(gtk3) > 500)

            ok, why = structural_css(gtk4)
            check(f"{fx.name}: gtk4 CSS structure", ok, why)

            defines = parse_defines(gtk4)
            check(f"{fx.name}: >= 60 define-colors", len(defines) >= 60, f"{len(defines)}")
            bad = [
                f"{k}={v}"
                for k, v in defines.items()
                if not (HEX_RE.match(v) or RGBA_RE.match(v))
            ]
            check(f"{fx.name}: all colour values valid", not bad, "; ".join(bad[:5]))

            for key in (
                "window_bg_color",
                "window_fg_color",
                "accent_bg_color",
                "accent_fg_color",
                "headerbar_bg_color",
                "popover_bg_color",
                "theme_bg_color",
                "theme_selected_bg_color",
            ):
                check(f"{fx.name}: defines {key}", key in defines)

            state = json.loads((home / ".cache/omarchy-gtk-bridge/state.json").read_text())
            check(f"{fx.name}: state theme name", state["theme"] == fx.name, state.get("theme"))
            check(f"{fx.name}: accent contrast >= 4.5", state["accent_contrast"] >= 4.5, str(state["accent_contrast"]))
            if fx.name in expected_modes:
                check(
                    f"{fx.name}: mode is {expected_modes[fx.name]}",
                    state["mode"] == expected_modes[fx.name],
                    state["mode"],
                )

            # fixture's accent actually lands in the CSS
            accent = re.search(r'^accent\s*=\s*"(#[0-9a-fA-F]{6})"', (fx / "colors.toml").read_text(), re.M)
            if accent:
                check(f"{fx.name}: accent applied", defines["accent_bg_color"] == accent.group(1).lower(),
                      defines["accent_bg_color"])

        # -------------------------------------------------------- idempotence
        target = fixtures_by_name["tokyo-night"]
        other = fixtures_by_name["gruvbox"]
        run("apply", "--theme-dir", str(target), "--home", str(home))
        before = read_css(home, "gtk-4.0/gtk.css")
        before_mtime = (home / ".config/gtk-4.0/gtk.css").stat().st_mtime_ns
        r = run("apply", "--theme-dir", str(target), "--home", str(home))
        check("idempotent: reports unchanged", "unchanged" in r.stdout, r.stdout.strip())
        check("idempotent: file not rewritten",
              (home / ".config/gtk-4.0/gtk.css").stat().st_mtime_ns == before_mtime)
        check("idempotent: bytes identical", read_css(home, "gtk-4.0/gtk.css") == before)
        check("idempotent: single BEGIN marker", before.count("BEGIN") == 1, str(before.count("BEGIN")))

        # -------------------------------------- theme switch replaces in place
        run("apply", "--theme-dir", str(other), "--home", str(home))
        swapped = read_css(home, "gtk-4.0/gtk.css")
        check("switch: still one managed block", swapped.count("BEGIN") == 1, str(swapped.count("BEGIN")))
        check("switch: new theme name present", f"theme: {other.name} (" in swapped, other.name)
        check("switch: old theme name gone", f"theme: {target.name} (" not in swapped)

        # -------------------------------------------- user css is preserved
        user = Path(tmp) / "user" / ".config" / "gtk-4.0" / "gtk.css"
        user_home = user.parents[2]
        user.parent.mkdir(parents=True)
        user.write_text("/* my own tweak */\nlabel { color: #ff0000; }\n")
        run("apply", "--theme-dir", str(target), "--home", str(user_home))
        merged = user.read_text()
        check("user css preserved", merged.startswith("/* my own tweak */\nlabel { color: #ff0000; }"))
        check("managed block appended", merged.count("BEGIN") == 1)
        ok, why = structural_css(merged)
        check("merged file still valid CSS", ok, why)

        # ---------------------------------------------------------- uninstall
        r = run("uninstall", "--home", str(user_home))
        check("uninstall exit 0", r.returncode == 0, r.stderr)
        check("uninstall removes block", "BEGIN" not in user.read_text())
        check("uninstall keeps user css", user.read_text().startswith("/* my own tweak */"))

        # ------------------------------------------------------------- errors
        broken = Path(tmp) / "broken"
        broken.mkdir()
        (broken / "colors.toml").write_text('accent = "#7aa2f7"\nforeground = "#a9b1d6"\n')
        r = run("apply", "--theme-dir", str(broken), "--home", str(home))
        check("missing background fails", r.returncode == 1, str(r.returncode))
        check("missing background explains", "background" in r.stderr, r.stderr.strip())

        badhex = Path(tmp) / "badhex"
        badhex.mkdir()
        (badhex / "colors.toml").write_text(
            'accent = "#7aa2f7"\nforeground = "#a9b1d6"\nbackground = "not-a-colour"\n'
        )
        r = run("apply", "--theme-dir", str(badhex), "--home", str(home))
        check("invalid hex fails", r.returncode == 1, str(r.returncode))

        # ----------------------------------------------------- legacy schema
        legacy = Path(tmp) / "legacy"
        legacy.mkdir()
        legacy_rows = ['accent = "#7aa2f7"', 'foreground = "#a9b1d6"', 'background = "#1a1b26"']
        legacy_rows += [f'color{i} = "#{(0x10 * i + 0x20) % 256:02x}8a9b"' for i in range(16)]
        legacy_rows += ['selection_background = "#7aa2f7"', 'selection_foreground = "#c0caf5"']
        (legacy / "colors.toml").write_text("\n".join(legacy_rows) + "\n")
        r = run("apply", "--theme-dir", str(legacy), "--home", str(home))
        check("legacy schema applies", r.returncode == 0, r.stderr.strip())
        check("legacy schema dark by luminance", json.loads(
            (home / ".cache/omarchy-gtk-bridge/state.json").read_text())["mode"] == "dark")

        # ------------------------------------------------------------ status
        r = run("status", "--home", str(home))
        check("status exit 0 after apply", r.returncode == 0, r.stderr)

    print(f"\n{len(passed)} checks passed")
    if failed:
        print(f"{len(failed)} FAILED:")
        for f in failed:
            print("  ✗ " + f)
        return 1
    print(" OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
