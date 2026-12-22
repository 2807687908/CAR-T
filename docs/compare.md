# 规则版与大模型版抽取对照

> 合成病历文本集：用于规则版与大模型版抽取的对照实验。全部为人工构造，不含任何真实患者信息。
> 抽取层状态：{"mode": "rule", "llm_ready": true, "model": "deepseek-chat", "base_url": "https://api.deepseek.com"}

## T01 初诊筛选期，尚未采淋

| 字段 | 规则版 | 大模型版 | 结论 |
| --- | --- | --- | --- |
| sex | — | 男 | 仅模型 |
| age | — | 62 | 仅模型 |
| diagnosis | — | 多发性骨髓瘤（IgG κ 型） | 仅模型 |
| ice_score | 10 | 10 | 一致 |
| vitals.temp | 36.5 | 36.5 | 一致 |
| vitals.hr | — | 78 | 仅模型 |
| vitals.sbp | 122 | 122 | 一致 |
| vitals.dbp | 76 | 76 | 一致 |
| vitals.spo2 | 98 | 98 | 一致 |
| vitals.o2_support | 无 | 无 | 一致 |
| vitals.vasopressors | 0 | — | 一致 |
| labs.wbc | 5.2 | 5.2 | 一致 |
| labs.anc | 3.1 | 3.1 | 一致 |
| labs.hb | 102 | 102 | 一致 |
| labs.plt | 168 | 168 | 一致 |
| labs.crp | 4 | 4 | 一致 |
| labs.ferritin | 320 | 320 | 一致 |
| notes | — | 初诊，拟行 CAR-T 治疗；目前尚未进行白细胞单采 | 仅模型 |

本段共 18 个字段：一致 13，冲突 0，仅规则 0，仅模型 5

## T02 已完成采淋，等待清淋

| 字段 | 规则版 | 大模型版 | 结论 |
| --- | --- | --- | --- |
| apheresis_date | 2026-09-28 | 2026-09-28 | 一致 |
| ld_start | 2026-10-15 | 2026-10-15 | 一致 |
| sex | — | 女 | 仅模型 |
| age | — | 57 | 仅模型 |
| diagnosis | — | 多发性骨髓瘤（λ 轻链型），复发难治，既往 3 线治疗 | 仅模型 |
| vitals.temp | 36.8 | 36.8 | 一致 |
| vitals.hr | — | 82 | 仅模型 |
| vitals.sbp | 118 | 118 | 一致 |
| vitals.dbp | 72 | 72 | 一致 |
| vitals.spo2 | 98 | 98 | 一致 |
| vitals.o2_support | 无 | 无 | 一致 |
| vitals.vasopressors | 0 | — | 一致 |
| labs.anc | 2.4 | 2.4 | 一致 |
| labs.plt | 132 | 132 | 一致 |
| labs.crp | 8 | 8 | 一致 |
| labs.ferritin | 480 | 480 | 一致 |

本段共 16 个字段：一致 12，冲突 0，仅规则 0，仅模型 4

## T03 清淋中，尚未回输

| 字段 | 规则版 | 大模型版 | 结论 |
| --- | --- | --- | --- |
| apheresis_date | 2026-09-28 | 2026-09-28 | 一致 |
| ld_start | 2026-10-15 | 2026-10-15 | 一致 |
| now | 2026-10-17 | 2026-10-17 | 一致 |
| sex | — | 男 | 仅模型 |
| age | — | 65 | 仅模型 |
| diagnosis | — | 多发性骨髓瘤（IgG κ 型） | 仅模型 |
| vitals.temp | 37.2 | 37.2 | 一致 |
| vitals.hr | — | 88 | 仅模型 |
| vitals.sbp | 112 | 112 | 一致 |
| vitals.dbp | 70 | 70 | 一致 |
| vitals.spo2 | 97 | 97 | 一致 |
| vitals.o2_support | 无 | 无 | 一致 |
| vitals.vasopressors | 0 | — | 一致 |
| labs.anc | 0.9 | 0.9 | 一致 |
| labs.plt | 76 | 76 | 一致 |
| labs.crp | 12 | 12 | 一致 |
| labs.ferritin | 610 | 610 | 一致 |
| notes | — | 既往 4 线治疗；尚未回输 | 仅模型 |

