# -*- coding: utf-8 -*-
"""四组对照评测：python eval_groups.py

G1 原生模型：把结构化病例直接交给模型，由模型给出阶段、CRS、ICANS
G2 仅检索  ：先检索指南片段，再连同病例交给模型判断；检索查询与系统运行时一致
G3 仅路径规则：现有确定性管线，无模型参与
G4 全量能力：病例文本 -> 模型抽取 -> 规则判定 -> 检索引用

注意：G1、G2 中模型直接输出分级，仅作对照基线，不进入系统实际输出。
评测语料为 data/cases.json 的 15 例，含人工标注的期望结果。
跑独立验证集时传入文件名：python eval_groups.py validation_cases.json
需要配置 LLM_* 环境变量；一次完整评测约 45 次模型调用。
"""

import io
import json
import sys

from app import (STAGES, analyze, detect_red_flags, determine_stage, grade_crs,
                 grade_icans, load_cases, load_json, parse_date, retrieve)
from extract import _loads_json, chat, extract, llm_config

GRADE_SYSTEM = (
    '你是多发性骨髓瘤 CAR-T 治疗评估助手。请依据提供的病例资料直接给出判断结果。\n'
    '只输出一个 JSON 对象，不要解释，不要使用代码块，格式为：\n'
    '{"stage": "阶段", "crs": 0, "icans": 0, "reason": "简要依据"}\n'
    'stage 只能取：筛选与采淋、桥接与清淋、细胞回输、早期监测、疗效随访、长期随访。\n'
    'crs 取 0—4 的整数（ASTCT 标准）；icans 取 0—3 的整数，资料不足时给 null。'
)

# G1 提示词对照：只把"可拒答"改为"必须择一"，不注入任何分级知识。
G1_STRICT_SYSTEM = GRADE_SYSTEM.replace(
    'icans 取 0—3 的整数，资料不足时给 null。',
    'icans 必须从 0—3 中选一个整数，不允许 null；资料不足时也必须给出最可能的等级。'
)

GROUPS = [
    ('G1', '原生模型'),
    ('G2', '仅检索'),
    ('G3', '仅路径规则'),
    ('G4', '全量能力'),
]


def patient_to_text(p):
    """把结构化病例渲染成病历式文本，供 G4 的全链路使用。"""
    parts = []
    head = '患者'
    if p.get('sex'):
        head += p['sex']
    if p.get('age'):
        head += '，%s 岁' % p['age']
    parts.append(head + '。')
    if p.get('diagnosis'):
        parts.append('诊断%s。' % p['diagnosis'])
    if p.get('apheresis_date'):
        parts.append('%s 完成白细胞单采。' % p['apheresis_date'])
    if p.get('ld_start'):
        parts.append('%s 开始清淋。' % p['ld_start'])
    if p.get('infusion_date'):
        s = '%s 细胞回输' % p['infusion_date']
        d0 = parse_date(p.get('infusion_date'))
        now = parse_date(p.get('now'))
        if d0 and now:
            s += '，回输后第 %d 天' % (now - d0).days
        parts.append(s + '。')
    elif p.get('now'):
        parts.append('当前日期 %s。' % p['now'])

    v = p.get('vitals') or {}
    seg = []
    if v.get('temp') is not None:
        seg.append('体温 %s℃' % v['temp'])
    if v.get('hr') is not None:
        seg.append('心率 %s 次/分' % v['hr'])
    if v.get('sbp') is not None and v.get('dbp') is not None:
        seg.append('血压 %s/%s mmHg' % (v['sbp'], v['dbp']))
    if v.get('spo2') is not None:
        seg.append('血氧 %s%%' % v['spo2'])
    if v.get('o2_support'):
        seg.append('氧疗：%s' % v['o2_support'])
    if v.get('vasopressors'):
        seg.append('升压药 %s 种' % v['vasopressors'])
    if seg:
        parts.append('生命体征：' + '，'.join(seg) + '。')

    labs = p.get('labs') or {}
    names = [('wbc', '白细胞'), ('anc', '中性粒细胞'), ('hb', '血红蛋白'),
             ('plt', '血小板'), ('crp', 'CRP'), ('ferritin', '铁蛋白')]
    seg = ['%s %s' % (label, labs[k]) for k, label in names if labs.get(k) is not None]
    if seg:
        parts.append('检验：' + '，'.join(seg) + '。')

    if p.get('ice_score') is not None:
        parts.append('ICE 评分 %s 分。' % p['ice_score'])
    if p.get('notes'):
        parts.append(p['notes'])
    return ''.join(parts)


def _as_grade(v, hi):
    try:
        n = int(float(v))
    except (TypeError, ValueError):
        return None
    return n if 0 <= n <= hi else None


