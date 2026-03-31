import unittest
from types import SimpleNamespace
from unittest.mock import patch

from app.services.message_understanding import understand_message


def _groq_response(payload: str):
    return SimpleNamespace(
        choices=[SimpleNamespace(message=SimpleNamespace(content=payload))]
    )


class MessageUnderstandingTests(unittest.TestCase):
    @patch("app.services.message_understanding.groq_client.chat.completions.create")
    def test_understand_message_uses_override_and_cleaned_message_when_available(self, mock_create):
        mock_create.return_value = _groq_response(
            '{"spoken_language":"hindi","reply_language_override":"tamil","cleaned_message":"what do i have"}'
        )

        result = understand_message("what do i have, say in tamil")

        self.assertEqual(result.spoken_language, "english")
        self.assertEqual(result.reply_language_override, "tamil")
        self.assertEqual(result.cleaned_message, "what do i have")
        self.assertEqual(result.reply_language, "tamil")

    @patch("app.services.message_understanding.groq_client.chat.completions.create")
    def test_understand_message_falls_back_to_regex_override(self, mock_create):
        mock_create.side_effect = RuntimeError("network down")

        result = understand_message("what do i have, say in tamil")

        self.assertEqual(result.spoken_language, "english")
        self.assertEqual(result.reply_language_override, "tamil")
        self.assertEqual(result.cleaned_message, "what do i have")

    @patch("app.services.message_understanding.groq_client.chat.completions.create")
    def test_romanized_tamil_stays_tamil_even_if_model_disagrees(self, mock_create):
        mock_create.return_value = _groq_response(
            '{"spoken_language":"english","reply_language_override":null,"cleaned_message":"innikku arisi vanduchu"}'
        )

        result = understand_message("innikku arisi vanduchu")

        self.assertEqual(result.spoken_language, "tamil")
        self.assertEqual(result.reply_language, "tamil")

    @patch("app.services.message_understanding.groq_client.chat.completions.create")
    def test_kannada_script_detected_as_kannada(self, mock_create):
        mock_create.return_value = _groq_response(
            '{"spoken_language":"english","reply_language_override":null,"cleaned_message":"ಇಂದು ಅಕ್ಕಿ ತಂದೆ"}'
        )

        result = understand_message("ಇಂದು ಅಕ್ಕಿ ತಂದೆ")

        self.assertEqual(result.spoken_language, "kannada")
        self.assertEqual(result.reply_language, "kannada")


if __name__ == "__main__":
    unittest.main()
