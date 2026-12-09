# C4 gateway · Architecture｜架构

**Role｜职责**：the single HTTP entry of the AR stack behind the host nginx.｜宿主机 nginx 之后 AR 的唯一入口。

## Runtime｜运行环境
| Item | Value |
|---|---|
| Container | `audiobook_nginx`（nginx:1.30-alpine），compose 发布 `${HTTP_PORT}` → 80（线上 8123；只经宿主机 nginx 访问） |
| Mounts | `./nginx/nginx.conf`、`./nginx/conf.d`、`./media → /var/www/media:ro` |
| Upstream | `frontend:3000`、`backend:8000`、`dk-english-app-cloud:8000`（另一应用） |
| Body limit | 容器内 `client_max_body_size 1717M`；**宿主机** nginx 约 20 MB（worker 分块 8 MiB 因此而定） |
| Compose project | `audiobook_web_app`；服务 db、backend、frontend、nginx（certbot 未使用） |

## Routes｜路由（`conf.d/app.conf`）
| Location | Target |
|---|---|
| `= /login` `= /register` `= /upload` `^~ /reader/` `^~ /epub-reader/` | 302 到 `/ar…`（旧链接） |
| `/api/` | backend（去掉 `/api` 前缀），超时 300 s |
| `^~ /media/books/hyt/` | **404**（HearYoutube 不公开） |
| `^~ /_hyt_media/hyt/` | `internal`，alias `/var/www/media/books/hyt/`（K-04） |
| `/media/` | 公开 alias（旧书，见 backend B-01） |
| `/` | frontend |
| `/dk/` | dk-english 应用（sub_filter 改写路径） |

## Scheduled tasks｜定时任务（`ops/`）
| 项 | 值 |
|---|---|
| 执行器 | `ops/run_due.sh`，部署用户的 crontab：`17 3 * * *`（UTC） |
| 任务 | `ops/due/YYYY-MM-DD_<slug>.sh`，公共函数在 `ops/due_lib.sh`（T01/T02、AR 健康检查） |
| 状态 | `ops-state/`（不进 git）：`<slug>.done/.failed/.attempts`、`heartbeat` |
| 记录 | `logs/scheduled.log`、`logs/scheduled-<slug>-<n>.log`、`CHANGES.md` |
| 查看 | `ops/run_due.sh --status` |
| 失败告警 | 任务失败（每次重试前都会）发邮件：`sudo -n docker exec -i audiobook_backend python -m app.utils.alerts`，正文含 `RESULT`/`CHECK` 行和最后 60 行输出；是否发出写进日志和 `CHANGES.md`（Q20，2026-12-09） |
| 登记表 | `ops/SCHEDULED.md` |
| 队列看门狗 | `ops/watch_hyt_queue.sh`，crontab `*/10 * * * *`：任务排队超过 2 小时无人领取 → 发邮件；持续时每 24 小时提醒；恢复时再发一封。判断逻辑在 `backend/app/utils/hyt_watch.py`，状态在 `ops-state/hyt-watch.json`，日志 `logs/hyt-watch.log`，发过的邮件记入 `CHANGES.md`（Q24，2026-12-09） |

## Deploy｜部署（VPS，每一步都不能省）
1. 读服务器 `~/CLAUDE.md` 与 `~/VPS-ENVIRONMENT.md`；`free -h; df -h /; docker ps`。
2. **基线**：跑服务器规则里规定的业务冒烟测试（T01 + T02），必须全 PASS，否则停止。
3. 服务器 `cd ~/apps/Audiobook_web_APP && git status`：有未提交改动 → 先收回仓库（L-03）。
4. 推代码：本机 `git push <vps>:/home/ubuntu/apps/Audiobook_web_APP HEAD:refs/heads/deploy-x`；服务器 `git merge --ff-only deploy-x`。
5. 服务器 `.env` 追加 `HYT_WORKER_TOKEN=$(openssl rand -hex 32)`（只做一次；不打印）。
6. 备份数据库：`docker exec audiobook_db pg_dump -U audiobook audiobook | gzip > ~/backups/ar-<date>.sql.gz`。
7. `docker run --rm -v …/nginx:/etc/nginx:ro --add-host backend:127.0.0.1 --add-host frontend:127.0.0.1 --add-host dk-english-app-cloud:127.0.0.1 nginx:1.30-alpine nginx -t`。
8. 🆕 2026-12-09 起用 `bash ops/deploy.sh <label> <服务…>`（服务器上运行：前后各跑 T01+T02、快进到 deploy-x、打回退镜像 `pre-<label>`、构建并只重启这些服务、**把 Docker 构建缓存压到 30 GB**（与 EC `build-image.sh` 相同，作者 A10）、打印回退命令）。等价的手工步骤：`docker compose build backend frontend && docker compose up -d --no-deps backend frontend`；等 backend healthy（迁移自动执行）；`docker exec audiobook_nginx nginx -t && docker exec audiobook_nginx nginx -s reload`。
9. 验收：`/ar/` 200、`/api/health`、`/dk/` 200、HearYoutube 提交页；再跑 T01 + T02，结果与基线一致。失败 → 先回滚（`git checkout <旧提交>` 后重建这两个容器），再查原因。
10. 在服务器 `~/apps/Audiobook_web_APP/CHANGES.md` 记录：日期 · 改了什么 · 为什么 · 回滚点。
