# C2 frontend · Architecture｜架构

**Role｜职责**：all UI under `/ar`.｜`/ar` 下的全部界面。

## Runtime｜运行环境
| Item | Value |
|---|---|
| Container｜容器 | `audiobook_frontend`（node:22-slim，adapter-node，端口 3000，仅 compose 网络内） |
| Build｜构建 | pnpm 11（Dockerfile 固定）；本机 `npx pnpm@11 run build` |
| Base path | `vite.config.ts` → `sveltekit({ paths: { base: '/ar' } })`（SvelteKit 3 起不再有 `svelte.config.js`）；API 用绝对路径 `/api`（不带 `/ar`） |
| Auth | `localStorage` 的 `audiobook_token` / `audiobook_user`；HearYoutube 页面 `ssr = false` |
| Media ticket｜媒体票据 | `authStore.ensureMediaTicket()`（页面加载和登录时；剩余 < 12 h 才更新，避免播放中途换 URL），存 `audiobook_media_ticket`；`authStore.mediaUrl(url)` 给音频/封面/EPUB 加 `?t=`，没有票据时返回空串，票据到了自动更新 |
| Device storage｜本机存储 | `hyt_prefs_v1`（N、M、X0、Xch、中文字幕、模式）；`hyt_pos_<bookId>`（`{state, t, source}`，每次阶段变化和暂停时立即写） |

## HearYoutube player design｜播放器设计
| Module | File | Role |
|---|---|---|
| Engine｜引擎 | `src/lib/hyt/engine.ts` | 纯函数状态机：`tick / jumpTo / seekTo / subtitleFor / videoTimeFor / secondsToBoundary`；无 DOM，可单测 |
| Driver｜驱动 | `src/lib/hyt/driver.ts::HytDriver` | 🆕 2026-12-09：两个 `<audio>`（每个音轨一个）。空闲的那个暂停在该音轨下一次要用的位置并提前缓冲，en↔zh 切换 = 暂停一个、播放另一个（不重新下载、不重启解码器）。**iOS 锁屏/后台**仍只用用户点过的第一个元素切 src（iOS 只允许它在后台出声）。apply 串行执行。静音 `<video>`：中文阶段按英文倍速 x0 在段内循环（不再跟中文 1.75× 跑）；切换中（busy）不跟随、上一次 seek 未完成不再 seek、音频缓冲时画面暂停；边界用精确定时器 + `timeupdate`；busy 时不报告快照 |
| Key words｜关键词 | `src/lib/hyt/keywords.ts` | 🆕 去掉已会的词后，按距离从邻近段（±6）补足到 6 个；全文显示本段词 |
| Vocabulary｜词汇表 | `src/lib/vocab/api.ts`、`src/routes/vocab/+page.svelte` | 🆕 K-06 客户端；`/vocab` 页面；书架“词汇表”按钮 |
| API | `src/lib/hyt/api.ts` | K-03；打开播放器时取一次媒体票据，`mediaUrl()` 用票据（`?t=`），不把登录 JWT 放进 URL |
| Pages | `src/routes/hyt/+page.svelte`、`src/routes/hyt/[bookId]/+page.svelte` | 提交与任务列表（处理中每 5 s 刷新）；播放器（三种模式、设置、Media Session、快捷键；宽屏画面铺满左侧，右列 = 全文 + 关键词（最多 6 个），手机单列；返回直达书架） |

Modes｜模式：**Video｜视频**（画面 + 声音 + 字幕 + 关键词）、**Audio｜音频**（不下载视频）、**Listen｜聆听**（只有声音和大按钮，包用 `?lite=true`）。
Keyword panel shows segment `k` = current segment, or the next one as soon as the previous ended (requirement 6).｜关键词显示第 k 段：正在播放的段，或上一段刚结束后的下一段（需求 6）。

## Stack｜技术栈
| Part | Choice | Why |
|---|---|---|
| Framework | SvelteKit 3.5.0 + Svelte 5.60 runes + Vite 8.4.1 + TypeScript 6 + Tailwind 3 | 框架选择原有。2026-12-08 从 SvelteKit 2 升级以清除最后 5 个安全告警；版本精确锁定（无 `^`），经 issue 核查无影响本应用的未关闭回归。代码里 `$lib` 改为 `#lib/…ts`（`package.json` 的 `imports`） |
| Node | node:22-slim（实测 22.23），SvelteKit 3 要求 ≥ 22.17 | 换镜像前先核对版本 |
| Engine tests | `node --test tests/`（Node ≥ 22.18 直接运行 TS） | 不引入 vitest 依赖 |
