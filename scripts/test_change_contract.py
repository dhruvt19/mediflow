"""A commented template or duplicate heading must not count as real PR evidence."""

from __future__ import annotations

import unittest

from check_change_contract import REQUIRED, validate


class ChangeContractTests(unittest.TestCase):
    """Require visible, substantive and unambiguous change-contract sections."""

    @staticmethod
    def completed_body() -> str:
        return "\n".join(f"## {name}\nConcrete reviewable evidence.\n" for name in REQUIRED)

    def test_complete_visible_contract_passes_on_both_line_endings(self) -> None:
        body = self.completed_body()
        self.assertEqual(validate(body), [])
        self.assertEqual(validate(body.replace("\n", "\r\n")), [])

    def test_commented_or_unterminated_template_cannot_pass(self) -> None:
        body = self.completed_body()
        self.assertEqual(set(validate("<!--\n" + body + "-->")), set(REQUIRED))
        self.assertEqual(set(validate("<!--\n" + body)), set(REQUIRED))

    def test_fenced_template_is_not_sections_but_visible_code_is_valid_content(self) -> None:
        body = self.completed_body()
        self.assertEqual(set(validate("```markdown\n" + body + "\n```")), set(REQUIRED))
        visible_code = body.replace(
            "## Problem\nConcrete reviewable evidence.",
            "## Problem\n```html\n<!-- visible code example\n```",
        )
        self.assertEqual(validate(visible_code), [])

    def test_duplicate_or_empty_required_section_is_rejected(self) -> None:
        body = self.completed_body()
        self.assertIn("Problem", validate(body + "\n## Problem\nDuplicate evidence."))
        empty = body.replace(
            "## Problem\nConcrete reviewable evidence.", "## Problem\n<!-- template -->"
        )
        self.assertIn("Problem", validate(empty))
