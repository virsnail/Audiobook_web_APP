# Learnings｜AI 在本项目犯过或险些犯的错

Format｜格式：wrong assumption → what is true → how to check next time｜错误假设 → 事实 → 下次怎么查。

| # | Wrong assumption｜错误假设 | Truth｜事实 | Check｜怎么查 |
|---|---|---|---|
| L-01 | 云主机能直接用 yt-dlp 下载 YouTube | 数据中心 IP 被 YouTube 要求"登录确认不是机器人"；家庭网络正常（2026-12-08 实测） | 在目标机器上 `yt-dlp -J <url>` 看是否报 "Sign in to confirm" |
| L-02 | NAS 能装任意 Python wheel / deno | NAS glibc 2.23：manylinux_2_28 wheel 装不上或静默退回纯 Python；deno、node ≥20 跑不了 → 用 Entware QuickJS、NLTK | `ldd --version`；装完检查扩展模块文件名是否 `.so` |
| L-03 | 仓库里的 `nginx/conf.d/app.conf` 就是线上配置 | 线上曾被直接改过（`/ar` 跳转、`/dk/` 反代）却没提交；已于 2026-12-08 收回仓库 | 部署前在服务器 `git status` / `git diff`，有差异先收回仓库 |
| L-04 | 仓库 git 身份没问题 | 历史提交用了真实 gmail 作为作者邮箱；已改为 noreply（只影响新提交，旧历史未改写） | `git log --format='%an <%ae> %cn <%ce>'` |
| L-05 | 一个 `<audio>` 切换 src 后可立即读 currentTime | 加载期间 currentTime 为 0，若此时保存进度会存成 0 → driver 在 busy 时不发快照 | 播放器 E2E：切到中文阶段时刷新页面，看能否回到原位 |
| L-07 | 本机从源码跑通 = NAS 上也能跑 | NAS 上是 `pip install .`（非可编辑安装），`__file__` 在 `venv/site-packages` 里，按它找 `.env` 找不到；首次上线时 cron 每次静默退出 | 部署后在 NAS 上 `venv/bin/python -c "from hyt_worker.main import ROOT; print(ROOT)"`，再看 `logs/worker.log` 是否有新行 |
| L-08 | `translators` 包是 Google 之外的保底 | 它默认的引擎就是 Google，和 gtx 一起被 429；家里 Mac 和 NAS 共用一个公网 IP，本机测试也会消耗同一份限额 | 保底必须是别家服务（bing / alibaba）；看日志里每个后端的名字 |
| L-09 | Google 免费翻译的 429 一定是我们请求太多 | 2026-09 起 Google 对 `client=gtx` 这个标识本身返回 429，与 IP 和用量无关；换成 `dict-chrome-ex` 就正常 | 出现 429 先查各项目的 issue（gtt #43、QTranslate #433），在目标机器上每个接口只发 1 次请求对比 |
| L-15 🆕 | 作者在聊天里同意了功能，就可以直接改契约/跨组件写代码 | 根 `CLAUDE.md` 要求：涉及契约、数据格式或跨组件，先写 `docs/changes/<日期>-<slug>/proposal.md`，作者批准后才动代码。2026-12-09 两次漏掉（K-02 关键词、K-06 词汇表），事后补记 | 动手前自问：这次是否改了 `docs/contracts.md`、数据库表或不止一个组件？是 → 先写提案并请作者批准具体方案（不只是批准需求） |
| L-14 🆕 | 卡顿是因为没有缓存，加缓存就好 | HTTP 缓存早就有（7 天、Range）；卡顿来自每次切换换 src 丢掉缓冲、切换中视频跟随无效时钟、画面跟中文倍速跑。先量化（空档 ms、跳 0:00 次数、画面倍速）再下结论 | 本地 bench：真实 Chrome + 延迟中间件，新旧 driver 对比同一组指标 |
| L-13 | 免费翻译接口要么成功、要么报错（429/5xx） | 谷歌会静默返回 HTTP 200 + 空字符串，条数完全正确 | 对任何外部服务的结果，除了格式还要核对**内容**（这里：非空原文必须有非空译文）；上线后抽查成品，不只看任务状态是 done |
| L-12 | 用 `pip-audit --no-deps` 审计 `requirements.txt` 就够了 | `--no-deps` 只查文件里直接列出的包；间接依赖（torch、mlx…）完全漏掉。`uv.lock` 还会锁定 optional extra 里的包，GitHub 照样告警 | 审计**实际安装的环境**（容器/NAS 的 `pip freeze`），或先 `uv pip compile` 解析出完整版本再审计；再用 `osv-scanner scan source -r .` 交叉检查整个仓库 |
| L-11 | `pnpm add pkg@<exact>` 只是装上指定版本 | pnpm 11 遇到发布不足 1 天的版本时，会**悄悄**往 `pnpm-workspace.yaml` 写 `minimumReleaseAgeExclude`，等于关掉防投毒保护 | 每次 `pnpm add/update` 后看 `git diff pnpm-workspace.yaml`；出现这一项就删掉并改用更早的版本（锁文件里已有新版本时，先从 main 恢复锁文件再 `pnpm install`） |
| L-10 | 用本机 `gh` 查 Dependabot 告警 | 本机 `gh` 登录的是另一个 GitHub 账户；用它访问本仓库会把两个账户关联起来（隐私红线） | 用 `pnpm audit` / `pip-audit`（同一个公开漏洞库）在本地或容器里审计实际安装的包 |
| L-06 | 书卡"开始阅读"按钮可用 | 它调用的处理函数遇到 button 就 return，按钮一直无效（旧 bug，2026-12-08 修复） | 点按钮看是否跳转 |
