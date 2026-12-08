# C3 hearyoutube-worker · Backlog

## Bugs
（暂无已知 bug｜none known）

## Gaps｜缺口
| ID | Gap | Severity | Notes |
|---|---|---|---|
| G-01 | 没有"工作机挂了"的外部告警（cron 死掉时任务一直排队） | 中 | 可选：用户页显示"最后心跳"；或接入 NAS 现有的邮件告警 |
| G-02 | 家庭网络切到 4G 备份时仍会下载（每个视频约 0.35 GB） | 中 | 可检测 ip-api `mobile:true` 后暂停（NAS netwatch 已有判断方法） |
| G-03 | QTS Python3 App 被停用或升级小版本时 venv 失效 | 中 | 重新运行 `deploy/install_nas.sh` |
| G-04 | 无标点的 ASR 段落只能按停顿切，语义边界不完美 | 低 | 未来接入免费 LLM 时可做标点恢复 |
| G-06 | 在 NAS 上 `translators:bing` 需要 Node.js（NAS 跑不了），`translators:alibaba` 返回空（2026-12-08 实测）；目前真正可用的只有 Google + 可选 LLM | 中 | 配上 LLM key（I-01）后基本不依赖 Google；也可以把这两个从默认链里去掉 |
| G-05 | 关键词翻译只翻译单词，不看上下文（多义词可能译偏） | 低 | 换 LLM 翻译器时一起改 |

## Ideas｜想法
| ID | Idea |
|---|---|
| I-01 | ✅ 已实现为 `llm.py::LlmLesson`（2026-12-08），等作者提供 key 后实测 |
| I-02 | 订阅频道：自动把 DOAC 新视频加入队列（需作者确认存储上限） |
