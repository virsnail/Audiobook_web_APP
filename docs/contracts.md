# Cross-component contracts｜跨组件契约

Every interface between components lives only here. Component docs link here, never copy.
Changing a contract needs a proposal first (root `CLAUDE.md`).｜组件之间的每个接口只记在这里；修改契约先写提案。

## K-01 · C3 worker → C1 backend: jobs API｜任务 API
- **Transport｜传输**：HTTPS `<your-domain>/api/hyt/worker/*`，header `X-Worker-Token: <HYT_WORKER_TOKEN>`（`hmac.compare_digest`；backend 未配置 token 时整个 API 返回 401）。
- **Calls｜调用**

| Call | Request | Response |
|---|---|---|
| `POST /claim` | — | `204` 无任务；`200 {job_id, url, video_id, max_height, attempt}` |
| `POST /jobs/{id}/progress` | `{stage ≤30, message ≤500}` | `{ok}`（同时是心跳 heartbeat） |
| `PUT /jobs/{id}/files/{name}?offset=N` | 原始字节 raw bytes ≤ 16 MiB（worker 用 8 MiB） | `200 {size}`；`409 {size}` = 服务器已有 size 字节，从那里续传 |
| `POST /jobs/{id}/complete` | `{files:{name:{size,sha256}}, title, channel, duration, segments, zh_audio}` | `{ok}`；`409` 大小/校验不符（该文件需重传） |
| `POST /jobs/{id}/fail` | `{error ≤2000, retryable, rate_limited?: bool, retry_after?: 60–86400 s}` | `{ok}`；`rate_limited` → 状态 `queued`、stage `waiting`、`not_before = now + retry_after`（默认 3 h），**不计入尝试次数**；任务创建超过 3 天后按普通失败处理。**最终失败**（不再重试）时 backend 给 `ALERT_EMAIL` 发邮件，写明原因（Q20） |
| `POST /alert`（2026-12-09 起） | `{subject 1–200, detail ≤4000}` | `{ok}`；backend 发告警邮件（同一主题 6 小时内只发一次）。worker 用它报告不属于某个任务失败的问题（依赖自检失败、回滚） |

- **Job states｜状态**：`queued → processing → done | failed`。`processing` 超过 30 分钟无心跳会被重新领取；最多 3 次尝试；可重试失败按 `10 × attempts` 分钟退避（`not_before`）。
- **File names｜文件名白名单**：`video.mp4, en.m4a, zh.m4a, zh_tts.mp3, thumb.jpg, en.json3, zh.json3, segments.json`。`segments.json` 最后移入目录（完成标志）。
- **Producer｜生产方**：C3 `hyt_worker/api.py::ApiClient`、`hyt_worker/main.py::process_job / prepare`
- **Consumer｜消费方**：C1 `app/routers/hyt.py::claim / progress / upload_chunk / complete / fail / worker_alert`
- **Compatibility｜兼容**：只允许新增可选字段；改名或删字段要同时升级两边并在此登记。
- **On failure｜故障**：backend 不可达 → worker 重试 5 次（5–25 s 退避）后放弃本轮，下次 cron 再来；worker 宕机 → 任务停在 `queued`，用户页面显示"等待家中工作机"。磁盘低于 `HYT_MIN_DISK_FREE_GB` → 上传 507。

## K-02 · C3 worker → C1 backend → C2 frontend: package format｜成品包格式
- **Where｜位置**：VPS `media/books/hyt/<video_id>/`（Book.storage_path = `hyt/<video_id>`）。
- **Media files are stored exactly as YouTube served them (red line RL1)**｜媒体文件与 YouTube 原样一致，不转码、不剪切。

| File | Content |
|---|---|
| `video.mp4` | 仅画面 H.264 ≤ 480p（无声） |
| `en.m4a` | 英文原声 AAC |
| `zh.m4a` *或* `zh_tts.mp3` | YouTube 中文配音（与视频同一时间轴）*或* Edge-TTS 合成的中文（CBR MP3，各段首尾相接） |
| `thumb.jpg`, `en.json3`, `zh.json3` | 封面；YouTube 英文/中文字幕原件（zh 可能缺失） |
| `segments.json` | 见下 |

