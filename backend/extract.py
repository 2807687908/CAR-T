# -*- coding: utf-8 -*-
"""抽取层：把自由文本病历转成结构化 patient 字段。

设计要点（答辩口径）：
- 抽取层只负责"文本 -> 字段"，不做任何临床判断；
- 每个抽出的字段都带回它在原文中的依据片段，便于医生核对；
- 抽不到就留空，交由规则层输出"缺失资料"，绝不用默认值补齐；
- 抽取层有规则版与大模型版两套实现，输出结构完全一致，
  上层 analyze() 与前端不需要区分。

两套实现由环境变量 EXTRACTOR 控制，默认走规则版（离线可跑）：
    EXTRACTOR=rule   规则版，默认值，不联网
    EXTRACTOR=llm    大模型版，需要配置 LLM_BASE_URL / LLM_MODEL

大模型版的三条约束：
- 只允许输出 patient 与 evidence 两个键，字段白名单外的一律丢弃；
- 模型失败、超时、返回非 JSON、字段越界时自动回退规则版，并标注回退原因；
- 模型不得输出 CRS/ICANS 分级、剂量、治疗建议，出现即丢弃并记入 warnings。
"""

import json
import os
import re
from datetime import datetime, timedelta
from urllib import request as urlrequest
from urllib.parse import urlparse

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
    ('vitals.hr', ('心率', 'HR'), r'(?:心率|HR)\s*[:：]?\s*(\d{2,3})'),
    ('vitals.spo2', ('血氧', 'SpO2'), r'(?:血氧|SpO2)\s*[:：]?\s*(\d{2,3})'),
    ('ice_score', ('ICE',), r'ICE\s*(?:评分)?\s*[:：]?\s*(\d{1,2})'),
    ('labs.wbc', ('白细胞', 'WBC'), r'(?:白细胞(?:计数)?|WBC)\s*[:：]?\s*(\d+(?:\.\d+)?)'),
    ('labs.anc', ('中性粒细胞', 'ANC'), r'(?:中性粒细胞(?:绝对值)?|ANC)\s*[:：]?\s*(\d+(?:\.\d+)?)'),
    ('labs.hb', ('血红蛋白', 'Hb', 'HGB'), r'(?:血红蛋白(?:浓度)?|Hb|HGB)\s*[:：]?\s*(\d+(?:\.\d+)?)'),
    ('labs.plt', ('血小板', 'PLT'), r'(?:血小板|PLT)\s*[:：]?\s*(\d+(?:\.\d+)?)'),
    ('labs.crp', ('CRP',), r'CRP\s*[:：]?\s*(\d+(?:\.\d+)?)'),
    ('labs.ferritin', ('铁蛋白',), r'铁蛋白\s*[:：]?\s*(\d+(?:\.\d+)?)'),
]

BP_RE = re.compile(r'(\d{2,3})\s*/\s*(\d{2,3})\s*mmHg')

# 人口学字段：性别优先取显式"性别：X"，其次取"患者男/女"，
# 用负向断言排除"男性/女性"，避免把"男性患者"这种描述误读成取值。
SEX_RE_EXPLICIT = re.compile(r'性别\s*[:：]?\s*([男女])')
SEX_RE_PREFIX = re.compile(r'(?:^|患者|病人)\s*([男女])(?![性别])')
AGE_RE = re.compile(r'(\d{1,3})\s*岁')

# 神经危重表现：ASTCT 中 ICANS 4 级只看这两项，与 ICE 分数无关
UNROUSABLE_KEYS = ('不能唤醒', '无法唤醒', '不可唤醒', '意识丧失', '呼之不应', '昏迷')
SEIZURE_KEYS = ('惊厥持续状态', '癫痫持续状态', '持续状态性惊厥', '持续抽搐')

# 升压药：按药名去重计数，"肾上腺素"在"去甲肾上腺素"命中后不再重复计
VASO_DRUGS = ('去甲肾上腺素', '血管加压素', '垂体后叶素', '间羟胺', '多巴胺', '肾上腺素')
VASO_MULTI_KEYS = ('多种升压药', '两种升压药', '2 种升压药', '两种及以上升压药')
# 否定表述先剥离，避免"未使用升压药"被读成阳性
NEG_VASO_RE = re.compile(r'(?:未|不|无需|不需|无)(?:使用|用|予)?(?:任何)?(?:升压药|血管活性药)')

