#!/usr/bin/env python3
"""Generate or verify all marketplace index files from plugins.json.

Usage:
  scripts/generate-marketplaces.py          # write generated indexes
  scripts/generate-marketplaces.py --check  # validate catalog and fail on drift
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CATALOG_PATH = ROOT / "plugins.json"

KEBAB_RE = re.compile(r"^[a-z0-9]+(-[a-z0-9]+)*$")
REPO_RE = re.compile(r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$")


def load_and_validate() -> dict:
    if not CATALOG_PATH.is_file():
        raise SystemExit(f"ERROR: missing catalog at {CATALOG_PATH}")
    catalog = json.loads(CATALOG_PATH.read_text(encoding="utf-8"))

    for key in ("name", "displayName", "description", "owner", "plugins"):
        if not catalog.get(key):
            raise SystemExit(f"ERROR: plugins.json missing required field {key!r}")
    if not isinstance(catalog["owner"], dict) or not catalog["owner"].get("name"):
        raise SystemExit("ERROR: plugins.json owner.name is required")
    if not isinstance(catalog["plugins"], list) or not catalog["plugins"]:
        raise SystemExit("ERROR: plugins.json plugins must be a non-empty list")

    seen: set[str] = set()
    for entry in catalog["plugins"]:
        for key in ("name", "repo", "description", "category"):
            if not entry.get(key) or not isinstance(entry[key], str):
                raise SystemExit(f"ERROR: plugin entry missing string field {key!r}: {entry}")
        name = entry["name"]
        if not KEBAB_RE.fullmatch(name):
            raise SystemExit(f"ERROR: plugin name {name!r} must be kebab-case")
        if name in seen:
            raise SystemExit(f"ERROR: duplicate plugin name {name!r}")
        seen.add(name)
        if not REPO_RE.fullmatch(entry["repo"]):
            raise SystemExit(f"ERROR: plugin {name!r} has invalid repo {entry['repo']!r}")
        if "version" in entry:
            raise SystemExit(
                f"ERROR: plugin {name!r} must not duplicate version in nmr-plugins"
            )

    return catalog


def build_targets(catalog: dict) -> dict[Path, str]:
    claude_cursor = {
        "name": catalog["name"],
        "description": catalog["description"],
        "owner": catalog["owner"],
        "plugins": [
            {
                "name": p["name"],
                "source": {
                    "source": "github",
                    "repo": p["repo"],
                },
                "description": p["description"],
                "category": p["category"],
            }
            for p in catalog["plugins"]
        ],
    }

    codex = {
        "name": catalog["name"],
        "interface": {
            "displayName": catalog["displayName"],
        },
        "plugins": [
            {
                "name": p["name"],
                "source": {
                    "source": "url",
                    "url": f"https://github.com/{p['repo']}.git",
                },
                "policy": {
                    "installation": "AVAILABLE",
                    "authentication": "ON_INSTALL",
                },
                "category": p.get("codexCategory") or p["category"].title(),
            }
            for p in catalog["plugins"]
        ],
    }

    fmt = lambda obj: json.dumps(obj, indent=2) + "\n"
    return {
        ROOT / ".claude-plugin" / "marketplace.json": fmt(claude_cursor),
        ROOT / ".github" / "plugin" / "marketplace.json": fmt(claude_cursor),
        ROOT / ".cursor-plugin" / "marketplace.json": fmt(claude_cursor),
        ROOT / ".agents" / "plugins" / "marketplace.json": fmt(codex),
    }


def main() -> int:
    check = "--check" in sys.argv[1:]
    extra = [a for a in sys.argv[1:] if a != "--check"]
    if extra:
        raise SystemExit(f"usage: {sys.argv[0]} [--check]")

    catalog = load_and_validate()
    targets = build_targets(catalog)

    if check:
        drift = []
        for path, expected in targets.items():
            if not path.is_file():
                drift.append(f"missing: {path.relative_to(ROOT)}")
            elif path.read_text(encoding="utf-8") != expected:
                drift.append(f"out of sync: {path.relative_to(ROOT)}")
        if drift:
            print("Marketplace indexes are out of sync with plugins.json:", file=sys.stderr)
            for item in drift:
                print(f"  - {item}", file=sys.stderr)
            print("Run scripts/generate-marketplaces.py to regenerate.", file=sys.stderr)
            return 1
        print(f"marketplaces OK ({len(catalog['plugins'])} plugins, {len(targets)} indexes)")
        return 0

    for path, content in targets.items():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")
        print(f"wrote {path.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
