# C1 backend · Update history｜更新历史

Derived from `git log -- backend/`.｜由 git 历史整理。

## Era 1 — TXT audiobooks with alignment｜TXT 有声书与对齐（2026-02-02 → 02-08）
`c5071f7` 初版；`379864a` 音频 HTTP Range 支持 seek；`54ae28b`/`22da482` 上传 TXT/MD 后端自动 Edge-TTS 生成音频和对齐；`2695962` 用户活动记录（不记录 IP）；`36f6697` 改密码需邮箱验证码 + 数据审计脚本。

## Era 2 — hardening and accounts｜加固与账户（2026-02-12 → 02-19）
`bcf88c1` 代码安全加固；`3d483e5` 忘记密码；`374829a` 书签。

## Era 3 — tags｜标签（2026-04-09 → 05-19）
`9502a3d` 书籍标签（每用户命名空间）；`3491733` 删书时先删 book_tags；`fc65de3` 上传上限 1.67 GB。原因未知 — 待作者确认：为什么上传上限是 1717M 这个值。

## Era 7 — failure alerts by e-mail (2026-12-09)
- **What**：Q20（作者 2026-12-09："失败就给我发邮件，写明失败的原因"）。新增 `app/utils/alerts.py`、`ALERT_EMAIL` 配置、worker 接口 `POST /api/hyt/worker/alert`（K-01）；`hyt.py::_mark_failed` 在任务最终失败时发邮件。
- **Fixed on the way｜顺带修复**：服务器 `.env` 的 `SMTP_FROM` 填的是显示名（不是邮箱地址），旧代码把它当地址放进 `From: <…>`，邮件头不合法。`email.py::from_header` 现在：`SMTP_FROM` 含 `@` 就当地址，否则当显示名、地址用 `SMTP_USER`。`send_email` 现在返回是否发送成功（原来总是 None）。
- **Why only the final failure｜为什么只在最终失败时发**：可重试的失败多数会自己恢复（限流、网络），每次都发会把真正需要处理的邮件淹没。
- **Verify**：单元测试 19 个（新增 3 个：发件人头、收件人与去重、最终失败邮件内容）。

## Era 8 — queue watchdog (2026-12-09)
- **What**：Q24（作者同意）。`app/utils/hyt_watch.py::decide`：排队（或处理中断后无人接手）超过 2 小时 → 告警；持续时每 24 小时提醒；恢复时发"已恢复"。重试退避和限流等待（`not_before` 在未来）不算卡住。由 VPS cron 每 10 分钟调用（`ops/watch_hyt_queue.sh`），状态存在宿主机，邮件发送失败时下次再发。
- **Why not inside the web process｜为什么不放在 web 进程里**：命令行 + cron 只有一个实例，不会因为多个 worker 进程重复发信；web 重启不影响状态。

## Era 6 — legacy URL token cut-off (2026-12-09)
- **What**：Q15（作者 2026-12-09 批准）：`?token=<登录 JWT>` 的媒体链接只在 `LEGACY_URL_TOKEN_UNTIL`（默认 2026-12-22，UTC）之前接受，之后等同于没带凭据。三处入口共用 `deps.py::legacy_url_token`；EPUB iframe 用的 Cookie 不受影响。每次使用都记一条 warning，可以对照真实流量。
- **Why a date switch**：今天部署、今天测完，到期不需要再部署；到期验证由定时任务 SCH-02 自动完成（见 `ops/SCHEDULED.md`）。
- **Verify**：单元测试 16 个；`tests/e2e_regression.py` 按日期判断预期，截止日前后（用环境变量把截止日设到过去）各跑一遍，均 60/60。

