# Component C1: backend｜后端（FastAPI）

Users, books, tags, progress, sharing; HearYoutube jobs API, package and media authorisation.｜用户、书籍、标签、进度、分享；HearYoutube 任务 API、成品包与媒体鉴权。完整资料在 `doc/`。

## 🚫 Red lines｜红线（唯一记录处）
| 对象 What | 规则 Rule | 原因 Reason | 起始 Since | 何时可重新评估 Revisit when |
|---|---|---|---|---|
| RL1 HearYoutube 媒体 | 服务器上的 `video.mp4 / en.m4a / zh.m4a` 只做原样存放与发送，不转码、不剪切、不复制 | 作者要求：N+M 全靠播放逻辑 | 2026-12-08 | 作者另有决定 |
| RL3 数据库迁移 | Alembic 迁移只能新增（表/可空列）；不删除、不改名、不改类型 | 线上库是唯一数据；VPS 维护规则 | 2026-12-08 | 有完整备份 + 回滚演练并经作者批准时 |
| RL4 旧功能 | txt/zip/epub 书、标签、进度、书签、分享必须继续可用；HearYoutube 只做加法 | 作者要求 | 2026-12-08 | — |
| 媒体路径 | HearYoutube 文件放在 `media/books/hyt/<video_id>/`，`storage_path = hyt/<video_id>` | 旧的删书代码（`books.py::delete_book`）只允许删 `media/books` 下的目录 | 2026-12-08 | 改删书逻辑时一起评估 |

碰到红线：引用这一行，说明后果，由作者决定；作者推翻的话，在同一个改动里更新这一行。

## Reading order｜阅读顺序
1. `doc/backlog.md` 2. `doc/workflow-diagram.md` 3. `doc/architecture.md` 4. `doc/update-history.md` 5. `doc/test-suite.md`

## Interfaces｜接口
`../docs/contracts.md`：K-01（worker API，消费方）、K-02（包格式，校验方）、K-03（用户 API，生产方）、K-04（X-Accel，生产方）、K-05（配置）、K-06（词汇表 API，生产方）。
