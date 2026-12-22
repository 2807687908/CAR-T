# -*- coding: utf-8 -*-
"""病例库批量评测：python eval.py

对 data/cases.json 中的每个病例运行一次分析，与人工标注的期望结果比对，
输出 Markdown 表格与汇总指标，可直接粘贴到论文的实验章节。
"""

import io
import sys

from app import batch_eval


def main():
    if (sys.stdout.encoding or '').lower() not in ('utf-8', 'utf8'):
        sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8', errors='replace')

    b = batch_eval()
    print('| 编号 | 病例 | 期望阶段 | 实测阶段 | CRS 期望/实测 | ICANS 期望/实测 | 结论 |')
    print('| --- | --- | --- | --- | --- | --- | --- |')
    for r in b['rows']:
        print('| %s | %s | %s | %s（%s） | %s / %s | %s / %s | %s |' % (
            r['id'], r['name'], r['expect']['stage'], r['got']['stage'], r['got']['dday'],
            r['expect']['crs'], r['got']['crs'],
            r['expect']['icans'], r['got']['icans'],
            '通过' if r['passed'] else '未通过'))
    print()
    print('病例总数 %d，整例通过 %d；阶段一致 %d，CRS 一致 %d，ICANS 一致 %d' % (
        b['total'], b['passed'], b['stage_ok'], b['crs_ok'], b['icans_ok']))


if __name__ == '__main__':
    main()
