"""Optional native Windows XInput reader and SendInput keyboard/mouse bridge.

Falls back cleanly on non-Windows platforms or when no controller is attached,
and supports `--dry-run` so remapping can be verified without injecting keys.
"""

from __future__ import annotations

import ctypes
import sys
import time
from dataclasses import dataclass
from typing import Dict, Optional, Set, Tuple

# XInput button bitmasks
XINPUT_GAMEPAD_DPAD_UP = 0x0001
XINPUT_GAMEPAD_DPAD_DOWN = 0x0002
XINPUT_GAMEPAD_DPAD_LEFT = 0x0004
XINPUT_GAMEPAD_DPAD_RIGHT = 0x0008
XINPUT_GAMEPAD_START = 0x0010
XINPUT_GAMEPAD_BACK = 0x0020
XINPUT_GAMEPAD_LEFT_THUMB = 0x0040
XINPUT_GAMEPAD_RIGHT_THUMB = 0x0080
XINPUT_GAMEPAD_LEFT_SHOULDER = 0x0100
XINPUT_GAMEPAD_RIGHT_SHOULDER = 0x0200
XINPUT_GAMEPAD_A = 0x1000
XINPUT_GAMEPAD_B = 0x2000
XINPUT_GAMEPAD_X = 0x4000
XINPUT_GAMEPAD_Y = 0x8000

BIT_TO_BUTTON: Dict[int, str] = {
    XINPUT_GAMEPAD_DPAD_UP: "dpad_up",
    XINPUT_GAMEPAD_DPAD_DOWN: "dpad_down",
    XINPUT_GAMEPAD_DPAD_LEFT: "dpad_left",
    XINPUT_GAMEPAD_DPAD_RIGHT: "dpad_right",
    XINPUT_GAMEPAD_START: "start",
    XINPUT_GAMEPAD_BACK: "select",
    XINPUT_GAMEPAD_LEFT_THUMB: "l3",
    XINPUT_GAMEPAD_RIGHT_THUMB: "r3",
    XINPUT_GAMEPAD_LEFT_SHOULDER: "lb",
    XINPUT_GAMEPAD_RIGHT_SHOULDER: "rb",
    XINPUT_GAMEPAD_A: "south",
    XINPUT_GAMEPAD_B: "east",
    XINPUT_GAMEPAD_X: "west",
    XINPUT_GAMEPAD_Y: "north",
}

# Common Windows Virtual-Key codes for `key:<NAME>` targets
VK_MAP: Dict[str, int] = {
    "SPACE": 0x20,
    "ENTER": 0x0D,
    "TAB": 0x09,
    "ESC": 0x1B,
    "SHIFT": 0x10,
    "CTRL": 0x11,
    "ALT": 0x12,
    "UP": 0x26,
    "DOWN": 0x28,
    "LEFT": 0x25,
    "RIGHT": 0x27,
    "BACKSPACE": 0x08,
    **{chr(c): c for c in range(ord("A"), ord("Z") + 1)},
    **{str(d): 0x30 + d for d in range(10)},
    **{f"F{i}": 0x6F + i for i in range(1, 13)},
}


@dataclass(frozen=True)
class ControllerState:
    """Normalized XInput controller snapshot."""

    slot: int
    packet_number: int
    buttons: Set[str]
    left_trigger: float
    right_trigger: float
    left_stick: Tuple[float, float]
    right_stick: Tuple[float, float]


def normalize_thumb(raw_value: int) -> float:
    """Convert signed 16-bit XInput thumb axis [-32768, 32767] to [-1.0, 1.0]."""
    if raw_value < 0:
        return max(-1.0, raw_value / 32768.0)
    return min(1.0, raw_value / 32767.0)


def decode_buttons(bitmask: int) -> Set[str]:
    """Decode XInput wButtons bitmask into canonical PadPulse button names."""
    return {name for bit, name in BIT_TO_BUTTON.items() if bitmask & bit}


def resolve_vk_code(target: str) -> Optional[int]:
    """Resolve a `key:<NAME>` target string to a Windows Virtual-Key code."""
    if not target.startswith("key:"):
        return None
    name = target[4:].strip().upper()
    return VK_MAP.get(name)


def compute_key_transitions(
    previous_buttons: Set[str],
    current_buttons: Set[str],
    remap: Dict[str, str],
) -> Tuple[Set[str], Set[str]]:
    """Compute (targets_pressed, targets_released) accounting for multi-button bindings."""
    prev_targets = {remap[b] for b in previous_buttons if b in remap and remap[b].startswith("key:")}
    curr_targets = {remap[b] for b in current_buttons if b in remap and remap[b].startswith("key:")}
    return (curr_targets - prev_targets, prev_targets - curr_targets)


