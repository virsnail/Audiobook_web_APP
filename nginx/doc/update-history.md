# C4 gateway · Update history｜更新历史

## Era 1 — single-host compose｜单机 compose（2026-02-02 → 05-19）
`c5071f7` nginx 反代 + certbot；`cc0a48c` 改 nginx 配置；`fc65de3` 上传上限 1717M；`0d3c20f` 去掉 compose `version` 字段。
## Era 2 — behind the host nginx｜挂到宿主机 nginx 之后（2026-11）
`8aa767d` 应用路径 `/ar`；`387199f` nginx 1.27 → 1.30。线上曾直接加了旧路径跳转和 `/dk/` 反代，`820f0bc`（2026-12-08）收回仓库（L-03）。原因未知 — 待作者确认：`/dk/` 为什么挂在 AR 的 nginx 里而不是宿主机 nginx。
## Era 3 — HearYoutube（2026-12-08）
- **What**：`/_hyt_media/hyt/` internal + `/media/books/hyt/` 404；compose 给 backend 传 `HYT_*`。
- **Why**：媒体需要鉴权但要 nginx 原生发送（Range、性能）→ X-Accel；HearYoutube 只给登录用户（作者决定，版权风险控制）。
- **Rejected**：改宿主机 nginx 放大上传上限（VPS 规则不允许动其他站点配置）。
