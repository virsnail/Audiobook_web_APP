# C1 backend · Backlog

## Bugs
| ID | Bug | Severity | Notes |
|---|---|---|---|
| B-🆕 2026-12-09 | 给不存在的书保存/读取进度返回 500，应为 404（`/books/{id}/progress`；本地栈联调时发现，旧问题） | 低 | 只影响错误的书 ID |
| B-01 | 旧书的 `/media/books/<storage>/…` 无需登录即可直接访问（nginx `/media/` 公开 alias） | 中（旧问题） | HearYoutube 目录已单独屏蔽；旧书是否要收紧由作者决定 |
| B-02 | 日志里有 passlib "error reading bcrypt version" 警告 | 低（旧问题） | passlib 与 bcrypt 4.x 不兼容的已知警告，不影响登录 |

## Gaps｜缺口
| ID | Gap | Notes |
|---|---|---|
| G-01 | 没有后端集成测试框架（只有 `tests/test_hyt_unit.py`） | 现在用本地 docker 栈手动验证（见 test-suite） |
| G-02 | `_storage()` 每次遍历目录求大小 | 视频数 < 100 时可以忽略 |
| G-03 | 旧的 `?token=<JWT>` 兼容代码还在 | 2026-12-22 起已由 `LEGACY_URL_TOKEN_UNTIL` 自动停用（Q15，2026-12-09 部署）；SCH-02 验证通过后删除 `deps.py::legacy_url_token` 及其调用和该配置项（SCH-03） |

## Ideas
| ID | Idea |
|---|---|
| I-01 | 用户页显示 worker 最后心跳时间（配合 C3 G-01） |
