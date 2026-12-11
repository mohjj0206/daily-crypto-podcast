import unittest

from media.revideo_visual_audit import audit_revideo_pixels


class RevideoPixelAuditTests(unittest.TestCase):
    def test_ocr_is_disabled_and_never_required_for_rendering(self):
        result = audit_revideo_pixels("/missing/not-needed.mp4", 2.0, media_role="native")
        self.assertFalse(result["enabled"])
        self.assertFalse(result["available"])
        self.assertIsNone(result["passed"])
        self.assertEqual(result["method"], "disabled_ocr_geometry_contract_only")
        self.assertIn("ocr_disabled_geometry_contract_is_authoritative", result["warnings"])
        self.assertEqual(result["ocr_word_count"], 0)


if __name__ == "__main__":
    unittest.main()
