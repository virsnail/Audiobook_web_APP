# C3 hearyoutube-worker · Update history｜更新历史

## Era 1 — creation｜创建（2026-12-08）
- **What**：新组件。yt-dlp 下载三路原样媒体 + 字幕；规则切分语义段（1–5 句，目标 14 s，上限 26 s，长句 >20 s 按停顿拆）；批量翻译；NLTK 关键词；无配音时 Edge-TTS；分块上传。
- **Why｜为什么**：作者要求"给一个 URL，后台全自动"；VPS 被 YouTube 拒绝（L-01），所以放在家中 NAS（作者 2026-12-08 选择）。
- **Rejected alternatives｜放弃的方案**：VPS + YouTube cookies（封号风险，作者否决）；只在 Mac 上跑（Mac 不总开机）；spaCy（NAS glibc 2.23 装不了）；deno/node（同上）；用 YouTube 的 zh-Hans 自动字幕做中文（经常 429，且碎片化，段数无法与英文一一对应）——保留为 `zh_yt` 参考字段。
- **Do not revert because｜不要改回**：媒体不转码是红线 RL1；中文按"英文段"翻译保证段数一一对应（作者需求 3）。
- **2026-12-08 first production run｜首次线上运行**：① 工作机在 NAS 上找不到 `.env`（非可编辑安装，learnings L-07）→ `main.py::_app_dir`；② Google 对家里 IP 返回 429，`translators` 默认引擎也是 Google，等于没有备用 → 加 Bing、Alibaba 和翻译缓存。
- **Q09 (2026-12-08, 作者同意 c)**：a) 遇到 429 礼貌退避：Google 批次间隔 3 s，收到 429 立刻停，任务 3 h 后再试且不计尝试次数；b) 可选 LLM（OpenAI 兼容接口），关键词选择移到翻译之前，以便 LLM 同时给出语境义。
- **Keyless Google baseline (2026-12-08, 作者要求)**：调研后改为 `dict-chrome-ex` 为主、`gtx` 为辅；默认链去掉在 NAS 上用不了的 Bing/Alibaba（仍可通过 `HYT_TRANSLATORS` 配置）。依据：gtt issue #43（gtx 客户端被封，多网络复现）、QTranslate PR #433（dict-chrome-ex 34/34 成功，中位 182 ms；client=at 第 7 次起 429，所以不用 at）。**不要改回 gtx 为主**。
- **Dependency security (2026-12-08)**：`translators` 从依赖中移除（起初改成可选 extra，但 `uv.lock` 仍会锁定 extra 里的 js2py，GitHub 照样告警，所以整个删掉）：它带进来的 js2py 有无修复的沙箱逃逸漏洞，且默认链早已不用它。`TranslatorsLibTranslator` 代码保留，未安装时给出明确报错。升级后 pip-audit 0 个漏洞。
- **Measured｜实测**：2 小时 3 分的 DOAC 视频在 Mac 上约 3.5 分钟出包：579 段，中位 14 s；有中文配音，三路时长一致（7379 s）。关键词三项齐全 67%（其余是很短的段）。
