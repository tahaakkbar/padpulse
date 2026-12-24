"""Command-line interface for PadPulse."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import List, Optional

from . import __version__
from .profiles import DEFAULT_PROFILE_DIR, load_all_profiles, load_profile_file
from .server import serve
from .xinput_bridge import XInputReader, run_remap_loop


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="padpulse",
        description="Universal controller tester, drift & circularity analyzer, and zero-bloat remapper.",
    )
    parser.add_argument("--version", action="version", version=f"padpulse {__version__}")

    sub = parser.add_subparsers(dest="command")

    p_serve = sub.add_parser("serve", help="Launch the local visual controller tester & remapper UI")
    p_serve.add_argument("--host", default="127.0.0.1", help="Host to bind (default: 127.0.0.1)")
    p_serve.add_argument("--port", type=int, default=8765, help="Port to bind (default: 8765)")
    p_serve.add_argument("--no-browser", action="store_true", help="Do not auto-open the web browser")

    p_prof = sub.add_parser("profiles", help="List or validate community mapping profiles")
    prof_sub = p_prof.add_subparsers(dest="profiles_cmd")
    p_list = prof_sub.add_parser("list", help="List available mapping profiles")
    p_list.add_argument("--dir", type=Path, default=DEFAULT_PROFILE_DIR, help="Profiles directory")
    p_val = prof_sub.add_parser("validate", help="Validate all profiles in a directory or a single file")
    p_val.add_argument("path", type=Path, nargs="?", default=DEFAULT_PROFILE_DIR, help="File or directory")

    p_bridge = sub.add_parser("remap", help="Run native Windows XInput -> keyboard remapper bridge")
    p_bridge.add_argument("profile", type=Path, help="Path to a PadPulse profile JSON file")
    p_bridge.add_argument("--slot", type=int, default=0, help="XInput controller slot 0-3")
    p_bridge.add_argument("--hz", type=float, default=250.0, help="Polling rate in Hz (default: 250)")
    p_bridge.add_argument("--dry-run", action="store_true", help="Print key events instead of injecting them")
    p_bridge.add_argument("--duration", type=float, default=None, help="Optional duration in seconds")

    sub.add_parser("devices", help="List connected XInput controllers (Windows)")
    return parser


def main(argv: Optional[List[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    if args.command is None or args.command == "serve":
        host = getattr(args, "host", "127.0.0.1")
        port = getattr(args, "port", 8765)
        no_browser = getattr(args, "no_browser", False)
        return serve(host=host, port=port, open_browser=not no_browser)

    if args.command == "profiles":
        if args.profiles_cmd in (None, "list"):
            profiles = load_all_profiles(getattr(args, "dir", DEFAULT_PROFILE_DIR))
            for p in profiles:
                tags = ", ".join(p.get("tags", []))
                print(f"{p['id']:28s} {p['name']} [{tags}]")
            print(f"\n{len(profiles)} profile(s) loaded.")
            return 0
        if args.profiles_cmd == "validate":
            target: Path = args.path
            files = [target] if target.is_file() else sorted(target.glob("*.json"))
            if not files:
                print(f"No JSON profiles found at {target}", file=sys.stderr)
                return 1
            failed = 0
            for f in files:
                try:
                    load_profile_file(f)
                    print(f"[OK]   {f.name}")
                except (ValueError, json.JSONDecodeError) as exc:
                    print(f"[FAIL] {f.name}: {exc}", file=sys.stderr)
                    failed += 1
            return 1 if failed else 0

    if args.command == "devices":
        reader = XInputReader()
        if not reader.available:
            print("XInput is not available on this system (Windows only). Use `padpulse serve` for browser support.")
            return 0
        slots = reader.connected_slots()
        if not slots:
            print("No XInput controllers detected in slots 0-3.")
        else:
            for s in slots:
                print(f"Slot {s}: connected")
        return 0

    if args.command == "remap":
        profile = load_profile_file(args.profile)
        remap = profile.get("button_remap", {})
        return run_remap_loop(
            remap=remap,
            slot=args.slot,
            poll_hz=args.hz,
            dry_run=args.dry_run,
            duration_s=args.duration,
        )

    parser.print_help()
    return 1
