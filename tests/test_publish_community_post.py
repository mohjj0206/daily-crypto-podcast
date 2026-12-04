import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import publish_community_post as publisher


class CommunityPostPublisherSafetyTests(unittest.TestCase):
    def test_public_publish_requires_explicit_confirmation_before_oauth(self):
        with tempfile.TemporaryDirectory() as directory:
            draft_path = Path(directory) / "draft.json"
            with patch.object(publisher, "DRAFT_PATH", draft_path), patch.dict(
                os.environ,
                {"CONFIRM_PUBLIC_PUBLISH": "false", "YT_CLIENT_ID": "", "YT_CLIENT_SECRET": "", "YT_REFRESH_TOKEN": ""},
                clear=False,
            ), patch.object(publisher.Credentials, "refresh") as refresh:
                with self.assertRaisesRegex(RuntimeError, "CONFIRM_PUBLIC_PUBLISH=true"):
                    publisher.main()
                refresh.assert_not_called()


if __name__ == "__main__":
    unittest.main()
