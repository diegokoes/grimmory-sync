import json
import tempfile
import unittest
from pathlib import Path

from grimmory_sync.contract import find_problems, save_snapshot

SPEC = json.loads((Path(__file__).parent / "fixtures/api-docs.json").read_text())


class ContractTest(unittest.TestCase):
    def test_current_spec_has_everything(self):
        self.assertEqual(find_problems(SPEC), [])

    def test_missing_field(self):
        spec = json.loads(json.dumps(SPEC))
        del spec["components"]["schemas"]["BulkMetadataUpdateRequest"]["properties"]["mergeTags"]
        self.assertEqual(find_problems(spec), ["BulkMetadataUpdateRequest.mergeTags is gone"])

    def test_missing_operation_and_parameter(self):
        spec = json.loads(json.dumps(SPEC))
        del spec["paths"]["/api/magic-shelves"]["post"]
        spec["paths"]["/api/v1/books/batch"]["get"]["parameters"] = []
        self.assertEqual(len(find_problems(spec)), 2)

    def test_snapshot_reports_changes(self):
        with tempfile.TemporaryDirectory() as directory:
            state = Path(directory)
            self.assertIsNone(save_snapshot(SPEC, state))
            self.assertIsNone(save_snapshot(SPEC, state))
            changed = json.loads(json.dumps(SPEC))
            changed["paths"]["/api/v2/new"] = {}
            self.assertIn("1 paths added", save_snapshot(changed, state))
            self.assertEqual(len(list(state.glob("api-docs.*.json"))), 1)


if __name__ == "__main__":
    unittest.main()
