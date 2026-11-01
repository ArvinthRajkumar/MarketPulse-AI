import unittest

from app.services.message_understanding import understand_message


class MessageUnderstandingTests(unittest.TestCase):
    def test_override_and_cleaned_message(self):
        result = understand_message("what do i have, say in tamil")
        self.assertEqual(result.spoken_language, "english")
        self.assertEqual(result.reply_language_override, "tamil")
        self.assertEqual(result.cleaned_message, "what do i have")
        self.assertEqual(result.reply_language, "tamil")

    def test_reply_in_language_variants(self):
        for text, expected in (
            ("rice came today, reply in hindi", "hindi"),
            ("stock enna, Reply In Kannada", "kannada"),
            ("tell me in telugu what is low", "telugu"),
            ("english reply please, sugar sold", "english"),
        ):
            with self.subTest(text=text):
                self.assertEqual(understand_message(text).reply_language_override, expected)

    def test_no_override_without_explicit_instruction(self):
        result = understand_message("sold 5 tamil books")
        self.assertIsNone(result.reply_language_override)
        self.assertEqual(result.cleaned_message, "sold 5 tamil books")

    def test_instruction_only_keeps_original_text(self):
        result = understand_message("reply in tamil")
        self.assertEqual(result.reply_language_override, "tamil")
        self.assertEqual(result.cleaned_message, "reply in tamil")

    def test_romanized_tamil_detected(self):
        result = understand_message("innikku arisi vanduchu")
        self.assertEqual(result.spoken_language, "tamil")
        self.assertEqual(result.reply_language, "tamil")

    def test_kannada_script_detected(self):
        result = understand_message("ಇಂದು ಅಕ್ಕಿ ತಂದೆ")
        self.assertEqual(result.spoken_language, "kannada")

    def test_empty_text(self):
        result = understand_message("")
        self.assertEqual(result.spoken_language, "english")
        self.assertIsNone(result.reply_language_override)
        self.assertEqual(result.cleaned_message, "")


if __name__ == "__main__":
    unittest.main()
