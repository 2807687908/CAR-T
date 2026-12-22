# -*- coding: utf-8 -*-
"""检索回归测试：分词、TF-IDF 排序、always 条目追加与结果上限。

验收口径与 eval_retrieval.py 一致：标答条目必须排在前面；
always 条目固定追加但不参与打分，名次不由它决定。
"""

import unittest

from app import load_json, retrieve, tokenize

KB = load_json('kb.json')
ALWAYS = [h['id'] for h in KB if h.get('always')]


class TestTokenize(unittest.TestCase):
    def test_chinese_bigrams(self):
        self.assertEqual(tokenize('发热'), ['发热'])

    def test_synonym_is_normalized(self):
        self.assertIn('发热', tokenize('发烧'))

    def test_latin_token_kept_whole(self):
        self.assertEqual(tokenize('CRS'), ['crs'])

    def test_numbers_kept(self):
        self.assertIn('38', tokenize('体温 38.0'))

    def test_generic_question_words_removed(self):
        tokens = tokenize('当前处于哪个阶段')
        self.assertNotIn('阶段', tokens)
        self.assertNotIn('当前', tokens)

    def test_empty_text(self):
        self.assertEqual(tokenize(''), [])


class TestRetrieve(unittest.TestCase):
    def test_always_entry_always_returned(self):
        for q in ('CRS 怎么分级', 'zzz 无意义查询', ''):
            ids = [h['id'] for h in retrieve(q, KB)]
            self.assertEqual(ids[-1] in ALWAYS, True, q)

    def test_result_cap_is_four(self):
        hits = retrieve('发热 感染 CRS ICANS 神经 分级 随访 清淋 桥接 采淋 疗效', KB)
        self.assertLessEqual(len(hits), 4)

    def test_empty_query_returns_only_always(self):
        hits = retrieve('', KB)
        self.assertEqual(len(hits), len(ALWAYS))

    def test_unrelated_query_returns_only_always(self):
        hits = retrieve('zzz qqq', KB)
        self.assertEqual(len(hits), len(ALWAYS))

    def test_crs_query_ranks_crs_entry_first(self):
        hits = retrieve('CRS 怎么分级', KB)
        self.assertEqual(hits[0]['id'], 'KB-S4-01')

    def test_mrd_query_ranks_efficacy_entry_first(self):
        self.assertEqual(retrieve('MRD 怎么监测', KB)[0]['id'], 'KB-S6-02')

    def test_ld_query_ranks_bridge_entry_first(self):
        self.assertEqual(retrieve('清淋方案怎么选', KB)[0]['id'], 'KB-S5-01')

    def test_icans_query_ranks_icans_entry_first(self):
        self.assertEqual(retrieve('ICANS 的分级标准是什么', KB)[0]['id'], 'KB-S4-02')

    def test_always_entry_does_not_take_first_place(self):
        for q in ('CRS 怎么分级', 'MRD 怎么监测', '清淋方案怎么选'):
            self.assertNotIn(retrieve(q, KB)[0]['id'], ALWAYS, q)

    def test_result_is_deterministic(self):
        q = '发热需要排查什么'
        self.assertEqual([h['id'] for h in retrieve(q, KB)],
                         [h['id'] for h in retrieve(q, KB)])

    def test_hits_carry_source_and_text(self):
        for h in retrieve('CRS 怎么分级', KB):
            self.assertTrue(h.get('id'))
            self.assertTrue(h.get('source'))
            self.assertTrue(h.get('text'))


if __name__ == '__main__':
    unittest.main()
