# C1 backend · Update history｜更新历史

Derived from `git log -- backend/`.｜由 git 历史整理。

## Era 1 — TXT audiobooks with alignment｜TXT 有声书与对齐（2026-02-02 → 02-08）
`c5071f7` 初版；`379864a` 音频 HTTP Range 支持 seek；`54ae28b`/`22da482` 上传 TXT/MD 后端自动 Edge-TTS 生成音频和对齐；`2695962` 用户活动记录（不记录 IP）；`36f6697` 改密码需邮箱验证码 + 数据审计脚本。

## Era 2 — hardening and accounts｜加固与账户（2026-02-12 → 02-19）
`bcf88c1` 代码安全加固；`3d483e5` 忘记密码；`374829a` 书签。

## Era 3 — tags｜标签（2026-04-09 → 05-19）
`9502a3d` 书籍标签（每用户命名空间）；`3491733` 删书时先删 book_tags；`fc65de3` 上传上限 1.67 GB。原因未知 — 待作者确认：为什么上传上限是 1717M 这个值。

## Era 4 — HearYoutube（2026-12-08）
- **What**：`app/models/hyt.py`（`hyt_jobs`）、迁移 `e5f6a7b8c9d0`（只新增表）、`app/routers/hyt.py`、配置 `HYT_*`。
- **Why**：作者要求给 AR 用户提供 YouTube 双语 N+M 学习；下载只能在家中网络完成（learnings L-01），所以后端只做"任务队列 + 接收 + 鉴权发送"。
- **Changed old code｜改动的旧代码**：`PUT /books/{id}/tags` 只替换当前用户自己的标签（否则作者编辑标签会抹掉管理员的 HearYoutube 标签）；`BookProgressResponse.updated_at` 改为可选（没有进度时 `GET /progress` 原来返回 500）。
- **Media tickets｜媒体票据**：自动安全审查指出登录 JWT 放在媒体 URL 里会进日志；改为 `/media-ticket` 发 24 小时、按书和用户限定的 HMAC 票据。24 小时而不是几分钟：开车一次可能听几个小时，票据过期会让锁屏播放中断。
- **Q11 (2026-12-08)**：作者同意旧书也改用票据：`/auth/media-ticket` 发用户级 24 小时票据（一本书架几十个封面只要一张），每个接口仍按原逻辑检查书的权限。
- **Rate limits (2026-12-08)**：作者同意 Q09a：worker 报告 `rate_limited` 时等 `retry_after`，不计入尝试次数，3 天后放弃。原因：首次上线时 Google 429 两次就耗掉了 3 次中的 2 次。
- **Rejected｜放弃**：在 VPS 下载（被 YouTube 拒绝）；用后端 StreamingResponse 发视频（慢）；一次性大文件上传（宿主机 nginx 20 MB 上限，且不可续传）。
