# -*- coding: utf-8 -*-
"""规则版抽取回归测试：字段模板、相对天数三档口径、缺失不补默认值。"""

import unittest

from extract import extract_by_rule


class TestLabTemplates(unittest.TestCase):
    def test_english_abbreviations(self):
        r = extract_by_rule('血常规：WBC 3.2，ANC 1.8，Hb 102 g/L，PLT 156。')
        labs = r['patient']['labs']
        self.assertEqual(labs['wbc'], 3.2)
        self.assertEqual(labs['anc'], 1.8)
        self.assertEqual(labs['hb'], 102)
        self.assertEqual(labs['plt'], 156)

    def test_chinese_names(self):
        r = extract_by_rule('血红蛋白 78 g/L，白细胞计数 6.1。')
        labs = r['patient']['labs']
        self.assertEqual(labs['hb'], 78)
        self.assertEqual(labs['wbc'], 6.1)

    def test_apheresis_is_not_wbc(self):
        """“白细胞单采”是操作名称，不能抽成白细胞计数。"""
        r = extract_by_rule('2026-01-05 完成白细胞单采，采集过程顺利。')
        self.assertNotIn('labs', r['patient'])
        self.assertEqual(r['patient']['apheresis_date'], '2026-01-05')

    def test_neutrophil_is_not_wbc(self):
        r = extract_by_rule('中性粒细胞绝对值 0.35。')
        labs = r['patient']['labs']
        self.assertIn('anc', labs)
        self.assertNotIn('wbc', labs)

    def test_ferritin_and_crp(self):
        r = extract_by_rule('CRP 56，铁蛋白 1200。')
        labs = r['patient']['labs']
        self.assertEqual(labs['crp'], 56)
        self.assertEqual(labs['ferritin'], 1200)

    def test_no_labs_key_when_nothing_found(self):
        r = extract_by_rule('患者一般情况可。')
        self.assertNotIn('labs', r['patient'])


class TestVitals(unittest.TestCase):
    def test_blood_pressure(self):
        r = extract_by_rule('血压 86/54 mmHg。')
        self.assertEqual(r['patient']['vitals']['sbp'], 86)
        self.assertEqual(r['patient']['vitals']['dbp'], 54)

    def test_low_flow_oxygen(self):
        r = extract_by_rule('予低流量吸氧。')
        self.assertEqual(r['patient']['vitals']['o2_support'], '低流量')

    def test_defaults_for_oxygen_and_vasopressors(self):
        r = extract_by_rule('体温 36.5。')
        v = r['patient']['vitals']
        self.assertEqual(v['o2_support'], '无')
        self.assertEqual(v['vasopressors'], 0)

    def test_temp_boundary_38(self):
        r = extract_by_rule('体温 38.0 ℃。')
        self.assertEqual(r['patient']['vitals']['temp'], 38)

    def test_ice_score(self):
        r = extract_by_rule('ICE 评分 9 分。')
        self.assertEqual(r['patient']['ice_score'], 9)


class TestRelativeDays(unittest.TestCase):
    def test_after_infusion_adds_days(self):
        r = extract_by_rule('2026-01-10 细胞回输，回输后第 7 天复查。')
        self.assertEqual(r['patient']['infusion_date'], '2026-01-10')
        self.assertEqual(r['patient']['now'], '2026-01-17')
        self.assertIn('推算', r['evidence']['now'])

    def test_after_apheresis_adds_days(self):
        r = extract_by_rule('2026-01-01 完成采淋，采淋后第 5 天复查。')
        self.assertEqual(r['patient']['now'], '2026-01-06')

    def test_ld_day_n_is_offset_by_one(self):
        """清淋第 3 天按开始当天为第 1 天，即 +2。"""
        r = extract_by_rule('2026-01-05 开始清淋，清淋第 3 天复查。')
        self.assertEqual(r['patient']['ld_start'], '2026-01-05')
        self.assertEqual(r['patient']['now'], '2026-01-07')

    def test_ld_day_1_equals_ld_start(self):
        r = extract_by_rule('2026-01-05 开始清淋，清淋第 1 天。')
        self.assertEqual(r['patient']['now'], '2026-01-05')

    def test_no_anchor_no_now(self):
        r = extract_by_rule('回输后第 7 天复查，体温 36.8。')
        self.assertNotIn('now', r['patient'])

    def test_chinese_date_format(self):
        r = extract_by_rule('2026年1月5日完成白细胞单采。')
        self.assertEqual(r['patient']['apheresis_date'], '2026-01-05')


class TestEvidenceAndWarnings(unittest.TestCase):
    def test_evidence_keeps_source_snippet(self):
        r = extract_by_rule('体温 38.4，血压 106/62 mmHg。')
        self.assertIn('38.4', r['evidence']['vitals.temp'])
        self.assertIn('106', r['evidence']['vitals.sbp'])

    def test_keyword_without_date_warns(self):
        r = extract_by_rule('计划近期回输。')
        self.assertTrue(any('回输' in w for w in r['warnings']))

    def test_clean_text_has_no_warning(self):
        r = extract_by_rule('体温 36.5。')
        self.assertEqual(r['warnings'], [])


if __name__ == '__main__':
    unittest.main()
