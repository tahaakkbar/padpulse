import math
import unittest

from padpulse.math_utils import (
    apply_axial_deadzone,
    apply_radial_deadzone,
    apply_sensitivity_curve,
    clamp,
    compute_circularity,
    compute_drift_stats,
    compute_polling_stats,
    detect_button_bounce,
)


class TestMathUtils(unittest.TestCase):
    def test_clamp_bounds_and_nan(self):
        self.assertEqual(clamp(1.5, -1.0, 1.0), 1.0)
        self.assertEqual(clamp(-2.0, -1.0, 1.0), -1.0)
        self.assertEqual(clamp(0.3, -1.0, 1.0), 0.3)
        self.assertEqual(clamp(float("nan"), -1.0, 1.0), 0.0)
        self.assertEqual(clamp(float("nan"), 0.2, 1.0), 0.2)

    def test_sensitivity_curves(self):
        self.assertEqual(apply_sensitivity_curve(0.5, "linear"), 0.5)
        self.assertGreater(apply_sensitivity_curve(0.5, "aggressive"), 0.5)
        self.assertLess(apply_sensitivity_curve(0.5, "precision"), 0.5)
        self.assertAlmostEqual(apply_sensitivity_curve(0.5, "s-curve"), 0.5)
        self.assertAlmostEqual(apply_sensitivity_curve(0.0, "s-curve"), 0.0)
        self.assertAlmostEqual(apply_sensitivity_curve(1.0, "s-curve"), 1.0)
        self.assertAlmostEqual(apply_sensitivity_curve(0.25, "custom", exponent=2.0), 0.0625)
        with self.assertRaises(ValueError):
            apply_sensitivity_curve(0.5, "bogus")

    def test_radial_deadzone(self):
        self.assertEqual(apply_radial_deadzone(0.05, 0.04, inner=0.1), (0.0, 0.0))
        x, y = apply_radial_deadzone(1.0, 0.0, inner=0.1, outer=0.9)
        self.assertEqual((x, y), (1.0, 0.0))
        # Midpoint between 0.1 and 0.9 is 0.5
        x2, y2 = apply_radial_deadzone(0.5, 0.0, inner=0.1, outer=0.9)
        self.assertAlmostEqual(x2, 0.5, places=5)
        self.assertEqual(y2, 0.0)
        # NaN input never crashes
        self.assertEqual(apply_radial_deadzone(float("nan"), 0.0), (0.0, 0.0))

    def test_axial_deadzone(self):
        self.assertEqual(apply_axial_deadzone(0.05, 0.5, inner=0.1, outer=0.9), (0.0, 0.5))
        self.assertEqual(apply_axial_deadzone(-0.95, 0.95, inner=0.1, outer=0.9), (-1.0, 1.0))

    def test_circularity_perfect_and_empty(self):
        empty = compute_circularity([])
        self.assertEqual(empty.coverage_sectors, 0)
        self.assertEqual(empty.avg_error_percent, 0.0)

        ring = [(math.cos(i * 2 * math.pi / 144), math.sin(i * 2 * math.pi / 144)) for i in range(144)]
        res = compute_circularity(ring, sectors=72)
        self.assertEqual(res.coverage_sectors, 72)
        self.assertAlmostEqual(res.avg_error_percent, 0.0, places=2)

        # Overshoot square corners (r = 1.414 at diagonals)
        over = [(1.0, 1.0), (-1.0, 1.0), (1.0, -1.0), (-1.0, -1.0)]
        res_over = compute_circularity(over, sectors=36)
        self.assertGreater(res_over.avg_error_percent, 40.0)

    def test_drift_stats_levels(self):
        self.assertEqual(compute_drift_stats([]).severity, "none")
        self.assertEqual(compute_drift_stats([(0.01, -0.01)] * 20).severity, "none")
        self.assertEqual(compute_drift_stats([(0.04, 0.01)] * 20).severity, "minor")
        self.assertEqual(compute_drift_stats([(0.10, 0.0)] * 20).severity, "moderate")
        self.assertEqual(compute_drift_stats([(0.20, 0.0)] * 20).severity, "severe")

    def test_polling_stats_and_bounce(self):
        empty = compute_polling_stats([0.0, -5.0, float("nan")])
        self.assertEqual(empty.sample_count, 0)

        stats = compute_polling_stats([8.0, 8.0, 8.0, 8.0])
        self.assertAlmostEqual(stats.avg_hz, 125.0, places=1)
        self.assertEqual(stats.jitter_ms, 0.0)

        bounces = detect_button_bounce([100.0, 108.5, 250.0, 260.0, 400.0], threshold_ms=15.0)
        self.assertEqual(bounces, [8.5, 10.0])


if __name__ == "__main__":
    unittest.main()
