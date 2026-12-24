# -*- coding: utf-8 -*-
"""MM CAR-T 治疗智能体 · 可运行原型后端（仅用 Python 标准库）

启动：python app.py          # 默认 http://127.0.0.1:8123
说明：本原型用于演示"阶段判定 + 分级工具 + 证据检索"三段式流程，
      不依赖任何第三方库，默认不需要联网；阶段判定与分级均为确定性规则，
      抽取层可选接大模型（EXTRACTOR=llm），失败自动回退规则版。
"""

import json
import math
import os
import re
from datetime import datetime
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import urlparse

from extract import compare_extraction, extract, extractor_status

BASE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(BASE, 'data')

STAGES = [
    '筛选与采淋',
    '桥接与清淋',
    '细胞回输',
    '早期监测',
    '疗效随访',
    '长期随访',
]

# 各阶段应完成的核心事项（依据治疗路径整理，演示用精简版）
STAGE_TASKS = {
    '筛选与采淋': ['治疗可行性评估', '感染与免疫状态评估', '疾病基线评估', 'CAR-HEMATOTOX 评分', '核对采淋条件与用药洗脱期'],
    '桥接与清淋': ['必要时桥接治疗', '桥接后复评疾病与感染', '清淋前复评 CAR-HEMATOTOX', '识别活动性感染与未恢复毒性', '执行 FC 清淋方案'],
    '细胞回输': ['判断是否符合输注要求', '双人核对患者与细胞产品', '完成 ICE 与生命体征基线', '准备抗 IL-6 药物与急救设备', '监测输注反应'],
    '早期监测': ['血常规、肝肾功能、电解质', '凝血功能', 'CRP、铁蛋白、IL-6', 'ICE 及神经评估（D1—D14 每日）', 'CMV/EBV 病毒学监测', 'CAR 扩增检测'],
    '疗效随访': ['M 蛋白 / sFLC 及疗效评价', '骨髓与 MRD 检查', '按基线病灶复查影像', '评估免疫恢复与感染风险', '监测迟发神经异常'],
    '长期随访': ['每 6 个月随访至第 5 年', '持续疗效与安全性评估', '记录生存与后续治疗', '追踪迟发毒性、感染与第二肿瘤'],
}


def load_json(name):
    path = os.path.join(DATA, name)
    with open(path, encoding='utf-8') as f:
        return json.load(f)


def load_cases():
    return load_json('cases.json')


def parse_date(s):
    if not s:
        return None
    s = str(s).strip().replace('/', '-')
    for fmt in ('%Y-%m-%d', '%Y-%m-%d %H:%M'):
        try:
            return datetime.strptime(s, fmt)
        except ValueError:
            continue
    return None


def determine_stage(p):
    """依据实际发生的治疗事件优先、相对时间为辅判定阶段。"""
    apheresis = parse_date(p.get('apheresis_date'))
    ld_start = parse_date(p.get('ld_start'))
    infusion = parse_date(p.get('infusion_date'))
    now = parse_date(p.get('now')) or datetime.now()

    if infusion is None:
        if not apheresis:
            return '筛选与采淋', None, '尚未完成白细胞单采'
        if ld_start is None:
            return '桥接与清淋', None, '已完成单采，尚未开始清淋'
        return '桥接与清淋', None, '已开始清淋，尚未回输'
    dday = (now - infusion).days
    if dday < 0:
        return '细胞回输', dday, '尚未到实际回输日'
    if dday == 0:
        return '细胞回输', 0, '当日为实际回输日 D0'
    if 1 <= dday <= 28:
        return '早期监测', dday, '回输后 D1—W4 为早期监测期'
    if 29 <= dday <= 730:
        return '疗效随访', dday, 'M1 起进入计划疗效随访'
    return '长期随访', dday, '回输后 3—5 年为长期随访'


