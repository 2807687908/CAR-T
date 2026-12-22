# -*- coding: utf-8 -*-
"""分级规则回归测试：CRS（ASTCT）与 ICANS（ICE 分档）的阈值与等号行为。

重点在边界：38.0 ℃ 算发热、收缩压 90 不算低血压、血氧 90 不算低氧、
ICE 的 6/7、9/10 两处分档下沿，这些是答辩最容易被追问的地方。
"""

import unittest

from app import grade_crs, grade_icans


class TestGradeCrs(unittest.TestCase):
    def test_no_abnormality_is_grade0(self):
        g, _, hits = grade_crs({'temp': 36.5, 'sbp': 120, 'spo2': 98})
        self.assertEqual(g, 0)
        self.assertEqual(hits, [])

    def test_empty_vitals_is_grade0(self):
        g, _, _ = grade_crs({})
        self.assertEqual(g, 0)

    def test_temp_below_threshold_is_grade0(self):
        g, _, _ = grade_crs({'temp': 37.9})
        self.assertEqual(g, 0)

    def test_temp_exactly_38_is_grade1(self):
        g, reason, hits = grade_crs({'temp': 38.0})
        self.assertEqual(g, 1)
        self.assertIn('38.0', reason)
        self.assertEqual(len(hits), 1)

    def test_temp_as_string_is_accepted(self):
        g, _, _ = grade_crs({'temp': '38.4'})
        self.assertEqual(g, 1)

    def test_sbp_exactly_90_is_not_hypotension(self):
        g, _, _ = grade_crs({'sbp': 90})
        self.assertEqual(g, 0)

    def test_sbp_89_is_grade2(self):
        g, _, hits = grade_crs({'sbp': 89, 'temp': 38.5})
        self.assertEqual(g, 2)
        self.assertTrue(any('收缩压' in h for h in hits))

    def test_spo2_exactly_90_is_not_hypoxia(self):
        g, _, _ = grade_crs({'spo2': 90})
        self.assertEqual(g, 0)

    def test_spo2_89_is_grade2(self):
        g, _, _ = grade_crs({'spo2': 89})
        self.assertEqual(g, 2)

    def test_low_flow_oxygen_is_grade2(self):
        g, _, _ = grade_crs({'o2_support': '低流量'})
        self.assertEqual(g, 2)

    def test_low_flow_english_is_grade2(self):
        g, _, _ = grade_crs({'o2_support': 'low flow'})
        self.assertEqual(g, 2)

    def test_high_flow_is_grade3(self):
        g, _, _ = grade_crs({'o2_support': '高流量'})
        self.assertEqual(g, 3)

    def test_high_flow_english_is_grade3(self):
        g, _, _ = grade_crs({'o2_support': 'high flow'})
        self.assertEqual(g, 3)

    def test_one_vasopressor_is_grade3(self):
        g, _, _ = grade_crs({'vasopressors': 1})
        self.assertEqual(g, 3)

    def test_two_vasopressors_is_grade4(self):
        g, _, _ = grade_crs({'vasopressors': 2})
        self.assertEqual(g, 4)

    def test_vasopressor_as_string_is_accepted(self):
        g, _, _ = grade_crs({'vasopressors': '1'})
        self.assertEqual(g, 3)

    def test_grade4_dominates_other_signs(self):
        g, _, _ = grade_crs({'vasopressors': 2, 'temp': 39.0, 'sbp': 70})
        self.assertEqual(g, 4)

    def test_fever_without_hypotension_is_not_grade2(self):
        g, _, _ = grade_crs({'temp': 39.2, 'sbp': 110, 'spo2': 97})
        self.assertEqual(g, 1)


class TestGradeIcans(unittest.TestCase):
    def test_missing_ice_returns_none(self):
        g, reason, hits = grade_icans(None)
        self.assertIsNone(g)
        self.assertIn('无法分级', reason)
        self.assertEqual(hits, ['ICE 评分'])

    def test_ice_10_is_grade0(self):
        self.assertEqual(grade_icans(10)[0], 0)

    def test_ice_9_is_grade1(self):
        self.assertEqual(grade_icans(9)[0], 1)

    def test_ice_7_is_grade1(self):
        self.assertEqual(grade_icans(7)[0], 1)

    def test_ice_6_is_grade2(self):
        self.assertEqual(grade_icans(6)[0], 2)

    def test_ice_3_is_grade2(self):
        self.assertEqual(grade_icans(3)[0], 2)

    def test_ice_2_is_grade3(self):
        self.assertEqual(grade_icans(2)[0], 3)

    def test_ice_0_is_grade3(self):
        self.assertEqual(grade_icans(0)[0], 3)

    def test_ice_as_string_is_accepted(self):
        self.assertEqual(grade_icans('8')[0], 1)

    def test_reason_and_evidence_for_mid_band(self):
        _, reason, hits = grade_icans(4)
        self.assertIn('ICE', reason)
        self.assertEqual(hits, ['ICE 4 分'])


if __name__ == '__main__':
    unittest.main()
