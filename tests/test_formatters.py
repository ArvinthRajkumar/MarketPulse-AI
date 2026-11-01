import unittest
from datetime import datetime, timezone

from app.services.formatters import (
    build_confirmation_buttons,
    build_confirmation_text,
    build_low_stock_alert_buttons,
    build_low_stock_alert_text,
    build_working_capital_offer_buttons,
    build_working_capital_offer_text,
    build_working_capital_waitlist_reply,
    format_inventory_response,
    inventory_updated_label,
)


class FormatterTests(unittest.TestCase):
    def test_inventory_updated_label_uses_indian_12_hour_time(self):
        updated_at = datetime(2026, 3, 29, 10, 0, tzinfo=timezone.utc)
        label = inventory_updated_label(updated_at, "english")
        self.assertIn("29 Mar 03:30 PM", label)
        self.assertTrue(label.startswith("Last updated:"))

    def test_format_inventory_response_uses_english_display_names(self):
        items = [{"item_normalised": "rice", "status": "in_stock", "estimated_qty": 20, "qty_unit": "kg", "last_updated": datetime(2026, 3, 29, 10, 0, tzinfo=timezone.utc)}]
        response = format_inventory_response(items, "english")
        self.assertIn("Inventory summary:", response)
        self.assertIn("In stock (1)", response)
        self.assertIn("- Rice: 20 kg", response)
        self.assertIn("Total items: 1", response)
        self.assertIn("03:30 PM", response)

    def test_build_confirmation_text_summarizes_udhaar_entry(self):
        text = build_confirmation_text(
            event_type="udhaar_given",
            extracted_data={"party_name": "Raju", "total_amount": 500},
            language="english",
        )
        self.assertIn("Please confirm this entry", text)
        self.assertIn("Type: Udhaar given", text)
        self.assertIn("Party: Raju", text)
        self.assertIn("Amount: Rs 500", text)

    def test_tamil_confirmation_copy_is_fully_localized(self):
        text = build_confirmation_text(
            event_type="restock",
            extracted_data={"items": [{"canonical_id": "rice", "quantity": 20, "unit": "kg"}]},
            language="tamil",
        )
        self.assertIn("இதை சேமிக்க முன்னாடி உறுதி செய்யுங்க", text)
        self.assertIn("வகை: புதிய சரக்கு", text)
        self.assertNotIn("Confirm", text)
        self.assertNotIn("Type:", text)

    def test_build_confirmation_buttons_use_localized_labels(self):
        self.assertEqual(build_confirmation_buttons("tamil")[0]["title"], "உறுதி")
        self.assertEqual(build_confirmation_buttons("hindi")[1]["title"], "बदलें")
        self.assertEqual(build_confirmation_buttons("telugu")[0]["title"], "నిర్ధారించు")
        self.assertEqual(build_confirmation_buttons("kannada")[0]["title"], "ಖಚಿತ")
        self.assertEqual(build_confirmation_buttons("kannada")[1]["title"], "ತಿದ್ದು")

    def test_low_stock_alert_has_no_loan_text_by_default(self):
        for language in ("tamil", "hindi", "telugu", "kannada", "english"):
            with self.subTest(language=language):
                text = build_low_stock_alert_text(item_name="Rice", qty=5, unit="kg", language=language, estimated_days_remaining=1)
                self.assertNotIn("Rs", text)
                self.assertNotIn("loan", text.lower())
        # Hindi and Telugu used to be romanized ("Bhai, ... low stock mein hai").
        self.assertTrue(build_low_stock_alert_text(item_name="x", qty=1, unit=None, language="hindi").startswith("भाई"))
        self.assertTrue(build_low_stock_alert_text(item_name="x", qty=1, unit=None, language="telugu").startswith("అన్నా"))

    def test_low_stock_alert_builders_include_loan_cta_when_enabled(self):
        text = build_low_stock_alert_text(item_name="Rice", qty=5, unit="kg", language="english", estimated_days_remaining=1, with_loan_offer=True)
        self.assertIn("running low on Rice", text)
        self.assertIn("Rs 10,000 restock loan", text)
        buttons = build_low_stock_alert_buttons("english", "rice")
        self.assertEqual(buttons[0]["id"], "loan_offer:get:rice")
        self.assertEqual(buttons[1]["title"], "Later")

    def test_format_inventory_response_uses_native_tamil_script_not_romanised(self):
        # Items like "rice" used to display as Romanised "Arisi" instead of "அரிசி"
        # Items like "apple" used to fall back to English "Apple"
        items = [
            {"item_normalised": "rice", "status": "in_stock", "estimated_qty": 50, "qty_unit": "kg", "last_updated": None},
            {"item_normalised": "apple", "status": "in_stock", "estimated_qty": 20, "qty_unit": "kg", "last_updated": None},
            {"item_normalised": "biscuit", "status": "unknown", "estimated_qty": None, "qty_unit": None, "last_updated": None},
        ]
        response = format_inventory_response(items, "tamil")
        self.assertIn("அரிசி", response)          # native script, not "Arisi"
        self.assertIn("ஆப்பிள்", response)        # native script, not "Apple"
        self.assertIn("பிஸ்கட்", response)        # native script, not "Biscuit"
        self.assertNotIn("Arisi", response)
        self.assertNotIn("Apple", response)
        self.assertNotIn("Biscuit", response)

    def test_tamil_script_inputs_normalize_to_canonical_ids(self):
        from app.catalog.item_normalizer import normalize_item
        self.assertEqual(normalize_item("சேப்"), "apple")
        self.assertEqual(normalize_item("அரிசி"), "rice")
        self.assertEqual(normalize_item("வெங்காயம்"), "onion")
        self.assertEqual(normalize_item("சர்க்கரை"), "sugar")

    def test_format_inventory_response_uses_kannada_display_names(self):
        items = [{"item_normalised": "rice", "status": "in_stock", "estimated_qty": 10, "qty_unit": "kg", "last_updated": None}]
        response = format_inventory_response(items, "kannada")
        self.assertIn("ಇನ್ವೆಂಟರಿ ಸಾರಾಂಶ", response)
        self.assertIn("ಅಕ್ಕಿ", response)

    def test_working_capital_offer_builders_include_waitlist_flow(self):
        text = build_working_capital_offer_text("english")
        self.assertIn("festival season", text)
        self.assertIn("Rs 50,000 working capital loan", text)
        buttons = build_working_capital_offer_buttons("english")
        self.assertEqual(buttons[0]["id"], "working_capital:check_eligibility")
        self.assertEqual(buttons[1]["title"], "Not now")
        waitlist = build_working_capital_waitlist_reply("english")
        self.assertIn("digital consent", waitlist)
        self.assertIn("waitlist", waitlist.lower())


if __name__ == "__main__":
    unittest.main()