```json
{"schema": 1, "video_id": "…", "source_url": "…", "title": "…", "channel": "…", "duration": 7379.0,
 "created_at": "ISO-8601 UTC", "translator": "google-dict+google-gtx",
 "zh_audio": "dub | tts", "en_captions": "asr | manual",
 "checks": {"en_audio_s": 7379.1, "en_words": 21034, "en_captions_end_s": 7377.2,
            "zh_audio": "youtube dub | edge-tts (<why no dub>)", "zh_captions": "youtube | none (<why>)",
            "zh_tts_s": 1234.5, "zh_tts_bitrate": 48000, "zh_tts_rate": 24000, "zh_tts_voice": "…"},
 "files": {"video": "video.mp4", "en": "en.m4a", "zh": "zh.m4a | zh_tts.mp3", "thumb": "thumb.jpg|null",
           "captions_en": "en.json3", "captions_zh": "zh.json3|null"},
 "segments": [{"i": 0, "start": 0.0, "end": 4.8, "en": "…", "zh": "…", "zh_yt": "…(可选)",
               "kw": [{"pos": "verb|noun|adj|adv|phrase", "word": "as spoken", "lemma": "…", "zh": "…",
                       "cefr": "B1|B2|C1|C2", "rank": 4821, "est": true, "src": "llm|mt", "near": true}],
               "tts": [0.0, 2.1]}]}
```
- **`kw`（2026-12-09 起的新规则；旧包仍然合法）**：每段 0–6 项，数组顺序即显示顺序：先是本段自己的词（按说出来的先后），再是从前后各 3 段借来的词（近的在前），后者带 `near: true`（自己的词没有这个字段；借来的词的 `word` 是它在原段里的原话，本段原文里找不到）。必有 `pos, word, lemma, zh`（`zh` 非空）。`pos` 取值：旧包 `verb|noun|adj`，新包另有 `adv`、`phrase`（短语动词，`word` 是原话如 "figure it out"，`lemma` 是 "figure out"）。新增字段全部可选：`cefr`（`B1|B2|C1|C2`）和 `rank`（词元的词频名次，整数，1 = 最常用）——`phrase` 没有这两项；`est: true` 仅当该词不在 CEFR 词表里、`cefr` 是按名次估计的（否则不出现）；`src` = 释义来源，`llm`（按该词所在段的语境）或 `mt`（词元的机器翻译）。`translator` 字段自此只列免费翻译链，不再含 `llm:<model>`（LLM 只用于关键词，用量记在 `checks.keywords`）。旧包没有这些字段，每段最多 3 项。`checks.keywords`（可选）是 worker 的统计：`{words, near, llm, mt, reused, llm_usage?}`。选词规则见 `hearyoutube-worker/doc/architecture.md`「Key words」。
- **Invariants｜不变量**（backend `_validate_package` 检查）：`schema == 1`；segments 非空；每段 `end > start`；段与段不重叠且按时间排序。`tts` 仅在 `zh_audio == "tts"` 时出现，是 `zh_tts.mp3` 内的秒数区间。`checks`（2026-12-09 起，可选，旧包没有）是 worker 质检的记录，`zh_tts_*` 只在 TTS 时出现；backend 和前端目前不读它。worker 交包前保证（`qc.py`）：英文音频时长与视频一致、英文字幕覆盖视频；TTS 时 `zh_tts.mp3` 全部是同一码率（48 kbit/s）的 MP3 帧，各段 `tts` 区间首尾相接且终点等于文件时长。
- **Producer｜生产方**：C3 `hyt_worker/pipeline.py::build_package`
- **Consumers｜消费方**：C1 `app/routers/hyt.py::complete / get_package`；C2 `src/lib/hyt/engine.ts`、`src/routes/hyt/[bookId]/+page.svelte`
- **Compatibility｜兼容**：新增字段必须可选；破坏性变化 → `schema: 2`，前端同时支持 1 和 2 后再切换。

