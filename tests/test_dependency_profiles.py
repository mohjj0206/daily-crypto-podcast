import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class DependencyProfileTests(unittest.TestCase):
    def test_notebooklm_sdk_and_pdf_are_optional_not_core_dependencies(self):
        core = (ROOT / "requirements.txt").read_text(encoding="utf-8")
        optional = (ROOT / "requirements-notebooklm.txt").read_text(encoding="utf-8")
        self.assertNotIn("notebooklm-py", core)
        self.assertNotIn("PyMuPDF", core)
        self.assertIn("notebooklm-py==0.8.7", optional)
        self.assertIn("PyMuPDF", optional)

    def test_only_production_profile_installs_optional_notebooklm_dependencies(self):
        action = (ROOT / ".github/actions/setup-production-env/action.yml").read_text(encoding="utf-8")
        self.assertIn('if [ "$PROFILE" = "production" ]; then', action)
        self.assertIn("pip install -r requirements-notebooklm.txt", action)

    def test_production_image_installs_and_smoke_tests_optional_dependencies(self):
        dockerfile = (ROOT / "Dockerfile").read_text(encoding="utf-8")
        workflow = (ROOT / ".github/workflows/build-production-image.yml").read_text(encoding="utf-8")
        self.assertIn("COPY requirements-notebooklm.txt", dockerfile)
        self.assertIn("pip install --no-cache-dir -r /tmp/requirements-notebooklm.txt", dockerfile)
        self.assertIn("notebooklm, fitz", workflow)

    def test_historical_backups_are_ignored_except_for_the_main_branch_index(self):
        gitignore = (ROOT / ".gitignore").read_text(encoding="utf-8")
        self.assertIn("backups/*", gitignore)
        self.assertIn("!backups/README.md", gitignore)

    def test_docker_context_is_default_deny_and_never_includes_backups(self):
        dockerignore = (ROOT / ".dockerignore").read_text(encoding="utf-8")
        self.assertIn("**", dockerignore)
        self.assertIn("!Dockerfile", dockerignore)
        self.assertIn("!requirements.txt", dockerignore)
        self.assertIn("!requirements-notebooklm.txt", dockerignore)
        self.assertNotIn("!backups", dockerignore)


if __name__ == "__main__":
    unittest.main()
