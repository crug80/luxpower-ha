"""Sanity checks for manifest.json, strings.json, and translations."""

import json
from pathlib import Path
import re

COMPONENT_DIR = (
    Path(__file__).resolve().parent.parent / "custom_components" / "lxp_inverters"
)
QUOTED_PLACEHOLDER_RE = re.compile(r"'\{[^}]+\}'")


def _collect_paths(obj: dict[str, object], prefix: str = "") -> set[str]:
    paths: set[str] = set()
    for key, val in obj.items():
        path = f"{prefix}.{key}" if prefix else key
        if isinstance(val, dict):
            paths |= _collect_paths(val, path)
        else:
            paths.add(path)
    return paths


def test_manifest_hassfest_compliance() -> None:
    """Verify manifest.json key order and forbidden keys."""
    manifest = json.loads((COMPONENT_DIR / "manifest.json").read_text("utf-8"))
    keys = list(manifest.keys())
    assert keys[:2] == ["domain", "name"]
    assert keys[2:] == sorted(keys[2:])
    assert "quality_scale" not in manifest


def test_translations_synchronized_and_valid() -> None:
    """Verify strings.json and EN/IT translations match and have no unexpanded keys."""
    strings_raw = (COMPONENT_DIR / "strings.json").read_text("utf-8")
    strings_paths = _collect_paths(json.loads(strings_raw))

    for lang in ("en", "it"):
        tr_path = COMPONENT_DIR / "translations" / f"{lang}.json"
        tr_raw = tr_path.read_text("utf-8")
        assert "[%key:" not in tr_raw
        assert not QUOTED_PLACEHOLDER_RE.search(tr_raw)
        assert _collect_paths(json.loads(tr_raw)) == strings_paths
