import unittest
from unittest.mock import patch

from scripts import commons_asset_collector as collector


class CommonsCollectorTests(unittest.TestCase):
    def test_accepts_permissive_licenses_only(self):
        self.assertEqual(collector._license({"LicenseShortName": {"value": "CC BY 4.0"}}), "CC BY 4.0")
        self.assertEqual(collector._license({"LicenseShortName": {"value": "Public domain"}}), "Public domain")
        self.assertIsNone(collector._license({"LicenseShortName": {"value": "CC BY-NC 4.0"}}))
        self.assertIsNone(collector._license({"LicenseShortName": {"value": "CC BY-ND 4.0"}}))
        self.assertIsNone(collector._license({"LicenseShortName": {"value": "Unknown"}}))

    def test_license_normalization_accepts_whitespace_and_rejects_nc_nd(self):
        self.assertEqual(collector._license({"LicenseShortName": {"value": "CC BY 4.0"}}), "CC BY 4.0")
        self.assertIsNone(collector._license({"LicenseShortName": {"value": "CC BY-NC 4.0"}}))
        self.assertIsNone(collector._license({"LicenseShortName": {"value": "CC BY-ND 4.0"}}))

    def test_search_uses_commons_file_namespace_and_query(self):
        with patch.object(collector, "_api", return_value={"query": {"pages": []}}) as api:
            self.assertEqual(collector.search_commons("Brian Armstrong"), [])
        args = api.call_args.args[0]
        self.assertEqual(args["gsrnamespace"], 6)
        self.assertIn("Brian Armstrong", args["gsrsearch"])


if __name__ == "__main__":
    unittest.main()
