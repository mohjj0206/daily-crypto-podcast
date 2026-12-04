import importlib.util
import os
import unittest
from unittest.mock import patch

SPEC = importlib.util.spec_from_file_location(
    "qualification", "check_youtube_community_post_qualification.py"
)
MODULE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MODULE)


class QualificationCheckTests(unittest.TestCase):
    def test_missing_secrets_blocks_before_network(self):
        with patch.dict(os.environ, {}, clear=True):
            report = MODULE.run_check()
        self.assertEqual(report["overall"], "BLOCKED")
        self.assertEqual(report["oauth"]["status"], "MISSING_SECRETS")
        self.assertFalse(report["insert_called"])
        self.assertFalse(report["publishing_attempted"])

    def test_http_error_is_sanitized(self):
        class FakeResponse:
            status = 403

        class FakeError(Exception):
            resp = FakeResponse()
            content = b'{"error":{"errors":[{"reason":"forbidden"}]}}'

        status, reason = MODULE._http_error_details(FakeError())
        self.assertEqual(status, 403)
        self.assertEqual(reason, "forbidden")


if __name__ == "__main__":
    unittest.main()
