# -*- coding: utf-8 -*-
"""证据检索评测：python eval_retrieval.py

对 data/retrieval_cases.json 的 14 条人工标注问题，分别用两套实现检索，
比较标答条目在返回结果中的位次：关键词版（v1.4 的实现，原样冻结在下方）
与 TF-IDF 版（当前 app.retrieve）。输出 Markdown，可直接粘贴到论文。

关键词版保留为对照基线，不再被系统调用；改动它会让历史对比数字失效。
"""

import io
import json
import os
import re
import sys

from app import load_json, retrieve

BASE = os.path.dirname(os.path.abspath(__file__))


def keyword_retrieve(query, kb):
    """v1.4 的关键词版检索，逐句切词后按命中计数打分，作为对照基线。"""
    q = query or ''
    tokens = [t for t in re.split(r'[\s，,。；;、]+', q) if t]
    scored = []
    for item in kb:
        text = item['text'] + item.get('tags', '')
        score = 0
        for t in tokens:
            if t and t in text:
                score += 2
        for kw in item.get('tags', '').split('|'):
            if kw and kw in q:
                score += 3
        if score:
            scored.append((score, item))
    scored.sort(key=lambda x: -x[0])

    hits = [s[1] for s in scored[:3]]
    seen = set(i.get('id') for i in hits)
    for item in kb:
        if item.get('always') and item.get('id') not in seen:
            hits.append(item)
            seen.add(item.get('id'))
    return hits[:4]


def rank_of(hits, target):
    for i, h in enumerate(hits):
        if h.get('id') == target:
            return i + 1
    return None


def main():
    if (sys.stdout.encoding or '').lower() not in ('utf-8', 'utf8'):
        sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8', errors='replace')

    with open(os.path.join(BASE, 'data', 'retrieval_cases.json'), encoding='utf-8') as f:
        data = json.load(f)
    kb = load_json('kb.json')

    print('# 证据检索评测：关键词版与 TF-IDF 版对照')
    print()
    print('> %s' % data.get('intro', ''))
    print()
    print('| 问题 | 标答 | 关键词版 rank | TF-IDF 版 rank |')
    print('| --- | --- | --- | --- |')

    stat = {'旧': [0, 0], '新': [0, 0]}
    for c in data['cases']:
        old_hits = keyword_retrieve(c['q'], kb)
        new_hits = retrieve(c['q'], kb)
        ro = rank_of(old_hits, c['expect'])
        rn = rank_of(new_hits, c['expect'])
        stat['旧'][0] += 1 if ro == 1 else 0
        stat['旧'][1] += 1 if ro and ro <= 3 else 0
        stat['新'][0] += 1 if rn == 1 else 0
        stat['新'][1] += 1 if rn and rn <= 3 else 0
        print('| %s | %s | %s | %s |' % (
            c['q'], c['expect'],
            ro if ro else '—', rn if rn else '—'))

    total = len(data['cases'])
    print()
    print('共 %d 条标注问题。关键词版：top-1 %d（%.1f%%），top-3 %d（%.1f%%）；'
          'TF-IDF 版：top-1 %d（%.1f%%），top-3 %d（%.1f%%）' % (
              total,
              stat['旧'][0], 100.0 * stat['旧'][0] / total,
              stat['旧'][1], 100.0 * stat['旧'][1] / total,
              stat['新'][0], 100.0 * stat['新'][0] / total,
              stat['新'][1], 100.0 * stat['新'][1] / total))
    print()
    print('说明：rank 为标答条目在返回结果（最多 4 条）中的位次，— 表示未进入结果；'
          '两套实现都固定追加 always 条目，因此最多只有 3 个实际召回位。')


if __name__ == '__main__':
    main()
