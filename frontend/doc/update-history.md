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
- **Rejected｜放弃**：YouTube IFrame 播放器（不能切换音轨，倍速上限 2）；两个 audio 元素交替（iOS 锁屏下第二个元素无法自动播放）。→ 2026-12-09 改为“前台用两个、iOS 后台退回一个”，见 Era 5。
## Era 5 — smooth English↔Chinese switch｜中英切换不卡（2026-12-09）
- **What**：`driver.ts` 双 `<audio>` 热备；`engine.ts::videoTimeFor` 增加 `Settings` 参数，中文阶段画面按 x0/xch 比例放慢并在段内循环；页面 N 范围 1–10、M 范围 0–10（0 = 不播中文）。
- **Why（作者反馈）**：英文切中文时画面“急速播放”、有时卡顿。
- **Root causes（本地实测：真实 Chrome、每个请求加 400 ms 延迟、冷缓存、60 s，N=1 M=1 xch=1.75）**：
  1. 画面倍速复制音频倍速 → 中文阶段画面 1.75× 狂奔（“急速播放”）。
  2. 单一 `<audio>` 每次切换都换 src → 缓冲被丢弃、重新请求 + 读元数据 + seek → 音频空档 200 ms、`waiting` 4 次（手机网络更差）。
  3. rAF 里的 `syncVideo` 在切换中（busy）也运行，此时 `currentTime` 为 0 → 画面跳到 0:00 再跳回（60 s 内 5 次）。
  4. 音频缓冲时视频继续播，之后被漂移校正硬拉回 → 卡顿；慢网络下 seek 未落地又重复 seek，画面冻住（Fable 5.2 复核补充）。
  5. `play()` 被自己的切换打断（AbortError）时误判为用户暂停。
- **Result｜结果**：配音 最大空档 200 → 50 ms、画面跳 0:00 5 → 0、中文阶段画面倍速 1.75 → 1；TTS 最大空档 200 → 0 ms、跳 0:00 1 → 0。iOS 模拟：前台热备切换，后台只用第一个元素，阶段正常推进。
- **Not the cause｜不是原因**：缺少 HTTP 缓存。媒体已带 `Cache-Control: private, max-age=604800` 并支持 Range；问题是每次换 src 把已缓冲的数据扔掉。
- **Review｜复核**：Fable 5.2 静态审查发现并已修复：iOS 预热失败后切换卡死、预热未完成时被暂停、apply 并发交错、加载中用户暂停被覆盖、监听器堆积、destroy 后仍下载。
- **Open｜未完成**：真机 iPhone 锁屏/CarPlay 验证（backlog G-05）。
- **Layout (2026-12-09, author feedback)**：画面随页面宽度铺满（去掉 `max-w-6xl`）；宽屏右侧一列（`clamp(20rem, 28vw, 30rem)`）上为全文（宽屏默认展开，`max-h-[45vh]` 滚动）、下为关键词，两块同宽；手机单列。左上角返回改为直接回书架（`/`），不再经过 HearYoutube 列表页。关键词区改为两列网格、最多 6 个词，`pos` 改为任意字符串（新增 adv、phrase 标签，未知词性原样显示），词性旁显示 CEFR 等级；从邻近段（±3）借来的词（`near: true`）半透明并标“邻近”，以配合 worker 新的选词规则。
## Era 6 — vocabulary｜词汇表（2026-12-09）
- **What**：关键词旁的“✓ I know it｜我会了”（写入 K-06，状态“初步掌握”，6 秒内可撤销）；已会的词不再作为关键词出现，空位按距离从邻近段（最远 ±6）的本段词补足（`src/lib/hyt/keywords.ts`，纯函数）；全文每段下方显示本段关键词，四种显示方式可选（隐藏 / 英文 / 英文+中文 / 英文+中文+等级，存 `hyt_prefs_v1.tkw`，默认英文+中文）；新页面 `/vocab`（搜索、排序、重新学习）；书架加“词汇表 Vocabulary”按钮。
- **Why**：作者 Q30、Q31。
- **Design**：已会的词保存在服务器（多设备一致），不放 localStorage；词汇表加载失败时关键词照常显示，只隐藏“我会了”按钮并提示。
- **Verify**：单元测试 16/16（新增 5 个）；本地栈 + 浏览器实测：点“我会了”→ 词消失并补位 → 刷新后仍隐藏 → 词汇表页显示（含例句）→ 重新学习后消失；全文四种显示与记忆；书架按钮跳转；手机 390 宽无横向溢出。
