import re
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from app.services.formatters import build_assistant_trouble_reply, build_greeting_reply, build_unknown_reply
from app.services.message_processor import process_business_message
from app.storage.state_store import pending_confirmation_store, pending_store
from app.utils.greetings import greeting_language

_SAVE_WORDS = ("noted", "saved", "save", "recorded", "பதிவு பண்ணிட்டேன்", "சேமி", "नोट कर", "सेव", "నోట్ చేసాను", "సేవ్", "ನೋಂದಾಯಿಸ", "ಸೇವ್")

_SCRIPT_RANGES = {
    "tamil": ("஀", "௿"),
    "hindi": ("ऀ", "ॿ"),
    "telugu": ("ఀ", "౿"),
    "kannada": ("ಀ", "೿"),
}


def _groq_response(payload: str):
    return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=payload))])


class GreetingDetectionTests(unittest.TestCase):
    def test_greetings_in_all_five_languages(self):
        cases = {
            "english": ["Hello", "hi", "Hey!", "hello 👋", "Good morning", "help", "start", "help me please"],
            "tamil": ["வணக்கம்", "Vanakkam", "vanakkam anna", "வணக்கம் அண்ணா!", "உதவி", "hello anna"],
            "hindi": ["नमस्ते", "Namaste", "namaste ji", "नमस्कार", "namaskar bhai", "hi bhai", "मदद"],
            "telugu": ["నమస్కారం", "Namaskaram", "namaskaram garu", "నమస్తే", "సహాయం"],
            "kannada": ["ನಮಸ್ಕಾರ", "Namaskara", "namaskara avare", "ನಮಸ್ತೆ", "ಸಹಾಯ"],
        }
        for language, texts in cases.items():
            for text in texts:
                with self.subTest(text=text):
                    self.assertEqual(greeting_language(text), language)

    def test_business_messages_are_not_greetings(self):
        for text in ("hello, sold 5 rice", "hi 10 kg sugar came", "vanakkam arisi vanduchu", "help me order rice", "ok", "thanks", "", "   "):
            with self.subTest(text=text):
                self.assertIsNone(greeting_language(text))


class GreetingReplyTests(unittest.TestCase):
    def test_greeting_reply_uses_native_script_only(self):
        for language, (low, high) in _SCRIPT_RANGES.items():
            with self.subTest(language=language):
                reply = build_greeting_reply(language)
                self.assertTrue(any(low <= ch <= high for ch in reply))
                self.assertFalse(any("a" <= ch.lower() <= "z" for ch in reply), reply)

    def test_greeting_reply_has_example_and_no_save_claim(self):
        for language in ("tamil", "hindi", "telugu", "kannada", "english"):
            with self.subTest(language=language):
                reply = build_greeting_reply(language)
                self.assertIn("10", reply)
                self.assertLess(len(reply.split()), 150)
                for word in _SAVE_WORDS:
                    self.assertNotIn(word, reply.lower())

    def test_unknown_reply_never_implies_a_save_and_shows_two_examples(self):
        for language in ("tamil", "hindi", "telugu", "kannada", "english"):
            with self.subTest(language=language):
                reply = build_unknown_reply(language)
                for word in _SAVE_WORDS:
                    self.assertNotIn(word, reply.lower())
                self.assertEqual(len(re.findall(r"'[^']*\d[^']*'", reply)), 2, "expected two quoted examples")
        self.assertIn("didn't understand", build_unknown_reply("english"))
        self.assertTrue(build_unknown_reply("tamil").startswith("மன்னிக்கவும், இந்த கோரிக்கையை என்னால் புரிந்துகொள்ள முடியவில்லை."))


class GreetingPipelineTests(unittest.TestCase):
    def setUp(self):
        self._orig = (pending_store.use_database, pending_confirmation_store.use_database)
        pending_store.use_database = False
        pending_confirmation_store.use_database = False
        pending_store.data = {}
        pending_confirmation_store.data = {}

    def tearDown(self):
        pending_store.data = {}
        pending_confirmation_store.data = {}
        pending_store.use_database, pending_confirmation_store.use_database = self._orig

    @patch("app.services.message_processor.groq_client")
    def test_hello_gets_onboarding_without_any_llm_call(self, mock_groq):
        result = process_business_message("Hello", "user-g1")
        mock_groq.chat.completions.create.assert_not_called()
        self.assertEqual(result["event_type"], "greeting")
        self.assertEqual(result["language"], "english")
        self.assertNotIn("noted", result["ai_reply"].lower())
        self.assertIn("Example", result["ai_reply"])
        self.assertNotIn("needs_confirmation", result)

    @patch("app.services.message_processor.groq_client")
    def test_native_greetings_reply_in_their_language(self, mock_groq):
        for text, language in (("வணக்கம்", "tamil"), ("नमस्ते", "hindi"), ("నమస్కారం", "telugu"), ("ನಮಸ್ಕಾರ", "kannada")):
            with self.subTest(text=text):
                result = process_business_message(text, "user-g2")
                self.assertEqual(result["language"], language)
                self.assertEqual(result["ai_reply"], build_greeting_reply(language))
        mock_groq.chat.completions.create.assert_not_called()

    @patch("app.services.message_processor.groq_client")
    def test_reply_language_override_applies_to_greeting(self, mock_groq):
        result = process_business_message("hello, reply in hindi", "user-g3")
        self.assertEqual(result["language"], "hindi")
        self.assertEqual(result["ai_reply"], build_greeting_reply("hindi"))
        mock_groq.chat.completions.create.assert_not_called()

    @patch("app.services.message_processor.groq_client")
    def test_unknown_classification_returns_did_not_understand(self, mock_groq):
        mock_groq.chat.completions.create.return_value = _groq_response("other")
        result = process_business_message("what is the weather", "user-g4")
        self.assertEqual(result["event_type"], "unknown")
        self.assertEqual(result["ai_reply"], build_unknown_reply("english"))
        self.assertEqual(mock_groq.chat.completions.create.call_count, 1)

    @patch("app.services.message_processor.groq_client")
    def test_groq_outage_never_says_noted(self, mock_groq):
        mock_groq.chat.completions.create.side_effect = RuntimeError("groq down")
        result = process_business_message("arisi vanduchu anna", "user-g5")
        self.assertEqual(result["event_type"], "llm_unavailable")
        self.assertEqual(result["ai_reply"], build_assistant_trouble_reply("tamil"))

    @patch("app.services.message_processor.groq_client", None)
    def test_missing_groq_client_never_says_noted(self):
        result = process_business_message("rice 10 kg", "user-g6")
        self.assertEqual(result["ai_reply"], build_assistant_trouble_reply("english"))

    @patch("app.services.message_processor.groq_client")
    def test_compound_with_no_usable_events_does_not_acknowledge(self, mock_groq):
        mock_groq.chat.completions.create.side_effect = [
            _groq_response("compound"),
            _groq_response('{"reply":"Noted both! ✓","events":[{"event_type":"sale","extracted_data":{"items":[]}}]}'),
        ]
        result = process_business_message("sold something and bought something", "user-g7")
        self.assertNotIn("noted", result["ai_reply"].lower())
        self.assertNotIn("user-g7", pending_confirmation_store.data)


if __name__ == "__main__":
    unittest.main()