def grade_crs(v):
    """ASTCT 共识：按发热、低血压、低氧三要素分级。

    氧疗取值统一为 无 / 低流量 / 高流量 / 正压通气 四档：
    面罩、储氧面罩归低流量；无创或有创机械通气归正压通气，对应 4 级。
    """
    temp = v.get('temp')
    sbp = v.get('sbp')
    spo2 = v.get('spo2')
    o2 = (v.get('o2_support') or '').lower()
    vaso = int(v.get('vasopressors') or 0)
    fever = temp is not None and float(temp) >= 38.0
    positive_pressure = '正压' in o2 or '机械通气' in o2 or '无创' in o2
    low_flow = '低流量' in o2 or 'low' in o2 or '面罩' in o2
    hypoxia = low_flow or (spo2 is not None and float(spo2) < 90)
    hypotension = sbp is not None and float(sbp) < 90
    if vaso >= 2 or positive_pressure:
        hits = []
        if vaso >= 2:
            hits.append('低血压需≥2 种升压药')
        if positive_pressure:
            hits.append('需正压通气')
        return 4, '需要多种升压药或正压通气', hits
    if vaso == 1 or ('高流量' in o2 or 'high' in o2):
        return 3, '需要 1 种升压药或高流量氧疗', ['低血压需升压药' if vaso == 1 else '需高流量氧疗']
    if hypotension or hypoxia:
        r = []
        if hypotension:
            r.append('收缩压 <90 mmHg 且未用升压药')
        if hypoxia:
            r.append('需低流量氧疗或血氧 <90%')
        return 2, '低血压（无需升压药）或低氧（需低流量氧疗）', r
    if fever:
        return 1, '仅发热 ≥38.0 ℃，无低血压、无低氧', ['体温 %.1f ℃' % float(temp)]
    return 0, '无发热、无低血压、无低氧', []


def grade_icans(ice, unrousable=False, status_epilepticus=False):
    """ICANS：ICE 评分为主，意识与惊厥两项单独判定 4 级。

    ASTCT 中 4 级不由 ICE 分数决定：意识不能唤醒，或出现惊厥持续状态
    （需持续静脉抗癫痫治疗）即为 4 级，此时 ICE 可能因无法配合而未测。
    """
    if unrousable:
        return 4, '意识不能唤醒（ASTCT 4 级）', ['意识不能唤醒']
    if status_epilepticus:
        return 4, '惊厥持续状态（ASTCT 4 级）', ['惊厥持续状态']
    if ice is None:
        return None, '未提供 ICE 评分，无法分级', ['ICE 评分']
    ice = int(ice)
    if ice >= 10:
        return 0, 'ICE 10 分，无意识或书写异常', []
    if 7 <= ice <= 9:
        return 1, 'ICE 7—9 分', ['ICE %d 分' % ice]
    if 3 <= ice <= 6:
        return 2, 'ICE 3—6 分', ['ICE %d 分' % ice]
    return 3, 'ICE 0—2 分，需评估意识水平', ['ICE %d 分' % ice]


def detect_red_flags(p, crs, icans):
    flags = []
    if crs is not None and crs >= 1:
        flags.append('发热：需同步排查感染与 IEC-HS，不能仅凭 CRP、铁蛋白区分 CRS 与感染')
    if icans is not None and icans >= 4:
        flags.append('ICANS 4 级：需立即重症监护与神经专科处理，按癫痫持续状态准备用药')
    elif icans is not None and icans >= 1:
        flags.append('神经症状：30 分钟内复评 ICE，必要时请神经专科评估并考虑头颅影像')
    labs = p.get('labs') or {}
    if labs.get('anc') is not None and float(labs['anc']) < 0.5:
        flags.append('中性粒细胞缺乏：评估感染风险与 G-CSF 指征')
    if labs.get('plt') is not None and float(labs['plt']) < 50:
        flags.append('血小板 <50×10⁹/L：关注出血风险')
    return flags


def collect_missing(p):
    miss = []
    if not p.get('infusion_date'):
        miss.append('实际回输日 D0')
    if p.get('ice_score') is None:
        miss.append('ICE 评分')
    labs = p.get('labs') or {}
    for k, label in [('crp', 'CRP'), ('ferritin', '铁蛋白'), ('anc', '中性粒细胞绝对值')]:
        if labs.get(k) is None:
            miss.append(label)
    return miss


