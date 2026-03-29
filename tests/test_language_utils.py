import unittest

from app.utils.language_utils import heuristic_detect_language, normalize_language


class LanguageUtilsTests(unittest.TestCase):
    def test_normalize_language_accepts_supported_values(self):
        self.assertEqual(normalize_language("Tamil"), "tamil")
        self.assertEqual(normalize_language("english"), "english")

    def test_normalize_language_falls_back_for_unknown(self):
        self.assertEqual(normalize_language("spanish", "english"), "english")
        self.assertIsNone(normalize_language("spanish"))

    def test_heuristic_detect_language_handles_english(self):
        self.assertEqual(heuristic_detect_language("what do i have in my inventory?"), "english")

    def test_heuristic_detect_language_handles_tamil_script(self):
        self.assertEqual(heuristic_detect_language("என்ன stock இருக்கு"), "tamil")

    def test_heuristic_detect_language_handles_telugu_romanized(self):
        self.assertEqual(heuristic_detect_language("stock enti"), "telugu")


if __name__ == "__main__":
    unittest.main()
