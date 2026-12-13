#!/usr/bin/env python3
"""omarchy-gtk-bridge: derive GTK3 + GTK4/libadwaita CSS from an Omarchy colors.toml.

Omarchy themes ship colors.toml and the upstream theme-set only flips GNOME's
color-scheme and gtk-theme to Adwaita / Adwaita-dark (bin/omarchy-theme-set-gnome).
GTK4/libadwaita apps therefore keep stock Adwaita blue-grey while the rest of the
desktop is themed. This module emits the named colours libadwaita and GTK3
actually read, as a delimited block appended to the user's gtk.css so any
hand-written CSS is preserved.

Supports both known colors.toml schemas:

  4.6+  mode, accent, selection, muted, background/dark_background/
        darker_background/lighter_background, foreground/dark_foreground/
        light_foreground/bright_foreground, red/yellow/orange/green/cyan/
        blue/magenta/brown, bright_*
  legacy a(nsi)  accent, foreground, background, selection_*, color0..15

Stdlib only. Python 3.11+ (tomllib).
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sys
import tempfile
import tomllib
from pathlib import Path

BEGIN = "/* >>> omarchy-gtk-bridge: BEGIN (managed block, edits here are overwritten) */"
END = "/* <<< omarchy-gtk-bridge: END */"

HEX_RE = re.compile(r"^#[0-9a-fA-F]{6}$")
REQUIRED = ("accent", "foreground", "background")

# canonical name -> legacy ansi index
ANSI_ALIASES = {
    "red": 1,
    "green": 2,
    "yellow": 3,
    "blue": 4,
    "magenta": 5,
    "cyan": 6,
}
NAMED = ("red", "yellow", "orange", "green", "cyan", "blue", "magenta", "brown")


class ThemeError(Exception):
    pass


# ---------------------------------------------------------------- colour maths


def parse_hex(value: str) -> tuple[int, int, int]:
    if not isinstance(value, str) or not HEX_RE.match(value.strip()):
        raise ThemeError(f"expected #rrggbb, got {value!r}")
    v = value.strip().lstrip("#")
    return int(v[0:2], 16), int(v[2:4], 16), int(v[4:6], 16)


def to_hex(rgb: tuple[int, int, int]) -> str:
    return "#%02x%02x%02x" % tuple(max(0, min(255, round(c))) for c in rgb)


def _channel(c: float) -> float:
    c = c / 255.0
    return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4


def luminance(rgb: tuple[int, int, int]) -> float:
    r, g, b = (_channel(x) for x in rgb)
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def contrast(a: tuple[int, int, int], b: tuple[int, int, int]) -> float:
    la, lb = luminance(a), luminance(b)
    hi, lo = max(la, lb), min(la, lb)
    return (hi + 0.05) / (lo + 0.05)


def mix(a: tuple[int, int, int], b: tuple[int, int, int], t: float) -> tuple[int, int, int]:
    """t=0 -> a, t=1 -> b."""
    return (
        round(a[0] + (b[0] - a[0]) * t),
        round(a[1] + (b[1] - a[1]) * t),
        round(a[2] + (b[2] - a[2]) * t),
    )


def rgba(rgb: tuple[int, int, int], alpha: float) -> str:
    return "rgba(%d, %d, %d, %s)" % (rgb[0], rgb[1], rgb[2], ("%g" % round(alpha, 3)))


def readable_on(bg: tuple[int, int, int], candidates: list[tuple[int, int, int]]) -> tuple[int, int, int]:
    """Highest-contrast candidate; ties keep the earlier (more theme-native) one."""
    best = candidates[0]
    best_c = contrast(bg, best)
    for cand in candidates[1:]:
        c = contrast(bg, cand)
        if c > best_c + 1e-9:
            best, best_c = cand, c
    return best


# ---------------------------------------------------------------------- theme


def _hex_or_none(raw: dict, key: str) -> str | None:
    value = raw.get(key)
    if isinstance(value, str) and HEX_RE.match(value.strip()):
        return value.strip().lower()
    return None


def load_theme(theme_dir: Path) -> dict:
    colors_file = theme_dir / "colors.toml"
    if not colors_file.is_file():
        raise ThemeError(f"{colors_file} not found")
    with colors_file.open("rb") as fh:
        try:
            raw = tomllib.load(fh)
        except tomllib.TOMLDecodeError as exc:
            raise ThemeError(f"{colors_file} is not valid TOML: {exc}") from exc

    missing = [k for k in REQUIRED if not _hex_or_none(raw, k)]
    if missing:
        raise ThemeError(f"{colors_file}: missing or invalid {', '.join(missing)}")

    palette = {k: _hex_or_none(raw, k) for k in REQUIRED}

    # semantic colours: named (4.6) first, then legacy ansi
    for name, idx in ANSI_ALIASES.items():
        palette[name] = _hex_or_none(raw, name) or _hex_or_none(raw, f"color{idx}")
    palette["orange"] = _hex_or_none(raw, "orange") or None
    palette["brown"] = _hex_or_none(raw, "brown") or None

    if not palette.get("blue"):
        palette["blue"] = palette["accent"]

    # surfaces
    palette["surface"] = (
        _hex_or_none(raw, "dark_background")
        or _hex_or_none(raw, "lighter_background")
        or _hex_or_none(raw, "color0")
    )
    palette["surface_deep"] = _hex_or_none(raw, "darker_background") or _hex_or_none(raw, "color8")
    palette["surface_high"] = _hex_or_none(raw, "lighter_background")
    palette["muted"] = _hex_or_none(raw, "muted") or _hex_or_none(raw, "selection_background")
    palette["selection"] = _hex_or_none(raw, "selection") or _hex_or_none(raw, "selection_background")
    palette["dim"] = _hex_or_none(raw, "dark_foreground") or _hex_or_none(raw, "color8")
    palette["bright_fg"] = _hex_or_none(raw, "bright_foreground") or _hex_or_none(raw, "color15")
    palette["sel_fg"] = _hex_or_none(raw, "selection_foreground")

    mode = raw.get("mode")
    is_light = (mode == "light") if mode in ("light", "dark") else luminance(parse_hex(palette["background"])) > 0.5
    if (theme_dir / "light.mode").exists():
        is_light = True
    palette["is_light"] = is_light
    palette["mode"] = "light" if is_light else "dark"
    return palette


def build(p: dict, label: str) -> dict[str, str]:
    bg = parse_hex(p["background"])
    fg = parse_hex(p["foreground"])
    accent = parse_hex(p["accent"])
    is_light = p["is_light"]

    def col(key: str, fallback: tuple[int, int, int]) -> tuple[int, int, int]:
        return parse_hex(p[key]) if p.get(key) else fallback

    surface = col("surface", mix(bg, fg, 0.06))
    surface_deep = col("surface_deep", mix(bg, (0, 0, 0) if not is_light else (255, 255, 255), 0.12 if not is_light else 0.20))
    surface_high = col("surface_high", mix(bg, fg, 0.10))
    selection = col("selection", accent)
    muted = col("muted", mix(bg, fg, 0.16))
    dim = col("dim", mix(bg, fg, 0.45))
    bright_fg = col("bright_fg", fg)

    red = col("red", (204, 51, 51))
    green = col("green", (51, 153, 85))
    yellow = col("yellow", (204, 153, 0))
    blue = col("blue", accent)

    border = mix(bg, fg, 0.16)
    shade_alpha = 0.36 if not is_light else 0.12
    accent_fg = readable_on(accent, [fg, (255, 255, 255), (17, 17, 17)])

    def on(c: tuple[int, int, int]) -> str:
        return to_hex(readable_on(c, [fg, (255, 255, 255), (17, 17, 17)]))

    shared = {
        # GTK3 / generic
        "theme_bg_color": to_hex(bg),
        "theme_fg_color": to_hex(fg),
        "theme_base_color": to_hex(bg),
        "theme_text_color": to_hex(fg),
        "theme_selected_bg_color": to_hex(accent),
        "theme_selected_fg_color": to_hex(accent_fg),
        "theme_unfocused_bg_color": to_hex(bg),
        "theme_unfocused_fg_color": to_hex(mix(fg, bg, 0.35)),
        "theme_unfocused_base_color": to_hex(bg),
        "theme_unfocused_text_color": to_hex(mix(fg, bg, 0.35)),
        "theme_unfocused_selected_bg_color": to_hex(mix(accent, bg, 0.35)),
        "theme_unfocused_selected_fg_color": to_hex(accent_fg),
        "insensitive_bg_color": to_hex(surface),
        "insensitive_fg_color": to_hex(dim),
        "insensitive_base_color": to_hex(surface),
        "borders": to_hex(border),
        "unfocused_borders": to_hex(mix(bg, fg, 0.10)),
        "content_view_bg": to_hex(bg),
        "text_view_bg": to_hex(bg),
        "link_color": to_hex(blue),
        "warning_color": to_hex(yellow),
        "error_color": to_hex(red),
        "success_color": to_hex(green),
        # GTK4 / libadwaita named colours
        "window_bg_color": to_hex(bg),
        "window_fg_color": to_hex(fg),
        "view_bg_color": to_hex(bg),
        "view_fg_color": to_hex(fg),
        "headerbar_bg_color": to_hex(surface),
        "headerbar_fg_color": to_hex(fg),
        "headerbar_border_color": to_hex(border),
        "headerbar_backdrop_color": to_hex(bg),
        "headerbar_shade_color": rgba((0, 0, 0), shade_alpha),
        "sidebar_bg_color": to_hex(surface_high),
        "sidebar_fg_color": to_hex(fg),
        "sidebar_backdrop_color": to_hex(bg),
        "sidebar_shade_color": rgba((0, 0, 0), shade_alpha),
        "secondary_sidebar_bg_color": to_hex(bg),
        "secondary_sidebar_fg_color": to_hex(fg),
        "secondary_sidebar_backdrop_color": to_hex(bg),
        "secondary_sidebar_shade_color": rgba((0, 0, 0), shade_alpha),
        "card_bg_color": to_hex(surface),
        "card_fg_color": to_hex(fg),
        "card_shade_color": rgba((0, 0, 0), shade_alpha),
        "dialog_bg_color": to_hex(surface),
        "dialog_fg_color": to_hex(fg),
        "popover_bg_color": to_hex(surface_high),
        "popover_fg_color": to_hex(fg),
        "popover_shade_color": rgba((0, 0, 0), shade_alpha),
        "thumbnail_bg_color": to_hex(surface_deep),
        "thumbnail_fg_color": to_hex(fg),
        "accent_bg_color": to_hex(accent),
        "accent_fg_color": to_hex(accent_fg),
        "accent_color": to_hex(accent),
        "destructive_bg_color": to_hex(red),
        "destructive_fg_color": on(red),
        "destructive_color": to_hex(red),
        "success_bg_color": to_hex(green),
        "success_fg_color": on(green),
        "success_color": to_hex(green),
        "warning_bg_color": to_hex(yellow),
        "warning_fg_color": on(yellow),
        "warning_color": to_hex(yellow),
        "error_bg_color": to_hex(red),
        "error_fg_color": on(red),
        "error_color": to_hex(red),
        "shade_color": rgba((0, 0, 0), shade_alpha),
        # extras some GTK3 themes/apps still read
        "wm_title": to_hex(surface),
        "wm_borders": to_hex(border),
        "menu_bg": to_hex(surface_high),
        "menu_fg": to_hex(fg),
        "selection_bg": to_hex(selection),
        "selection_fg": to_hex(accent_fg if p.get("sel_fg") is None else parse_hex(p["sel_fg"])),
        "muted_fg": to_hex(muted),
        "bright_fg": to_hex(bright_fg),
    }

    lines = [
        BEGIN,
        f"/* theme: {label} ({p['mode']}) — generated from colors.toml */",
    ]
    lines += [f"@define-color {key} {value};" for key, value in sorted(shared.items())]
    lines.append(END)
    block = "\n".join(lines) + "\n"

    return {
        "block": block,
        "accent_fg": to_hex(accent_fg),
        "contrast_accent": round(contrast(accent, accent_fg), 2),
        "colors": shared,
    }


# ---------------------------------------------------------------------- files


def replace_block(existing: str, block: str) -> str:
    start = existing.find(BEGIN)
    end = existing.find(END)
    if start != -1 and end != -1 and end > start:
        return existing[:start] + block + existing[end + len(END) + 1 :]
    if start != -1 or end != -1:
        raise ThemeError("gtk.css has a half-written omarchy-gtk-bridge block; fix it by hand")
    sep = "" if not existing else ("\n" if existing.endswith("\n") else "\n\n")
    return existing + sep + block


def write_if_changed(path: Path, content: str) -> bool:
    if path.is_file() and path.read_text(encoding="utf-8") == content:
        return False
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=str(path.parent), prefix=".gtk-bridge-")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(content)
        os.replace(tmp, path)
    except BaseException:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise
    return True


def theme_label(theme_dir: Path) -> str:
    """Omarchy keeps the current theme under .../current/theme and records its name
    in .../current/theme.name; fall back to the directory name for plain repos."""
    name_file = theme_dir.parent / "theme.name"
    if name_file.is_file():
        label = name_file.read_text(encoding="utf-8").strip()
        if label and re.fullmatch(r"[a-z0-9][a-z0-9-]{0,63}", label):
            return label
    return theme_dir.name


def apply_theme(theme_dir: Path, home: Path, quiet: bool = False) -> dict:
    palette = load_theme(theme_dir)
    label = theme_label(theme_dir)
    built = build(palette, label)

    changed: list[str] = []
    for rel in ("gtk-4.0/gtk.css", "gtk-3.0/gtk.css"):
        target = home / ".config" / rel
        existing = target.read_text(encoding="utf-8") if target.is_file() else ""
        if write_if_changed(target, replace_block(existing, built["block"])):
            changed.append(rel)

    state = {
        "theme": label,
        "mode": palette["mode"],
        "accent_fg": built["accent_fg"],
        "accent_contrast": built["contrast_accent"],
        "define_colors": len(built["colors"]),
        "sha256": hashlib.sha256(built["block"].encode()).hexdigest(),
    }
    state_path = home / ".cache" / "omarchy-gtk-bridge" / "state.json"
    state_path.parent.mkdir(parents=True, exist_ok=True)
    write_if_changed(state_path, json.dumps(state, indent=2, sort_keys=True) + "\n")

    status = "changed" if changed else "unchanged"
    if not quiet:
        print(f"omarchy-gtk-bridge: {label} ({state['mode']}) {status}")
        if changed:
            print("  wrote " + ", ".join(changed))
    return {"state": state, "status": status, "changed": changed, "built": built}


def uninstall(home: Path) -> int:
    removed = []
    for rel in ("gtk-4.0/gtk.css", "gtk-3.0/gtk.css"):
        target = home / ".config" / rel
        if not target.is_file():
            continue
        existing = target.read_text(encoding="utf-8")
        start, end = existing.find(BEGIN), existing.find(END)
        if start == -1 or end == -1:
            continue
        content = existing[:start] + existing[end + len(END) + 1 :]
        content = content.rstrip("\n") + "\n" if content.strip() else ""
        write_if_changed(target, content)
        removed.append(rel)
    state_path = home / ".cache" / "omarchy-gtk-bridge" / "state.json"
    if state_path.is_file():
        state_path.unlink()
    print("omarchy-gtk-bridge: removed managed block from " + (", ".join(removed) or "nothing"))
    return 0


def status(home: Path) -> int:
    state_path = home / ".cache" / "omarchy-gtk-bridge" / "state.json"
    if not state_path.is_file():
        print("omarchy-gtk-bridge: not applied")
        return 1
    print(state_path.read_text(encoding="utf-8").rstrip())
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="omarchy-gtk-bridge")
    parser.add_argument("command", nargs="?", default="apply", choices=("apply", "status", "uninstall"))
    parser.add_argument("--theme-dir", type=Path, default=None)
    parser.add_argument("--home", type=Path, default=None, help="override HOME (tests)")
    parser.add_argument("--quiet", action="store_true")
    args = parser.parse_args(argv)

    home = args.home or Path(os.environ.get("HOME", Path.home()))
    if args.command == "status":
        return status(home)
    if args.command == "uninstall":
        return uninstall(home)

    theme_dir = args.theme_dir or home / ".config" / "omarchy" / "current" / "theme"
    try:
        apply_theme(theme_dir, home, quiet=args.quiet)
    except ThemeError as exc:
        print(f"omarchy-gtk-bridge: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