# ---- 证据检索：字二元 + TF-IDF 余弦（仅用标准库，无分词模型） ----
# 中文不依赖分词词典，按相邻两字切分；英文缩写与数值整体成词。
# 同义词先归一，避免“发烧/发热”被当成两个不相干的词。
SYNONYMS = (
    ('发烧', '发热'), ('高烧', '发热'), ('血压低', '低血压'),
    ('中性粒细胞减少', '中性粒细胞缺乏'), ('吸氧', '氧疗'), ('氧气', '氧疗'),
    ('神经系统', '神经'), ('神志', '意识'),
)
# 纯虚词组成的二元组不参与打分，避免“的级”“为 0”这类噪声词抬高分数。
STOP_CHARS = frozenset('的了在为是与及或和中等其该此则并按可无有都即对从以之而且但如若将已被把')
# 提问里的泛化词：任何条目都能匹配上，留着只会把无关片段顶进引用（如“阶段”命中 KB-S1-01）。
STOP_BIGRAMS = frozenset(['阶段', '哪些', '什么', '怎么', '如何', '当前', '目前', '进行',
                          '情况', '注意', '需要', '分别', '记录', '资料', '下一', '一步',
                          '该做', '要查', '还要', '可以'])
RUN_RE = re.compile(u'[\\u4e00-\\u9fa5]+|[0-9A-Za-z]+')


def tokenize(text):
    s = (text or '').lower()
    for a, b in SYNONYMS:
        s = s.replace(a, b)
    tokens = []
    for run in RUN_RE.findall(s):
        if not run[0].isascii():
            for i in range(len(run) - 1):
                bg = run[i:i + 2]
                if bg[0] in STOP_CHARS and bg[1] in STOP_CHARS:
                    continue
                if bg in STOP_BIGRAMS:
                    continue
                tokens.append(bg)
        elif len(run) > 1 or run.isdigit():
            tokens.append(run)
    return tokens


def _tf(tokens):
    tf = {}
    for t in tokens:
        tf[t] = tf.get(t, 0) + 1
    return tf


def _idf(n, df):
    """平滑 IDF：log((N+1)/(df+1)) + 1，语料未出现的词取 df=0（权重最高）。"""
    return math.log((n + 1.0) / (df + 1.0)) + 1.0


def _vector(tf, idf, n):
    """次线性 TF（1+log tf）乘 IDF，抑制长文档与重复词的影响。"""
    return dict((t, (1.0 + math.log(c)) * idf.get(t, _idf(n, 0)))
                for t, c in tf.items())


def _cosine(a, b):
    if not a or not b:
        return 0.0
    dot = sum(v * b.get(t, 0.0) for t, v in a.items())
    if not dot:
        return 0.0
    na = math.sqrt(sum(v * v for v in a.values()))
    nb = math.sqrt(sum(v * v for v in b.values()))
    return dot / (na * nb)


def retrieve(query, kb):
    """TF-IDF 余弦检索，返回带出处的片段。

    打分口径：文档向量由正文与标签拼接后按字二元切分得到，查询同样切分，
    取余弦相似度前 3 条。标注 always 的基础条目不参与打分，而是固定追加，
    这样既保证阴性判定基准不会因措辞不同被漏召回，也不会挤占实际召回位。
    """
    # always 条目由末尾统一追加，这里不参与排序，避免其宽泛标签长期占据第一名
    pool = [h for h in kb if not h.get('always')]
    n = len(pool) or 1
    doc_tf = [_tf(tokenize(h['text'] + ' ' + h.get('tags', ''))) for h in pool]
    df = {}
    for tf in doc_tf:
        for t in tf:
            df[t] = df.get(t, 0) + 1
    idf = dict((t, _idf(n, c)) for t, c in df.items())
    qvec = _vector(_tf(tokenize(query)), idf, n)

    scored = []
    for item, tf in zip(pool, doc_tf):
        sim = _cosine(qvec, _vector(tf, idf, n))
        if sim > 0:
            scored.append((sim, item.get('id') or '', item))
    scored.sort(key=lambda x: (-x[0], x[1]))

    hits = [s[2] for s in scored[:3]]
    seen = set(i.get('id') for i in hits)
    for item in kb:
        if item.get('always') and item.get('id') not in seen:
            hits.append(item)
            seen.add(item.get('id'))
    return hits[:4]


