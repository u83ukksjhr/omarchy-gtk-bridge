#!/usr/bin/env python3
"""Standalone replica of the manifest checks `omarchy plugin validate` performs.

The Omarchy CLI is not installed on the machine this plugin was built on, so the
published rules from https://plugins.omarchy.org/publish.html and
https://omarchy.org/manual/shell-plugins/ are re-implemented here: schemaVersion,
required fields, reserved namespace, entry points that are safe relative paths and
exist, an entry point per declared kind, and no symlinks in the repository.

Usage: python3 test/test_manifest.py [PLUGIN_DIR]
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else Path(__file__).resolve().parent.parent

KINDS = {"bar-widget", "panel", "overlay", "menu", "service", "bar"}
ENTRY_KEYS = {
    "bar-widget": "barWidget",
    "panel": "panel",
    "overlay": "overlay",
    "menu": "menu",
    "service": "service",
    "bar": "bar",
}
REQUIRED = ("schemaVersion", "id", "name", "version", "kinds", "entryPoints", "author", "description", "license")

errors: list[str] = []
checks = 0


def ok(cond: bool, message: str) -> None:
    global checks
    checks += 1
    if not cond:
        errors.append(message)


manifest_path = ROOT / "manifest.json"
ok(manifest_path.is_file(), "manifest.json is at the repository root")
if not manifest_path.is_file():
    print("✗ manifest.json missing")
    raise SystemExit(1)

raw = manifest_path.read_text(encoding="utf-8")
try:
    manifest = json.loads(raw)
except json.JSONDecodeError as exc:
    print(f"✗ manifest.json is not valid JSON: {exc}")
    raise SystemExit(1)

for field in REQUIRED:
    ok(field in manifest, f"manifest.json is missing required field '{field}'")

ok(manifest.get("schemaVersion") == 1, "schemaVersion must be 1")

plugin_id = str(manifest.get("id", ""))
ok(
    plugin_id == plugin_id.lower() and plugin_id.count(".") >= 2,
    f"id '{plugin_id}' must be lowercase and namespaced",
)
ok(not plugin_id.startswith("omarchy."), "id must not use the reserved omarchy.* namespace")
ok(
    all(part.replace("-", "").replace("_", "").isalnum() for part in plugin_id.split(".")),
    f"id '{plugin_id}' must be dot-separated alphanumeric segments",
)

ok(0 < len(str(manifest.get("version", ""))) <= 64, "version must be 1-64 characters")
ok(manifest.get("license") == "MIT", "license should be an SPDX id matching the LICENSE file")
ok(bool(str(manifest.get("description", "")).strip()), "description must not be empty")

kinds = manifest.get("kinds")
ok(isinstance(kinds, list) and bool(kinds), "kinds must be a non-empty list")
entry_points = manifest.get("entryPoints")
ok(isinstance(entry_points, dict), "entryPoints must be an object")

for kind in kinds if isinstance(kinds, list) else []:
    ok(kind in KINDS, f"unknown kind '{kind}'")
    key = ENTRY_KEYS.get(kind)
    entry = entry_points.get(key) if isinstance(entry_points, dict) else None
    ok(bool(entry), f"kinds includes '{kind}' but entryPoints.{key} is missing")
    if entry:
        ok(not str(entry).startswith("/"), f"entryPoints.{key} must be a relative path")
        ok(".." not in Path(str(entry)).parts, f"entryPoints.{key} must not escape the plugin dir")
        ok((ROOT / str(entry)).is_file(), f"entryPoints.{key} -> {entry} does not exist")

ok((ROOT / "README.md").is_file(), "README.md is at the repository root")
ok((ROOT / "LICENSE").is_file(), "LICENSE is at the repository root")
ok(not any(p.is_symlink() for p in ROOT.rglob("*")), "repository must contain no symlinks")

if errors:
    print(f"{len(errors)} problem(s) in {ROOT}:")
    for err in errors:
        print("  ✗ " + err)
    raise SystemExit(1)

print(f"manifest OK ({checks} checks) — id={plugin_id}, kinds={','.join(kinds)}")
