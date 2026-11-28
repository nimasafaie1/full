import ast
import asyncio
import unittest
from pathlib import Path
from types import SimpleNamespace


ROOT = Path(__file__).resolve().parents[1]


def load_target_function():
    source = (ROOT / "handlers.py").read_text(encoding="utf-8")
    tree = ast.parse(source)
    node = next(
        n for n in tree.body
        if isinstance(n, ast.AsyncFunctionDef) and n.name == "_load_exam_dates"
    )
    module = ast.Module(body=[node], type_ignores=[])
    ast.fix_missing_locations(module)
    calls = []

    async def reply_text(*args, **kwargs):
        return None

    namespace = {
        "Update": object,
        "ContextTypes": SimpleNamespace(DEFAULT_TYPE=object),
        "_handle_restart": lambda update, context: asyncio.sleep(0, result=None),
        "_get_user_dict": lambda context, key: context.user_data.get(key),
        "get_unique_exam_dates": lambda provider, subject, grade: (
            calls.append((provider, subject, grade)) or [{"id": 10, "exam_date": "۱ آبان ۱۴۰۵", "duplicate_ids": []}]
        ),
        "exam_date_keyboard": lambda rows: ("keyboard", rows),
        "main_keyboard": lambda: "main-keyboard",
        "exam_maz_grade_keyboard": lambda: "maz-grade-keyboard",
        "exam_subject_keyboard": lambda provider: ("subject-keyboard", provider),
        "exam_grade_keyboard": lambda: "grade-keyboard",
        "is_final_exam_provider": lambda provider: provider == "امتحان نهایی",
        "FINAL_EXAM_GRADE": "دوازدهم",
        "CHOOSING_EXAM_DATE": 43,
        "CHOOSING_EXAM_MAZ_GRADE": 58,
        "CHOOSING_EXAM_KHEILI_FIELD": 66,
        "CHOOSING_EXAM_SUBJECT": 41,
        "CHOOSING_EXAM_GRADE": 42,
        "ORDER_ENTRY": 16,
    }
    exec(compile(module, str(ROOT / "handlers.py"), "exec"), namespace)
    return namespace["_load_exam_dates"], calls


class ArmanExamFilterTests(unittest.TestCase):
    def test_arman_ignores_stale_subject_from_previous_provider(self):
        func, calls = load_target_function()
        browse = {"provider": "آرمان", "subject": "ریاضی"}
        message = SimpleNamespace(reply_text=lambda *a, **k: asyncio.sleep(0))
        update = SimpleNamespace(message=message)
        context = SimpleNamespace(user_data={"exam_browse": browse})

        result = asyncio.run(func(update, context, grade="دهم"))

        self.assertEqual(result, 43)
        self.assertEqual(calls, [("آرمان", None, "دهم")])
        self.assertIsNone(browse["subject"])
        self.assertEqual(browse["grade"], "دهم")


if __name__ == "__main__":
    unittest.main()
