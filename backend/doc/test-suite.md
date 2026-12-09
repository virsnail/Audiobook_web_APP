# C1 backend · Test suite｜测试

Run｜运行：`docker compose exec backend python -m pytest -q tests`。Manual E2E｜手动端到端：用 scratch compose 起一套本地栈（db + backend + frontend + nginx），再让 worker 指向它（2026-12-08 做过一次，全部通过）。

## Common｜常规
| ID | Name | Input | Expected | Mechanism | Test |
|---|---|---|---|---|---|
| C-01 | 解析 YouTube 链接 | watch/youtu.be/shorts/live/非 YouTube | 正确 id 或 None | `hyt.py::parse_video_id` | `tests/test_hyt_unit.py::test_parse_video_id` |
| C-02 | 包校验 | 合法/空/倒序/重叠/非数字 | 合法通过，其余 400 | `hyt.py::_validate_package` | `test_valid_package`, `test_invalid_package` |
| C-03 | 提交 → 领取 → 上传 → 完成 | 真实视频 | Book ready，标题/时长/段数/封面正确 | `hyt.py` 全流程 | manual（2026-12-08） |
| C-04 | 文件原样（RL1） | 上传后 | 服务器文件 sha256 = worker 原件 | `complete` | manual（2026-12-08） |
| C-05 | 媒体 Range | `Range: bytes=1000-1999` | 206，1000 字节，类型正确 | `get_media` + nginx | manual（2026-12-08） |
| C-06 | 聆听模式包 | `?lite=true` | 只有时间字段（≈ 5% 大小） | `get_package` | manual（481 KB → 24 KB） |
| C-07 | 删书清理 | DELETE /books/{id} | 目录、hyt_jobs、book_tags 都删掉；可重新提交 | `books.py::delete_book` + FK 级联 | manual（2026-12-08） |
| C-08 | 迁移 | 空库 `alembic upgrade head` | 到 `e5f6a7b8c9d0` | alembic | manual（2026-12-08） |

| C-10 🆕 | 词汇表 API | 本地栈，管理员 + 第二个用户 | 增/改（幂等）/列/删；非法单词 400、非法状态 400、超长 422；未登录 401；别人看不到、删不掉；不可见书的链接被丢弃 | `routers/vocab.py` | `tests/e2e_vocab.py`（2026-12-09：21/21） |
| C-11 🆕 | 迁移 | 空库 `alembic upgrade head` | 到 `f6a7b8c9d0e1`（新表 `vocab_entries`） | alembic | manual（2026-12-09） |
| C-09 | 全接口回归 | 本地栈 | 认证、两种上传、阅读、音频、EPUB、进度、书签、标签、分享、活动、HearYoutube + worker 全流程、删除 | 全部 | `tests/e2e_regression.py`（2026-12-08：59/59） |
| C-10 | 旧链接截止日 | `?token=` 访问章节音频/EPUB | 截止日前 200；截止日后 401；`?t=` 票据和 Cookie 不受影响 | `deps.py::legacy_url_token` | `tests/test_hyt_unit.py::test_legacy_url_token_is_honoured_only_before_the_cut_off`；`tests/e2e_regression.py`（`LEGACY_URL_TOKEN_UNTIL` 设到过去再跑一次） |

## Abnormal｜异常
| ID | Name | Input | Expected | Mechanism | Test |
|---|---|---|---|---|---|
| A-01 | 错误 worker token | `X-Worker-Token: wrong` | 401 | `require_worker` | manual |
| A-02 | 媒体无 token / 非白名单名 / 直链 / internal 路径 | — | 401 / 404 / 404 / 404 | `get_media` + nginx | manual（2026-12-08） |
| A-03 | 续传错位 | offset ≠ .part 大小 | 409 `{size}` | `upload_chunk` | not automated |
| A-04 | 校验和不符 | sha256 错 | 409，删除该 .part | `complete` | not automated |
| A-05 | 存储满 | used ≥ cap | 507 | `submit_job` | not automated |
| A-07 | 媒体票据 | 换书 / 过期 / 伪造 / 旧 `?token=` | 401 / 401 / 401 / 422 | `hyt.py::check_ticket` | `test_media_ticket_scoped_to_book_and_time` + manual（2026-12-08） |
| A-08 | 旧书媒体票据 | 章节音频/封面：票据、旧 token、伪造、无凭据 | 200 / 200 / 401 / 401 | `deps.py::get_current_user_token_or_query` | `test_general_media_ticket_scope_and_expiry` + manual（2026-12-08） |
| A-09 | 限流不耗尝试次数 | 连续 5 次 `rate_limited` | 仍 `queued`、stage `waiting`、attempts 不增加、等待期内 claim 返回 204 | `hyt.py::fail` | manual（2026-12-08） |
| A-10 | 任务最终失败发邮件 | 第 3 次失败 | 状态 failed；邮件主题含视频，正文含原因和 "3/3" | `hyt.py::_mark_failed` → `alerts.py::alert_later` | `test_final_job_failure_sends_an_alert_with_the_reason`；线上真实邮件见 update-history Era 7 |
| A-11 | 告警去重 | 同一主题 6 小时内两次 | 只发第一次；命令行调用不去重 | `alerts.py::send_alert` | `test_alerts_go_to_alert_email_and_repeats_are_suppressed` |
| A-12 | 发件人只写了名字 | `SMTP_FROM=AudioBook Reader APP` | `From: AudioBook Reader APP <SMTP_USER>` | `email.py::from_header` | `test_from_header_always_carries_an_address` |
| A-13 | 队列卡住 | 排队 2 小时无人领取 → 10 小时 → 26 小时 → 被领取 | 告警 → 不重复 → 每日提醒 → 恢复邮件 | `hyt_watch.py::decide` | `test_queue_watchdog_alerts_reminds_and_closes` |
| A-14 | 不该报的等待 | 限流退避中；重试刚到期；处理中断 2.5 小时 | 前两个不报；第三个报 | `hyt_watch.py::waiting_since` | `test_queue_watchdog_ignores_back_off_and_catches_a_dead_processing_job` |
| A-06 | 无进度时读进度 | 新书 | 200 默认值（以前 500） | `books.py::get_progress` | manual |
