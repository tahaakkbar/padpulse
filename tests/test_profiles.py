import json
import tempfile
import unittest
from pathlib import Path

from padpulse.profiles import (
    DEFAULT_PROFILE_DIR,
    load_all_profiles,
    save_profile_file,
    validate_profile,
)


class TestProfiles(unittest.TestCase):
    def test_all_builtin_profiles_valid(self):
        profiles = load_all_profiles(DEFAULT_PROFILE_DIR)
        self.assertGreaterEqual(len(profiles), 6)
        ids = {p["id"] for p in profiles}
        self.assertIn("default-standard", ids)
        self.assertIn("fps-low-deadzone", ids)
        self.assertIn("switch-to-xbox", ids)

    def test_invalid_profiles_rejected(self):
        ok, errs = validate_profile("not-a-dict")
        self.assertFalse(ok)
        self.assertTrue(errs)

        bad = {
            "schema_version": 2,
            "id": "../evil",
            "name": "x",
            "layout": "atari",
            "sticks": {"left": {"inner_deadzone": 0.9, "outer_deadzone": 0.5, "curve": "wild", "exponent": True}},
            "button_remap": {"fake_btn": "bad_target"},
            "tags": ["", 123],
        }
        ok, errs = validate_profile(bad)
        self.assertFalse(ok)
        self.assertGreaterEqual(len(errs), 7)

    def test_save_profile_roundtrip_and_traversal_block(self):
        with tempfile.TemporaryDirectory() as tmp:
            pdir = Path(tmp)
            valid = {
                "schema_version": 1,
                "id": "custom-test",
                "name": "Custom Test Profile",
                "layout": "xbox",
                "sticks": {
                    "left": {"inner_deadzone": 0.05, "outer_deadzone": 0.97, "curve": "linear", "exponent": 1.0},
                },
                "button_remap": {"south": "key:SPACE"},
                "tags": ["test"],
            }
            saved = save_profile_file(valid, pdir)
            self.assertEqual(saved.parent, pdir.resolve())
            self.assertEqual(json.loads(saved.read_text(encoding="utf-8"))["id"], "custom-test")

            evil = dict(valid, id="../escape")
            with self.assertRaises(ValueError):
                save_profile_file(evil, pdir)


if __name__ == "__main__":
    unittest.main()
