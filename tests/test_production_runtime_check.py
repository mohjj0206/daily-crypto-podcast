import unittest

from scripts.production_runtime_check import REVIDEO_PACKAGES


class ProductionRuntimeContractTests(unittest.TestCase):
    def test_revideo_runtime_versions_are_pinned(self):
        self.assertEqual(REVIDEO_PACKAGES["@revideo/core"], "0.11.0")
        self.assertEqual(REVIDEO_PACKAGES["@revideo/2d"], "0.11.0")
        self.assertEqual(REVIDEO_PACKAGES["@revideo/renderer"], "0.11.0")
        self.assertEqual(REVIDEO_PACKAGES["@revideo/vite-plugin"], "0.11.0")
        self.assertEqual(REVIDEO_PACKAGES["mp4-wasm"], "1.0.6")
        self.assertEqual(REVIDEO_PACKAGES["vite"], "8.1.2")
        self.assertEqual(REVIDEO_PACKAGES["typescript"], "6.0.3")

    def test_runtime_check_does_not_install_or_mutate_packages(self):
        import inspect
        from scripts import production_runtime_check

        source = inspect.getsource(production_runtime_check)
        self.assertNotIn('["npm", "install"', source)
        self.assertNotIn('["apt-get"', source)
        self.assertNotIn('["pip", "install"', source)


if __name__ == "__main__":
    unittest.main()
