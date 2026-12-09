# C3 hearyoutube-worker · Architecture｜架构

**Role｜职责**：turn one YouTube URL into the K-02 package and deliver it through K-01.｜把一个 YouTube 链接变成 K-02 成品包，并通过 K-01 交付。

## Runtime｜运行环境
| Item | Value |
|---|---|
| Host｜主机 | 家中 QNAP NAS（aarch64，glibc 2.23），目录 `/share/CACHEDEV1_DATA/projects/hearyoutube-worker` |
| Why here｜为什么放家里 | YouTube 拒绝云主机 IP（learnings L-01）；NAS 全天在线 |
| Schedule｜调度 | `/etc/config/crontab` 每 2 分钟 `venv/bin/hyt-worker run`（行尾标记 `# hearyoutube-worker`）；`autorun.sh` 开机后调用 `deploy/nas_setup.sh --boot` 重新补 cron |
| Concurrency｜并发 | `work/.lock` 上 `fcntl.flock`：上一轮没跑完时新一轮直接退出；每轮最多 3 个任务 |
| Per job｜每个任务 | `cmd_run` 领到任务后先 `upgrade.py::ensure_latest`（升级 + 自检 + 必要时回滚，结果写进任务进度和 `logs/upgrades.log`），再用**新的 Python 子进程**（`hyt-worker job <json>`）处理任务，保证用的是刚升级到磁盘上的版本；子进程异常退出由父进程报告失败 |
| Python | venv，基于 QTS Python3 App 3.12（隐藏依赖：App 停用或升级小版本会让 venv 失效） |
| JS runtime | Entware `/opt/bin/qjs`（yt-dlp EJS 需要） |
| Config｜配置 | 项目目录 = venv 的上一级（`main.py::_app_dir`，可用 `HYT_HOME` 覆盖）；`.env`（chmod 600）：`HYT_API_BASE`、`HYT_WORKER_TOKEN`、`HYT_JS_RUNTIMES`；可选 `HYT_MAX_HEIGHT`、`HYT_TRANSLATORS`、`HYT_WORK_DIR`、`HYT_LOG_DIR`、`HYT_NLTK_DIR`、`HYT_TTS_VOICE`（默认 `zh-CN-YunyangNeural`）、`HYT_UPGRADE_COOLDOWN_DAYS`（默认 2，0 = 最新发布）、`HYT_STATE_DIR`（默认 `state/`）；关键词 LLM：`HYT_LLM_BASE_URL`、`HYT_LLM_MODEL`（可逗号分隔多个）、`HYT_LLM_API_KEY`（只放 `.env`）、`HYT_LLM_RPM/RPD/TPM/TPD`、`HYT_LLM_JOB_SHARE`、`HYT_LLM_RESERVE`、`HYT_LLM_MAX_MINUTES`、`HYT_LLM_REASONING_EFFORT`（见 `.env.example`） |
| Logs｜日志 | `logs/worker.log`（2 MB × 4 轮转）；`logs/upgrades.log`（每个任务一行 JSON：版本变化、自检结果、步骤） |
| Disk｜磁盘 | `work/<video_id>/` 处理中约 0.35–0.6 GB，成功后删除；失败的保留以便续传 |
| State｜跨任务状态 | `state/llm_budget.json`（每个模型当天（UTC）已用的请求数和 token 数）、`state/kw_meanings.json`（跨视频复用的关键词释义）。删掉不影响出包，只是从零计数、重新查词 |
| Also runs on｜也可在 Mac 运行 | `uv sync && .venv/bin/hyt-worker local <url> <dir>`（不连服务器，测试用） |

