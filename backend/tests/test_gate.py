# -*- coding: utf-8 -*-
"""模型侧门禁与重复性输出（v1.7）的离线测试。

只测纯逻辑：阈值取整、参数解析、门禁判定与区间文案。
真正的 G1/G2/G4 评测需要外部模型接口，不进单测。
"""

import contextlib
import io
import unittest

from eval_groups import need, parse_args, print_gate, print_repeat

EXPECT = {'stage': '早期监测', 'crs': 1, 'icans': 1}
BAD = {'stage': '筛选与采淋', 'crs': 0, 'icans': 0}


def make_rows(count, g1=True, g2=True, g3=True, g4=True):
    rows = []
    for i in range(count):
        rows.append({
            'id': 'C%02d' % (i + 1),
            'name': '测试例',
            'expect': dict(EXPECT),
            'G1': dict(EXPECT if g1 else BAD),
            'G2': dict(EXPECT if g2 else BAD),
            'G3': dict(EXPECT if g3 else BAD),
            'G4': dict(EXPECT if g4 else BAD),
        })
    return rows


def capture(fn, *args):
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        result = fn(*args)
    return result, buf.getvalue()


class TestNeed(unittest.TestCase):
    def test_main_set_thresholds(self):
        self.assertEqual(need(15, 85), 13)
        self.assertEqual(need(15, 80), 12)
        self.assertEqual(need(15, 100), 15)

    def test_validation_set_thresholds(self):
        self.assertEqual(need(7, 85), 6)
        self.assertEqual(need(7, 80), 6)
        self.assertEqual(need(7, 100), 7)

    def test_rounds_up_not_truncates(self):
        """0.85×15 = 12.75，必须进到 13，不能被截断为 12。"""
        self.assertNotEqual(need(15, 85), 12)


class TestParseArgs(unittest.TestCase):
    def test_defaults(self):
        self.assertEqual(parse_args(['eval_groups.py']), ('cases.json', 1, False, False))

    def test_positional_filename(self):
        self.assertEqual(parse_args(['eval_groups.py', 'validation_cases.json'])[0],
                         'validation_cases.json')

    def test_repeat_with_space(self):
        self.assertEqual(parse_args(['x.py', '--repeat', '3'])[1], 3)

    def test_repeat_with_equals(self):
        self.assertEqual(parse_args(['x.py', '--repeat=3'])[1], 3)

    def test_repeat_without_value_defaults_to_two(self):
        self.assertEqual(parse_args(['x.py', '--repeat'])[1], 2)

    def test_repeat_with_bad_value_defaults_to_two(self):
        self.assertEqual(parse_args(['x.py', '--repeat', 'abc'])[1], 2)

    def test_check_flag(self):
        self.assertTrue(parse_args(['x.py', '--check'])[2])

    def test_flags_and_filename_together(self):
        self.assertEqual(
            parse_args(['x.py', 'validation_cases.json', '--repeat', '3', '--check']),
            ('validation_cases.json', 3, True, False))

    def test_g1_strict_flag(self):
        self.assertEqual(parse_args(['x.py', '--g1-strict']),
                         ('cases.json', 1, False, True))

    def test_g1_strict_with_other_flags(self):
        self.assertEqual(
            parse_args(['x.py', 'validation_cases.json', '--repeat=3', '--check', '--g1-strict']),
            ('validation_cases.json', 3, True, True))


class TestPrintGate(unittest.TestCase):
    def test_all_groups_pass(self):
        rows = make_rows(15)
        ok, out = capture(print_gate, [rows], 15)
        self.assertTrue(ok)
        self.assertIn('门禁结果：通过', out)

    def test_g2_below_threshold_fails(self):
        rows = make_rows(15, g2=False)
        ok, out = capture(print_gate, [rows], 15)
        self.assertFalse(ok)
        self.assertIn('未通过', out)

    def test_g1_has_no_threshold(self):
        rows = make_rows(15, g1=False)
        ok, out = capture(print_gate, [rows], 15)
        self.assertTrue(ok)
        self.assertIn('不设（对照基线）', out)

    def test_gate_uses_worst_run(self):
        good = make_rows(15)
        bad = make_rows(15, g2=False)
        ok, _ = capture(print_gate, [good, bad], 15)
        self.assertFalse(ok)

    def test_threshold_text_is_visible(self):
        _, out = capture(print_gate, [make_rows(15)], 15)
        self.assertIn('≥13/15', out)
        self.assertIn('=15/15', out)


class TestPrintRepeat(unittest.TestCase):
    def test_stable_runs_report_stable(self):
        rows = make_rows(15)
        _, out = capture(print_repeat, [rows, rows, rows], 15)
        self.assertIn('（稳定）', out)

    def test_varying_runs_report_interval(self):
        lo = make_rows(15, g1=False)
        hi = make_rows(15)
        _, out = capture(print_repeat, [lo, hi], 15)
        self.assertIn('0—15/15', out)

    def test_notes_temperature_zero_limit(self):
        rows = make_rows(15)
        _, out = capture(print_repeat, [rows], 15)
        self.assertIn('temperature=0', out)


if __name__ == '__main__':
    unittest.main()
