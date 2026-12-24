# -*- coding: utf-8 -*-
"""模型输出校验回归测试：白名单、越界值丢弃、时间补算、依据过滤。

这层是"大模型只负责理解、不负责判断"的执行点：模型越界输出或给出
非法值时必须被丢弃并留下 warning，而不是悄悄进入 patient。
"""

import unittest

from extract import validate_llm_output


class TestStructure(unittest.TestCase):
    def test_non_dict_raises(self):
        with self.assertRaises(ValueError):
            validate_llm_output(['not', 'a', 'dict'])

    def test_missing_patient_raises(self):
        with self.assertRaises(ValueError):
            validate_llm_output({'evidence': {}})

    def test_patient_not_dict_raises(self):
        with self.assertRaises(ValueError):
            validate_llm_output({'patient': []})

    def test_non_empty_evidence_list_raises(self):
        with self.assertRaises(ValueError):
            validate_llm_output({'patient': {}, 'evidence': [{'ice_score': 'x'}]})

    def test_empty_evidence_list_is_treated_as_absent(self):
        """空列表等价于没给依据，不报错，只按空依据处理。"""
        patient, evidence, _ = validate_llm_output({'patient': {}, 'evidence': []})
        self.assertEqual(patient, {})
        self.assertEqual(evidence, {})


class TestWhitelist(unittest.TestCase):
    def test_forbidden_grading_keys_are_dropped(self):
        patient, _, warnings = validate_llm_output(
            {'patient': {'crs': 2, 'icans': 1, 'ice_score': 5}})
        self.assertNotIn('crs', patient)
        self.assertNotIn('icans', patient)
        self.assertEqual(patient['ice_score'], 5)
        self.assertTrue(any('越界' in w for w in warnings))

    def test_unknown_key_is_dropped(self):
        patient, _, warnings = validate_llm_output({'patient': {'foo': 1}})
        self.assertNotIn('foo', patient)
        self.assertTrue(any('不在白名单' in w for w in warnings))

    def test_unknown_lab_key_is_dropped(self):
        patient, _, warnings = validate_llm_output(
            {'patient': {'labs': {'crp': 12, 'nonsense': 3}}})
        self.assertEqual(patient['labs'], {'crp': 12})
        self.assertTrue(any('labs.nonsense' in w for w in warnings))


class TestValueCleaning(unittest.TestCase):
    def test_numeric_string_is_accepted(self):
        patient, _, _ = validate_llm_output({'patient': {'labs': {'anc': '0.35'}}})
        self.assertEqual(patient['labs']['anc'], 0.35)

    def test_non_numeric_lab_is_dropped(self):
        patient, _, warnings = validate_llm_output({'patient': {'labs': {'anc': '偏低'}}})
        self.assertNotIn('labs', patient)
        self.assertTrue(any('不是数值' in w for w in warnings))

    def test_boolean_number_is_dropped(self):
        patient, _, warnings = validate_llm_output({'patient': {'labs': {'crp': True}}})
        self.assertNotIn('labs', patient)
        self.assertTrue(any('不是数值' in w for w in warnings))

    def test_ice_score_above_range_is_dropped(self):
        patient, _, warnings = validate_llm_output({'patient': {'ice_score': 11}})
        self.assertNotIn('ice_score', patient)
        self.assertTrue(any('超出合理范围' in w for w in warnings))

    def test_ice_score_10_is_kept(self):
        patient, _, _ = validate_llm_output({'patient': {'ice_score': 10}})
        self.assertEqual(patient['ice_score'], 10)

    def test_age_int_is_kept(self):
        patient, _, _ = validate_llm_output({'patient': {'age': 62}})
        self.assertEqual(patient['age'], 62)

    def test_oxygen_value_is_normalized(self):
        patient, _, _ = validate_llm_output(
            {'patient': {'vitals': {'o2_support': '鼻导管'}}})
        self.assertEqual(patient['vitals']['o2_support'], '低流量')

    def test_mask_oxygen_is_low_flow(self):
        patient, _, _ = validate_llm_output(
            {'patient': {'vitals': {'o2_support': '面罩吸氧'}}})
        self.assertEqual(patient['vitals']['o2_support'], '低流量')

    def test_positive_pressure_oxygen_is_kept(self):
        patient, _, _ = validate_llm_output(
            {'patient': {'vitals': {'o2_support': '无创通气'}}})
        self.assertEqual(patient['vitals']['o2_support'], '正压通气')

    def test_unknown_oxygen_value_is_dropped(self):
        patient, _, warnings = validate_llm_output(
            {'patient': {'vitals': {'o2_support': '高压氧治疗'}}})
        self.assertNotIn('vitals', patient)
        self.assertTrue(any('无法识别' in w for w in warnings))

    def test_impossible_date_is_dropped(self):
        patient, _, warnings = validate_llm_output({'patient': {'ld_start': '2026-02-30'}})
        self.assertNotIn('ld_start', patient)
        self.assertTrue(any('不是合法日期' in w for w in warnings))

    def test_true_neuro_flag_is_kept(self):
        patient, _, _ = validate_llm_output({'patient': {'unrousable': True}})
        self.assertIs(patient['unrousable'], True)

    def test_false_neuro_flag_is_not_written(self):
        """False 与"未记录"在判定上等价，落字段只会制造无意义的差异。"""
        patient, _, _ = validate_llm_output(
            {'patient': {'unrousable': False, 'status_epilepticus': '否'}})
        self.assertNotIn('unrousable', patient)
        self.assertNotIn('status_epilepticus', patient)


