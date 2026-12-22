# -*- coding: utf-8 -*-
"""端到端与判等口径回归测试：analyze 输出契约、整库评测、双路字段判等。"""

import unittest

from app import analyze, batch_eval, load_json
from extract import diff_fields

KB_IDS = set(h['id'] for h in load_json('kb.json'))


class TestAnalyze(unittest.TestCase):
    def test_early_monitoring_case(self):
        r = analyze({
            'patient': {'infusion_date': '2026-11-01', 'now': '2026-11-08',
                        'ice_score': 9, 'vitals': {'temp': 38.4}},
            'question': 'CRS 和 ICANS 分别几级？',
        })
        self.assertEqual(r['stage'], '早期监测')
        self.assertEqual(r['dday'], 'D7')
        self.assertEqual(r['grading']['crs']['grade'], 1)
        self.assertEqual(r['grading']['icans']['grade'], 1)

    def test_empty_patient_falls_back_to_screening(self):
        r = analyze({'patient': {}, 'question': ''})
        self.assertEqual(r['stage'], '筛选与采淋')
        self.assertEqual(r['dday'], '—')
        self.assertIsNone(r['grading']['icans']['grade'])

    def test_missing_items_are_reported(self):
        r = analyze({'patient': {'infusion_date': '2026-11-01', 'now': '2026-11-08'},
                     'question': ''})
        self.assertIn('ICE 评分', r['missing'])
        self.assertIn('中性粒细胞绝对值', r['missing'])

    def test_citations_are_from_kb_and_capped(self):
        r = analyze({'patient': {'infusion_date': '2026-11-01', 'now': '2026-11-08',
                                 'ice_score': 9, 'vitals': {'temp': 38.4}},
                     'question': 'CRS 和 ICANS 分别几级？'})
        ids = [c['id'] for c in r['citations']]
        self.assertLessEqual(len(ids), 4)
        self.assertTrue(set(ids) <= KB_IDS)
        self.assertTrue(ids)

    def test_conclusion_mentions_stage_and_grades(self):
        r = analyze({'patient': {'infusion_date': '2026-11-01', 'now': '2026-11-05',
                                 'vitals': {'temp': 38.6}},
                     'question': ''})
        self.assertIn('早期监测', r['conclusion'])
        self.assertIn('CRS', r['conclusion'])

    def test_tasks_follow_stage(self):
        r = analyze({'patient': {'infusion_date': '2026-11-01', 'now': '2026-11-05'},
                     'question': ''})
        self.assertTrue(r['tasks'])
        self.assertTrue(any('ICE' in t for t in r['tasks']))


class TestBatchEval(unittest.TestCase):
    def test_all_cases_pass(self):
        b = batch_eval()
        self.assertEqual(b['total'], 15)
        self.assertEqual(b['passed'], b['total'])
        self.assertEqual(b['stage_ok'], b['total'])
        self.assertEqual(b['crs_ok'], b['total'])
        self.assertEqual(b['icans_ok'], b['total'])


class TestDiffFields(unittest.TestCase):
    def test_implicit_zero_vasopressor_is_consistent(self):
        rows, summary = diff_fields({'vitals': {'vasopressors': 0}}, {})
        self.assertEqual(rows[0]['status'], '一致')
        self.assertEqual(summary['一致'], 1)

    def test_real_vasopressor_is_rule_only(self):
        rows, _ = diff_fields({'vitals': {'vasopressors': 1}}, {})
        self.assertEqual(rows[0]['status'], '仅规则')

    def test_numeric_type_does_not_matter(self):
        rows, _ = diff_fields({'vitals': {'temp': 38}}, {'vitals': {'temp': 38.0}})
        self.assertEqual(rows[0]['status'], '一致')

    def test_string_whitespace_does_not_matter(self):
        rows, _ = diff_fields({'sex': '男 '}, {'sex': '男'})
        self.assertEqual(rows[0]['status'], '一致')

    def test_value_mismatch_is_conflict(self):
        rows, _ = diff_fields({'labs': {'wbc': 5.2}}, {'labs': {'wbc': 5.3}})
        self.assertEqual(rows[0]['status'], '冲突')

    def test_model_only_field(self):
        rows, _ = diff_fields({}, {'labs': {'wbc': 5.2}})
        self.assertEqual(rows[0]['status'], '仅模型')

    def test_summary_counts_match_rows(self):
        rows, summary = diff_fields(
            {'sex': '男', 'labs': {'wbc': 5.2}},
            {'sex': '女', 'age': 62})
        self.assertEqual(summary['total'], len(rows))
        self.assertEqual(sum(summary[k] for k in ('一致', '冲突', '仅规则', '仅模型')),
                         summary['total'])
        self.assertEqual(summary['冲突'], 1)
        self.assertEqual(summary['仅规则'], 1)
        self.assertEqual(summary['仅模型'], 1)


if __name__ == '__main__':
    unittest.main()
