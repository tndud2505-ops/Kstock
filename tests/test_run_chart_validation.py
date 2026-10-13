"""Research inputs and output ownership must fail closed before either replay."""
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest

spec = importlib.util.spec_from_file_location('validation', Path(__file__).parents[1] / 'scripts/run_chart_validation.py')
m = importlib.util.module_from_spec(spec)
spec.loader.exec_module(m)
host_spec = importlib.util.spec_from_file_location('host_validation', Path(__file__).parents[1] / 'scripts/run_chart_validation_docker.py')
host = importlib.util.module_from_spec(host_spec)
host_spec.loader.exec_module(host)


class EvidenceBoundaries(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.evidence = self.root / 'evidence'
        self.output = self.root / 'output'
        self.evidence.mkdir()
        (self.evidence / 'history.json.gz').write_bytes(b'sealed research prices')
        base = dict(authority='research_only', orders_authorized=False,
                    input_sha256=m.sha(self.evidence / 'history.json.gz'), builder_sha256='b',
                    policy_module_sha256='p', detector_sha256='d', detector_dependencies={},
                    start='20260713', cutoff='20261012', frames={})
        for name, kinds in [('tape-all.json', []), ('tape.json', ['symmetrical_triangle'])]:
            (self.evidence / name).write_text(json.dumps(dict(base, policy={'excluded_kinds': kinds})), encoding='utf-8')
        self.seal()

    def seal(self):
        (self.evidence / 'manifest.json').write_text(json.dumps({n: m.sha(self.evidence / n) for n in m.FILES}), encoding='utf-8')

    def test_valid_pair_then_no_result_overwrite(self):
        m.verify(self.evidence, self.output)
        (self.output / 'all.json').write_text('prior result')
        with self.assertRaisesRegex(ValueError, 'empty'):
            m.verify(self.evidence, self.output)

    def test_tamper_and_wrong_authority(self):
        path = self.evidence / 'tape.json'
        value = json.loads(path.read_text())
        value['orders_authorized'] = True
        path.write_text(json.dumps(value))
        with self.assertRaisesRegex(ValueError, 'integrity'):
            m.verify(self.evidence, self.output)
        self.seal()
        with self.assertRaisesRegex(ValueError, 'research-only'):
            m.verify(self.evidence, self.output)

    def test_source_mismatch_and_shared_directory(self):
        path = self.evidence / 'tape.json'
        value = json.loads(path.read_text())
        value['detector_sha256'] = 'different'
        path.write_text(json.dumps(value))
        self.seal()
        with self.assertRaisesRegex(ValueError, 'identities differ'):
            m.verify(self.evidence, self.output)
        with self.assertRaisesRegex(ValueError, 'separate'):
            m.verify(self.evidence, self.evidence / 'output')

    def test_host_bind_alias_and_reviewed_manifest(self):
        with self.assertRaisesRegex(ValueError, 'overlap'):
            host.validate_host_paths(self.evidence, self.evidence / 'output')
        with self.assertRaisesRegex(ValueError, 'manifest seal'):
            m.verify(self.evidence, self.output, 'wrong expected digest')
        m.verify(self.evidence, self.output, m.sha(self.evidence / 'manifest.json'))

    def test_host_preserves_existing_sidecar_receipt(self):
        receipt = self.output.with_name(self.output.name + '.container.json')
        receipt.write_text('previous receipt', encoding='utf-8')
        with self.assertRaisesRegex(ValueError, 'receipt path'):
            host.validate_host_paths(self.evidence, self.output)
        self.assertEqual(receipt.read_text(encoding='utf-8'), 'previous receipt')


if __name__ == '__main__':
    unittest.main()