# 相对治疗日表述：(锚点字段, 正则, 天数偏移, 依据里的起点名称)
# 回输后第 7 天 = 回输日 + 7；采淋后第 5 天 = 采淋日 + 5；
# 清淋第 3 天按清淋开始当天算第 1 天，即 +2，与上面两种口径相差一天。
REL_DAY_RULES = [
    ('infusion_date', re.compile(r'回输后第?\s*(\d+)\s*天'), 0, '回输日'),
    ('apheresis_date', re.compile(r'(?:采淋|单采|采集)后第?\s*(\d+)\s*天'), 0, '采淋日'),
    ('ld_start', re.compile(r'清淋第?\s*(\d+)\s*天'), -1, '清淋开始日'),
]

# ---- 大模型输出的字段白名单 ----
PATIENT_KEYS = ('name', 'sex', 'age', 'diagnosis', 'apheresis_date', 'ld_start',
                'infusion_date', 'now', 'ice_score', 'bridging', 'notes',
                'unrousable', 'status_epilepticus', 'vitals', 'labs')
DATE_KEYS = ('apheresis_date', 'ld_start', 'infusion_date', 'now')
# 布尔字段：只有"是"才算真，其余一律视为未记录，避免把否定描述读成阳性
BOOL_KEYS = ('unrousable', 'status_epilepticus')
VITALS_KEYS = ('temp', 'hr', 'sbp', 'dbp', 'spo2', 'o2_support', 'vasopressors')
LABS_KEYS = ('wbc', 'anc', 'hb', 'plt', 'crp', 'ferritin', 'il6', 'alt', 'ast', 'creat')
INT_RANGE = {'age': (0, 120), 'ice_score': (0, 10)}
# 氧疗四档：面罩类归低流量、机械通气归正压通气，判定层只认这四个值
O2_VALUES = ('无', '低流量', '高流量', '正压通气')
# 模型越界输出：出现即丢弃，不进入 patient
FORBIDDEN_KEYS = ('crs', 'icans', 'grade', 'grading', 'dose', 'dosage',
                  'advice', 'recommendation', 'treatment', 'conclusion')

SYSTEM_PROMPT = (
    '你是病历信息抽取器，只把文本转成结构化字段，不做任何医学判断。\n'
    '严格输出一个 JSON 对象，不要输出解释、不要用 Markdown 代码块。\n'
    '顶层只能有两个键：patient 与 evidence。\n'
    'patient 允许的键：name, sex, age, diagnosis, apheresis_date, ld_start, '
    'infusion_date, now, ice_score, unrousable, status_epilepticus, '
    'vitals, labs, bridging, notes。\n'
    'vitals 允许的键：temp, hr, sbp, dbp, spo2, o2_support, vasopressors。\n'
    'labs 允许的键：wbc, anc, hb, plt, crp, ferritin, il6, alt, ast, creat。\n'
    '日期统一 YYYY-MM-DD；数值不要带单位；o2_support 只能取 无 / 低流量 / 高流量 / 正压通气。\n'
    'unrousable 表示意识不能唤醒，status_epilepticus 表示惊厥持续状态，二者只在原文明确描述时给 true。\n'
    '原文没有的字段直接省略，不要推测、不要用默认值补齐。\n'
    'evidence 是 字段名 -> 该字段所在原文片段 的映射，每个抽出的字段都必须有。\n'
    '禁止输出 CRS/ICANS 分级、剂量、治疗建议或诊断结论。'
)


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


def _derive_now(patient, text):
    """now 缺失时用原文的相对天数从对应治疗日推算，返回依据片段；算不出返回 None。

    模型常把"回输后第 7 天"直接当 now 返回，日期校验会丢弃它。
    now 一空上层就退回系统当天日期，治疗日与阶段判定随之出错，
    所以必须在这里补上，并在依据里注明是推算值。
    三个起点的口径不同：回输后、采淋后按 +N；清淋第 N 天按 +N-1。
    """
    if patient.get('now'):
        return None
    for field, rx, offset, label in REL_DAY_RULES:
        if not patient.get(field):
            continue
        m = rx.search(text or '')
        if not m:
            continue
        try:
            d0 = datetime.strptime(patient[field], '%Y-%m-%d')
        except ValueError:
            continue
        days = int(m.group(1)) + offset
        if days < 0:
            continue
        patient['now'] = (d0 + timedelta(days=days)).strftime('%Y-%m-%d')
        return '%s（由%s推算）' % (m.group(0), label)
    return None


