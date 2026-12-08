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
| Config｜配置 | 项目目录 = venv 的上一级（`main.py::_app_dir`，可用 `HYT_HOME` 覆盖）；`.env`（chmod 600）：`HYT_API_BASE`、`HYT_WORKER_TOKEN`、`HYT_JS_RUNTIMES`；可选 `HYT_MAX_HEIGHT`、`HYT_TRANSLATORS`、`HYT_WORK_DIR`、`HYT_LOG_DIR`、`HYT_NLTK_DIR`、`HYT_TTS_VOICE`（默认 `zh-CN-YunyangNeural`）、`HYT_UPGRADE_COOLDOWN_DAYS`（默认 2，0 = 最新发布） |
| Logs｜日志 | `logs/worker.log`（2 MB × 4 轮转）；`logs/upgrades.log`（每个任务一行 JSON：版本变化、自检结果、步骤） |
| Disk｜磁盘 | `work/<video_id>/` 处理中约 0.35–0.6 GB，成功后删除；失败的保留以便续传 |
| Also runs on｜也可在 Mac 运行 | `uv sync && .venv/bin/hyt-worker local <url> <dir>`（不连服务器，测试用） |

## Stack｜技术栈
| Part | Choice | Pros | Cons | Why this one |
|---|---|---|---|---|
| Download | yt-dlp（Python API） | 维护活跃（2026-12 发布），支持多音轨/字幕 | YouTube 常变，需要经常升级 | 唯一可靠的选择；`nas_setup.sh` 每次部署都 `--upgrade` |
| Segmentation | 自写规则（`segment.py`） | 无模型、无网络；ASR 字幕自带标点、`>>` 说话人标记、逐词时间 | 无标点的长段只能按停顿切 | VPS/NAS 都没有 LLM（作者 2026-12-08 说明） |
| POS tagging | NLTK perceptron + WordNet | 纯 Python，NAS 能跑 | 准确度低于 spaCy | glibc 2.23 装不了 spaCy 依赖 |
| Word rarity | wordfreq Zipf | 离线静态词频 | 2023 年后不再更新（数据静态，风险低） | 无更好的离线替代 |
| LLM（可选） | `llm.py::LlmLesson`，任意 OpenAI 兼容接口（`HYT_LLM_BASE_URL/MODEL/API_KEY`）；一次调用同时给出整段译文和关键词语境义，每批 20 段，缓存 `work/<id>/lesson.json` | 译文更自然；关键词按语境解释 | 需要作者申请 key；免费额度有限（Groq 约每天 20 万 token，一个 2 小时视频约用一半） | 作者同意 Q09b（2026-12-08）；没配 key 时完全不启用；失败的批次交给下面的免费翻译 |
| Translation（免费保底，无 key） | `CachedTranslator` → `FallbackTranslator`：**`google-dict`**（`translate_a/t?client=dict-chrome-ex`，主）→ `google-gtx`（`translate_a/single?client=gtx`，辅） | 不要 key；`dict-chrome-ex` 原生批量（多个 `q` → 等长数组，不会错位）；两种不同的客户端标识和响应格式，Google 改掉其中一个，另一个还能用 | 非官方接口，没有服务保证；随时可能被 Google 调整 | 2026-12-08 调研：Google 从 2026-09-14 起对 `gtx` 这个客户端标识本身返回 429（多个网络复现），`dict-chrome-ex` 实测稳定；NAS 实测同一分钟 dict 200、gtx 429。收到 429 时同一服务商的其他接口不再尝试（尊重限流，不绕开），任务退避 3 h |
| Chinese audio fallback | Edge-TTS，AR 自己的声音 `zh-CN-YunyangNeural`（`backend/app/utils/tts_utils.py::TTSConfig.VOICE`） | 免费、AR 已在用；听起来和站内有声书一致 | 需要联网；微软改协议时旧版 edge-tts 会失效 | YouTube 中文配音试 3 次仍拿不到时使用（Q19，2026-12-09 起；之前是 Xiaoxiao） |
| Package freshness｜依赖保鲜 | `upgrade.py`：每个任务开始前 `pip install --upgrade --upgrade-strategy eager --uploaded-prior-to P2D edge-tts httpx certifi`，`selftest.py` 自检（真实 Edge-TTS 一句话 + 真实 Google 翻译一句话），失败先试最新发布，仍失败就回滚到原版本并发邮件 | 微软/谷歌改接口时自动拿到修复；坏版本不会留下 | 每个任务多约 10–30 s；依赖 PyPI 可达（不可达时照常用现有版本） | 作者要求（2026-12-09）；2 天冷静期：新发布的坏版本或恶意版本通常在这段时间内被撤下，自检失败时跳过冷静期，所以急需的修复不会被耽误 |
| Upload | httpx，8 MiB 分块 + 断点续传 + sha256 | 宿主机 nginx 单请求上限 20 MB；可续传 | 请求数多 | 不改宿主机 nginx（VPS 规则） |

## Failure model｜故障模型
- **Q19 质检（`qc.py`）**：英文音频（`en.m4a` 时长与视频相差 ≤ max(5 s, 2 %)）和英文字幕（有词，且覆盖到视频的 30 % 以后）是必需的，不合格 → `QualityError` → 任务失败（可重试，3 次后最终失败并发邮件）。中文配音和中文字幕各试 3 次（每次之间重新读取格式列表，等 20 s、40 s），拿不到不算失败：配音改用 Edge-TTS，字幕用机器翻译（中文字幕本来就始终由英文段翻译生成）；原因写进 `segments.json` 的 `checks`。TTS 生成的 `zh_tts.mp3` 逐帧检查：必须全部是 48 kbit/s、24 kHz 的 MP3 帧、没有 ID3 标签、每段区间首尾相接且终点等于文件时长——播放器按时间跳转，只有这样才精确。
- **最终失败发邮件（Q20）**：由后端在任务最终失败时发送（见 `backend/app/utils/alerts.py`）；工作机自己的问题（依赖自检失败、回滚）经 `POST /hyt/worker/alert` 请后端代发。
- YouTube 机器人校验 → `fail(retryable=False)`，任务失败，停下问作者（RL2）。
- 其他下载/翻译/网络错误 → `fail(retryable=True)`：后端退避后重新排队，最多 3 次。
- 翻译被限流：Google 一收到 429 立刻停（不连续重试），换下一个服务；全部失败且有限流 → `RateLimited` → 报告 `rate_limited`，任务 3 小时后再试且不计尝试次数（K-01）；已完成的翻译保留在缓存里。
- NAS 断电/重启：处理中的任务 30 分钟无心跳后被重新领取；`work/` 里已下载的文件被复用。
- 家庭网络故障切到 4G 备份时也会下载（见 backlog G-02）。
