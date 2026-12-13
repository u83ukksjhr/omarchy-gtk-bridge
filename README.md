# GTK Bridge — an Omarchy shell plugin

Omarchy themes the terminal, bar, Hyprland borders and most TUIs, but its theme
setter only tells GNOME to use `Adwaita` / `Adwaita-dark`
(`bin/omarchy-theme-set-gnome`). GTK4/libadwaita applications therefore stay
stock blue-grey whatever theme you pick — the top-reacted open request in the
Omarchy issue tracker is exactly this (#7557).

**GTK Bridge** reads the active theme's `colors.toml` and writes the named
colours GTK3 and libadwaita actually consume into `~/.config/gtk-4.0/gtk.css`
and `~/.config/gtk-3.0/gtk.css`, as a delimited block that never touches your
own CSS. It regenerates on every theme switch through Omarchy's own
`theme-set` hook.

Free, MIT, no network calls, no telemetry.

## Install

```bash
omarchy plugin add https://github.com/u83ukksjhr/omarchy-gtk-bridge.git --enable
```

Requires `python3` (>= 3.11, for `tomllib`) on `PATH`. Nothing else.

Then restart the GTK apps you want recoloured (libadwaita reads user CSS once at
startup per app):

```bash
omarchy-restart-terminal        # alacritty/ghostty — not GTK, unaffected
# just close and reopen Files, Settings, Text Editor, Calculator, …
```

Shortcuts to apply without the shell:

```bash
omarchy-gtk-bridge apply        # not installed on PATH; use the plugin dir
bash ~/.config/omarchy/plugins/io.github.u83ukksjhr.gtk-bridge/bridge.sh apply
bash ~/.config/omarchy/plugins/io.github.u83ukksjhr.gtk-bridge/bridge.sh status
```

## What it changes on disk

| Path | Change |
|---|---|
| `~/.config/gtk-4.0/gtk.css` | adds/replaces one `/* >>> omarchy-gtk-bridge: BEGIN … END */` block |
| `~/.config/gtk-3.0/gtk.css` | same block, for GTK3 apps |
| `~/.config/omarchy/hooks/theme-set.d/50-omarchy-gtk-bridge` | a hook that re-runs the generator on every `omarchy theme set` |
| `~/.cache/omarchy-gtk-bridge/state.json` | last theme, mode, accent contrast, block hash |

Existing content outside the block is preserved byte-for-byte. A second apply of
the same theme rewrites nothing.

## How it works

1. `Service.qml` (kind `service`) runs `bridge.sh install` once when the shell
   loads: it drops the `theme-set` hook and applies the current theme.
2. Every later `omarchy theme set` runs the hook, which re-runs
   `lib/gtk_bridge.py apply` against `~/.config/omarchy/current/theme`.
3. The generator maps the theme's palette onto ~71 GTK3 (`theme_*`,
   `insensitive_*`, `borders`) and libadwaita (`window_bg_color`,
   `headerbar_*`, `card_*`, `popover_*`, `accent_*`, `destructive_*`,
   `success_*`, `warning_*`, `error_*`, `sidebar_*`) colour names. Text on the
   accent is chosen by WCAG contrast, so light accents get dark text.

It understands both `colors.toml` schemas in the wild: the 4.6 named palette
(`mode`, `red`/`green`/`blue`, `dark_background`, `muted`, …) and the older
ANSI palette (`color0`–`color15`, `selection_*`).

## Compatibility & limits — read this

- **libadwaita only reads `gtk.css`.** Apps using libadwaita honour these
  overrides; flatpak apps need the same file inside their sandbox
  (`~/.var/app/<id>/config/gtk-4.0/gtk.css`, not handled by this plugin yet).
- **`accent_*` overrides need a recent libadwaita.** Older stacks ignore them
  and keep Adwaita blue while the surfaces still recolour.
- **GTK apps started before the theme change keep the old colours** until they
  restart. This plugin does not kill your applications.
- **No support for `GTK_THEME` set explicitly** — GTK honours that first.
- Not implemented: GTK2 apps, QT apps, Electron apps, icon themes, cursors.

## Verification status (honest)

| Part | Status |
|---|---|
| `lib/gtk_bridge.py` on 5 real Omarchy 4.6 `colors.toml` files | **headless-tested** — 110 assertions, `python3 test/test_generate.py` |
| Generated CSS grammar (balanced braces, terminated declarations, valid `#rrggbb`/`rgba()`) | **headless-tested** by a strict structural parser in `test/` — *not* by GTK's own CSS parser |
| Idempotence, theme switching, user-CSS preservation, uninstall, bad-input errors | **headless-tested** |
| `manifest.json` against the published schema rules | **headless-tested** by `test/test_manifest.py`, a re-implementation of `omarchy plugin validate` — the real CLI was not available where this was built |
| `Service.qml` loading inside `omarchy-shell` | **NOT tested** — no Hyprland session and no `qmllint` on the build machine. It uses only QtQuick + `Quickshell.Io` (`Process`, `StdioCollector`, `ShellIpc`), copied from the structure of the first-party `omarchy.nightlight` service. |
| Actual colours in running GTK apps | **NOT tested** — needs a desktop. |

If the service misbehaves you lose nothing but the automatic trigger: the
`bridge.sh` script works standalone and can be run from a theme hook, a
keybinding, or cron.

## Uninstall

```bash
bash ~/.config/omarchy/plugins/io.github.u83ukksjhr.gtk-bridge/bridge.sh uninstall
omarchy plugin remove io.github.u83ukksjhr.gtk-bridge
```

`uninstall` removes the hook and our CSS block, leaving any other CSS intact.

## Tests

```bash
python3 test/test_manifest.py     # manifest ↔ published schema rules
python3 test/test_generate.py     # generator, 110 assertions, no GTK needed
```

Fixtures under `test/fixtures/` are unmodified copies of
`github.com/omacom/omarchy @ quattro : themes/<name>/colors.toml`.

## Licence

MIT — see [LICENSE](LICENSE).
