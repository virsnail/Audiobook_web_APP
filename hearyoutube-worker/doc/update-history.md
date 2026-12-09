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

## Era 3 — key words: six "common yet hard" words, LLM only for their meanings｜关键词重写（2026-12-09）
- **What**：① 选词从「动词、名词、形容词各一个最罕见的词（Zipf ≤ 5.2）」改成「每段最多 6 个，词频名次 3000–10000 × CEFR B2–C1」；新增副词和短语动词；② LLM 只用于关键词的语境释义，整段翻译回到只用免费翻译链（删除 `LlmLesson`）；③ LLM 额度守卫（按天、按任务、按分钟）；④ 跨视频的释义缓存；⑤ `hyt-worker rekey`：对已有的 `segments.json` 重新选词（只写新文件，不上传）。
- **Why｜为什么**：作者反馈旧规则选出的是学习者早就会的词（honor、commitment、similar），并给出新定义（两把尺交叉）和规定（LLM 只能用于关键词；免费 Groq key 要够每天 2 个任务，每个任务最多用当天额度的约 45 %）。
- **How**：`vocab.py`（词元名次表 + CEFR 词表）、`keywords.py`（`select_keywords` 纯函数、`add_meanings`、`keyword_stage`）、`llm.py`（`Budget`、`KeywordGlosser`）、`hyt_worker/data/cefr_en.tsv`；K-02 的 `kw` 新增可选字段 `cefr`、`rank`、`est`、`src`，`pos` 新增 `adv`、`phrase`。
- **Design choices｜设计取舍**（详细规则和数字在 architecture.md「Key words」）：
  - 名次按**词元**算，不按 wordfreq 的词形算：wordfreq 把 founded、fingers 和人名都各算一个，直接用它的名次，「前 3000」里有大量变形和人名，和「学习者掌握 3000 词」不是一回事。
  - CEFR 用 CEFR-J + Octanove：这是找到的唯一明确允许随应用分发（含商业用途）的英语 CEFR 词表。它比 Cambridge EVP 粗（只到 B2，且 stubborn、negotiate 这类词标成 B1），中频段约一半的词没收录，所以：未收录的中频词算作目标词并标 `est`；B1 的中频词作为补位。
  - **不凑满 6 个**：真实访谈实测平均每段只有约 1 个合格的词（口语 35 个词里超出常用 3000 的本来就少）。凑满就只能放回 honor 这类词，正是作者要去掉的。这一点与「显示 6 个」的字面要求不同，已在交付说明里请作者决定是否放宽下限。
  - 显示顺序按说出来的先后，不按难度：边听边看时更容易对上。
  - 义项少的词一个视频只问一次（同一场谈话里一个词基本只用一个意思），并跨视频复用；义项多的词每段单独问。实测一个 623 段的视频：646 个显示位，571 个问题。
  - 省 token：一次请求约 65 个词；输入是「一行语境 + 编号的词」，输出是 `{"编号":"释义"}`；语境只取词的前后约 70 个字符；系统提示约 120 token；qwen 关闭推理、gpt-oss 用 low。
  - 额度按 UTC 自然日记账（作者说明 Groq 按天重置）。Groq 是否其实是滚动 24 小时窗口**未核实**；为此保留了两道保险：响应头里的当天剩余请求数比本地少时以它为准；收到长等待的 429 时把模型标记到那个时间之前不可用。
- **Rejected alternatives｜放弃的方案**：让 LLM 从候选里做最终挑选（多花 token，结果不可复现）；严格 `json_schema` 输出（schema 本身每次都要计 token，改用 `json_object` + 本地校验）；按位置返回数组（少一个就整批错位，改用编号做键）；把整段原文发给 LLM（语境 token 占大头，截取后够用）；Oxford 3000/5000、Cambridge EVP（没有找到允许再分发的许可）。
- **Do not revert because｜不要改回**：LLM 不得用于整段翻译是作者的规定；`Budget` 的任务份额（45 %）是「每天至少 2 个任务」的保证；不凑数是为了不再出现已掌握的词。
- **Verified｜验证**：单元测试 63 个（其中 30 个是本次新增的 `tests/test_keywords.py`）；对预算守卫和选词规则各做了改坏代码的反向检查（测试会失败）。真实文稿：用 yt-dlp 只下载了一个公开访谈（1 小时 49 分）的英文字幕，623 段。无 key：`hyt-worker rekey` 全程用 Google 免费接口，646 个词全部有释义，约 50 s。有 key 的路径：用本机模拟的 OpenAI 兼容服务器跑通全流程（9 次请求，20,075 token，每分钟 2 次，约 3 分钟；key 没有出现在任何日志或状态文件里）。**没有验证的**：真实 Groq key（参数是否被接受、真实 token 数、中文释义质量）；NAS 上的运行（词元名次表首次生成的耗时）。
- **2026-12-09 作者看过真实结果后的决定**（作者自己的视频：598 段，Groq qwen 实际用了 8 次请求、16,339 token、547 个词；281 段为 0 个词）：
  - **Q01 邻段补位**：保持严格的选词定义，空位用前后各 3 段自己的词补（顺序 k-1、k+1、k-2、k+2、k-3、k+3），借来的词标 `near: true`，释义沿用它自己那一段的，不增加 LLM 用量。实现为选词纯函数里的确定性后处理 `keywords.py::fill_from_neighbours`。本机样本文稿（623 段）：平均 1.04 → 5.14 个，满 6 个的段 1 % → 64 %，0 个的段 43 % → 1.3 %，LLM 问题数 571 → 571。同一段里发给 LLM 的词改为按说出的先后排列，这样有没有借词，请求内容完全一样。
  - **Q02**：保留短语动词。**Q04**：已有视频由主会话直接替换服务器上的 `segments.json`，不做上传通道；`rekey` 保证除 `kw` 和 `checks.keywords` 外的所有字段（包级字段、字段顺序、每段的其他字段）原样不变（测试 K-21）。
  - 上面「不凑满 6 个」一条因此更新为：不拿**已掌握的词**凑数，改用邻段的难词补位。
  - `llm.py::Limits.from_env` 的类型标注修正（Pyright）；K-02 示例里的 `translator` 改为不含 `llm:`。
  - 测试 67 个（`tests/test_keywords.py` 34 个）。