if sys.platform == "win32":
    class _XINPUT_GAMEPAD(ctypes.Structure):
        _fields_ = [
            ("wButtons", ctypes.c_ushort),
            ("bLeftTrigger", ctypes.c_ubyte),
            ("bRightTrigger", ctypes.c_ubyte),
            ("sThumbLX", ctypes.c_short),
            ("sThumbLY", ctypes.c_short),
            ("sThumbRX", ctypes.c_short),
            ("sThumbRY", ctypes.c_short),
        ]

    class _XINPUT_STATE(ctypes.Structure):
        _fields_ = [
            ("dwPacketNumber", ctypes.c_ulong),
            ("Gamepad", _XINPUT_GAMEPAD),
        ]


def _load_xinput_dll():
    if sys.platform != "win32":
        return None
    for dll_name in ("xinput1_4.dll", "xinput1_3.dll", "xinput9_1_0.dll"):
        try:
            return ctypes.WinDLL(dll_name)
        except OSError:
            continue
    return None


def _send_vk_event(vk_code: int, key_up: bool) -> None:
    if sys.platform != "win32":
        return
    KEYEVENTF_KEYUP = 0x0002
    flags = KEYEVENTF_KEYUP if key_up else 0
    ctypes.windll.user32.keybd_event(vk_code, 0, flags, 0)


class XInputReader:
    """Thin wrapper around Windows XInputGetState."""

    def __init__(self) -> None:
        self._dll = _load_xinput_dll()

    @property
    def available(self) -> bool:
        return self._dll is not None

    def read_slot(self, slot: int = 0) -> Optional[ControllerState]:
        if not (0 <= slot <= 3):
            raise ValueError("XInput slot must be between 0 and 3")
        if self._dll is None or sys.platform != "win32":
            return None
        state = _XINPUT_STATE()
        res = self._dll.XInputGetState(slot, ctypes.byref(state))
        if res != 0:
            return None
        gp = state.Gamepad
        return ControllerState(
            slot=slot,
            packet_number=int(state.dwPacketNumber),
            buttons=decode_buttons(gp.wButtons),
            left_trigger=round(gp.bLeftTrigger / 255.0, 4),
            right_trigger=round(gp.bRightTrigger / 255.0, 4),
            left_stick=(round(normalize_thumb(gp.sThumbLX), 4), round(normalize_thumb(gp.sThumbLY), 4)),
            right_stick=(round(normalize_thumb(gp.sThumbRX), 4), round(normalize_thumb(gp.sThumbRY), 4)),
        )

    def connected_slots(self) -> list[int]:
        return [slot for slot in range(4) if self.read_slot(slot) is not None]


def run_remap_loop(
    remap: Dict[str, str],
    slot: int = 0,
    poll_hz: float = 250.0,
    dry_run: bool = False,
    duration_s: Optional[float] = None,
) -> int:
    """Run XInput -> keyboard remapper loop until Ctrl+C or duration_s expires."""
    reader = XInputReader()
    if not reader.available:
        print("XInput is only available on Windows with an XInput DLL installed.", file=sys.stderr)
        return 1

    interval = 1.0 / max(10.0, min(poll_hz, 1000.0))
    prev_buttons: Set[str] = set()
    start_time = time.monotonic()
    print(f"PadPulse XInput bridge watching slot {slot} at {poll_hz:.0f} Hz (dry_run={dry_run}). Press Ctrl+C to stop.")
    try:
        while True:
            if duration_s is not None and (time.monotonic() - start_time) >= duration_s:
                break
            state = reader.read_slot(slot)
            if state is not None:
                pressed, released = compute_key_transitions(prev_buttons, state.buttons, remap)
                for tgt in sorted(pressed):
                    vk = resolve_vk_code(tgt)
                    if vk is None:
                        continue
                    if dry_run:
                        print(f"[DRY-RUN] PRESS {tgt} (vk=0x{vk:02X})")
                    else:
                        _send_vk_event(vk, key_up=False)
                for tgt in sorted(released):
                    vk = resolve_vk_code(tgt)
                    if vk is None:
                        continue
                    if dry_run:
                        print(f"[DRY-RUN] RELEASE {tgt} (vk=0x{vk:02X})")
                    else:
                        _send_vk_event(vk, key_up=True)
                prev_buttons = state.buttons
            time.sleep(interval)
    except KeyboardInterrupt:
        print("\nStopped.")
    finally:
        # Release any held mapped keys so nothing gets stuck down on exit
        held_targets = {remap[b] for b in prev_buttons if b in remap and remap[b].startswith("key:")}
        for tgt in sorted(held_targets):
            vk = resolve_vk_code(tgt)
            if vk is None:
                continue
            if dry_run:
                print(f"[DRY-RUN] RELEASE {tgt} (vk=0x{vk:02X})")
            else:
                _send_vk_event(vk, key_up=True)
    return 0
