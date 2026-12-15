import unittest

import quality


class QualityTests(unittest.TestCase):
    def test_screen_size_is_rounded_to_even_dimensions(self):
        self.assertEqual(quality.screen_capture_size(1921, 1081), (1920, 1080))

    def test_native_choice_keeps_screen_size(self):
        self.assertEqual(quality.output_size("native", (1920, 1080)), (1920, 1080))

    def test_preset_choice_overrides_size(self):
        self.assertEqual(quality.output_size("1280x720", (1920, 1080)), (1280, 720))

    def test_presets_larger_than_screen_are_not_offered(self):
        choices = quality.available_resolution_choices((1920, 1080))
        self.assertIn("1920x1080", choices)
        self.assertNotIn("2560x1440", choices)
        self.assertEqual(choices[0], "native")

    def test_unavailable_choice_falls_back_to_native(self):
        self.assertEqual(
            quality.coerce_resolution_choice("2560x1440", (1920, 1080)), "native"
        )

    def test_raw_bitrate_estimate(self):
        # yuv420p: 1.5 байта на пиксель
        self.assertAlmostEqual(
            quality.raw_megabytes_per_second((1920, 1080), 30), 93.312, places=3
        )

    def test_invalid_resolution_text_is_rejected(self):
        self.assertIsNone(quality.parse_resolution("abc"))
        self.assertIsNone(quality.parse_resolution(None))


if __name__ == "__main__":
    unittest.main()
