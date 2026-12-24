"""Every name the pages use of the shared Application object exists.

The pages are mixins of one class, so neither Python nor mypy notices a helper
or attribute that was renamed in another file.
"""

import ast
import importlib
import inspect
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

try:
    app_main = importlib.import_module("config_app.main")
except (ImportError, ValueError):  # pragma: no cover
    app_main = None


@unittest.skipIf(app_main is None, "needs GTK 4 and Libadwaita")
class ApplicationNamesTest(unittest.TestCase):
    def test_every_name_is_defined(self):
        known = set(dir(app_main.Application()))
        used = {}
        for part in app_main.Application.__mro__:
            if not part.__module__.startswith("config_app."):
                continue
            tree = ast.parse(Path(inspect.getfile(part)).read_text())
            body = next(node for node in tree.body if isinstance(node, ast.ClassDef) and node.name == part.__name__)
            for node in ast.walk(body):
                if isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name) and node.value.id == "self":
                    if isinstance(node.ctx, ast.Store):
                        known.add(node.attr)
                    else:
                        used[node.attr] = f"{part.__name__}, line {node.lineno}"
        self.assertGreater(len(used), 100)
        self.assertEqual({name: where for name, where in used.items() if name not in known}, {})


if __name__ == "__main__":
    unittest.main()
