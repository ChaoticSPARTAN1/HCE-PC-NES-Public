"""Privacy checks must detect real input without matching their own patterns."""
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import repo_audit


class PrivacyTests(unittest.TestCase):
    def test_home_paths_credentials_and_local_notes(self):
        home = ('C:' + '/Users/' + 'example/project').encode()
        self.assertIn('personal identifier/path', list(repo_audit.findings('source.py', home)))
        key = b'ghp_' + b'A' * 36
        self.assertIn('possible credential', list(repo_audit.findings('source.py', key)))
        self.assertIn('assistant/local notes', list(repo_audit.findings('docs/AGENTS.md', b'notes')))
        self.assertIn('private path', list(repo_audit.findings('private/log.txt', b'log')))

    def test_scanner_does_not_flag_its_own_patterns(self):
        self.assertEqual(list(repo_audit.findings('tools/repo_audit.py',
            Path(repo_audit.__file__).read_bytes())), [])

    def test_worker_results_and_local_metadata_are_private_without_secret_content(self):
        for path in ('worker-results/RESULT.md', 'variants/terrain/Worker-Results/review.txt',
                     'BASELINE.local.json', '.github-account.local.txt', 'config/cache.LOCAL.json'):
            with self.subTest(path=path):
                self.assertIn('private path', list(repo_audit.findings(path, b'ordinary notes')))
        self.assertEqual(list(repo_audit.findings('docs/worker-results-guide.md', b'public guide')), [])





class IncludedSourcePrivacyTests(unittest.TestCase):
    def test_nested_backend_generated_data_and_notes_are_blocked(self):
        for path in ('variants/terrain/src/gen/data.s','variants/terrain/assets/gen/tiles.txt',
                     'variants/terrain/docs/AGENTS.md','variants/terrain/review.LOCAL.json',
                     'variants/terrain/worker-results/notes.py'):
            with self.subTest(path=path):
                self.assertTrue(list(repo_audit.findings(path,b'ordinary data')))


if __name__ == '__main__':
    unittest.main()