class TestNowDerivation(unittest.TestCase):
    def test_relative_now_is_derived_from_infusion(self):
        patient, evidence, _ = validate_llm_output(
            {'patient': {'infusion_date': '2026-01-10', 'now': '回输后第 7 天'}},
            '2026-01-10 细胞回输，回输后第 7 天复查。')
        self.assertEqual(patient['now'], '2026-01-17')
        self.assertIn('推算', evidence['now'])

    def test_relative_now_from_ld_start_is_offset(self):
        patient, _, _ = validate_llm_output(
            {'patient': {'ld_start': '2026-01-05', 'now': '清淋第 3 天'}},
            '2026-01-05 开始清淋，清淋第 3 天。')
        self.assertEqual(patient['now'], '2026-01-07')

    def test_unparsable_now_warns(self):
        patient, _, warnings = validate_llm_output(
            {'patient': {'infusion_date': '2026-01-10', 'now': '上周'}})
        self.assertNotIn('now', patient)
        self.assertTrue(any('无法解析' in w for w in warnings))

    def test_missing_now_without_anchor_warns(self):
        _, _, warnings = validate_llm_output({'patient': {'infusion_date': '2026-01-10'}})
        self.assertTrue(any('未给出当前日期' in w for w in warnings))

    def test_explicit_now_is_kept(self):
        patient, _, _ = validate_llm_output({'patient': {'now': '2026/1/17'}})
        self.assertEqual(patient['now'], '2026-01-17')


class TestEvidenceFiltering(unittest.TestCase):
    def test_evidence_for_existing_field_is_kept(self):
        _, evidence, _ = validate_llm_output(
            {'patient': {'ice_score': 8}, 'evidence': {'ice_score': 'ICE 8 分'}})
        self.assertEqual(evidence['ice_score'], 'ICE 8 分')

    def test_evidence_without_field_is_dropped(self):
        _, evidence, warnings = validate_llm_output(
            {'patient': {'ice_score': 8},
             'evidence': {'ice_score': 'ICE 8 分', 'crs': 'CRS 2 级'}})
        self.assertNotIn('crs', evidence)
        self.assertTrue(any('没有对应字段' in w for w in warnings))

    def test_empty_patient_warns(self):
        patient, _, warnings = validate_llm_output({'patient': {}})
        self.assertEqual(patient, {})
        self.assertTrue(any('未抽出任何可用字段' in w for w in warnings))


if __name__ == '__main__':
    unittest.main()
