"""用说明中的虚构示例检查漏写、重排和旧稿引文。"""
import json
from pathlib import Path
import unittest

from check_scene import check


class SceneCheck(unittest.TestCase):
    def setUp(self):
        doc = Path(__file__).with_name("交稿复核.md").read_text(encoding="utf-8")
        self.plan = json.loads(doc.split("```json")[1].split("```")[0])
        self.rows = self.plan[0]["核对"]
        self.quotes = [quote for _, quote in self.rows]
        self.draft = "\n".join(self.quotes)

    def test_full_scene(self):
        self.assertEqual(check(self.draft, self.plan), [])

    def test_regressions(self):
        start, action, response, end = self.quotes
        for draft in [
            start + "过了一会儿。" + end,
            start + response + action + end,
            self.draft + action,
            self.draft.replace(action, "她发现了问题。"),
        ]:
            with self.subTest(draft=draft):
                self.assertTrue(check(draft, self.plan))

    def test_missing_evidence_and_empty_plan(self):
        self.rows[1][1] = ""
        self.assertTrue(check(self.draft, self.plan))
        self.rows.pop(1)
        self.rows.pop(1)
        self.assertTrue(check(self.draft, self.plan))
        with self.assertRaises(ValueError):
            check(self.draft, [])


if __name__ == "__main__":
    unittest.main()
