import ast
from csv import DictReader
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BROWSER_FUNCTION = re.compile(
    r"^\s*(?:async\s+)?function\s+(\w+)\s*\("
    r"|^\s*(?:const|let)\s+(\w+)\s*=\s*\([^\n]*?\)\s*=>",
    re.M,
)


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
        paths = [*(ROOT / "src").rglob("*.py"), ROOT / "release/build.py"]
        for path in paths:
            module = ".".join(path.relative_to(ROOT).with_suffix("").parts)
            source = path.read_text(encoding="utf-8")
            application.update(functions(ast.parse(source), module))
            application.update(f"Browser {name or arrow}() in {path.name}"
                               for name, arrow in BROWSER_FUNCTION.findall(source))
        mappings = {}
        with (ROOT / "tests" / "function-inventory.tsv").open(encoding="utf-8", newline="") as inventory:
            for row in DictReader(inventory, delimiter="\t"):
                function = row["function"]
                self.assertNotIn(function, mappings)
                self.assertTrue(row["behavior"])
                mappings[function] = row["tests"].split(", ")
        self.assertEqual(set(mappings), application)
        for function, test_ids in mappings.items():
            with self.subTest(function=function):
                self.assertTrue(test_ids)
                for test_id in test_ids:
                    loader = unittest.TestLoader()
                    loaded = loader.loadTestsFromName(test_id)
                    self.assertFalse(loader.errors, loader.errors)
                    self.assertEqual([case.id() for case in loaded], [test_id])