def _o2_value(clause):
    """把一句氧疗描述归到四档取值；识别不出返回 None。

    判定顺序有讲究：先看正压通气，再看高流量，最后才是面罩类低流量，
    否则"无创通气"会因为含"通气"被归错档。
    """
    if any(k in clause for k in ('正压通气', '机械通气', '无创通气', '有创通气', '气管插管')):
        return '正压通气'
    if '高流量' in clause:
        return '高流量'
    if any(k in clause for k in ('低流量', '鼻导管', '面罩', '储氧')):
        return '低流量'
    if any(k in clause for k in ('未吸氧', '不吸氧', '无吸氧', '未予吸氧', '鼻导管未用')):
        return '无'
    return None


def _count_vasopressors(text):
    """按药名去重计数，返回 (种数, 依据片段)；未提及时为 0。

    先剥掉"未使用升压药"这类否定表述，否则"升压药"三个字会被当成阳性。
    """
    rest = NEG_VASO_RE.sub('', text or '')
    if any(k in rest for k in VASO_MULTI_KEYS):
        return 2, '多种升压药'
    n = 0
    for name in VASO_DRUGS:
        if name in rest:
            n += 1
            rest = rest.replace(name, '')
    if n:
        return min(n, 2), None
    if '升压药' in rest or '血管活性药' in rest:
        return 1, '升压药'
    return 0, None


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

    m = SEX_RE_EXPLICIT.search(text or '') or SEX_RE_PREFIX.search(text or '')
    if m:
        patient['sex'] = m.group(1)
        evidence['sex'] = m.group(0).strip()

    m = AGE_RE.search(text or '')
    if m and 0 <= int(m.group(1)) <= 120:
        patient['age'] = int(m.group(1))
        evidence['age'] = m.group(0).strip()

    for c in clauses:
        if '吸氧' in c or '氧疗' in c or '通气' in c:
            value = _o2_value(c)
            if value:
                patient['vitals']['o2_support'] = value
                evidence['vitals.o2_support'] = c
                break

    vaso_n, vaso_hit = _count_vasopressors(text)
    patient['vitals']['vasopressors'] = vaso_n
    if vaso_hit:
        evidence['vitals.vasopressors'] = vaso_hit
    elif vaso_n:
        for c in clauses:
            if any(d in c for d in VASO_DRUGS):
                evidence['vitals.vasopressors'] = c
                break

    for c in clauses:
        if any(k in c for k in UNROUSABLE_KEYS):
            patient['unrousable'] = True
            evidence['unrousable'] = c
            break

    for c in clauses:
        if any(k in c for k in SEIZURE_KEYS):
            patient['status_epilepticus'] = True
            evidence['status_epilepticus'] = c
            break

    patient['vitals'].setdefault('o2_support', '无')

    now_evidence = _derive_now(patient, text)
    if now_evidence:
        evidence['now'] = now_evidence

    # 清理空容器，避免把"未抽取"误当成"已抽取"
    if not patient['vitals']:
        patient.pop('vitals')
    if not patient['labs']:
        patient.pop('labs')

    return {'patient': patient, 'evidence': evidence, 'warnings': warnings}


# ---------------- 大模型抽取 ----------------

def llm_config():
    """从环境变量读取模型配置；base_url 与 model 都给了才算配置完整。"""
    base = (os.environ.get('LLM_BASE_URL') or '').strip()
    model = (os.environ.get('LLM_MODEL') or '').strip()
    key = (os.environ.get('LLM_API_KEY') or '').strip()
    try:
        timeout = float(os.environ.get('LLM_TIMEOUT') or 20)
    except ValueError:
        timeout = 20.0
    return {'base_url': base, 'model': model, 'api_key': key,
            'timeout': timeout, 'ready': bool(base and model)}


def current_mode():
    mode = (os.environ.get('EXTRACTOR') or 'rule').strip().lower()
    return mode if mode in ('rule', 'llm') else 'rule'


def extractor_status():
    """给前端用：当前抽取方式与是否具备调用条件，不含密钥。"""
    cfg = llm_config()
    return {'mode': current_mode(), 'llm_ready': cfg['ready'],
            'model': cfg['model'] or None, 'base_url': cfg['base_url'] or None}


