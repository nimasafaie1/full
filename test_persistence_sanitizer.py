import ast
import os
import pickle
import shutil
import tempfile
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parent


def load_sanitizer_functions():
    source = (ROOT / "bot.py").read_text(encoding="utf-8")
    tree = ast.parse(source)
    wanted = {"sanitize_pickled_conversations", "sanitize_persistence_file"}
    nodes = [
        node for node in tree.body
        if isinstance(node, ast.FunctionDef) and node.name in wanted
    ]
    namespace = {"os": os, "pickle": pickle, "shutil": shutil}
    module = ast.Module(body=nodes, type_ignores=[])
    exec(compile(ast.fix_missing_locations(module), str(ROOT / "bot.py"), "exec"), namespace)
    return namespace


class PersistenceSanitizerTests(unittest.TestCase):
    def test_removes_orphaned_state_and_preserves_valid_state_and_other_data(self):
        funcs = load_sanitizer_functions()
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "persistence.pkl"
            original = {
                "conversations": {
                    "order_conv": {("private", 100): 1, ("private", 101): 16},
                    "registration_conv": {("private", 102): 1},
                },
                "user_data": {100: {"cart": [{"price": 100}]}},
                "bot_data": {"keep": True},
            }
            path.write_bytes(pickle.dumps(original))

            removed = funcs["sanitize_persistence_file"](
                str(path),
                {
                    "registration_conv": {1},
                    "order_conv": {16},
                },
            )

            saved = pickle.loads(path.read_bytes())
            self.assertEqual(len(removed), 1)
            self.assertEqual(saved["conversations"]["order_conv"], {("private", 101): 16})
            self.assertEqual(saved["conversations"]["registration_conv"], {("private", 102): 1})
            self.assertEqual(saved["user_data"], original["user_data"])
            self.assertEqual(saved["bot_data"], original["bot_data"])
            self.assertTrue(Path(str(path) + "_pre_repair.bak").exists())


if __name__ == "__main__":
    unittest.main()
