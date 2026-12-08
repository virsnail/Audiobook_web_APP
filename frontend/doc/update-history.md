# C2 frontend · Update history｜更新历史

Derived from `git log -- frontend/`.｜由 git 历史整理。

## Era 1 — reader｜阅读器（2026-02-02 → 02-19）
`c5071f7` 初版阅读器与上传；`379864a` seek 修复、自动切章；`0729cb8` 界面英文；`4969601` 代码块展示；`374829a` 自动滚动 + 书签。
## Era 2 — player rewrite and tags｜播放器重构与标签（2026-04-09 → 05-03）
`9502a3d` v2.6 标签 + 播放器重构；`c01ae92` iPhone 界面修复；`979e391` 书架默认按最新排序并记住偏好。
## Era 3 — build and path｜构建与路径（2026-05-19 → 11-12）
`640ee10` Dockerfile 固定 pnpm 11（原因未知 — 待作者确认：为什么不是更新版本）；`8aa767d` 应用挂到 `/ar` 下。
## Era 4 — HearYoutube（2026-12-08）
- **What**：`src/lib/hyt/*`、`src/routes/hyt/*`、书架 HearYoutube 按钮；HearYoutube 书点击进入自己的播放器；连播（PlayAll）跳过 HearYoutube 视频。
- **Why**：作者需求 4–9（N+M、倍速、关键词侧栏、暂停不乱、音频模式、聆听模式）。
- **Design decisions｜设计决定**：纯函数引擎 + 驱动分离（可单测）；单一 `<audio>`（iOS 锁屏）；`busy` 时不报告快照（learnings L-05）；Media Session 的上一首/下一首 = 上一段/下一段（方向盘按键）。
- **Old bug fixed｜修复旧 bug**：书卡"开始阅读"按钮从未生效（learnings L-06），改为 `openBook()`。
- **Media tickets for old books (Q11)**：书架封面、TXT 阅读器音频、EPUB 内容与音频改用 `authStore.mediaUrl`；`chapters.svelte.ts` 只存不带凭据的地址。顺带修复：EPUB 阅读器的音频地址原来不带任何凭据。
- **SvelteKit 3 (2026-12-08)**：Kit 2.70 → 3.5.0、Vite 7 → 8.4.1、vite-plugin-svelte 7.3.3、adapter-node 6.0.6、TypeScript 6.0.3。用官方 `sv migrate sveltekit-3`：配置并入 `vite.config.ts`、`$lib` → `#lib/…ts`、`$app/environment` → `$app/env`、tsconfig 改为继承 `$app/tsconfig`。手工改动：开发示例路径 `${base}/sample` 改为 `SAMPLE_BASE`（`asset()` 只接受具体文件，`resolve()` 只接受路由）。结果：`pnpm audit` 0 个漏洞；svelte-check 错误 21 → 3（剩余 3 个升级前就有）。
  - **Version choice**：pnpm 11 默认拒绝安装刚发布的包（`minimumReleaseAge`，防供应链投毒）。Kit 3.5.1 / adapter-node 6.0.7 发布不到一天，**不要**用 `minimumReleaseAgeExclude` 绕过它，退回 Kit 3.5.0（12-04）/ adapter-node 6.0.6（11-25）；3.5.1 只修开发模式的 Content-Type，6.0.7 改动了线上静态文件的返回方式，等它被别人用一段时间再升。同理不用当天发布的 Vite 8.4.2；TypeScript 用 6.x，因为 Kit 3 只接受 `^6 || ^7.1`，而 7 的最新正式版是 7.0.2。
  - **Verify**：浏览器实测登录跳转、书架封面、TXT/EPUB 阅读器播放、播放全部（`?playlist=`）、HearYoutube N+M（en×2 → zh → 下一段，单一 `<audio>`、视频静音）、聆听模式只取 lite 包；6 个页面零报错；后端回归 59/59。
- **Dependency security (2026-12-08)**：`pnpm update`（不跨大版本）修掉 12/13 个有漏洞的包（kit 2.50→2.70、vite 7.3.8、svelte 5.60、devalue、rollup、postcss…）；`pnpm-workspace.yaml` 用 override 把 postcss-selector-parser 提到 ≥6.1.5。剩余见 backlog B-04。 同时删除了 2026-02 改用 pnpm 后遗留、构建从不使用的 `package-lock.json`（Dependabot 仍按它报 15 个告警）；本项目只认 `pnpm-lock.yaml`。
- **Rejected｜放弃**：YouTube IFrame 播放器（不能切换音轨，倍速上限 2）；两个 audio 元素交替（iOS 锁屏下第二个元素无法自动播放）。
