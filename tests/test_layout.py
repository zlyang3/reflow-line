from pathlib import Path
import sys, unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "reflow_line"))
from layout import tracks, minimum_span, distance, span


class Layout(unittest.TestCase):
    def test_gaps(self):
        self.assertEqual(tracks([1, 2, 3], 8), ([0.5, 3, 6.5], False))

    def test_pitch_fit(self):
        widths = [1, 4, 2]
        self.assertEqual(minimum_span(widths, True), 7.5)
        self.assertTrue(tracks(widths, 7, True)[1])
        self.assertEqual(tracks(widths, 7.5, True), ([0.5, 3.5, 6.5], False))

    def test_units(self):
        self.assertEqual(distance("30cm", 0.01), 30)
        self.assertAlmostEqual(distance("3 mm", 1), 0.003)
        self.assertEqual(distance("2 BU", 0.001), 2)
        with self.assertRaises(ValueError):
            distance("1/0", 1)

    def test_input(self):
        self.assertEqual(span([1, 2, 3], "Pitch", 4), 10)
        self.assertEqual(span([1, 2, 3], "Gap", -0.5), 5)
        with self.assertRaises(ValueError):
            span([1, 2], "Length", 0)


if __name__ == "__main__":
    unittest.main()
