"""Offline checks for the mathematics, controller, transport, and saved run."""
import copy
import io
import json
import os
import unittest
from fractions import Fraction as F
from pathlib import Path
from unittest.mock import patch

from auc_researcher.agent import Study, config, replay
from auc_researcher.math_tools import (
    audit, best_shuffle, challenge, enumerate_shuffles, locate, scan, scores
)
from auc_researcher.planners import PlannerError, chat, drive
from auc_researcher.report import render

ROOT = Path(__file__).resolve().parents[1]


def example():
    return json.loads((ROOT / "examples/classroom/trace.json").read_text(encoding="utf-8"))


class MathTests(unittest.TestCase):
    def test_counts(self):
        case = scores("a" + "A" * 9 + "b" * 9 + "B")
        self.assertEqual((case['global'], case['within'], case['between']),
                         ('81/100', '0', '81/82'))
        self.assertEqual((case['pairs'], case['within_pairs'], case['between_pairs']),
                         (100, 18, 82))
        self.assertEqual(scores("ABab")['within'], '1')
        self.assertEqual(scores("abAB")['global'], '0')
        with self.assertRaises(ValueError):
            scores('AaB')

    def test_decomposition(self):
        from itertools import permutations
        for letters in permutations("AaBb"):
            r = scores("".join(letters))
            w = F(r["within_pairs"], r["pairs"])
            self.assertEqual(F(r["global"]), w * F(r["within"]) + (1-w) * F(r["between"]))

    def test_dp_against_enumeration_and_proof(self):
        for n in range(2, 8):
            for a in range(1, n):
                for b in range(1, n):
                    r = best_shuffle(n, a, b)
                    wins = max(a * (n-b), b * (n-a))
                    self.assertEqual(r["global"], enumerate_shuffles(n, a, b)["maximum"])
                    self.assertEqual(r["wins"], wins)
                    self.assertEqual(r["order"].replace('b', '').replace('B', ''), 'a'*(n-a)+'A'*a)

    def test_optima(self):
        for mode, expected in [('equal', '1/4'), ('free', '81/100'), ('band', '49/100')]:
            self.assertEqual(scan(10, mode, F(3, 10))['best']['global'], expected)
        self.assertEqual(challenge('free', F(1, 4), 8, F(3, 10))['through_n'], 3)
        self.assertEqual(challenge('equal', F(1, 4), 8, F(3, 10))['verdict'],
                         'not_refuted_on_grid')

    def test_boundary_targets(self):
        for target, expected in [('0.2', 1), ('0.25', 1), ('0.5', 3), ('0.8', 9),
                                 ('0.81', 9), ('0.811', 10), ('0.99', 199)]:
            result = locate(F(target))
            self.assertEqual(result['minimum_m'], expected)
            self.assertGreaterEqual(F(scores(result['order'])['global']), F(target))
            self.assertLess(F((expected-1)**2, expected**2), F(target))
        self.assertIsNone(audit(F('0.9'), 19)['19']['enumeration'])

    def test_invalid_config(self):
        for kwargs in [dict(target='0'), dict(target='1/0'), dict(target='1'),
                       dict(n=0), dict(n=1000), dict(n=3, band='1/2')]:
            with self.assertRaises(ValueError):
                config(**kwargs)


class AgentTests(unittest.TestCase):
    def test_record_replays(self):
        st = replay(example())
        self.assertEqual(st.summary['enumerated'], 233376)
        self.assertEqual([t['m'] for t in st.threshold['trace']], [1,2,4,8,16,12,10,9])
        self.assertEqual(st.checks[0]['verdict'], 'refuted')
        self.assertIn('81/100', render(st.record()))

    def test_corrupt_trace(self):
        r = example()
        r['events'][0]['result']['best']['global'] = '1'
        with self.assertRaises(ValueError):
            replay(r)

    def test_policy_branches(self):
        small = drive(Study(config('0.2', 2), 'local'))
        other = drive(Study(config('0.5', 5), 'local'))
        self.assertEqual(small.events[3]['action']['tool'], 'locate')
        self.assertEqual(other.events[3]['action']['tool'], 'scan')
        self.assertEqual(small.summary['minimum_m'], 1)
        self.assertEqual(other.summary['minimum_m'], 3)

    def test_guard(self):
        st = Study(config(), 'local')
        for name, args in [('audit', {}), ('finish', {}), ('os.system', {}),
                           ('scan', {'mode': []}), ('scan', {'mode':'free', 'code':0})]:
            with self.assertRaises(ValueError):
                st.step(dict(tool=name, args=args, purpose='test'))
        self.assertEqual(st.events, [])

    def test_html_escaping(self):
        r = copy.deepcopy(example())
        r['events'][0]['action']['purpose'] = '<script>alert(1)</script>'
        self.assertNotIn('<script>', render(r))

    def test_no_silent_fallback(self):
        with patch.dict(os.environ, {}, clear=True):
            with self.assertRaises(PlannerError):
                drive(Study(config(), 'chat'))
        with patch.dict(os.environ, {'AUC_CHAT_URL':'http://example.net/chat','AUC_MODEL':'test'}):
            with self.assertRaises(PlannerError):
                chat({}, '')

    def test_simulated_chat_with_bad_first_action(self):
        """Exercise request encoding, dynamic state, rejection and recovery; no API traffic."""
        original = example()
        replies = iter(['{"tool":"finish","args":{},"purpose":"early"}'] +
                       [json.dumps(e['action']) for e in original['events']])
        payloads = []

        def respond(req, timeout):
            body = json.loads(req.data)
            self.assertEqual(body['model'], 'test')
            self.assertEqual(req.get_header('Authorization'), 'Bearer testsecret')
            payloads.append(json.loads(body['messages'][1]['content']))
            raw = {'choices': [{'message': {'content':next(replies)}}]}
            return io.BytesIO(json.dumps(raw).encode())

        settings = {'AUC_CHAT_URL':'https://example.net/chat','AUC_MODEL':'test',
                    'AUC_API_KEY':'testsecret'}
        with patch.dict(os.environ, settings), patch('urllib.request.build_opener') as opener:
            opener.return_value.open.side_effect = respond
            st = drive(Study(config(), 'chat'))
        self.assertIn("Rejected", payloads[1]['validation_feedback'])
        self.assertEqual(len(payloads[-1]['history']), len(original['events'])-1)
        self.assertEqual(st.summary, original['summary'])
        self.assertNotIn('testsecret', json.dumps(st.record()))


if __name__ == '__main__':
    unittest.main()
