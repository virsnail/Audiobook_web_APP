# C4 gateway · Update history｜更新历史

## Era 1 — single-host compose｜单机 compose（2026-02-02 → 05-19）
`c5071f7` nginx 反代 + certbot；`cc0a48c` 改 nginx 配置；`fc65de3` 上传上限 1717M；`0d3c20f` 去掉 compose `version` 字段。
## Era 2 — behind the host nginx｜挂到宿主机 nginx 之后（2026-11）
`8aa767d` 应用路径 `/ar`；`387199f` nginx 1.27 → 1.30。线上曾直接加了旧路径跳转和 `/dk/` 反代，`820f0bc`（2026-12-08）收回仓库（L-03）。原因未知 — 待作者确认：`/dk/` 为什么挂在 AR 的 nginx 里而不是宿主机 nginx。
## Era 3 — HearYoutube（2026-12-08）
- **What**：`/_hyt_media/hyt/` internal + `/media/books/hyt/` 404；compose 给 backend 传 `HYT_*`。
- **Why**：媒体需要鉴权但要 nginx 原生发送（Range、性能）→ X-Accel；HearYoutube 只给登录用户（作者决定，版权风险控制）。
- **Rejected**：改宿主机 nginx 放大上传上限（VPS 规则不允许动其他站点配置）。

## Era 4 — scheduled ops tasks（2026-12-09）
- **What**：`ops/run_due.sh` 到期任务执行器 + `ops/SCHEDULED.md` 登记表。起因：作者要求"以后要做的事立刻安排、做过的事有记录有闭环"。
- **Design**：任务文件名带日期，到期执行一次；漏跑补跑；失败次日重试，最多 3 次；每次运行写日志并自动追加 `CHANGES.md`；改服务器的任务前后都跑 T01/T02；`--status` 一眼看全部状态和执行器心跳。
- **Rejected**：`at` 命令（重启后可能丢、没有执行记录）；一次性 systemd timer（不进 git、看不到状态）；只写提醒（靠记忆，不闭环）。
- **2026-12-09 failure e-mail（Q20）**：失败的到期任务经后端的 SMTP 发邮件（不在 ops 里另配邮件服务，避免两套凭据）。
- **2026-12-09 queue watchdog（Q24）**：NAS 停机时任务只会排队、不会失败，所以不会触发失败邮件；看门狗补上这个盲区。告警、提醒、恢复三种邮件，形成闭环。放在 VPS 上（而不是 NAS 上），因为要检测的正是 NAS 不在线。
