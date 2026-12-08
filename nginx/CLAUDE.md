# Component C4: gateway｜网关（容器内 nginx + docker-compose）

`nginx/nginx.conf`, `nginx/conf.d/app.conf`, root `docker-compose.yml`. Routes `/ar/`, `/api/`, `/media/`, `/dk/`
and the internal `/_hyt_media/`.｜路由与编排。完整资料在 `doc/`。

## 🚫 Red lines｜红线（唯一记录处）
| 对象 What | 规则 Rule | 原因 Reason | 起始 Since | 何时可重新评估 Revisit when |
|---|---|---|---|---|
| RL3 VPS 安全 | 部署严格按 `doc/architecture.md` §Deploy：服务器规则文件先读；业务冒烟测试前后各跑一次且结果一致；只动 `audiobook_*` 容器；宿主机 nginx 只 reload 不 restart；不 prune | 同一台 VPS 上有在用的业务系统 | 2026-12-08 | 服务器规则变更时 |
| 线上配置先收回 | 部署前在服务器 `git status`；线上有未提交的改动先收回仓库再部署 | learnings L-03 | 2026-12-08 | — |
| `/_hyt_media/` | 必须 `internal`；`/media/books/hyt/` 必须 404 | HearYoutube 内容只给登录用户（K-04） | 2026-12-08 | — |
| `/dk/` 块 | 属于另一个应用（dk-english），保持原样 | 不影响其他软件 | 2026-12-08 | 该应用迁出时 |

## Reading order｜阅读顺序
1. `doc/backlog.md` 2. `doc/workflow-diagram.md` 3. `doc/architecture.md` 4. `doc/update-history.md` 5. `doc/test-suite.md`

## Interfaces｜接口
`../docs/contracts.md`：K-04（X-Accel，消费方）、K-05（compose → backend 配置）。
