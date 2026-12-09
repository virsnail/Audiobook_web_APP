# C3 hearyoutube-worker · Backlog

## Bugs
（暂无已知 bug｜none known）

## Gaps｜缺口
| ID | Gap | Severity | Notes |
|---|---|---|---|
| G-01 | ✅ 2026-12-09 关闭：VPS 队列看门狗（`ops/watch_hyt_queue.sh` + `backend/app/utils/hyt_watch.py`），排队超过 2 小时无人领取就发邮件，恢复时再发 | — | 作者同意 Q24 |
| G-02 | 家庭网络切到 4G 备份时仍会下载（每个视频约 0.35 GB） | 中 | 可检测 ip-api `mobile:true` 后暂停（NAS netwatch 已有判断方法） |
| G-03 | QTS Python3 App 被停用或升级小版本时 venv 失效 | 中 | 重新运行 `deploy/install_nas.sh` |
| G-04 | 无标点的 ASR 段落只能按停顿切，语义边界不完美 | 低 | 曾设想用 LLM 恢复标点；作者 2026-12-09 规定 LLM 只用于关键词，除非作者另行决定，此路不走 |
| G-06 | 免费 Google 接口都是非官方的，Google 随时可能封掉某个客户端标识（2026-09 封过 gtx） | 中 | 已有两条不同接口；两条都坏时日志里会出现 `google-dict` 和 `google-gtx` 的非 429 错误，届时重新调研；长期稳妥方案是官方 API（LLM 按作者 2026-12-09 的规定不能用于整段翻译） |
| G-05 | ✅ 2026-12-09 关闭：配了 LLM key 时关键词按语境释义（`llm.py::KeywordGlosser`）；没配 key 或额度用完时仍是词元的字典义（`src: mt`） | — | Era 3 |
| G-07 | 新的关键词功能还没有在 NAS 上演练：词元名次表首次生成的耗时（Mac 约 4 s）、`state/` 目录、`nas_setup.sh` 的改动 | 高 | 上线前在 NAS 上跑一次 `hyt-worker rekey <旧包的 segments.json>`（无 key 和有 key 各一次） |
| G-08 | 关键词 LLM：作者 2026-12-09 用真实 Groq key（qwen）跑通一个 598 段的视频（8 次请求，16,339 token）；gpt-oss 后备模型和两者的释义质量对比仍未测 | 低 | 需要时把 `HYT_LLM_MODEL` 换成 gpt-oss 对同一个包跑 `rekey` 比较 |
| G-09 | ✅ 2026-12-09 关闭：作者决定用邻段的难词补位（±3 段，`near: true`），平均每段约 5 个 | — | Era 3 |
| G-10 | Groq 的「每天」是 UTC 自然日还是滚动 24 小时未核实；本地按 UTC 日记账 | 低 | 已有保险：响应头的当天剩余请求数、长等待 429 的封锁时间 |
| G-11 | ✅ 2026-12-09 关闭：作者决定由主会话直接替换服务器上的 `segments.json`，不做上传通道 | — | `rekey` 只生成本地文件 |
| G-12 | CEFR-J 等级偏宽且只到 B2；不在词表里的词按名次估计（`est`） | 低 | 若作者取得 Oxford 5000 / Cambridge EVP 的使用许可，换 `data/cefr_en.tsv` 即可 |
| G-13 | `vocab.py` 用了 NLTK 的内部函数 `wordnet._morphy`（取一个词形的全部可能词元） | 低 | NLTK 大版本升级后先跑测试 K-02 |

## Ideas｜想法
| ID | Idea |
|---|---|
| I-01 | ✅ 2026-12-08 实现为 `LlmLesson`；2026-12-09 按作者规定改为只做关键词释义（`KeywordGlosser`），整段翻译不再用 LLM |
| I-03 | LLM 额度紧张时优先问多义词（现在按段落顺序问） |
| I-04 | 额度有余时用 `rekey` 把 `src: mt` 的释义升级成 LLM 释义 |
| I-02 | 订阅频道：自动把 DOAC 新视频加入队列（需作者确认存储上限） |
