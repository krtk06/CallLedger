"""Run all project checks, including the provisioned CPU recording tests."""

import unittest

from src.sample_setup import use_installed_runtime


if __name__ == "__main__":
    use_installed_runtime()
    loader = unittest.TestLoader()
    suite = loader.discover(".")
    suite.addTests(loader.loadTestsFromName("tests.verify_cpu_recordings"))
    suite.addTests(loader.loadTestsFromName("tests.verify_heldout"))
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    raise SystemExit(not result.wasSuccessful() or bool(result.skipped))
