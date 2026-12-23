# -*- coding: utf-8 -*-
"""G1 强制作答对照：离线验证提示词差异与开关传递，不调用模型。"""

import contextlib
import inspect
import io
import unittest
from unittest import mock

import eval_groups

CASE = {
    'id': 'V01',
    'name': '边界病例',
    'patient': {'now': '2026-01-08', 'infusion_date': '2026-01-01'},
    'question': '',
}

OLD_SENTENCE = 'icans 取 0—3 的整数，资料不足时给 null。'
NEW_SENTENCE = 'icans 必须从 0—3 中选一个整数，不允许 null；资料不足时也必须给出最可能的等级。'


class TestG1StrictPrompt(unittest.TestCase):
    def test_strict_prompt_changes_only_the_icans_sentence(self):
        strict = getattr(eval_groups, 'G1_STRICT_SYSTEM', '')
        self.assertTrue(strict, '尚未定义 G1_STRICT_SYSTEM')
        self.assertEqual(strict, eval_groups.GRADE_SYSTEM.replace(OLD_SENTENCE, NEW_SENTENCE))
        self.assertIn('不允许 null', strict)
        self.assertNotIn(OLD_SENTENCE, strict)

    def test_g1_model_uses_strict_prompt_only_when_enabled(self):
        if 'strict' not in inspect.signature(eval_groups.ask_grades).parameters:
            self.fail('ask_grades 尚未支持 strict 参数')
        response = '{"stage":"早期监测","crs":1,"icans":0,"reason":"测试"}'
        with mock.patch.object(eval_groups, 'chat', return_value=response) as chat:
            eval_groups.ask_grades(CASE['patient'])
            default_prompt = chat.call_args[0][0]
            eval_groups.ask_grades(CASE['patient'], strict=True)
            strict_prompt = chat.call_args[0][0]
        self.assertEqual(default_prompt, eval_groups.GRADE_SYSTEM)
        self.assertEqual(strict_prompt, eval_groups.G1_STRICT_SYSTEM)
        self.assertNotEqual(default_prompt, strict_prompt)

    def test_evaluate_passes_strict_only_to_g1(self):
        if 'g1_strict' not in inspect.signature(eval_groups.evaluate).parameters:
            self.fail('evaluate 尚未支持 g1_strict 参数')
        grade = {'stage': '早期监测', 'crs': 1, 'icans': 0}
        data = {'cases': [CASE]}
        with mock.patch.object(eval_groups, 'load_json', return_value=[]), \
                mock.patch.object(eval_groups, 'ask_grades', return_value=grade) as ask, \
                mock.patch.object(eval_groups, 'full_grades', return_value=grade), \
                contextlib.redirect_stderr(io.StringIO()):
            eval_groups.evaluate(data, g1_strict=True)
        self.assertEqual(ask.call_args_list[0], mock.call(CASE['patient'], strict=True))
        self.assertEqual(ask.call_args_list[1], mock.call(CASE['patient'], []))


if __name__ == '__main__':
    unittest.main()