def _chat_url(base_url):
    """兼容各家路径差异：只给主机端口时补 /v1，其余只在末尾补 /chat/completions。

    http://127.0.0.1:11434                 -> /v1/chat/completions（Ollama 的兼容层）
    https://api.deepseek.com               -> /v1/chat/completions
    https://dashscope.aliyuncs.com/compatible-mode/v1 -> /chat/completions（通义）
    https://open.bigmodel.cn/api/paas/v4   -> /chat/completions（智谱）
    """
    url = base_url.rstrip('/')
    if url.endswith('/chat/completions'):
        return url
    if urlparse(url).path in ('', '/'):
        url += '/v1'
    return url + '/chat/completions'


def chat(system, user, temperature=0):
    """通用的 OpenAI 兼容对话调用，抽取层与对照实验共用。"""
    cfg = llm_config()
    if not cfg['ready']:
        raise RuntimeError('未配置 LLM_BASE_URL / LLM_MODEL')
    body = json.dumps({
        'model': cfg['model'],
        'messages': [{'role': 'system', 'content': system},
                     {'role': 'user', 'content': user}],
        'temperature': temperature,
        'stream': False,
    }).encode('utf-8')
    req = urlrequest.Request(_chat_url(cfg['base_url']), data=body, method='POST')
    req.add_header('Content-Type', 'application/json')
    if cfg['api_key']:
        req.add_header('Authorization', 'Bearer %s' % cfg['api_key'])
    with urlrequest.urlopen(req, timeout=cfg['timeout']) as resp:
        data = json.loads(resp.read().decode('utf-8', 'replace'))
    return data['choices'][0]['message']['content']


def extract_by_llm(text):
    """调用 OpenAI 兼容接口抽取；任何异常都由 extract() 统一处理。"""
    content = chat(SYSTEM_PROMPT, '病历文本：\n' + (text or ''))
    patient, evidence, warnings = validate_llm_output(_loads_json(content), text)
    return {'patient': patient, 'evidence': evidence, 'warnings': warnings,
            'extractor': 'llm', 'model': llm_config()['model'],
            'fallback': False, 'fallback_reason': None}


def _loads_json(content):
    """模型常把 JSON 包在 ``` 里，这里剥掉围栏再取最外层对象。"""
    s = (content or '').strip()
    if s.startswith('```'):
        s = re.sub(r'^```[a-zA-Z]*\s*', '', s)
        s = re.sub(r'\s*```$', '', s)
    i, j = s.find('{'), s.rfind('}')
    if i < 0 or j <= i:
        raise ValueError('返回内容中没有 JSON 对象')
    return json.loads(s[i:j + 1])


def _to_number(v):
    if isinstance(v, bool):
        raise ValueError('布尔值')
    if isinstance(v, (int, float)):
        return float(v)
    if isinstance(v, str):
        m = re.search(r'-?\d+(?:\.\d+)?', v)
        if m:
            return float(m.group(0))
    raise ValueError('非数值')


def _to_date(v):
    m = DATE_RE.search(str(v) or '')
    if not m:
        raise ValueError('非日期')
    y, mo, d = int(m.group(1)), int(m.group(2)), int(m.group(3))
    datetime(y, mo, d)  # 非法日期（如 2 月 30 日）在此抛错
    return '%04d-%02d-%02d' % (y, mo, d)


def _clean_numbers(raw, allowed, prefix, warnings):
    if not isinstance(raw, dict):
        warnings.append('模型给出的 %s 不是对象，已丢弃' % prefix)
        return {}
    out = {}
    for k, v in raw.items():
        if k not in allowed:
            warnings.append('%s.%s 不在允许字段内，已丢弃' % (prefix, k))
            continue
        if k == 'o2_support':
            s = str(v).strip().lower()
            if any(x in s for x in ('正压', '机械通气', '无创', '有创', '插管')):
                out[k] = '正压通气'
            elif '高流量' in s or 'high' in s:
                out[k] = '高流量'
            elif ('低流量' in s or '鼻导管' in s or '面罩' in s or 'low' in s):
                out[k] = '低流量'
            elif '无' in s or not s:
                out[k] = '无'
            else:
                warnings.append('%s.o2_support 取值无法识别（%r），已丢弃' % (prefix, v))
            continue
        try:
            num = _to_number(v)
        except ValueError:
            warnings.append('%s.%s 不是数值（%r），已丢弃' % (prefix, k, v))
            continue
        out[k] = int(num) if num == int(num) else num
    return out


