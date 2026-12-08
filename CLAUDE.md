# AudioBook Reader (AR) + HearYoutube｜有声书阅读器 + 双语听力

项目级别：**L3（长期运行、多组件）** —— 按 `project-knowledge-base` 技能维护文档。

One line｜一句话：a self-hosted audiobook reader at `/ar` (txt/zip/epub books with synced text) plus
**HearYoutube**, which turns a YouTube video into a bilingual N+M listening lesson.｜自托管有声书阅读器（`/ar`），
外加 HearYoutube：把 YouTube 视频变成"英文 N 遍 + 中文 M 遍"的双语听力课。

## Component map｜组件地图
| 组件 Component | 路径 Path | 职责 Role | 怎么运行 How | 运行在哪 Where |
|---|---|---|---|---|
| C1 backend | `backend/` | FastAPI：用户、书籍、标签、进度；HearYoutube 任务 API、包与媒体鉴权 | docker 容器 `audiobook_backend` | VPS |
| C2 frontend | `frontend/` | SvelteKit（`/ar`）：书架、阅读器、HearYoutube 提交页和 N+M 播放器 | docker 容器 `audiobook_frontend` | VPS |
| C3 hearyoutube-worker | `hearyoutube-worker/` | 家中工作机：下载 → 语义切分 → 翻译 → 关键词 →（无配音时 TTS）→ 分块上传 | cron 每 2 分钟 | 家中 NAS（QNAP，aarch64） |
| C4 gateway & ops | `nginx/` + `docker-compose.yml` + `ops/` | 容器内 nginx：`/ar/`、`/api/`、`/media/`、内部 `/_hyt_media/`；compose 编排；到期任务执行器 `ops/run_due.sh`（登记表 `ops/SCHEDULED.md`） | docker 容器 `audiobook_nginx`；cron 每天 03:17 UTC | VPS |

每个组件目录都有 `CLAUDE.md`（红线 + 阅读顺序）和 `doc/`（五件套）。组件之间的接口只记在 `docs/contracts.md`。

```mermaid
flowchart LR
  U[浏览器 Browser] -- "HTTPS · 宿主机 nginx" --> G[C4 gateway nginx]
  G -- "/ar/*" --> F[C2 frontend]
  G -- "/api/* (K-03)" --> B[C1 backend]
  B -- "X-Accel-Redirect (K-04)" --> G
  G -- "/_hyt_media/* 文件" --> U
  W[C3 worker @ NAS] -- "K-01 轮询任务 / 分块上传 · HTTPS" --> G
  W -- "yt-dlp · 家庭网络" --> Y[(YouTube)]
  B --> DB[(PostgreSQL)]
  B --> M[(media/books/hyt/&lt;id&gt;)]
```

## Global rules｜全局规则
- **每次会话开始**：`ssh <vps> ~/apps/Audiobook_web_APP/ops/run_due.sh --status`，把结果同步到 `ops/SCHEDULED.md` 的状态列，失败的任务先处理。
- **以后要做的事当天排期**：写成 `ops/due/YYYY-MM-DD_<slug>.sh`（自带验证，输出 `RESULT`/`CHECK` 行）并登记到 `ops/SCHEDULED.md`；不能自动做的（需要改代码）也登记，并写明触发条件。
- 改任何组件之前：先读它的 `CLAUDE.md`，再按需读 `doc/`。
- 改动涉及红线、`docs/contracts.md` 里的契约、磁盘上的数据格式，或者跨了不止一个组件：先在
  `docs/changes/<日期>-<slug>/proposal.md` 写提案，作者批准后才动代码。
- 文档和代码在同一个 commit 里更新；纯重构不需要改文档的，在回复里明说。AI 犯过的错记在 `docs/learnings.md`。
- **隐私（本仓库公开，GitHub 账户 virsnail）**：提交作者/邮箱只用 `virsnail` + GitHub noreply 邮箱；
  提交一律 `TZ=UTC git commit …`；仓库里不出现真实姓名、域名、IP、主机名、家庭网络信息——用占位符
  （`<your-domain>`、`<NAS_IP>`、`192.0.2.10`）。推送前扫描工作区和全部历史。
- **VPS 维护**：服务器上的 `~/CLAUDE.md` 和 `~/VPS-ENVIRONMENT.md` 是服务器规则的唯一来源，部署前必读
  （含"每次维护前后跑业务冒烟测试"的要求）。只能 reload、不能 restart 宿主机 nginx。

## Commands｜命令
| What｜做什么 | Command｜命令 |
|---|---|
| Frontend engine tests｜播放引擎单测 | `cd frontend && node --test tests/` |
| Frontend type check / build | `cd frontend && npx pnpm@11 run check` / `npx pnpm@11 run build` |
| Backend unit tests (in container) | `docker compose exec backend python -m pytest -q tests` |
| Worker tests | `cd hearyoutube-worker && uv sync && .venv/bin/python -m pytest -q` |
| Worker local dry run (no server) | `.venv/bin/hyt-worker local <youtube-url> <out-dir>` |
| Worker deploy to NAS | `hearyoutube-worker/deploy/install_nas.sh <user>@<NAS_IP> <port>` |
| Server deploy | see `nginx/doc/architecture.md` §Deploy｜部署 |

## Environment｜环境
- Secrets｜密钥：VPS 上 `<app>/.env`（`DB_PASSWORD`、`SECRET_KEY`、`HYT_WORKER_TOKEN` …）；NAS 上
  `hearyoutube-worker/.env`（`HYT_WORKER_TOKEN`）。都不进仓库，chmod 600。
- Legacy docs｜旧文档：`README.md`（对外介绍）、`docs/CLOUD_DEPLOYMENT.md`、`docs/LOCAL_DEPLOYMENT.md`（部署手册）。