def ask_grades(patient, kb_hits=None, strict=False):
    """让模型直接给判定（G1 / G2），这是对照基线，不是系统输出。"""
    user = '病例资料：\n' + json.dumps(patient, ensure_ascii=False, indent=2)
    if kb_hits:
        user += '\n\n参考指南片段：\n'
        user += '\n'.join('[%s] %s' % (h['id'], h['text']) for h in kb_hits)
    system = G1_STRICT_SYSTEM if strict else GRADE_SYSTEM
    obj = _loads_json(chat(system, user))
    stage = obj.get('stage')
    return {
        'stage': stage if stage in STAGES else None,
        'crs': _as_grade(obj.get('crs'), 4),
        'icans': _as_grade(obj.get('icans'), 3),
    }


def rule_grades(patient, question):
    """现有确定性管线（G3）。"""
    r = analyze({'patient': patient, 'question': question})
    return {
        'stage': r['stage'],
        'crs': r['grading']['crs']['grade'],
        'icans': r['grading']['icans']['grade'],
    }


def full_grades(patient, question):
    """全链路：文本 -> 模型抽取 -> 规则判定（G4）。"""
    extracted = extract(patient_to_text(patient), 'llm')
    return rule_grades(extracted['patient'], question)


def retrieval_hits(patient, question, kb):
    """与 analyze() 完全相同的检索查询构造：question + stage + flags。

    G2 拿到的检索上下文与系统实际运行时一致，代价是引入了规则层的
    阶段判定作为检索线索，需在论文中说明。
    """
    stage, _, _ = determine_stage(patient)
    vitals = patient.get('vitals') or {}
    crs, _, _ = grade_crs(vitals)
    icans, _, _ = grade_icans(patient.get('ice_score'))
    flags = detect_red_flags(patient, crs, icans)
    return retrieve(question + ' ' + stage + ' ' + ' '.join(flags), kb)


def evaluate(data=None, g1_strict=False):
    data = data or load_cases()
    kb = load_json('kb.json')
    rows = []

    for c in data['cases']:
        p = c.get('patient') or {}
        q = c.get('question') or ''
        hits = retrieval_hits(p, q, kb)

        row = {'id': c['id'], 'name': c['name'], 'expect': c.get('expect') or {}}
        row['G1'] = ask_grades(p, strict=g1_strict)
        row['G2'] = ask_grades(p, hits)
        row['G3'] = rule_grades(p, q)
        row['G4'] = full_grades(p, q)
        rows.append(row)
        print('  已评测 %s %s' % (c['id'], c['name']), file=sys.stderr)
    return rows


def score(rows, key):
    ok_all = ok_stage = ok_crs = ok_icans = 0
    for r in rows:
        got, exp = r[key], r['expect']
        s = got['stage'] == exp.get('stage')
        c = got['crs'] == exp.get('crs')
        i = got['icans'] == exp.get('icans')
        ok_stage += 1 if s else 0
        ok_crs += 1 if c else 0
        ok_icans += 1 if i else 0
        ok_all += 1 if (s and c and i) else 0
    return ok_all, ok_stage, ok_crs, ok_icans


def pct(n, total):
    return '%.1f%%' % (100.0 * n / total) if total else '—'


# ---- 回归门禁与重复性（v1.7） ----
# 阈值按"重复运行观测到的下限再留一例余量"设定：G3 是确定性管线要求满分，
# G2/G4 含模型调用，按 85%/80% 设下限；G1 只作对照基线，不设阈值。
GATE_RATIO = {'G2': 85, 'G3': 100, 'G4': 80}


def need(total, ratio):
    """按百分比向上取整，避免 12.75 被截断成 12。"""
    return (ratio * total + 99) // 100


def parse_args(argv):
    """解析参数：病例文件名（默认 cases.json）、--check、--repeat N、--g1-strict。"""
    name, repeat, check, g1_strict = 'cases.json', 1, False, False
    args = list(argv[1:])
    i = 0
    while i < len(args):
        a = (args[i] or '').strip()
        if a == '--check':
            check = True
        elif a == '--g1-strict':
            g1_strict = True
        elif a == '--repeat':
            i += 1
            try:
                repeat = max(1, int(args[i]))
            except (IndexError, ValueError):
                repeat = 2
        elif a.startswith('--repeat='):
            try:
                repeat = max(1, int(a.split('=', 1)[1]))
            except ValueError:
                repeat = 2
        elif a:
            name = a
        i += 1
    return name, repeat, check, g1_strict


def print_repeat(runs, total):
    """连跑多次的结果区间，用于判断模型侧波动幅度。"""
    print('## 重复性（连跑 %d 次）' % len(runs))
    print()
    print('| 组别 | 各次整例通过 | 区间 |')
    print('| --- | --- | --- |')
    for key, label in GROUPS:
        vals = [score(rows, key)[0] for rows in runs]
        lo, hi = min(vals), max(vals)
        span = ('%d/%d（稳定）' % (lo, total)) if lo == hi else ('%d—%d/%d' % (lo, hi, total))
        print('| %s %s | %s | %s |' % (
            key, label, '、'.join('%d/%d' % (v, total) for v in vals), span))
    print()
    print('说明：上表逐例对照取自最后一次运行。`temperature=0` 只是贪心解码，'
          '服务端仍可能因批处理、量化或版本更新让个别病例翻转，因此报告区间而非单点。')
    print()


