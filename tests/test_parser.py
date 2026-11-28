"""Run with:  python -m unittest discover tests   (no Flask needed for the parser tests)"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "app", "services"))
import parser as p  # noqa: E402

SAMPLE = """TAX INVOICE
Invoice No: INV-2025-001
Invoice Date: 05-Oct-2025
Due Date: 04/11/2025
Bill To:
Sunrise Electronics
GSTIN: 33ABCDE1234F1Z5
1 Widget A 10 500.00 5,000.00
2 Gadget B 2 1,500.00 3,000.00
Subtotal: ₹8,000.00
CGST @ 9%: ₹720.00
SGST @ 9%: ₹720.00
Grand Total: ₹9,440.00
"""


class ParserTests(unittest.TestCase):
    def test_extract(self):
        f, _ = p.extract_invoice_fields(SAMPLE)
        self.assertEqual(f["invoice_number"], "INV-2025-001")
        self.assertEqual(f["invoice_date"], "2025-10-05")
        self.assertEqual(f["due_date"], "2025-11-04")
        self.assertEqual(f["customer_name"], "Sunrise Electronics")
        self.assertEqual((f["subtotal"], f["gst_amount"], f["total"]), (8000.0, 1440.0, 9440.0))
        self.assertEqual(len(f["items"]), 2)

    def test_validation(self):
        f, _ = p.extract_invoice_fields(SAMPLE)
        self.assertEqual(p.validate(p.normalize(f))[0], [])
        f["total"] = 0
        self.assertTrue(p.validate(p.normalize(f))[0])
        f["total"], f["due_date"] = 9440, "2025-09-01"
        self.assertIn("Due date cannot be earlier than the invoice date.", p.validate(p.normalize(f))[0])

    def test_csv_rows(self):
        f, _ = p.extract_invoice_fields("", [{"Invoice No": "A1", "Date": "2025-10-02", "Customer": "XYZ",
                                               "Item": "Pen", "Qty": 3, "Rate": 10, "GST %": 18, "Amount": 30}])
        self.assertEqual(f["invoice_number"], "A1")
        self.assertEqual(f["total"], 35.4)


if __name__ == "__main__":
    unittest.main()
