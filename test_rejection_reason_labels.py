import ast
import unittest
from pathlib import Path


class RejectionReasonLabelTests(unittest.TestCase):
    def test_exactly_three_rejection_reasons_are_preserved(self):
        source = (Path(__file__).resolve().parents[0] / "handlers.py").read_text(encoding="utf-8")
        tree = ast.parse(source)
        assignment = next(
            node for node in tree.body
            if isinstance(node, ast.Assign)
            and any(isinstance(target, ast.Name) and target.id == "PAYMENT_REJECTION_REASONS" for target in node.targets)
        )
        actual = ast.literal_eval(assignment.value)
        self.assertEqual(actual, {
            "unreadable": "فیش ناخوانا",
            "amount_less": "مبلغ کمتر",
            "invalid": "فیش نامعتبر است",
        })


if __name__ == "__main__":
    unittest.main()