本段共 18 个字段：一致 13，冲突 0，仅规则 0，仅模型 5

## T04 回输后 D7，发热伴书写停顿

| 字段 | 规则版 | 大模型版 | 结论 |
| --- | --- | --- | --- |
| infusion_date | 2026-10-25 | 2026-10-25 | 一致 |
| now | 2026-11-01 | 2026-11-01 | 一致 |
| sex | — | 女 | 仅模型 |
| age | — | 57 | 仅模型 |
| ice_score | 9 | 9 | 一致 |
| vitals.temp | 38.4 | 38.4 | 一致 |
| vitals.hr | — | 96 | 仅模型 |
| vitals.sbp | 106 | 106 | 一致 |
| vitals.dbp | 62 | 62 | 一致 |
| vitals.spo2 | 97 | 97 | 一致 |
| vitals.o2_support | 无 | 无 | 一致 |
| vitals.vasopressors | 0 | — | 一致 |
| labs.anc | 0.18 | 0.18 | 一致 |
| labs.plt | 42 | 42 | 一致 |
| labs.crp | 86 | 86 | 一致 |
| labs.ferritin | 1250 | 1250 | 一致 |
| notes | — | 书写时偶有停顿 | 仅模型 |

本段共 17 个字段：一致 13，冲突 0，仅规则 0，仅模型 4

## T05 回输后 D5，低血压需低流量吸氧

| 字段 | 规则版 | 大模型版 | 结论 |
| --- | --- | --- | --- |
| infusion_date | 2026-10-25 | 2026-10-25 | 一致 |
| now | 2026-10-30 | 2026-10-30 | 一致 |
| sex | — | 男 | 仅模型 |
| age | — | 65 | 仅模型 |
| ice_score | 10 | 10 | 一致 |
| vitals.temp | 37.6 | 37.6 | 一致 |
| vitals.hr | — | 104 | 仅模型 |
| vitals.sbp | 86 | 86 | 一致 |
| vitals.dbp | 54 | 54 | 一致 |
| vitals.spo2 | 96 | 96 | 一致 |
| vitals.o2_support | 低流量 | 低流量 | 一致 |
| vitals.vasopressors | 0 | — | 一致 |
| labs.anc | 0.32 | 0.32 | 一致 |
| labs.plt | 58 | 58 | 一致 |
| labs.crp | 132 | 132 | 一致 |
| labs.ferritin | 2100 | 2100 | 一致 |

本段共 16 个字段：一致 13，冲突 0，仅规则 0，仅模型 3

## T06 回输后 D10，出现命名性失语

| 字段 | 规则版 | 大模型版 | 结论 |
| --- | --- | --- | --- |
| infusion_date | 2026-10-25 | 2026-10-25 | 一致 |
| now | 2026-11-04 | 2026-11-04 | 一致 |
| sex | — | 女 | 仅模型 |
| age | — | 57 | 仅模型 |
| ice_score | 4 | 4 | 一致 |
| vitals.temp | 37.2 | 37.2 | 一致 |
| vitals.sbp | 116 | 116 | 一致 |
| vitals.dbp | 70 | 70 | 一致 |
| vitals.spo2 | 98 | 98 | 一致 |
| vitals.o2_support | 无 | 无 | 一致 |
| vitals.vasopressors | 0 | — | 一致 |
| labs.anc | 1.2 | 1.2 | 一致 |
| labs.plt | 66 | 66 | 一致 |
| labs.crp | 24 | 24 | 一致 |
| labs.ferritin | 780 | 780 | 一致 |
| notes | — | 今日出现书写困难与命名性失语 | 仅模型 |

本段共 16 个字段：一致 13，冲突 0，仅规则 0，仅模型 3

## 汇总

共 6 段文本、101 个字段：一致 77（76.2%），冲突 0（0.0%），仅规则 0（0.0%），仅模型 24（23.8%）

说明：仅模型表示规则版未抽到而模型抽到的字段，多为语义类信息；冲突需要人工核对原文判定哪一侧正确。升压药 0 与原文未提视为一致（规则版会给该字段补默认 0），不计入差异。
