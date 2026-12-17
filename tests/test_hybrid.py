import json
import sys
import tempfile
import unittest
import uuid
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
import build_plugin
import routing_decision as core
import routing_outcomes as outcomes
import routing_runtime as runtime
import routing_state as state


class Hybrid(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.ledger = state.Ledger(Path(self.tmp.name))
        self.packet = core.load_file(ROOT/'assets/routing-packet.example.json')
        self.result = runtime.route(self.packet, offline=True)

    def record(self, idx=0, passed=True, elapsed=200, tokens=None, cost=None, key=None):
        c = self.packet['candidates'][idx]
        return outcomes.record(self.ledger, key or str(uuid.uuid4()), 'lint', 'clean', 'native',
                               c['model'], c['effort'], passed, elapsed, tokens, cost)

    def compare(self):
        return outcomes.compare(self.ledger, 'lint', 'clean')

    def test_measured_denominators_retention_and_clear(self):
        self.record(passed=False, tokens=150, cost=1)
        self.record(tokens=50, cost=0.25)
        row, = self.compare()
        self.assertEqual((row['tokens_per_success'], row['usd_per_success'], row['success_rate']), (200,1.25,0.5))
        self.record()
        self.assertIsNone(self.compare()[0]['usd_per_success'])
        self.assertEqual(self.ledger.snapshot(), [])
        self.assertEqual(outcomes.compare(self.ledger,'lint','other'), [])
        with self.ledger.connect() as db:
            db.execute('UPDATE outcomes SET updated=0')
        self.assertEqual(self.compare(), [])
        self.record()
        self.ledger.clear()
        self.assertEqual(self.compare(), [])

    def test_bad_duplicate_and_disabled(self):
        key = str(uuid.uuid4())
        self.record(key=key)
        for opts in [dict(key=key), dict(cost=-1), dict(passed='ok'), dict(tokens=True), dict(elapsed=-1)]:
            with self.assertRaises(ValueError):
                self.record(**opts)
        self.ledger = state.Ledger(self.ledger.root, state.LedgerSettings(enabled=False))
        with self.assertRaises(ValueError):
            self.record()
        self.assertEqual(self.compare(), [])

    def test_adaptation_never_reintroduces_excluded_choice(self):
        for i in range(5):
            self.record()
            self.record(1, elapsed=100)
        def adapt(override=core.Overrides()):
            return outcomes.adapt(self.result, self.compare(), override)
        self.assertEqual(adapt(), {'candidate_id': 'luna_high'})
        self.assertEqual(adapt(core.Overrides(effort='low')), 'explicit_policy')
        self.result['provenance']['admitted_choices'].pop(1)
        self.assertEqual(adapt(), 'retain_fallback')

    def test_sparse_missing_and_worse_metrics(self):
        for i in range(5):
            self.record(cost=0.1)
        self.record(1, elapsed=10)
        self.assertEqual(outcomes.adapt(self.result, self.compare(), core.Overrides()), 'retain_fallback')
        for i in range(5):
            self.record(1, elapsed=10, cost=0.2)
        self.assertEqual(outcomes.adapt(self.result, self.compare(), core.Overrides()), 'retain_fallback')
        self.assertEqual(outcomes.adapt(self.result, [], core.Overrides()), 'insufficient_history')

    def test_local_protocol(self):
        self.packet.update(local_work_eligible=True, require_local=True)
        self.packet['candidates'].append(dict(id='local', model='example', action='delegate',
                                              adapter='local', effort='default'))
        cfg = runtime.Config.parse(dict(schema_version=1, local=dict(enabled=True,
                                   model='example',base_url='http://127.0.0.1:8000/v1')))
        def call(model='example', reason='stop'):
            def wire(method, *_):
                if method == 'GET':
                    return b'{"data":[{"id":"example"}]}'
                return json.dumps(dict(model=model, usage=dict(input_tokens=3,output_tokens=2),
                    choices=[dict(message=dict(content='ok'),finish_reason=reason)])).encode()
            return runtime.execute_local(self.packet,cfg,transport=wire,allow_local_inference=True)
        self.assertEqual(call()['observations']['downstream_usage']['input_tokens'],3)
        self.assertEqual(call(model='wrong')['execution']['reason'],'unexpected_model')
        self.assertEqual(call(reason='length')['execution']['reason'],'incomplete_output')
        self.packet['required_modalities'] = ['image']
        with self.assertRaisesRegex(ValueError, 'require_local_unavailable'):
            call()
        self.packet['required_modalities'] = 'audio'
        with self.assertRaisesRegex(ValueError, 'invalid_required_modalities'):
            call()

    def test_archive(self):
        dest = Path(self.tmp.name)
        base = build_plugin.build(dest)
        with zipfile.ZipFile(dest/'codex-model-routing.zip') as z:
            self.assertIsNone(z.testzip())
            self.assertEqual(z.read('skills/codex-model-routing/SKILL.md'), (ROOT/'SKILL.md').read_bytes())
            self.assertIn('scripts/routing_mcp.py', z.namelist())
            self.assertFalse(any('venv' in s or 'marketplace' in s for s in z.namelist()))
            self.assertEqual(json.loads(z.read('plugin.json'))['name'], base.name)
