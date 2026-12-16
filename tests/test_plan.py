import unittest

from grimmory_sync.categories import load_categories
from grimmory_sync.plan import PlanEntry, PlanError, parse_plan, parse_tags, plan_header, render_plan

CATEGORIES = load_categories()


def entries():
    return [
        PlanEntry(1, "1984 (George Orwell)", ["Novel", "Dystopia"], "high", "surveillance state", True),
        PlanEntry(2, "The Guns of August (Barbara Tuchman)", ["History"], "medium", "WWI origins"),
        PlanEntry(3, "A / strange [book]", [], "low", "low confidence, guessed Novel: ?"),
    ]


class PlanFileTest(unittest.TestCase):
    def test_round_trip(self):
        text = plan_header("claude-sonnet-5-5 (medium)", CATEGORIES) + "\n" + render_plan(entries(), CATEGORIES)
        parsed, model_name = parse_plan(text, CATEGORIES)
        self.assertEqual(model_name, "claude-sonnet-5-5 (medium)")
        self.assertEqual(sorted(parsed, key=lambda e: e.book_id), entries())

    def test_groups_by_first_tag_with_unsorted_last(self):
        headings = [line for line in render_plan(entries(), CATEGORIES).splitlines() if line.startswith("==")]
        self.assertEqual(headings, ["== Novel (1) ==", "== History (1) ==", "== Unsorted (1) =="])

    def test_edited_tags_are_read(self):
        parsed, _ = parse_plan("  7 | history ,  dystopia | Some book | high | x\n", CATEGORIES)
        self.assertEqual(parsed[0].tags, ["History", "Dystopia"])

    def test_problems_are_collected(self):
        text = "1 | Histry | A\n2 | | B\n2 | | C\nnot a line\n"
        with self.assertRaises(PlanError) as raised:
            parse_plan(text, CATEGORIES)
        self.assertEqual(len(raised.exception.problems), 3)


class TagParsingTest(unittest.TestCase):
    def test_prefixes(self):
        self.assertEqual(parse_tags("nov, dys, post", CATEGORIES), (["Novel", "Dystopia", "Post-Apocalyptic"], None))

    def test_ambiguous_prefix(self):
        tags, problem = parse_tags("sci", CATEGORIES)
        self.assertIsNone(tags)
        self.assertEqual(problem, "'sci' matches Sci-Fi and Science")

    def test_punctuation_is_ignored(self):
        self.assertEqual(parse_tags("scifi", CATEGORIES), (["Sci-Fi"], None))

    def test_unsorted(self):
        self.assertEqual(parse_tags("uns", CATEGORIES), ([], None))


if __name__ == "__main__":
    unittest.main()
