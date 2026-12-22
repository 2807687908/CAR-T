# -*- coding: utf-8 -*-
"""双路抽取对比：python compare.py

对 data/texts.json 中的每段合成病历分别用规则版与大模型版抽取，
逐字段比对并输出 Markdown，可直接粘贴到论文实验章节。

需要配置 LLM_* 环境变量；未配置时只会提示大模型侧不可用。
"""

import io
import json
import os
import sys

from extract import compare_extraction, extractor_status

BASE = os.path.dirname(os.path.abspath(__file__))


def load_texts():
    with open(os.path.join(BASE, 'data', 'texts.json'), encoding='utf-8') as f:
        return json.load(f)


def fmt(v):
    if v is None:
        return '—'
    return str(v)


def main():
    if (sys.stdout.encoding or '').lower() not in ('utf-8', 'utf8'):
        sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8', errors='replace')

    data = load_texts()
    print('# 规则版与大模型版抽取对照')
    print()
    print('> %s' % data.get('intro', ''))
    print('> 抽取层状态：%s' % json.dumps(extractor_status(), ensure_ascii=False))
    print()

    totals = {'total': 0, '一致': 0, '冲突': 0, '仅规则': 0, '仅模型': 0}
    usable = 0

    for item in data['texts']:
        r = compare_extraction(item['text'])
        print('## %s %s' % (item['id'], item['name']))
        print()
        if not r['llm_available']:
            print('大模型侧不可用：%s' % (r['llm_reason'] or '未知原因'))
            print()
            continue

        usable += 1
        print('| 字段 | 规则版 | 大模型版 | 结论 |')
        print('| --- | --- | --- | --- |')
        for row in r['rows']:
            print('| %s | %s | %s | %s |' % (
                row['field'], fmt(row['rule']), fmt(row['llm']), row['status']))
        s = r['summary']
        print()
        print('本段共 %d 个字段：一致 %d，冲突 %d，仅规则 %d，仅模型 %d' % (
            s['total'], s['一致'], s['冲突'], s['仅规则'], s['仅模型']))
        print()
        for k in totals:
            totals[k] += s[k]

    if usable:
        print('## 汇总')
        print()
        print('共 %d 段文本、%d 个字段：一致 %d（%.1f%%），冲突 %d（%.1f%%），'
              '仅规则 %d（%.1f%%），仅模型 %d（%.1f%%）' % (
                  usable, totals['total'],
                  totals['一致'], 100.0 * totals['一致'] / totals['total'],
                  totals['冲突'], 100.0 * totals['冲突'] / totals['total'],
                  totals['仅规则'], 100.0 * totals['仅规则'] / totals['total'],                  totals['仅模型'], 100.0 * totals['仅模型'] / totals['total']))
        print()
        print('说明：仅模型表示规则版未抽到而模型抽到的字段，多为语义类信息；'
              '冲突需要人工核对原文判定哪一侧正确。'
              '升压药 0 与原文未提视为一致（规则版会给该字段补默认 0），不计入差异。')


if __name__ == '__main__':
    main()