def validate_llm_output(obj, text=''):
    """校验模型输出，只保留白名单字段。

    text 用于在 now 缺失时按相对天数补算，避免上层退回系统当天日期。
    返回 (patient, evidence, warnings)；结构不合法时抛 ValueError，
    由 extract() 捕获并回退规则版。
    """
    if not isinstance(obj, dict):
        raise ValueError('顶层不是 JSON 对象')
    if not isinstance(obj.get('patient'), dict):
        raise ValueError('缺少 patient 对象')
    raw_evidence = obj.get('evidence') or {}
    if not isinstance(raw_evidence, dict):
        raise ValueError('evidence 不是对象')

    warnings = []
    patient = {}
    bad_now = None
    for k, v in obj['patient'].items():
        if k in FORBIDDEN_KEYS:
            warnings.append('模型输出含越界字段 %s（分级/建议类），已丢弃' % k)
            continue
        if k not in PATIENT_KEYS:
            warnings.append('字段 %s 不在白名单内，已丢弃' % k)
            continue
        if k == 'vitals':
            cleaned = _clean_numbers(v, VITALS_KEYS, 'vitals', warnings)
            if cleaned:
                patient['vitals'] = cleaned
        elif k == 'labs':
            cleaned = _clean_numbers(v, LABS_KEYS, 'labs', warnings)
            if cleaned:
                patient['labs'] = cleaned
        elif k in DATE_KEYS:
            try:
                patient[k] = _to_date(v)
            except ValueError:
                if k == 'now':
                    bad_now = v  # 多为"回输后第 7 天"，留给下面的补算处理
                else:
                    warnings.append('%s 不是合法日期（%r），已丢弃' % (k, v))
        elif k in BOOL_KEYS:
            # 只在明确为真时落字段：写 False 与"未记录"在判定上等价，
            # 但会让"仅模型"多出无信息量的差异，故一律不写。
            s = 'true' if v is True else str(v).strip().lower()
            if s in ('true', '1', '是', 'yes', 'y', '有'):
                patient[k] = True
            elif s in ('false', '0', '否', 'no', 'n', '无', ''):
                continue
            else:
                warnings.append('%s 不是布尔值（%r），已丢弃' % (k, v))
        elif k in INT_RANGE:
            lo, hi = INT_RANGE[k]
            try:
                num = int(_to_number(v))
            except ValueError:
                warnings.append('%s 不是数值（%r），已丢弃' % (k, v))
                continue
            if lo <= num <= hi:
                patient[k] = num
            else:
                warnings.append('%s 超出合理范围（%r），已丢弃' % (k, v))
        else:
            patient[k] = str(v).strip()

    derived_now = _derive_now(patient, text)
    if not patient.get('now') and patient.get('infusion_date'):
        if bad_now is not None:
            warnings.append('当前日期 %r 无法解析，也无法由相对天数推算，分析时将按系统当天日期计算治疗日'
                            % (bad_now,))
        else:
            warnings.append('未给出当前日期，且无法由相对天数推算，分析时将按系统当天日期计算治疗日')

    evidence = {}
    for k, v in raw_evidence.items():
        if k.split('.')[0] in patient and str(v).strip():
            evidence[k] = str(v).strip()
    if derived_now:
        evidence['now'] = derived_now
    dropped = sum(1 for k, v in raw_evidence.items()
                  if not (k.split('.')[0] in patient and str(v).strip()))
    if dropped > 0:
        warnings.append('有 %d 条依据没有对应字段，已丢弃' % dropped)

    if not patient:
        warnings.append('模型未抽出任何可用字段')
    return patient, evidence, warnings


def extract_by_llm(text):
    """调用 OpenAI 兼容接口抽取；任何异常都由 extract() 统一处理。"""
    content = chat(SYSTEM_PROMPT, '病历文本：\n' + (text or ''))
    patient, evidence, warnings = validate_llm_output(_loads_json(content), text)
    return {'patient': patient, 'evidence': evidence, 'warnings': warnings,
            'extractor': 'llm', 'model': llm_config()['model'],
            'fallback': False, 'fallback_reason': None}