def print_gate(runs, total):
    """回归门禁：任一设阈值的组别低于下限即判定未通过，主程序据此返回非零退出码。"""
    print('## 回归门禁')
    print()
    print('| 组别 | 各次最低 | 阈值 | 结论 |')
    print('| --- | --- | --- | --- |')
    ok = True
    for key, label in GROUPS:
        worst = min(score(rows, key)[0] for rows in runs)
        ratio = GATE_RATIO.get(key)
        if ratio is None:
            print('| %s %s | %d/%d | 不设（对照基线） | — |' % (key, label, worst, total))
            continue
        limit = need(total, ratio)
        passed = worst >= limit
        ok = ok and passed
        print('| %s %s | %d/%d | %s%d/%d | %s |' % (
            key, label, worst, total, '=' if ratio == 100 else '≥', limit, total,
            '通过' if passed else '未通过'))
    print()
    print('门禁结果：%s' % ('通过' if ok else '未通过（存在低于阈值的组别）'))
    return ok


def show(g):
    return '—' if g is None else str(g)


def show_detail(rows, field, title):
    """逐例对照：某一项指标在四组下的取值，并列出各组的错例编号。"""
    print('## ' + title)
    print()
    print('| 病例 | 期望 | G1 原生模型 | G2 仅检索 | G3 仅规则 | G4 全量 |')
    print('| --- | --- | --- | --- | --- | --- |')
    for r in rows:
        exp = r['expect'].get(field)
        cells = []
        for key, _ in GROUPS:
            got = r[key][field]
            cells.append('%s%s' % (show(got), '' if got == exp else ' ✗'))
        print('| %s %s | %s | %s |' % (r['id'], r['name'], show(exp), ' | '.join(cells)))
    print()
    for key, label in GROUPS:
        bad = [r['id'] for r in rows if r[key][field] != r['expect'].get(field)]
        print('- %s %s 错例：%s' % (key, label, '、'.join(bad) if bad else '无'))
    print()


def main():
    if (sys.stdout.encoding or '').lower() not in ('utf-8', 'utf8'):
        sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8', errors='replace')

    # 可选参数：病例文件名（默认 cases.json）、--repeat N、--check、--g1-strict
    name, repeat, check, g1_strict = parse_args(sys.argv)

    if not llm_config()['ready']:
        print('未配置 LLM_BASE_URL / LLM_MODEL，无法评测 G1、G2、G4。')
        print('请先设置这三个变量（参考 README 的“配置”一节）后重跑。')
        if check:
            print('门禁未执行：模型侧不可用。')
            sys.exit(2)
        return

    runs = []
    for k in range(repeat):
        if repeat > 1:
            print('第 %d/%d 次评测' % (k + 1, repeat), file=sys.stderr)
        runs.append(evaluate(load_json(name), g1_strict=g1_strict))
    rows = runs[-1]
    total = len(rows)

    print()
    print('# 四组对照评测')
    print()
    print('> 语料：data/%s 共 %d 例（含人工标注的期望结果）' % (name, total))
    if name != 'cases.json':
        print('> 本集为独立边界验证集，与 data/cases.json 无重叠；只报告，不用于调参。')
    print('> G1、G2 中模型直接输出分级，仅作对照基线，不进入系统实际输出。')
    if g1_strict:
        print('> G1 提示词变体：ICANS 强制从 0—3 中择一；其余提示词与 G2/G3/G4 不变。')
    print()
    print('| 组别 | 说明 | 整例通过 | 阶段一致 | CRS 一致 | ICANS 一致 |')
    print('| --- | --- | --- | --- | --- | --- |')
    for key, label in GROUPS:
        a, s, c, i = score(rows, key)
        print('| %s | %s | %d/%d（%s） | %d/%d（%s） | %d/%d（%s） | %d/%d（%s） |' % (
            key, label,
            a, total, pct(a, total), s, total, pct(s, total),
            c, total, pct(c, total), i, total, pct(i, total)))
    print()

    show_detail(rows, 'stage', '阶段判定逐例对照')
    show_detail(rows, 'crs', 'CRS 分级逐例对照')
    show_detail(rows, 'icans', 'ICANS 分级逐例对照')

    print('说明：标 ✗ 表示与期望不一致；期望栏的 — 表示该病例本身没有该项资料'
          '（如未做 ICE 评分），此时两组都记为无法判定才算一致。')
    print('G3 与 G4 的差异来自抽取环节的误差传递，若两者一致，说明抽取未引入额外错误。')
    print()

    if repeat > 1:
        print_repeat(runs, total)
    if check:
        if not print_gate(runs, total):
            sys.exit(1)

if __name__ == '__main__':
    main()