def analyze(payload):
    p = payload.get('patient') or {}
    question = payload.get('question') or ''
    stage, dday, reason = determine_stage(p)
    vitals = p.get('vitals') or {}
    crs, crs_reason, crs_hits = grade_crs(vitals)
    icans, icans_reason, icans_hits = grade_icans(
        p.get('ice_score'),
        unrousable=p.get('unrousable') is True,
        status_epilepticus=p.get('status_epilepticus') is True,
    )
    flags = detect_red_flags(p, crs, icans)
    missing = collect_missing(p)
    kb = load_json('kb.json')
    hits = retrieve(question + ' ' + stage + ' ' + ' '.join(flags), kb)
    tasks = STAGE_TASKS.get(stage, [])
    dday_text = '—' if dday is None else ('D%d' % dday if dday >= 0 else 'D%d' % dday)
    conclusion = build_conclusion(stage, dday, crs, icans, flags)
    return {
        'stage': stage,
        'dday': dday_text,
        'stage_reason': reason,
        'tasks': tasks,
        'grading': {
            'crs': {'grade': crs, 'reason': crs_reason, 'evidence': crs_hits},
            'icans': {'grade': icans, 'reason': icans_reason, 'evidence': icans_hits},
        },
        'flags': flags,
        'missing': missing,
        'conclusion': conclusion,
        'citations': [{'id': h['id'], 'source': h['source'], 'text': h['text']} for h in hits],
    }


def build_conclusion(stage, dday, crs, icans, flags):
    parts = ['当前处于%s阶段（%s）。' % (stage, 'D0' if dday == 0 else ('D%d' % dday if dday is not None else '阶段起点'))]
    if crs is not None:
        parts.append('按 ASTCT 标准，CRS 为 %d 级。' % crs)
    if icans is not None:
        parts.append('按 ICE 评分，ICANS 为 %d 级。' % icans)
    if flags:
        parts.append('需优先处理：%s。' % '；'.join(flags[:2]))
    parts.append('以上判断均基于已提供的资料，缺失项需补充后再复核。')
    return ''.join(parts)


def batch_eval():
    """对病例库逐例运行分析，与人工标注的期望结果比对。"""
    data = load_cases()
    rows = []
    for c in data['cases']:
        r = analyze({'patient': c.get('patient') or {}, 'question': c.get('question') or ''})
        e = c.get('expect') or {}
        crs = r['grading']['crs']['grade']
        icans = r['grading']['icans']['grade']
        stage_ok = r['stage'] == e.get('stage')
        crs_ok = crs == e.get('crs')
        icans_ok = icans == e.get('icans')
        rows.append({
            'id': c['id'],
            'name': c['name'],
            'expect': e,
            'got': {'stage': r['stage'], 'dday': r['dday'], 'crs': crs, 'icans': icans},
            'stage_ok': stage_ok,
            'crs_ok': crs_ok,
            'icans_ok': icans_ok,
            'passed': stage_ok and crs_ok and icans_ok,
        })
    total = len(rows)
    return {
        'rows': rows,
        'total': total,
        'passed': sum(1 for x in rows if x['passed']),
        'stage_ok': sum(1 for x in rows if x['stage_ok']),
        'crs_ok': sum(1 for x in rows if x['crs_ok']),
        'icans_ok': sum(1 for x in rows if x['icans_ok']),
    }


