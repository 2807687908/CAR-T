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

    def test_heart_rate(self):
        r = extract_by_rule('体温 38.6 ℃，心率 104 次/分。')
        v = r['patient']['vitals']
        self.assertEqual(v['hr'], 104)
        self.assertEqual(v['temp'], 38.6)

    def test_heart_rate_does_not_leak_into_spo2(self):
        r = extract_by_rule('心率 88 次/分，血氧 97%。')
        v = r['patient']['vitals']
        self.assertEqual(v['hr'], 88)
        self.assertEqual(v['spo2'], 97)


class TestDemographics(unittest.TestCase):
    def test_patient_prefix_sex_and_age(self):
        r = extract_by_rule('患者男，62 岁。诊断多发性骨髓瘤。')
        self.assertEqual(r['patient']['sex'], '男')
        self.assertEqual(r['patient']['age'], 62)

    def test_explicit_sex_label_wins(self):
        r = extract_by_rule('性别：女，57 岁。')
        self.assertEqual(r['patient']['sex'], '女')
        self.assertEqual(r['patient']['age'], 57)

    def test_masculine_wording_is_not_a_sex_value(self):
        """"男性"是描述用语，不是"性别：男"这种取值。"""
        r = extract_by_rule('男性患者，一般情况可。')
        self.assertNotIn('sex', r['patient'])

    def test_age_out_of_range_is_ignored(self):
        r = extract_by_rule('随访 260 岁记录有误。')
        self.assertNotIn('age', r['patient'])


class TestOxygenAndVasopressors(unittest.TestCase):
    def test_nasal_cannula_is_low_flow(self):
        r = extract_by_rule('鼻导管低流量吸氧。')
        self.assertEqual(r['patient']['vitals']['o2_support'], '低流量')

    def test_mask_is_low_flow(self):
        r = extract_by_rule('面罩吸氧 5 L/min。')
        self.assertEqual(r['patient']['vitals']['o2_support'], '低流量')

    def test_non_invasive_ventilation_is_positive_pressure(self):
        r = extract_by_rule('因低氧予无创通气支持。')
        self.assertEqual(r['patient']['vitals']['o2_support'], '正压通气')

    def test_single_drug_counts_one(self):
        r = extract_by_rule('予去甲肾上腺素维持血压。')
        self.assertEqual(r['patient']['vitals']['vasopressors'], 1)

    def test_two_drugs_count_two(self):
        r = extract_by_rule('予去甲肾上腺素联合多巴胺维持血压。')
        self.assertEqual(r['patient']['vitals']['vasopressors'], 2)

    def test_adrenaline_inside_noradrenaline_is_not_double_counted(self):
        r = extract_by_rule('泵入去甲肾上腺素。')
        self.assertEqual(r['patient']['vitals']['vasopressors'], 1)

    def test_negated_vasopressor_is_zero(self):
        r = extract_by_rule('目前未使用升压药。')
        self.assertEqual(r['patient']['vitals']['vasopressors'], 0)


class TestNeuroFlags(unittest.TestCase):
    def test_unrousable_phrase(self):
        r = extract_by_rule('患者呼之不应，意识不能唤醒。')
        self.assertTrue(r['patient'].get('unrousable'))

    def test_status_epilepticus_phrase(self):
        r = extract_by_rule('出现癫痫持续状态，需静脉抗癫痫治疗。')
        self.assertTrue(r['patient'].get('status_epilepticus'))

    def test_absent_neuro_flags_are_not_written(self):
        """没描述不等于没有，缺省不写 False。"""
        r = extract_by_rule('体温 36.5，神志清楚。')
        self.assertNotIn('unrousable', r['patient'])
        self.assertNotIn('status_epilepticus', r['patient'])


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