## K-03 · C1 backend → C2 frontend: HearYoutube user API｜用户 API
- `POST /api/hyt/jobs {url}` → job（同一视频已存在则返回现有 job；失败的会重新排队）；`507` 存储满（`HYT_STORAGE_CAP_GB`）或磁盘低。
- `GET /api/hyt/jobs` → `{jobs[≤50], storage{used_bytes, cap_bytes, disk_free_bytes, min_disk_free_bytes}}`
- `POST /api/hyt/jobs/{job_id}/retry`（提交者或管理员）
- `GET /api/hyt/{book_id}/package[?lite=true]` → K-02 的 JSON + `book_id`；`lite` 只留 `i,start,end,tts`（聆听模式省流量）；未完成 `409`。
- `GET /api/auth/media-ticket`（登录 JWT 放在 header）→ `{ticket, expires}`：24 小时、作用域 `media` 的用户票据。旧书接口 `chapters/{id}/audio`、`cover`、`epub_content/*` 接受 `?t=<ticket>`；旧的 `?token=<JWT>` 只在 2026-12-22（UTC）之前接受（`LEGACY_URL_TOKEN_UNTIL`，Q15），之后一律 401（见 backend backlog G-03）。
- `GET /api/hyt/{book_id}/media-ticket`（登录 JWT 放在 header）→ `{ticket, expires}`：24 小时有效、只对这一本书和这个用户有效的 HMAC 票据（用 `SECRET_KEY` 签名）。
- `GET /api/hyt/{book_id}/media/{name}?t=<ticket>` → 见 K-04。登录 JWT **不得**出现在 URL 里（会进访问日志）。票据过期 → 401，页面刷新即可。
- 复用的旧接口：`GET /api/books`（`book_type == "hyt"`）、`DELETE /api/books/{id}`（删目录 + 级联删 job）、`GET/PUT /api/books/{id}/progress`、`GET /api/books/{id}/cover`。
- **Visibility｜可见性**：HearYoutube 书 `is_public = true`，带一个由管理员拥有的共享标签 `HearYoutube`。

## K-04 · C1 backend → C4 gateway: protected media｜受保护媒体
- Backend 鉴权后返回空响应 + `X-Accel-Redirect: /_hyt_media/hyt/<video_id>/<name>`；nginx `location ^~ /_hyt_media/hyt/ { internal; alias /var/www/media/books/hyt/; }` 发送文件（支持 Range）。
- 公开路径 `/media/books/hyt/` 被 nginx 显式 404，HearYoutube 文件只能经鉴权访问。
- **Producer｜生产方**：C1 `app/routers/hyt.py::get_media`；**Consumer｜消费方**：C4 `nginx/conf.d/app.conf`
- **Compatibility｜兼容**：两边路径必须同时改；media 卷挂载点（backend `/app/media`，nginx `/var/www/media`）不可单独改。

## K-05 · C4 compose → C1 backend: settings｜配置
`HYT_WORKER_TOKEN`（空 = worker API 关闭）、`HYT_STORAGE_CAP_GB`（默认 15）、`HYT_MIN_DISK_FREE_GB`（默认 20）、`ALERT_EMAIL`（告警收件人，空 = `ADMIN_EMAIL`；2026-12-09 起）
由 `docker-compose.yml` 从 `.env` 传入 backend；backend 读 `app/config.py::Settings`。

## K-06 · C1 backend → C2 frontend: personal vocabulary API｜词汇表 API（2026-12-09）
Login required; every row belongs to the caller (nobody sees or changes anyone else's words).｜需登录；每行只属于调用者本人。
| Call | Body / result |
|---|---|
| `GET /vocab` | `{items: [{lemma, pos, zh, cefr, status, book_id, book_title, example, created_at, updated_at}], counts: {known: n}}`, newest first |
| `PUT /vocab/{lemma}` | body `{pos?, zh?, cefr?, status = "known", book_id?, example?}` → the stored item. Idempotent upsert per (user, lemma). `lemma` is lower-cased, `’` → `'`; allowed: letters, space, `-`, `'`, 1–80 chars, else 400. `status` only `known` (= 初步掌握), else 400. `book_id` is kept only if the caller may open that book, else silently `null` |
| `DELETE /vocab/{lemma}` | 204, also when the word was not in the list |
Producer: `backend/app/routers/vocab.py` (table `vocab_entries`, migration `f6a7b8c9d0e1`). Consumers: `frontend/src/lib/vocab/api.ts` (player "I know it", `/vocab` page). Test: `backend/tests/e2e_vocab.py`.
