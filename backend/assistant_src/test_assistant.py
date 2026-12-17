import os
import unittest

os.environ.setdefault("DATA_TABLE", "test-wedding-data")

from assistant import make_prompt, propose


GUESTS = [{"id": "guest-1", "name": "Nani Sharma"}, {"id": "guest-2", "name": "Uncle Raj"}]
TABLES = [{"id": "table-1", "name": "Heated Hall"}]


class AssistantTests(unittest.TestCase):
    def test_prompt_redacts_selected_and_unselected_names(self):
        prompt = make_prompt("Keep Nani Sharma and Uncle Raj apart near Heated Hall", GUESTS[:1], TABLES, ["Uncle Raj"])
        self.assertNotIn("Nani Sharma", prompt)
        self.assertNotIn("Uncle Raj", prompt)
        self.assertNotIn("Heated Hall", prompt)
        self.assertIn("guest-1", prompt)
        self.assertIn("[unselected item]", prompt)

    def test_accepts_valid_keep_apart_proposal(self):
        result = propose(
            "Keep these two guests at separate tables.", GUESTS, [],
            agent_factory=lambda _: {"status": "READY", "question": None, "proposals": [{"type": "keep_apart", "guest_ids": ["guest-1", "guest-2"], "table_ids": [], "reason": "They asked to sit apart."}]},
        )
        self.assertEqual(result["status"], "READY")

    def test_rejects_unselected_guest(self):
        with self.assertRaisesRegex(ValueError, "did not select"):
            propose(
                "Keep the selected guests apart.", GUESTS[:1], [],
                agent_factory=lambda _: {"status": "READY", "question": None, "proposals": [{"type": "keep_apart", "guest_ids": ["guest-1", "guest-2"], "table_ids": [], "reason": "Separate them."}]},
            )

    def test_ambiguous_request_returns_clarification(self):
        result = propose(
            "Make it better.", GUESTS[:1], [],
            agent_factory=lambda _: {"status": "NEEDS_CLARIFICATION", "question": "Which seating preference should I use?", "proposals": []},
        )
        self.assertEqual(result["status"], "NEEDS_CLARIFICATION")
        self.assertEqual(result["proposals"], [])

    def test_request_length_is_bounded(self):
        with self.assertRaisesRegex(ValueError, "800 characters"):
            propose("x" * 801, [], [], agent_factory=lambda _: {})


if __name__ == "__main__":
    unittest.main()