## Stack｜技术栈
| Part | Choice | Pros | Cons | Why this one |
|---|---|---|---|---|
| Download | yt-dlp（Python API） | 维护活跃（2026-12 发布），支持多音轨/字幕 | YouTube 常变，需要经常升级 | 唯一可靠的选择；`nas_setup.sh` 每次部署都 `--upgrade` |
| Segmentation | 自写规则（`segment.py`） | 无模型、无网络；ASR 字幕自带标点、`>>` 说话人标记、逐词时间 | 无标点的长段只能按停顿切 | VPS/NAS 都没有 LLM（作者 2026-12-08 说明） |
| POS tagging + lemma｜词性与词元 | NLTK perceptron + WordNet（`keywords.py`） | 纯 Python，NAS 能跑 | 准确度低于 spaCy（偶尔把形容词标成名词；用 CEFR 词表里登记的词性纠正） | glibc 2.23 装不了 spaCy 依赖 |
| Key word rulers｜关键词的两把尺 | 词频名次：wordfreq 词形表按 WordNet 折成词元后排名（`vocab.py`，缓存 `nltk_data/lemma_ranks.json`）；难度：`hyt_worker/data/cefr_en.tsv`（CEFR-J 1.5 + Octanove C1/C2） | 全部离线、确定性；词表许可允许随私有应用分发 | wordfreq 数据 2023 年后不再更新；CEFR-J 只分到 B2 且偏宽松，中频段约一半的词不在表里（按名次估计等级） | 见下面「Key words」一节 |
| LLM（可选，**只用于关键词释义**） | `llm.py::KeywordGlosser` + `Budget`，OpenAI 兼容接口（默认按 Groq 免费额度设计）；一次请求问约 60–70 个词 | 释义贴合该段语境；一个 600 段视频约 9 次请求、2–3 万 token | 需要作者提供 key；`qwen/qwen3.8-27b` 在 Groq 是 preview 模型，可能随时下线（所以 `HYT_LLM_MODEL` 可写多个，按顺序使用） | 作者 2026-12-09 规定：LLM 只能用于关键词功能，整段翻译只走免费翻译链；没配 key 时完全不启用 |
| Translation（免费保底，无 key） | `CachedTranslator` → `FallbackTranslator`：**`google-dict`**（`translate_a/t?client=dict-chrome-ex`，主）→ `google-gtx`（`translate_a/single?client=gtx`，辅） | 不要 key；`dict-chrome-ex` 原生批量（多个 `q` → 等长数组，不会错位）；两种不同的客户端标识和响应格式，Google 改掉其中一个，另一个还能用 | 非官方接口，没有服务保证；随时可能被 Google 调整 | 2026-12-08 调研：Google 从 2026-09-14 起对 `gtx` 这个客户端标识本身返回 429（多个网络复现），`dict-chrome-ex` 实测稳定；NAS 实测同一分钟 dict 200、gtx 429。收到 429 时同一服务商的其他接口不再尝试（尊重限流，不绕开），任务退避 3 h |
| Chinese audio fallback | Edge-TTS，AR 自己的声音 `zh-CN-YunyangNeural`（`backend/app/utils/tts_utils.py::TTSConfig.VOICE`） | 免费、AR 已在用；听起来和站内有声书一致 | 需要联网；微软改协议时旧版 edge-tts 会失效 | YouTube 中文配音试 3 次仍拿不到时使用（Q19，2026-12-09 起；之前是 Xiaoxiao） |
| Package freshness｜依赖保鲜 | `upgrade.py`：每个任务开始前 `pip install --upgrade --upgrade-strategy eager --uploaded-prior-to P2D edge-tts httpx certifi`，`selftest.py` 自检（真实 Edge-TTS 一句话 + 真实 Google 翻译一句话），失败先试最新发布，仍失败就回滚到原版本并发邮件 | 微软/谷歌改接口时自动拿到修复；坏版本不会留下 | 每个任务多约 10–30 s；依赖 PyPI 可达（不可达时照常用现有版本） | 作者要求（2026-12-09）；2 天冷静期：新发布的坏版本或恶意版本通常在这段时间内被撤下，自检失败时跳过冷静期，所以急需的修复不会被耽误 |
| Upload | httpx，8 MiB 分块 + 断点续传 + sha256 | 宿主机 nginx 单请求上限 20 MB；可续传 | 请求数多 | 不改宿主机 nginx（VPS 规则） |

## Key words｜关键词（2026-12-09 重写）
**Goal｜目标**（作者定义）：每段最多 6 个「最常用、又比较难」的词，带中文释义。两把尺交叉：词频名次 3000–10000（Paul Nation 的 mid-frequency 段）× CEFR B2–C1。

**Flow｜流程**：`keywords.py::keyword_stage(texts)` = `select_keywords`（纯函数：只看各段英文，不联网、不看时间，同样输入永远同样输出）+ `add_meanings`（释义）。流水线和 `hyt-worker rekey` 都调用它。

### Selection rules｜选词规则（`keywords.py::tier_of`）
| Tier | 条件 Condition | 说明 Why |
|---|---|---|
| 1 目标 | 名次 3000–10000，且（CEFR B2/C1，或不在任何词表里） | 作者的定义。不在表里的词按「难」处理并标 `est`（估计等级：≤5000 → B2，≤10000 → C1，之后 C2）：实测中频段约一半的词（vulnerable、leverage、thrive、mindset）CEFR-J 没收，全部丢掉会丢掉最该教的词 |
| 2 补位 | 名次 3000–10000 的 C2、名次 ≥5000 的 B1；名次 10000–20000 的 B2/C1/C2/未收录；WordNet 认识的短语动词（`pos: phrase`，每段最多 2 个） | 相邻的更难一档；CEFR-J 的 B1 偏宽（stubborn、negotiate 都标 B1） |
| 3 补位 | 名次 3000–5000 的 B1；名次 2000–3000 的 B2+；名次 10000–20000 的 B1 | |
| 4 补位 | 名次 2000–3000 的 B1 / 未收录 | 「已掌握 3000 词」的边缘 |
| 不显示 | 名次 < 2000；CEFR A1/A2；名次 > 20000；专有名词；缩写；非词典词 | 学习者已经会，或很难再遇到 |