## Era 5 — dependency security (2026-12-08)
- **What**：Dependabot 报 116 个告警。线上容器实测 9 个有漏洞的包：starlette 0.38.6（14）、python-multipart 0.0.12（14）、python-jose 3.3.0（6，含无修复的）、ecdsa（无修复）、pymdown-extensions、aiosmtplib、markdown、orjson、pytest。升级为 FastAPI 0.165.2 / Starlette 1.10.0 / python-multipart 0.0.34 / aiosmtplib 5.1.3 / pytest 9.2.0；python-jose → PyJWT 2.15.1（ecdsa 随之移除）；删除从未被代码引用的 markdown、pymdown-extensions、orjson。升级后 pip-audit 0 个漏洞。
- **Verify**：`tests/e2e_regression.py` 59/59；路由集合与旧版本完全一致；python-jose 签发的令牌被 PyJWT 接受；aiosmtplib 5 调用方式兼容。
- **Transitive floors**：`requirements.txt` 末尾加了 aiohttp/anyio/certifi/idna 的最低安全版本。线上本来就是更高版本，加它是为了让任何一次新构建都不可能解析到有漏洞的旧版（osv-scanner 对未加下限的文件会推算出旧版本并告警）。
- **Note**：FastAPI 0.165 起 `app.routes` 里是 `_IncludedRouter` 对象而不是逐条路由——不要用 `app.routes` 列路由，用 `/openapi.json`。

## Era 4 — HearYoutube（2026-12-08）
- **What**：`app/models/hyt.py`（`hyt_jobs`）、迁移 `e5f6a7b8c9d0`（只新增表）、`app/routers/hyt.py`、配置 `HYT_*`。
- **Why**：作者要求给 AR 用户提供 YouTube 双语 N+M 学习；下载只能在家中网络完成（learnings L-01），所以后端只做"任务队列 + 接收 + 鉴权发送"。
- **Changed old code｜改动的旧代码**：`PUT /books/{id}/tags` 只替换当前用户自己的标签（否则作者编辑标签会抹掉管理员的 HearYoutube 标签）；`BookProgressResponse.updated_at` 改为可选（没有进度时 `GET /progress` 原来返回 500）。
- **Media tickets｜媒体票据**：自动安全审查指出登录 JWT 放在媒体 URL 里会进日志；改为 `/media-ticket` 发 24 小时、按书和用户限定的 HMAC 票据。24 小时而不是几分钟：开车一次可能听几个小时，票据过期会让锁屏播放中断。
- **Q11 (2026-12-08)**：作者同意旧书也改用票据：`/auth/media-ticket` 发用户级 24 小时票据（一本书架几十个封面只要一张），每个接口仍按原逻辑检查书的权限。
- **Rate limits (2026-12-08)**：作者同意 Q09a：worker 报告 `rate_limited` 时等 `retry_after`，不计入尝试次数，3 天后放弃。原因：首次上线时 Google 429 两次就耗掉了 3 次中的 2 次。
- **Rejected｜放弃**：在 VPS 下载（被 YouTube 拒绝）；用后端 StreamingResponse 发视频（慢）；一次性大文件上传（宿主机 nginx 20 MB 上限，且不可续传）。

## 2026-12-09 — personal vocabulary｜个人词汇表
- **What**：新表 `vocab_entries`（迁移 `f6a7b8c9d0e1`，只新增，符合 RL3）与 `/vocab` 接口（K-06）。
- **Why（作者）**：在 HearYoutube 关键词旁点“我会了”，该词以后不再显示，并保存进词汇表的“初步掌握”；书架上要有“词汇表”按钮。
- **Design｜设计**：按 (用户, lemma) 唯一，PUT 幂等；状态只有 `known`，以后要加“生词”等状态只需扩展 `VOCAB_STATUSES`（加法）。`book_id` 只在调用者能打开那本书时保存（同播放器的权限规则），避免通过词汇表看到别人私有书的标题；删书时 `SET NULL`，词仍算已会。
- **Verify**：本地栈（postgres 16 + 本分支后端）迁移成功；`tests/e2e_vocab.py` 21/21；原有单元测试 21/21。
