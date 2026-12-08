# C1 backend · Backlog

## Bugs
| ID | Bug | Severity | Notes |
|---|---|---|---|
| B-01 | 旧书的 `/media/books/<storage>/…` 无需登录即可直接访问（nginx `/media/` 公开 alias） | 中（旧问题） | HearYoutube 目录已单独屏蔽；旧书是否要收紧由作者决定 |
| B-02 | 日志里有 passlib "error reading bcrypt version" 警告 | 低（旧问题） | passlib 与 bcrypt 4.x 不兼容的已知警告，不影响登录 |

## Gaps｜缺口
| ID | Gap | Notes |
|---|---|---|
| G-01 | 没有后端集成测试框架（只有 `tests/test_hyt_unit.py`） | 现在用本地 docker 栈手动验证（见 test-suite） |
| G-02 | `_storage()` 每次遍历目录求大小 | 视频数 < 100 时可以忽略 |
| G-03 | 旧书的音频接口仍用 `?token=<JWT>`（7 天有效），会进 nginx 访问日志 | HearYoutube 已改为短期票据（2026-12-08）；旧书是否跟进由作者决定 |

## Ideas
| ID | Idea |
|---|---|
| I-01 | 用户页显示 worker 最后心跳时间（配合 C3 G-01） |