class Handler(BaseHTTPRequestHandler):
    def _send(self, code, obj, ctype='application/json; charset=utf-8'):
        body = obj if isinstance(obj, bytes) else json.dumps(obj, ensure_ascii=False).encode('utf-8')
        self.send_response(code)
        self.send_header('Content-Type', ctype)
        self.send_header('Content-Length', str(len(body)))
        self.send_header('Access-Control-Allow-Origin', '*')
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, fmt, *args):
        pass

    def do_GET(self):
        parsed = urlparse(self.path)
        path = parsed.path
        if path in ('/', '/index.html'):
            fp = os.path.join(BASE, 'frontend', 'index.html')
            with open(fp, 'rb') as f:
                self._send(200, f.read(), 'text/html; charset=utf-8')
        elif path in ('/legacy', '/index.legacy.html'):
            fp = os.path.join(BASE, 'frontend', 'index.legacy.html')
            with open(fp, 'rb') as f:
                self._send(200, f.read(), 'text/html; charset=utf-8')
        elif path == '/vendor/vue.global.prod.js':
            fp = os.path.join(BASE, 'frontend', 'vendor', 'vue.global.prod.js')
            with open(fp, 'rb') as f:
                self._send(200, f.read(), 'text/javascript; charset=utf-8')
        elif path == '/api/case':
            data = load_cases()
            cid = None
            for kv in (parsed.query or '').split('&'):
                if kv.startswith('id='):
                    cid = kv[3:]
            chosen = None
            for c in data['cases']:
                if c['id'] == cid:
                    chosen = c
                    break
            if chosen is None:
                for c in data['cases']:
                    if c['id'] == data.get('default'):
                        chosen = c
                        break
            if chosen is None:
                chosen = data['cases'][0]
            self._send(200, {'id': chosen['id'], 'name': chosen['name'],
                             'patient': chosen['patient'], 'question': chosen.get('question', ''),
                             'expect': chosen.get('expect')})
        elif path == '/api/cases':
            data = load_cases()
            self._send(200, {'default': data.get('default'),
                             'cases': [{'id': c['id'], 'name': c['name']} for c in data['cases']]})
        elif path == '/api/stages':
            self._send(200, {'stages': STAGES})
        elif path == '/api/extractor':
            self._send(200, extractor_status())
        else:
            self._send(404, {'error': 'not found'})

    def do_POST(self):
        path = urlparse(self.path).path
        length = int(self.headers.get('Content-Length') or 0)
        raw = self.rfile.read(length).decode('utf-8') if length else '{}'
        try:
            payload = json.loads(raw)
        except ValueError:
            payload = {}
        if path == '/api/analyze':
            self._send(200, analyze(payload))
        elif path == '/api/extract':
            text = payload.get('text') or ''
            result = extract(text, payload.get('mode'))
            patient = result['patient']
            result['missing'] = collect_missing(patient)
            self._send(200, result)
        elif path == '/api/extract/compare':
            self._send(200, compare_extraction(payload.get('text') or ''))
        elif path == '/api/batch':
            self._send(200, batch_eval())
        elif path == '/api/grade/crs':
            g, r, e = grade_crs(payload.get('vitals') or {})
            self._send(200, {'grade': g, 'reason': r, 'evidence': e})
        elif path == '/api/grade/icans':
            g, r, e = grade_icans(
                payload.get('ice_score'),
                unrousable=payload.get('unrousable') is True,
                status_epilepticus=payload.get('status_epilepticus') is True,
            )
            self._send(200, {'grade': g, 'reason': r, 'evidence': e})
        elif path == '/api/search':
            kb = load_json('kb.json')
            hits = retrieve(payload.get('q', ''), kb)
            self._send(200, {'hits': hits})
        else:
            self._send(404, {'error': 'not found'})


class Server(HTTPServer):
    """跳过 socket.getfqdn()，避免中文主机名下解码报错。"""

    def server_bind(self):
        import socketserver
        socketserver.TCPServer.server_bind(self)
        host, port = self.server_address[:2]
        self.server_name = host
        self.server_port = port


if __name__ == '__main__':
    port = int(os.environ.get('PORT', '8123'))
    print('MM CAR-T Agent demo: http://127.0.0.1:%d' % port)
    Server(('127.0.0.1', port), Handler).serve_forever()
