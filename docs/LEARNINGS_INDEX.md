# 查经验

从仓库根按账户名、实验 ID、文件名或关键词搜[笔记](learnings/)。

```sh
python3 -m yoyo.cli.learnings live-allin3 评分
python3 -m yoyo.cli.learnings --topics
python3 -m yoyo.cli.learnings --topic research future --limit 5
```

[检索工具](../yoyo/cli/learnings.py)只读本机笔记。所有关键词都须出现在文件名或正文中，忽略大小写。默认显示前 20 条，`--limit 0` 显示全部。主题由文件名和标题推断，可以重叠，找不到先去掉主题过滤。

[新笔记](../.agents/skills/extract-approach/SKILL.md)自动可查。历史证据不改写，执行以[现行规则](../AGENTS.md)为准。
