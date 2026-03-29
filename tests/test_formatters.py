import unittest
from datetime import datetime, timezone

from app.services.formatters import format_inventory_response, inventory_updated_label


class FormatterTests(unittest.TestCase):
    def test_inventory_updated_label_uses_indian_12_hour_time(self):
        updated_at = datetime(2026, 3, 29, 10, 0, tzinfo=timezone.utc)

        label = inventory_updated_label(updated_at, "english")

        self.assertIn("29 Mar 03:30 PM", label)
        self.assertTrue(label.startswith("Last updated:"))

    def test_format_inventory_response_uses_english_display_names(self):
        items = [
            {
                "item_normalised": "rice",
                "status": "in_stock",
                "estimated_qty": 20,
                "qty_unit": "kg",
                "last_updated": datetime(2026, 3, 29, 10, 0, tzinfo=timezone.utc),
            }
        ]

        response = format_inventory_response(items, "english")

        self.assertIn("Inventory summary:", response)
        self.assertIn("In stock (1)", response)
        self.assertIn("- Rice: 20 kg", response)
        self.assertIn("Total items: 1", response)
        self.assertIn("03:30 PM", response)


if __name__ == "__main__":
    unittest.main()
