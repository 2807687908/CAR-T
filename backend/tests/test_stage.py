# -*- coding: utf-8 -*-
"""阶段判定回归测试：事件优先、时间为辅，以及 D28/D29/D730 三处分界。"""

import unittest
from datetime import datetime, timedelta

from app import collect_missing, determine_stage, parse_date


def d(offset_days=0, base='2026-01-01'):
    """以固定基准日推算日期字符串，避免手算跨月、闰年出错。"""
    return (datetime.strptime(base, '%Y-%m-%d') + timedelta(days=offset_days)).strftime('%Y-%m-%d')


class TestParseDate(unittest.TestCase):
    def test_dash_format(self):
        self.assertEqual(parse_date('2026-01-05').day, 5)

    def test_slash_format(self):
        self.assertEqual(parse_date('2026/01/05').month, 1)

    def test_datetime_format(self):
        self.assertEqual(parse_date('2026-01-05 12:30').hour, 12)

    def test_invalid_returns_none(self):
        self.assertIsNone(parse_date('不是日期'))

    def test_impossible_date_returns_none(self):
        self.assertIsNone(parse_date('2026-02-30'))

    def test_empty_returns_none(self):
        self.assertIsNone(parse_date(''))


class TestDetermineStage(unittest.TestCase):
    def test_no_apheresis_is_screening(self):
        stage, dday, reason = determine_stage({})
        self.assertEqual(stage, '筛选与采淋')
        self.assertIsNone(dday)
        self.assertIn('单采', reason)

    def test_apheresis_without_ld_is_bridging(self):
        stage, _, reason = determine_stage({'apheresis_date': '2026-01-05'})
        self.assertEqual(stage, '桥接与清淋')
        self.assertIn('清淋', reason)

    def test_ld_started_without_infusion_is_bridging(self):
        stage, _, _ = determine_stage({'apheresis_date': '2026-01-05',
                                       'ld_start': '2026-01-20'})
        self.assertEqual(stage, '桥接与清淋')

    def test_infusion_day_is_d0(self):
        stage, dday, reason = determine_stage({'infusion_date': '2026-01-10',
                                               'now': '2026-01-10'})
        self.assertEqual(stage, '细胞回输')
        self.assertEqual(dday, 0)
        self.assertIn('D0', reason)

    def test_now_before_infusion_stays_infusion_stage(self):
        stage, dday, reason = determine_stage({'infusion_date': '2026-01-10',
                                               'now': '2026-01-08'})
        self.assertEqual(stage, '细胞回输')
        self.assertEqual(dday, -2)
        self.assertIn('尚未到', reason)

    def test_d1_is_early_monitoring(self):
        stage, dday, _ = determine_stage({'infusion_date': '2026-01-01', 'now': d(1)})
        self.assertEqual(stage, '早期监测')
        self.assertEqual(dday, 1)

    def test_d28_is_still_early_monitoring(self):
        stage, dday, _ = determine_stage({'infusion_date': '2026-01-01', 'now': d(28)})
        self.assertEqual(stage, '早期监测')
        self.assertEqual(dday, 28)

    def test_d29_enters_efficacy_followup(self):
        stage, dday, _ = determine_stage({'infusion_date': '2026-01-01', 'now': d(29)})
        self.assertEqual(stage, '疗效随访')
        self.assertEqual(dday, 29)

    def test_d730_is_efficacy_followup(self):
        stage, dday, _ = determine_stage({'infusion_date': '2026-01-01', 'now': d(730)})
        self.assertEqual(stage, '疗效随访')
        self.assertEqual(dday, 730)

    def test_d731_enters_long_term(self):
        stage, dday, _ = determine_stage({'infusion_date': '2026-01-01', 'now': d(731)})
        self.assertEqual(stage, '长期随访')
        self.assertEqual(dday, 731)

    def test_missing_apheresis_beats_ld(self):
        """没有单采日时，即便给了清淋日也回落到筛选阶段（事件优先）。"""
        stage, _, _ = determine_stage({'ld_start': '2026-01-20'})
        self.assertEqual(stage, '筛选与采淋')


class TestCollectMissing(unittest.TestCase):
    def test_empty_patient_lists_core_items(self):
        miss = collect_missing({})
        self.assertIn('实际回输日 D0', miss)
        self.assertIn('ICE 评分', miss)
        self.assertIn('CRP', miss)

    def test_complete_patient_has_nothing_missing(self):
        p = {'infusion_date': '2026-01-10', 'ice_score': 10,
             'labs': {'crp': 5, 'ferritin': 300, 'anc': 2.1}}
        self.assertEqual(collect_missing(p), [])

    def test_labs_gap_is_reported(self):
        p = {'infusion_date': '2026-01-10', 'ice_score': 10,
             'labs': {'crp': 5}}
        miss = collect_missing(p)
        self.assertIn('铁蛋白', miss)
        self.assertIn('中性粒细胞绝对值', miss)


if __name__ == '__main__':
    unittest.main()
