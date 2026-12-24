"""Community controller mapping profile loader and strict schema validator."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any, Dict, List, Tuple

VALID_CURVES = {"linear", "aggressive", "precision", "s-curve", "custom"}
VALID_LAYOUTS = {"auto", "xbox", "playstation", "switch", "generic"}
VALID_DEADZONE_MODES = {"radial", "axial"}

CANONICAL_BUTTONS = {
    "south",      # A / Cross / B
    "east",       # B / Circle / A
    "west",       # X / Square / Y
    "north",      # Y / Triangle / X
    "lb",         # L1 / L
    "rb",         # R1 / R
    "lt",         # L2 / ZL
    "rt",         # R2 / ZR
    "select",     # View / Share / Minus
    "start",      # Menu / Options / Plus
    "l3",         # Left Stick Click
    "r3",         # Right Stick Click
    "dpad_up",
    "dpad_down",
    "dpad_left",
    "dpad_right",
    "home",       # Guide / PS / Home
}

DEFAULT_PROFILE_DIR = Path(__file__).resolve().parent.parent / "profiles"
SLUG_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{1,63}$")


def _validate_stick(name: str, cfg: Any, errors: List[str]) -> None:
    if not isinstance(cfg, dict):
        errors.append(f"sticks.{name} must be an object")
        return

    inner = cfg.get("inner_deadzone", 0.08)
    outer = cfg.get("outer_deadzone", 0.98)
    curve = cfg.get("curve", "linear")
    exponent = cfg.get("exponent", 1.0)
    mode = cfg.get("deadzone_mode", "radial")

    if not isinstance(inner, (int, float)) or isinstance(inner, bool) or not (0.0 <= inner <= 0.95):
        errors.append(f"sticks.{name}.inner_deadzone must be a number in [0.0, 0.95]")
    if not isinstance(outer, (int, float)) or isinstance(outer, bool) or not (0.05 <= outer <= 1.0):
        errors.append(f"sticks.{name}.outer_deadzone must be a number in [0.05, 1.0]")
    if (
        isinstance(inner, (int, float))
        and isinstance(outer, (int, float))
        and not isinstance(inner, bool)
        and not isinstance(outer, bool)
        and inner >= outer
    ):
        errors.append(f"sticks.{name}.inner_deadzone must be less than outer_deadzone")

    if curve not in VALID_CURVES:
        errors.append(f"sticks.{name}.curve must be one of {sorted(VALID_CURVES)}")
    if not isinstance(exponent, (int, float)) or isinstance(exponent, bool) or not (0.25 <= exponent <= 4.0):
        errors.append(f"sticks.{name}.exponent must be a number in [0.25, 4.0]")
    if mode not in VALID_DEADZONE_MODES:
        errors.append(f"sticks.{name}.deadzone_mode must be one of {sorted(VALID_DEADZONE_MODES)}")
    for flag in ("invert_x", "invert_y"):
        if flag in cfg and not isinstance(cfg[flag], bool):
            errors.append(f"sticks.{name}.{flag} must be a boolean")


def validate_profile(data: Any) -> Tuple[bool, List[str]]:
    """Validate a PadPulse profile dictionary. Returns (is_valid, error_messages)."""
    errors: List[str] = []
    if not isinstance(data, dict):
        return (False, ["Profile root must be a JSON object"])

    pid = data.get("id")
    if not isinstance(pid, str) or not SLUG_RE.match(pid):
        errors.append("id must match ^[a-z0-9][a-z0-9_-]{1,63}$")

    name = data.get("name")
    if not isinstance(name, str) or not (2 <= len(name.strip()) <= 80):
        errors.append("name must be a string between 2 and 80 characters")

    layout = data.get("layout", "auto")
    if layout not in VALID_LAYOUTS:
        errors.append(f"layout must be one of {sorted(VALID_LAYOUTS)}")

    schema_version = data.get("schema_version", 1)
    if schema_version != 1 or isinstance(schema_version, bool):
        errors.append("schema_version must be 1")

    sticks = data.get("sticks", {})
    if not isinstance(sticks, dict):
        errors.append("sticks must be an object")
    else:
        for stick_name in ("left", "right"):
            if stick_name in sticks:
                _validate_stick(stick_name, sticks[stick_name], errors)

    triggers = data.get("triggers", {})
    if not isinstance(triggers, dict):
        errors.append("triggers must be an object")
    else:
        for trig_name in ("left", "right"):
            if trig_name in triggers:
                tcfg = triggers[trig_name]
                if not isinstance(tcfg, dict):
                    errors.append(f"triggers.{trig_name} must be an object")
                    continue
                dz = tcfg.get("deadzone", 0.02)
                sens = tcfg.get("sensitivity", 1.0)
                if not isinstance(dz, (int, float)) or isinstance(dz, bool) or not (0.0 <= dz <= 0.5):
                    errors.append(f"triggers.{trig_name}.deadzone must be in [0.0, 0.5]")
                if not isinstance(sens, (int, float)) or isinstance(sens, bool) or not (0.5 <= sens <= 3.0):
                    errors.append(f"triggers.{trig_name}.sensitivity must be in [0.5, 3.0]")

    remap = data.get("button_remap", {})
    if not isinstance(remap, dict):
        errors.append("button_remap must be an object")
    else:
        for src, dst in remap.items():
            if src not in CANONICAL_BUTTONS:
                errors.append(f"button_remap source {src!r} is not a valid canonical button")
            if not isinstance(dst, str) or not dst.strip():
                errors.append(f"button_remap target for {src!r} must be a non-empty string")
            elif dst not in CANONICAL_BUTTONS and not dst.startswith(("key:", "mouse:")):
                errors.append(
                    f"button_remap target {dst!r} must be a canonical button, 'key:<NAME>', or 'mouse:<ACTION>'"
                )

    tags = data.get("tags", [])
    if not isinstance(tags, list) or not all(isinstance(t, str) and t.strip() for t in tags):
        errors.append("tags must be a list of non-empty strings")

    return (len(errors) == 0, errors)


def load_profile_file(path: Path) -> Dict[str, Any]:
    """Load and validate a single profile JSON file."""
    raw = json.loads(path.read_text(encoding="utf-8"))
    ok, errors = validate_profile(raw)
    if not ok:
        raise ValueError(f"Invalid profile {path.name}: {'; '.join(errors)}")
    return raw


def load_all_profiles(profile_dir: Path | None = None) -> List[Dict[str, Any]]:
    """Load all valid profiles from the given directory, sorted by name."""
    target = profile_dir or DEFAULT_PROFILE_DIR
    if not target.is_dir():
        return []
    profiles: List[Dict[str, Any]] = []
    for file in sorted(target.glob("*.json")):
        profiles.append(load_profile_file(file))
    profiles.sort(key=lambda p: p["name"].lower())
    return profiles


def save_profile_file(profile: Dict[str, Any], profile_dir: Path | None = None) -> Path:
    """Validate and save a profile safely inside profile_dir (prevents path traversal)."""
    ok, errors = validate_profile(profile)
    if not ok:
        raise ValueError("; ".join(errors))
    target_dir = (profile_dir or DEFAULT_PROFILE_DIR).resolve()
    target_dir.mkdir(parents=True, exist_ok=True)
    out_path = (target_dir / f"{profile['id']}.json").resolve()
    if out_path.parent != target_dir:
        raise ValueError("Invalid profile id path")
    out_path.write_text(json.dumps(profile, indent=2) + "\n", encoding="utf-8")
    return out_path