def _rule_result(text, fallback_reason=None):
    result = extract_by_rule(text)
    result['extractor'] = 'rule'
    result['fallback'] = fallback_reason is not None
    result['fallback_reason'] = fallback_reason
    return result


def extract(text, mode=None):
    """抽取入口：mode 为空时取环境变量 EXTRACTOR，大模型不可用时回退规则版。

    mode 由前端按次传入，便于同一进程内来回切换；
    环境变量只决定默认选中项，不限制运行时的选择。
    """
    mode = (mode or '').strip().lower()
    if mode not in ('rule', 'llm'):
        mode = current_mode()
    if mode != 'llm':
        return _rule_result(text)
    cfg = llm_config()
    if not cfg['ready']:
        return _rule_result(text, '未配置 LLM_BASE_URL / LLM_MODEL，已按离线规则运行')
    try:
        return extract_by_llm(text)
    except Exception as e:  # 演示场景下任何失败都不应让页面挂掉
        reason = '%s: %s' % (type(e).__name__, e)
        return _rule_result(text, '大模型抽取失败，已自动回退（%s）' % reason[:120])


# ---------------- 双路抽取对比 ----------------

# 表格展示顺序，未列出的字段按字母序追加
COMPARE_ORDER = [
    'apheresis_date', 'ld_start', 'infusion_date', 'now',
    'sex', 'age', 'diagnosis', 'ice_score',
    'vitals.temp', 'vitals.hr', 'vitals.sbp', 'vitals.dbp',
    'vitals.spo2', 'vitals.o2_support', 'vitals.vasopressors',
    'labs.wbc', 'labs.anc', 'labs.hb', 'labs.plt',
    'labs.crp', 'labs.ferritin', 'labs.il6',
]


def flatten_fields(patient):
    """把嵌套的 patient 打平成 字段路径 -> 值，便于逐字段比对。"""
    out = {}
    for k, v in (patient or {}).items():
        if isinstance(v, dict):
            for sub, sv in v.items():
                out['%s.%s' % (k, sub)] = sv
        else:
            out[k] = v
    return out


def _same(a, b):
    if isinstance(a, (int, float)) and isinstance(b, (int, float)):
        return abs(float(a) - float(b)) < 1e-9
    if isinstance(a, str) and isinstance(b, str):
        return a.strip() == b.strip()
    return a == b


# 规则版会给升压药补默认 0，模型版原文没写就留空；0 与"未提"临床等价
IMPLICIT_ZERO = ('vitals.vasopressors',)


def diff_fields(rule_patient, llm_patient):
    """逐字段比对两版抽取结果，返回差异行与统计。"""
    a = flatten_fields(rule_patient)
    b = flatten_fields(llm_patient)
    paths = [p for p in COMPARE_ORDER if p in a or p in b]
    paths += sorted(p for p in set(a) | set(b) if p not in COMPARE_ORDER)

    rows = []
    for p in paths:
        in_a, in_b = p in a, p in b
        if in_a and in_b:
            status = '一致' if _same(a[p], b[p]) else '冲突'
        elif p in IMPLICIT_ZERO and not (a.get(p) or b.get(p)):
            status = '一致'
        elif in_a:
            status = '仅规则'
        else:
            status = '仅模型'
        rows.append({'field': p, 'rule': a.get(p), 'llm': b.get(p), 'status': status})

    summary = {'total': len(rows)}
    for s in ('一致', '冲突', '仅规则', '仅模型'):
        summary[s] = sum(1 for r in rows if r['status'] == s)
    return rows, summary


def compare_extraction(text):
    """同一段文本分别走规则版与大模型版，返回两侧结果与逐字段差异。"""
    rule = extract(text, 'rule')
    llm = extract(text, 'llm')
    available = not llm.get('fallback')

    if available:
        rows, summary = diff_fields(rule['patient'], llm['patient'])
    else:
        rows = []
        summary = {'total': 0, '一致': 0, '冲突': 0, '仅规则': 0, '仅模型': 0}

    return {
        'text': text,
        'rule': {'patient': rule['patient'], 'evidence': rule['evidence'],
                 'warnings': rule['warnings']},
        'llm': {'patient': llm['patient'], 'evidence': llm['evidence'],
                'warnings': llm['warnings'], 'model': llm.get('model')},
        'llm_available': available,
        'llm_reason': llm.get('fallback_reason'),
        'rows': rows,
        'summary': summary,
    }
