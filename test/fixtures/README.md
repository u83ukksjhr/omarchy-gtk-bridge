# Test fixtures

Unmodified copies of real Omarchy theme files, used so the generator is tested
against the schema Omarchy actually ships rather than a hand-written sample.

Source: `https://github.com/omacom/omarchy` (branch `quattro`, Omarchy 4.6.x),
`themes/<name>/colors.toml`. Fetched 2026-12-13.

| Fixture | Theme schema | mode |
|---|---|---|
| `catppuccin` | 4.6 named palette | dark |
| `catppuccin-latte` | 4.6 named palette | light |
| `everforest` | 4.6 named palette | dark |
| `gruvbox` | 4.6 named palette | dark |
| `tokyo-night` | 4.6 named palette | dark |

The legacy `color0`–`color15` schema is covered by a synthetic theme generated
inside `test/test_generate.py`, because all 25 upstream themes have moved to the
named palette.

Licence of the fixture data: MIT, © Omarchy / the individual theme authors.
