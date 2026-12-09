# C1 backend · Architecture｜架构

**Role｜职责**：the only owner of the database and the media folder.｜数据库和媒体目录的唯一所有者。

## Runtime｜运行环境
| Item | Value |
|---|---|
| Container｜容器 | `audiobook_backend`（`backend/Dockerfile`，python:3.12-slim + ffmpeg），端口 8000 仅在 compose 网络内 |
| Start｜启动 | `start.sh`：升级 pip 和 edge-tts → `alembic upgrade head` → `uvicorn app.main:app`（用户 appuser） |
| DB | PostgreSQL 17（`audiobook_db`），async SQLAlchemy + asyncpg；迁移用 psycopg2 |
| Media｜媒体 | `/app/media`（宿主机 `./media`），书在 `media/books/<storage_path>/`，HearYoutube 在 `media/books/hyt/<video_id>/` |
| Settings｜配置 | `app/config.py::Settings`，来自环境变量（K-05）；HearYoutube：`HYT_WORKER_TOKEN`、`HYT_STORAGE_CAP_GB`=15、`HYT_MIN_DISK_FREE_GB`=20、`HYT_MAX_HEIGHT`=480 |
| Routers｜路由 | `/auth`、`/books`、`/activity`、`/tags`、`/hyt`（用户）、`/hyt/worker`（worker token）、🆕 `/vocab`（个人词汇表，K-06，表 `vocab_entries`：每个用户每个 lemma 一行，`status = known` = 初步掌握；删用户级联删除，删书只把 `book_id` 置空） |

## Stack｜技术栈
| Part | Choice | Why |
|---|---|---|
| Web | FastAPI 0.165.2 + Starlette 1.10.0（固定）+ uvicorn | 框架选择原有，原因未知 — 待作者确认。2026-12-08 为修安全漏洞从 0.115/0.38 升级；版本经过 issue 核查（0.165.0 的 include_router 404 报告无法复现、已关闭），并用 `tests/e2e_regression.py` 全接口回归 |
| ORM | SQLAlchemy 2 async | 原有 |
| Auth | JWT（**PyJWT**，2026-12-08 替换有未修复漏洞的 python-jose；HS256 令牌格式不变，旧令牌照常有效）放在 header；媒体 URL 用短期票据 `?t=`（`app/utils/media_ticket.py`：旧书作用域 `media`，HearYoutube 作用域 `hyt-media|<book>`） | 媒体元素不能带 header，登录 JWT 不进 URL；旧的 `?token=` 暂时仍接受 |
| HearYoutube media | `X-Accel-Redirect` 交给 nginx 发文件 | 视频几百 MB：Python 逐块转发慢且占 worker；nginx 原生支持 Range |
| HearYoutube upload | 分块 PUT（≤16 MiB）+ sha256 校验 + `.upload/*.part` 原子改名 | 宿主机 nginx 单请求 20 MB 上限；可续传；完成前不暴露半成品 |
| Job queue | 一张表 `hyt_jobs` + `SELECT … FOR UPDATE SKIP LOCKED` | 只有一个工作机，不需要消息队列 |
| Alerts｜告警 | `app/utils/alerts.py`：复用站点 SMTP（`app/utils/email.py`）发给 `ALERT_EMAIL`（空 = `ADMIN_EMAIL`）；同一主题 6 小时内只发一次；请求里用 `alert_later` 不阻塞响应；也可命令行调用（`python -m app.utils.alerts "主题" < 正文`，供 `ops/run_due.sh` 用） | 作者要求失败就发邮件、写明原因（Q20，2026-12-09）；SMTP 已有，不引入新服务 |

## HearYoutube data model｜数据模型
- 每个视频 = 一行 `books`（`book_type="hyt"`, `is_public=true`, `processing_status` processing→ready/failed）+ 一行 `hyt_jobs`（`book_id` 唯一，删书级联删除）。
- 共享标签 `HearYoutube` 由管理员（`ADMIN_EMAIL`）拥有，所有用户只看到一个标签。为此 `PUT /books/{id}/tags` 改为只替换当前用户自己的标签。
- 存储：提交时检查 `media/books/hyt` 总量 < 上限，且磁盘剩余 ≥ 20 GB；上传每块都检查磁盘剩余。

## Failure model｜故障模型
- 任务最终失败（`fail` 不再重试，或 `claim` 发现尝试次数用完）：`_mark_failed` 发告警邮件，含原因、视频链接、尝试次数、提交时间。中途的可重试失败不发。
- SMTP 不可用：告警只写日志（`alert NOT sent`），不影响任务状态。
- Worker 不在线：任务停在 `queued`，不影响其他功能。
- 上传中断：`.part` 文件保留，worker 续传；`complete` 校验大小与 sha256，不符则 409。
- 处理中删书：目录和 job 被删，worker 的下一次调用得到 404，任务结束。
