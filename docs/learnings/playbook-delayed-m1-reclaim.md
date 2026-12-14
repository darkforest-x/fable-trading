# M1 破起扫点后仍须跟踪周一区间收回

- **问题**　原生 1H 先破起扫点，收盘仍在周一区间外。此时结束跟踪会遗漏后续收回和回踩。
- **死胡同**　第一次同步检查就要求两个条件同时成立，会漏掉先破结构、后收回的情形。看过后续价格再补单也会破坏盲测。
- **有效路径**　区间外继续等待 1H 收回，期间照常检查扫针、中点与期限失效。收回的当根只更新状态，后续独立回踩才触发复核。
- **通用规则**　分别保留结构确认、区间收回、独立回踩的首次可见时间。失效后禁止恢复。区间外已形成整理的 M1-D 仍须按手册分组。
- **牵连**　[跟踪器](../../yoyo/research_workspace/playbook_follow.py)、[回归用例](../../tests/research_workspace/test_playbook_follow.py)、[原批次漏检](../../experiments/active/exp-playbook-track-okx5-10w-20261214-v1/late_reclaim_audit.json)、[后续独立样例](../../experiments/active/exp-playbook-track-okx5-10w-20261214-v2/week06/week06-002.prompt)。