- **排序**：先按 tier，同一 tier 里更常用的优先（「最常用」）；选出的词按**说出来的先后**排列显示，方便边听边对。
- **不拿已掌握的词凑数，空位用邻段的难词补（作者决定，2026-12-09）**：本段自己的词（按说出的先后）排在前面；不满 6 个时，依次补上第 k-1、k+1、k-2、k+2、k-3、k+3 段自己的词（近的优先，同距离先前后后；每段内按说出的先后），已在列表里的词元跳过，满 6 个为止（`keywords.py::fill_from_neighbours`，`NEAR_REACH = 3`）。借来的词带 `near: true`，释义就是它在自己那一段的释义，所以不增加任何 LLM 请求（实测借词前后发给 LLM 的问题都是 571 个）。一个借来的词最多会连续出现在 7 段里，这是有意的。实测（1 小时 49 分的真实访谈，623 段，每段约 35 个词）：只看本段时平均 **1.04 个**、43 % 的段为 0 个、1 % 满 6 个（口语里超出常用 3000 词的词本来就少）；借词后平均 **5.14 个**、64 % 满 6 个、1.3 % 为 0 个。作者在自己的视频上（598 段）测得借词后平均 4.87 个、55 % 满 6 个、1 % 为 0 个。
- **词元**：NLTK 词性 + WordNet 词元；标注的词性得不到词典词时依次按动词、名词再试（founded → found）；同一个词形也是某个最常用 2000 词的变形时不显示（saw、felt）；分词形式按词形本身和词元里较容易的那个判断（exciting 不算 excite）。
- **专名**：看整篇文稿的大小写：句中大写 = 专名；句首的词，如果它在句中大写的次数不少于小写的次数，也是专名；其余句首词转小写后再标注。全大写缩写、带撇号的缩略（don't）跳过，所有格 `'s` 先拆开。WordNet 里全部义项都是「实例」的词（London）不进词频表。
- **重复**：一个词在最近 20 段（约 5 分钟）内作为**本段自己的词**显示过，就不再作为自己的词显示，之后可以再出现。这条规则不管借来的词。
- **短语动词**：动词 + 小品词（中间最多隔两个词，figure it out），WordNet 有这个词条才算；`_EASY_PHRASES` 里列出的常见短语（go on、find out …）不显示——这是一张人工判断的表，可随时增减。
- **没做的**：不让 LLM 参与选词（要多花 token，且结果不再可复现）。

### Word lists and licences｜词表与许可
| 数据 | 来源 | 许可 | 用法 |
|---|---|---|---|
| CEFR-J Wordlist 1.5（A1–B2，约 7,800 条） | 东京外国语大学投野由纪夫研究室；经 `github.com/openlanguageprofiles/olp-en-cefrj` 获取 | 可免费用于研究和商业用途，须注明出处（版权归 TUFS 投野研究室） | 合并进 `hyt_worker/data/cefr_en.tsv`，出处写在文件头 |
| Octanove Vocabulary Profile C1/C2 1.0（约 2,100 条） | Octanove Labs，同一仓库 | CC BY-SA 4.0 | 同上；合并后的文件按 CC BY-SA 4.0 提供 |
| wordfreq 3.x 词频 | 已有依赖 | 数据按其 README 为 CC BY-SA 4.0（本次未重新核实）；未随仓库分发，运行时读取 | 运行时算词元名次，结果只缓存在本机 |

没有选用：Cambridge English Vocabulary Profile、Oxford 3000/5000（质量更好，但没有找到允许再分发的许可）；EFLLex、Kelly list（许可条款未核实）。

### Meanings｜释义（`keywords.py::add_meanings`）
来源顺序：本任务文件 `work/<id>/keywords.json`（重试不花钱）→ 共享文件 `state/kw_meanings.json` → LLM（预算允许时）→ 免费翻译链（翻译词元，不看语境）。每个词标 `src: llm | mt`。
- 义项少的词（WordNet 义项 ≤ 2）：一个视频里只问一次，答案跨视频复用。
- 义项多的词（pitch、stake）：每次显示都按该段语境单独问，不跨视频复用。
- 发给 LLM 的语境只取关键词前后各约 70 个字符，不发整段。

### LLM budget｜额度（`llm.py::Budget`，默认值 = Groq 免费额度，每个模型各自计算）
| 项目 | 数值 |
|---|---|
| 限额（作者提供） | 30 请求/分，1000 请求/天，8000 token/分，200,000 token/天 |
| 保留不用 | 10 %（`HYT_LLM_RESERVE`）→ 每天可用 180,000 token / 900 请求 |
| 每个任务上限 | 45 %（`HYT_LLM_JOB_SHARE`）= 90,000 token / 450 请求，保证每天至少 2 个任务（作者要求，2026-12-09）；同一任务重试时累计（`work/<id>/llm_usage.json`） |
| 每分钟 | 目标 90 %：7200 token、27 请求；每次请求约 2,900 token（含预留的输出上限），所以约每分钟 2 次 |
| 一次请求 | 约 60–70 个词；`temperature 0`、`response_format json_object`、`max_completion_tokens` 按词数给；qwen 发 `reasoning_effort: none`（无推理 token），gpt-oss 发 `reasoning_effort: low` + `include_reasoning: false`（关不掉，多留 500 token） |
| 600 段视频的预期 | 约 570 个问题 → **9 次请求、约 2.0–2.5 万 token**（本机模拟服务器实测 20,075；真实分词器未测），耗时约 3–4 分钟（等每分钟额度）；按每天额度约可做 7 个，任务上限只保证其中 2 个 |

- 每次请求前先估算；当天或本任务额度不够就不发，剩下的词交给免费翻译。实际用量从响应的 `usage` 读取；Groq 的 `x-ratelimit-remaining-requests`（按天）比本地计数多时以它为准，`x-ratelimit-remaining-tokens`（按分钟）用来决定等多久。Groq 没有「当天剩余 token」的响应头，所以按天的 token 只能本地记账。
- 429：`retry-after` ≤ 20 s 就等一次（最多两次）；更长就把该模型标记到那个时间之前不可用（写入 `llm_budget.json`，后面的任务也不会再问），换下一个模型或免费翻译。
- LLM 的任何故障（网络、5xx、答非所问、超过 `HYT_LLM_MAX_MINUTES`）都不会让任务失败。日志和 `segments.json` 的 `checks.keywords` 记录每个任务的用量；key 不写日志、不落盘。

**Recommended model｜推荐模型**：`HYT_LLM_MODEL=qwen/qwen3.8-27b,openai/gpt-oss-120b`。qwen 是中文母语模型，且可以完全关闭推理（token 最省）；gpt-oss-120b 是 Groq 的正式（production）模型，作为 qwen 下线或额度用完时的后备。两者的中文释义质量**尚未用真实 key 对比**（见 backlog G-08）。

## Failure model｜故障模型
- **Q19 质检（`qc.py`）**：英文音频（`en.m4a` 时长与视频相差 ≤ max(5 s, 2 %)）和英文字幕（有词，且覆盖到视频的 30 % 以后）是必需的，不合格 → `QualityError` → 任务失败（可重试，3 次后最终失败并发邮件）。中文配音和中文字幕各试 3 次（每次之间重新读取格式列表，等 20 s、40 s），拿不到不算失败：配音改用 Edge-TTS，字幕用机器翻译（中文字幕本来就始终由英文段翻译生成）；原因写进 `segments.json` 的 `checks`。TTS 生成的 `zh_tts.mp3` 逐帧检查：必须全部是 48 kbit/s、24 kHz 的 MP3 帧、没有 ID3 标签、每段区间首尾相接且终点等于文件时长——播放器按时间跳转，只有这样才精确。
- **最终失败发邮件（Q20）**：由后端在任务最终失败时发送（见 `backend/app/utils/alerts.py`）；工作机自己的问题（依赖自检失败、回滚）经 `POST /hyt/worker/alert` 请后端代发。
- YouTube 机器人校验 → `fail(retryable=False)`，任务失败，停下问作者（RL2）。
- 其他下载/翻译/网络错误 → `fail(retryable=True)`：后端退避后重新排队，最多 3 次。
- 翻译被限流：Google 一收到 429 立刻停（不连续重试），换下一个服务；全部失败且有限流 → `RateLimited` → 报告 `rate_limited`，任务 3 小时后再试且不计尝试次数（K-01）；已完成的翻译保留在缓存里。
- 关键词 LLM：额度不够、429、超时、答案不可用 → 只是这些词改用免费翻译，任务照常完成（见上面「LLM budget」）。
- NAS 断电/重启：处理中的任务 30 分钟无心跳后被重新领取；`work/` 里已下载的文件被复用。
- 家庭网络故障切到 4G 备份时也会下载（见 backlog G-02）。
