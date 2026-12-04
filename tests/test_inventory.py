import ast
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def functions(node, prefix):
    for child in ast.iter_child_nodes(node):
        qualified = prefix
        if isinstance(child, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
            qualified = f"{prefix}.{child.name}"
            if not isinstance(child, ast.ClassDef):
                yield qualified
        yield from functions(child, qualified)


class InventoryTests(unittest.TestCase):
    def test_inventory_maps_every_application_function_to_existing_tests(self):
        application = set()
        for path in (ROOT / "src").rglob("*.py"):
            module = ".".join(path.relative_to(ROOT).with_suffix("").parts)
            application.update(functions(ast.parse(path.read_text(encoding="utf-8")), module))
        mappings = {}
        inventory = (ROOT / "docs" / "function-tests.md").read_text(encoding="utf-8")
        for function, tests in re.findall(r"^\| `(src\.[^`]+)` \| ([^|]+)\|", inventory, re.M):
            self.assertNotIn(function, mappings)
            mappings[function] = re.findall(r"`(tests\.[^`]+)`", tests)
        self.assertEqual(set(mappings), application)
        for function, test_ids in mappings.items():
            with self.subTest(function=function):
                self.assertTrue(test_ids)
                for test_id in test_ids:
                    loader = unittest.TestLoader()
                    loaded = loader.loadTestsFromName(test_id)
                    self.assertFalse(loader.errors, loader.errors)
                    self.assertEqual([case.id() for case in loaded], [test_id])
