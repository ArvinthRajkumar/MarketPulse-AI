import unittest

from app.utils.language_utils import heuristic_detect_language, normalize_language


class LanguageUtilsTests(unittest.TestCase):
    def test_normalize_language_accepts_supported_values(self):
        self.assertEqual(normalize_language("TAMIL"), "tamil")

    def test_normalize_language_falls_back_for_unknown(self):
        self.assertEqual(normalize_language("spanish", "english"), "english")

    def test_heuristic_detect_language_handles_english(self):
        self.assertEqual(heuristic_detect_language("show inventory"), "english")

    def test_heuristic_detect_language_handles_tamil_script(self):
        self.assertEqual(heuristic_detect_language("இன்று அரிசி வந்துச்சு"), "tamil")

    def test_heuristic_detect_language_handles_telugu_romanized(self):
        self.assertEqual(heuristic_detect_language("stock enti"), "telugu")


if __name__ == "__main__":
    unittest.main()
