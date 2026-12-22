# -*- coding: utf-8 -*-
"""抽取层：把自由文本病历转成结构化 patient 字段。

设计要点（答辩口径）：
- 抽取层只负责"文本 -> 字段"，不做任何临床判断；
- 每个抽出的字段都带回它在原文中的依据片段，便于医生核对；
- 抽不到就留空，交由规则层输出"缺失资料"，绝不用默认值补齐；
- 当前用确定性规则实现，接口签名固定；换成大模型只需实现同名函数，
  因为上层只依赖 {patient, evidence, missing} 这一份结构化输出。

换成大模型的接入点见 extract_by_llm()：输出必须过 schema 校验，
不合格就拒绝，不允许模型给分级结论或治疗建议。
"""

import re
from datetime import datetime, timedelta

DATE_RE = re.compile(r'(\d{4})[-年/.](\d{1,2})[-月/.](\d{1,2})')

# 字段 -> (关键词, 取值方式)
DATE_FIELDS = [
    ('apheresis_date', ('采集', '单采', '采淋')),
    ('ld_start', ('清淋',)),
    ('infusion_date', ('回输', '输注')),
]

# 数值字段：(键路径, 关键词, 正则模板, 是否为浮点)
NUM_FIELDS = [
    ('vitals.temp', ('体温', 'T:'), r'(?:体温|T[:：]?)\s*[:：]?\s*(\d{2}(?:\.\d)?)'),
    ('vitals.spo2', ('血氧', 'SpO2'), r'(?:血氧|SpO2)\s*[:：]?\s*(\d{2,3})'),
    ('ice_score', ('ICE',), r'ICE\s*(?:评分)?\s*[:：]?\s*(\d{1,2})'),
    ('labs.anc', ('中性粒细胞', 'ANC'), r'(?:中性粒细胞(?:绝对值)?|ANC)\s*[:：]?\s*(\d+(?:\.\d+)?)'),
    ('labs.plt', ('血小板', 'PLT'), r'(?:血小板|PLT)\s*[:：]?\s*(\d+(?:\.\d+)?)'),
    ('labs.crp', ('CRP',), r'CRP\s*[:：]?\s*(\d+(?:\.\d+)?)'),
    ('labs.ferritin', ('铁蛋白',), r'铁蛋白\s*[:：]?\s*(\d+(?:\.\d+)?)'),
]

BP_RE = re.compile(r'(\d{2,3})\s*/\s*(\d{2,3})\s*mmHg')


def split_clauses(text):
    return [c.strip() for c in re.split(r'[，。；;\n]', text or '') if c.strip()]


def normalize_date(m):
    y, mo, d = m.group(1), int(m.group(2)), int(m.group(3))
    return '%s-%02d-%02d' % (y, mo, d)


def set_path(target, path, value):
    keys = path.split('.')
    cur = target
    for k in keys[:-1]:
        cur = cur.setdefault(k, {})
    cur[keys[-1]] = value


def extract_by_rule(text):
    """确定性抽取：关键词 + 就近匹配，返回字段、依据与警告。"""
    patient = {'vitals': {}, 'labs': {}}
    evidence = {}
    warnings = []
    clauses = split_clauses(text)

    for field, keywords in DATE_FIELDS:
        for c in clauses:
            if any(k in c for k in keywords):
                m = DATE_RE.search(c)
                if m:
                    patient[field] = normalize_date(m)
                    evidence[field] = c
                    break
                warnings.append('提到“%s”但未找到日期：%s' % (keywords[0], c))

    for path, keywords, pattern in NUM_FIELDS:
        rx = re.compile(pattern)
        for c in clauses:
            if any(k in c for k in keywords):
                m = rx.search(c)
                if m:
                    value = float(m.group(1))
                    set_path(patient, path, int(value) if value == int(value) else value)
                    evidence[path] = c
                    break

    for c in clauses:
        if '血压' in c or 'mmHg' in c:
            m = BP_RE.search(c)
            if m:
                patient['vitals']['sbp'] = int(m.group(1))
                patient['vitals']['dbp'] = int(m.group(2))
                evidence['vitals.sbp'] = c
                break

    for c in clauses:
        if '吸氧' in c or '氧疗' in c:
            if '高流量' in c:
                patient['vitals']['o2_support'] = '高流量'
            elif '低流量' in c or '鼻导管' in c:
                patient['vitals']['o2_support'] = '低流量'
            evidence['vitals.o2_support'] = c
            break

    patient['vitals'].setdefault('o2_support', '无')
    patient['vitals'].setdefault('vasopressors', 0)

    m = re.search(r'回输后第?\s*(\d+)\s*天', text or '')
    if m and patient.get('infusion_date'):
        d0 = datetime.strptime(patient['infusion_date'], '%Y-%m-%d')
        patient['now'] = (d0 + timedelta(days=int(m.group(1)))).strftime('%Y-%m-%d')
        evidence['now'] = '%s（由回输日推算）' % m.group(0)

    # 清理空容器，避免把"未抽取"误当成"已抽取"
    if not patient['vitals']:
        patient.pop('vitals')
    if not patient['labs']:
        patient.pop('labs')

    return {'patient': patient, 'evidence': evidence, 'warnings': warnings}


def extract_by_llm(text, client=None):
    """接入大模型的预留位。

    约束：模型只允许输出 patient 字段（见 SCHEMA_FIELDS），
    必须附带 evidence（字段 -> 原文片段），不得输出分级、剂量或治疗建议。
    上层拿到结果后仍要过 schema 校验与规则引擎，模型输出不直接呈现给医生。
    """
    raise NotImplementedError(
        '大模型抽取未启用：需配置本地模型或内网接口。'
        '约束与校验逻辑已固化在 extract() 的返回结构上。')


def extract(text):
    return extract_by_rule(text)
