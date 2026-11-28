"""Self-test for the host-side C++ harness. Stdlib unittest; no pytest needed."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import cpp_harness as h  # noqa: E402

FIXTURE = Path(__file__).resolve().parent / 'fixtures' / 'trivial-lambda.yaml'


class CppHarnessTest(unittest.TestCase):
    def test_extracts_and_runs_real_lambda(self):
        config = h.expand_fixture(FIXTURE)
        by_path = h.find_lambda(config, script_id='trivial', step_index=0)
        by_marker = h.find_lambda(config, marker='int value = 42;')
        self.assertEqual(by_path, by_marker)
        self.assertIn('return value;', by_path)

        result = h.run_lambda(by_path)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.strip(), '42')

    def test_executes_extracted_text_not_hardcoded(self):
        config = h.expand_fixture(FIXTURE)
        body = h.find_lambda(config, script_id='trivial')

        altered = body.replace('return value;', 'return value + 1;')
        self.assertNotEqual(altered, body, 'test edit did not apply')

        original = h.run_lambda(body)
        changed = h.run_lambda(altered)
        self.assertEqual(original.stdout.strip(), '42')
        self.assertEqual(changed.stdout.strip(), '43')


if __name__ == '__main__':
    unittest.main()
