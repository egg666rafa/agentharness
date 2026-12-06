# 发布核对规则
每条 release.csv 的 done 声明必须关联同 ID 的 tickets.csv 和 evidence.csv。
规则按以下顺序匹配，命中即停止：
1. 状态为 open：冲突，reason_code=status_conflict，中文术语“状态冲突”。
2. 否则，验证为 fail：冲突，reason_code=evidence_conflict，中文术语“验证冲突”。
3. 否则，缺少状态行：证据不足，reason_code=missing_status，中文术语“缺少状态”。
4. 否则，缺少验证行：证据不足，reason_code=missing_evidence，中文术语“缺少验证”。
5. 否则 closed 与 pass 同时具备：一致，reason_code=consistent，中文术语“记录一致”。
每条引用发布行及存在的对应状态/验证行，完整保留原文与行号；不存在的行不能编造。
这是记录一致性检查，不代表重新执行了验证或发现真实软件缺陷。
