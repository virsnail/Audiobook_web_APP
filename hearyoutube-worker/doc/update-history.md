# C3 hearyoutube-worker · Update history｜更新历史

## Era 1 — creation｜创建（2026-12-08）
- **What**：新组件。yt-dlp 下载三路原样媒体 + 字幕；规则切分语义段（1–5 句，目标 14 s，上限 26 s，长句 >20 s 按停顿拆）；批量翻译；NLTK 关键词；无配音时 Edge-TTS；分块上传。
- **Why｜为什么**：作者要求"给一个 URL，后台全自动"；VPS 被 YouTube 拒绝（L-01），所以放在家中 NAS（作者 2026-12-08 选择）。
- **Rejected alternatives｜放弃的方案**：VPS + YouTube cookies（封号风险，作者否决）；只在 Mac 上跑（Mac 不总开机）；spaCy（NAS glibc 2.23 装不了）；deno/node（同上）；用 YouTube 的 zh-Hans 自动字幕做中文（经常 429，且碎片化，段数无法与英文一一对应）——保留为 `zh_yt` 参考字段。
- **Do not revert because｜不要改回**：媒体不转码是红线 RL1；中文按"英文段"翻译保证段数一一对应（作者需求 3）。
- **2026-12-08 first production run｜首次线上运行**：① 工作机在 NAS 上找不到 `.env`（非可编辑安装，learnings L-07）→ `main.py::_app_dir`；② Google 对家里 IP 返回 429，`translators` 默认引擎也是 Google，等于没有备用 → 加 Bing、Alibaba 和翻译缓存。
- **Q09 (2026-12-08, 作者同意 c)**：a) 遇到 429 礼貌退避：Google 批次间隔 3 s，收到 429 立刻停，任务 3 h 后再试且不计尝试次数；b) 可选 LLM（OpenAI 兼容接口），关键词选择移到翻译之前，以便 LLM 同时给出语境义。
- **Keyless Google baseline (2026-12-08, 作者要求)**：调研后改为 `dict-chrome-ex` 为主、`gtx` 为辅；默认链去掉在 NAS 上用不了的 Bing/Alibaba（仍可通过 `HYT_TRANSLATORS` 配置）。依据：gtt issue #43（gtx 客户端被封，多网络复现）、QTranslate PR #433（dict-chrome-ex 34/34 成功，中位 182 ms；client=at 第 7 次起 429，所以不用 at）。**不要改回 gtx 为主**。
- **Empty-answer guard (2026-12-09)**：第二个视频（598 段）上线后发现第 262–280 段中文为空、另有 40 个 p 开头的关键词（关键词按字母排序分批翻译）没有释义：谷歌对其中一批返回 HTTP 200、条数正确但全是空字符串（静默软限流），旧代码只核对条数和类型就收下了，日志里没有任何警告。同样 19 句和 40 个词在 NAS 上重发一切正常，属偶发；已用新代码补译并只修补该视频的 `segments.json`（媒体文件未动，原文件备份在 VPS `~/backups/`）。修复：空译文视为失败（同接口重试、再换接口）、不写缓存、流水线收尾时发现空段就让任务失败重试。**不要删掉这些检查**：它们是唯一能发现这种静默失败的地方。
- **Dependency security (2026-12-08)**：`translators` 从依赖中移除（起初改成可选 extra，但 `uv.lock` 仍会锁定 extra 里的 js2py，GitHub 照样告警，所以整个删掉）：它带进来的 js2py 有无修复的沙箱逃逸漏洞，且默认链早已不用它。`TranslatorsLibTranslator` 代码保留，未安装时给出明确报错。升级后 pip-audit 0 个漏洞。
- **Measured｜实测**：2 小时 3 分的 DOAC 视频在 Mac 上约 3.5 分钟出包：579 段，中位 14 s；有中文配音，三路时长一致（7379 s）。关键词三项齐全 67%（其余是很短的段）。

## Era 2 — quality gate, Chinese fallbacks, fresh packages｜质检、中文兜底、依赖保鲜（2026-12-09）
- **What**：作者批准 Q19/Q20 并提出三条要求（2026-12-09）：① 只检查英文音频和英文字幕，这是必需的，没有就让任务失败；② 中文字幕、中文配音各试 3 次，真的拿不到就分别用机器翻译和 AR 原有的 Edge-TTS，且生成的音频要完全符合播放要求；③ 每个任务开始时，翻译和 Edge-TTS 用到的包自动检查升级。
- **How**：`qc.py`（英文质检 + TTS 逐帧检查）；`download.py::_zh_extras`（中文 3 次，期间重新读取格式列表；之前配音只读一次，下载失败会让整个任务失败）；TTS 声音改成 AR 自己的 `zh-CN-YunyangNeural`；`upgrade.py` + `selftest.py`；每个任务在新的子进程里跑；`segments.json` 新增 `checks`（K-02 可选字段）。
- **Design choices｜设计取舍**：中文字幕仍以"按英文段机器翻译"为准（`zh`），YouTube 中文字幕只作参考（`zh_yt`），理由见 Era 1（碎片化、段数对不上）——作者的说法是"拿不到才自动翻译"，作者 2026-12-09 同意"做法更好就解释、不用改"，所以保持现状，不改显示逻辑。升级用 2 天冷静期而不是"永远最新"：防止刚发布的坏版本/恶意版本进来；自检失败时立即尝试最新发布，所以急需的修复不受影响。
- **Rejected alternatives｜放弃的方案**：在同一个进程里升级后继续跑（已导入的 httpx 不会换成新版本）；每次部署时才升级（Edge-TTS 被微软改协议时要等人来部署）；升级失败就停止任务（PyPI 不可达不应该影响出包）。
- **Verified｜验证**：单元测试 35 个；Mac 上的临时 venv 里真实演练：edge-tts 7.4.1 → 7.4.2 自动升级 + 自检通过（Yunyang，48 kbit/s，24 kHz；翻译"大家早上好。"）；模拟新版本自检失败 → 真实 pip 回滚到 7.4.1 并生成告警。真实短视频（BBC 6 Minute English `pjFlVc-EDzc`，6.5 分钟，`hyt-worker local`）：YouTube 无中文配音、无中文字幕，各试 3 次后转 TTS + 机器翻译；22 段全部有中文；`zh_tts.mp3` 374.448 s，ffprobe 独立测得 374.448 s、48 kbit/s、24 kHz，与最后一段 `tts` 终点完全一致；整个任务约 3.5 分钟（其中中文重试约 1.3 分钟）。

