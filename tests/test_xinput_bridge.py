import unittest

from padpulse.xinput_bridge import (
    XINPUT_GAMEPAD_A,
    XINPUT_GAMEPAD_DPAD_UP,
    XINPUT_GAMEPAD_START,
    compute_key_transitions,
    decode_buttons,
    normalize_thumb,
    resolve_vk_code,
)


class TestXInputBridge(unittest.TestCase):
    def test_normalize_thumb(self):
        self.assertAlmostEqual(normalize_thumb(-32768), -1.0)
        self.assertAlmostEqual(normalize_thumb(0), 0.0)
        self.assertAlmostEqual(normalize_thumb(32767), 1.0)

    def test_decode_buttons(self):
        btns = decode_buttons(XINPUT_GAMEPAD_A | XINPUT_GAMEPAD_DPAD_UP | XINPUT_GAMEPAD_START)
        self.assertEqual(btns, {"south", "dpad_up", "start"})

    def test_resolve_vk_code(self):
        self.assertEqual(resolve_vk_code("key:SPACE"), 0x20)
        self.assertEqual(resolve_vk_code("key:a"), ord("A"))
        self.assertIsNone(resolve_vk_code("south"))
        self.assertIsNone(resolve_vk_code("key:NONEXISTENT"))

    def test_multi_button_same_key_no_premature_release(self):
        remap = {"south": "key:SPACE", "east": "key:SPACE", "west": "key:R"}
        # Press south -> SPACE down
        self.assertEqual(compute_key_transitions(set(), {"south"}, remap), ({"key:SPACE"}, set()))
        # Also press east (mapped to same key:SPACE) -> no new press/release
        self.assertEqual(compute_key_transitions({"south"}, {"south", "east"}, remap), (set(), set()))
        # Release south while east is still held -> SPACE stays DOWN!
        self.assertEqual(compute_key_transitions({"south", "east"}, {"east"}, remap), (set(), set()))
        # Release east -> now SPACE releases cleanly
        self.assertEqual(compute_key_transitions({"east"}, set(), remap), (set(), {"key:SPACE"}))


if __name__ == "__main__":
    unittest.main()
