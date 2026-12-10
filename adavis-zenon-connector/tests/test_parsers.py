"""
Unit tests for Zenon SCADA binary parsers.
Executes against actual Zenon sample archives.
Works with both pytest and python -m unittest.
"""

import os
import unittest
from pathlib import Path

from core.ars_parser import parse_ars_file
from core.arx_parser import parse_arx_measurements, parse_arx_header
from core.cel_parser import parse_cel_file
from core.aml_parser import parse_aml_file

SAMPLE_ZENON_DIR = Path("/home/shan/Downloads/cf-2/Zenon_Data 2026-11-03 06;25;04 (Full)/ACG-PC/ZENON")


class TestZenonParsers(unittest.TestCase):
    """Test suite for Zenon SCADA binary parsers."""

    def setUp(self):
        if not SAMPLE_ZENON_DIR.exists():
            self.skipTest(f"Sample Zenon directory not found at {SAMPLE_ZENON_DIR}")

    def test_parse_ars_metadata(self):
        """Verify parsing of batch metadata from .ARS file."""
        sample_ars = SAMPLE_ZENON_DIR / "AS260415055523.ARS"
        self.assertTrue(sample_ars.exists())

        meta = parse_ars_file(str(sample_ars), equipment_id="CF-02")
        self.assertIsNotNone(meta)
        self.assertEqual(meta.batch_id, "HRC26029")
        self.assertEqual(meta.operator, "srinivasulu")
        self.assertIn("Venlafaxine150mg", meta.product_recipe)
        self.assertEqual(meta.start_time, "2026-04-14 20:22:22")
        self.assertEqual(meta.end_time, "2026-04-15 11:25:20")
        self.assertEqual(meta.duration_seconds, 54178)
        self.assertEqual(meta.status, "COMPLETED")
        self.assertIsNotNone(meta.checksum_sha256)

    def test_parse_arx_header(self):
        """Verify parsing of .ARX archive header."""
        sample_pm = SAMPLE_ZENON_DIR / "PM260415055523.ARX"
        self.assertTrue(sample_pm.exists())

        header = parse_arx_header(str(sample_pm))
        self.assertIsNotNone(header)
        self.assertIn("BATCH_REPORT", header["archive_type"])
        self.assertEqual(header["batch_name"], "HRC26029")

    def test_parse_arx_measurements(self):
        """Verify decoding of 24-byte process measurements from .ARX file."""
        sample_pm = SAMPLE_ZENON_DIR / "PM260415055523.ARX"
        self.assertTrue(sample_pm.exists())

        measurements = parse_arx_measurements(str(sample_pm), header_offset=389)
        self.assertEqual(len(measurements), 264)
        first = measurements[0]
        self.assertIn(first.variable_index, (1, 2, 3, 4))
        self.assertTrue(30.0 < first.value < 40.0)
        self.assertTrue(first.timestamp.startswith("2026-04-14"))

    def test_parse_cel_audit_trail(self):
        """Verify decoding of 627-byte 21 CFR Part 11 audit records from .CEL file."""
        sample_cel = SAMPLE_ZENON_DIR / "C260414.CEL"
        self.assertTrue(sample_cel.exists())

        events = parse_cel_file(str(sample_cel))
        self.assertGreater(len(events), 0)
        texts = [e.event_description for e in events[:10]]
        self.assertTrue(any("@System was started" in t or "@User@" in t or "$Batch Started" in t for t in texts))

    def test_parse_aml_alarms(self):
        """Verify decoding of 409-byte alarm records from .AML file."""
        sample_aml = SAMPLE_ZENON_DIR / "A260414.AML"
        self.assertTrue(sample_aml.exists())

        alarms = parse_aml_file(str(sample_aml))
        self.assertEqual(len(alarms), 67)
        self.assertGreater(alarms[0].alarm_variable_id, 0)
        self.assertTrue(alarms[0].alarm_variable_hex.startswith("0x"))


if __name__ == "__main__":
    unittest.main()
