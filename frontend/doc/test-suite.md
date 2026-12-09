# C2 frontend · Test suite｜测试

Run｜运行：`node --test tests/`（`tests/hyt-engine.test.ts` 11 个 + `tests/hyt-keywords.test.ts` 5 个）。

## Common｜常规
| ID | Name | Input | Expected | Mechanism | Test |
|---|---|---|---|---|---|
| C-01 | N=2, M=1 配音 | 3 段含间隙 | 每段英文 2 遍、中文 1 遍（1.75×）、间隙只播 1 遍、回到段尾继续 | `engine.ts::tick` | `N=2, M=1 with the dub…` |
| C-02 | TTS 模式 | M=2 | 中文播放 `seg.tts` 区间 | `tick`, `zhRange` | `TTS mode plays…` |
| C-03 | N=0 / M=0 | — | 跳过对应阶段 | `tick` | `N=0 skips…` |
| C-04 | N=M=0 | — | 普通连续播放 | `tick` | `N=M=0 is plain playback…` |
| C-05 | 长暂停 | 重复中暂停 1000 个 tick | 状态不变、结果与不暂停相同 | `tick` | `a long pause…` |
| C-06 | 关键词段 | 间隙中 | 显示下一段 | `segmentAt` | `segmentAt picks…` |
| C-07 | 跳段/拖进度 | — | 正确阶段 | `jumpTo`, `seekTo` | `jumpTo and seekTo` |
| C-08 | 中文字幕选项 | zhSubs true/false | 中文阶段显示中/英 | `subtitleFor` | `subtitles…` |
| C-09 | TTS 画面循环 | — | 视频在段内循环 | `videoTimeFor` | `TTS Chinese phase loops…` |
| C-09a 🆕 | 中文阶段画面速度 | 配音，xch=1.75 | 画面按 x0 走（1 s 墙钟 = 1 s 画面），段内循环 | `videoTimeFor(…, settings)` | `Chinese phase picture runs at the English speed…` |
| C-09b 🆕 | M=0 | N=1、3、10 | 从不进入中文阶段，不切源 | `tick` | `M=0 with N=1..10…` |
| C-17 🆕 | 中英切换流畅度（bench） | 真实 Chrome，400 ms 延迟/请求，冷缓存，60 s，配音和 TTS | 最大音频空档 ≤ 50 ms；画面不跳 0:00；中文阶段画面倍速 = x0 | `driver.ts` | manual bench（2026-12-09 通过；旧版 200 ms / 5 次 / 1.75） |
| C-20 🆕 | 我会了 / 补位 | `tests/hyt-keywords.test.ts` | 本段词在前、近处优先、同距离先前后后；忽略包里的 near；已会的词跳过并从更远处补足；上限 6；首尾段 | `keywords.ts` | 5 个单元测试 |
| C-21 🆕 | 词汇表联调 | 本地栈 + 浏览器 | 我会了 → 消失并补位 → 刷新仍隐藏 → `/vocab` 显示 → 重新学习；全文关键词四种显示；书架按钮 | page + `/vocab` | manual（2026-12-09 通过） |
| C-19 🆕 | 播放页布局 | 模拟包（6 个关键词），1700×1000 与 390×844 | 宽屏：视频宽 1145 px 占满左侧，右列 476 px（全文在上、关键词 6 个在下）；手机：无横向溢出，右列排到控制按钮下方；返回链接指向书架 `/ar/` | page | manual（2026-12-09 通过，Playwright 截图） |
| C-18 🆕 | iOS 模拟 | `IOS = true`，前台 / 后台 | 前台热备切换；后台只用第一个元素换 src，阶段推进 | `driver.ts` | manual bench（2026-12-09 通过）；真机见 backlog G-05 |
| C-10 | 浏览器实测 N+M | Chromium，真实包 | en1 → en2 → zh@1.75 → 下一段 en1 | `driver.ts` | manual（2026-12-08 通过） |
| C-11 | 暂停 6 s 后继续 | 中文阶段 | 继续中文并进入下一段 | `driver.ts` | manual（2026-12-08 通过） |
| C-12 | 刷新恢复 | 中文阶段暂停后刷新 | 同段、同阶段、同秒数、同源、同倍速 | page `persist/restorePosition` | manual（2026-12-08 通过） |
| C-13 | 聆听模式 | 切换 | 无 video、无关键词、只取 lite 包 | page | manual（2026-12-08 通过） |
| C-14 | 手机布局 | 390×844 | 视频、字幕、按钮、关键词纵向排列 | page | manual（2026-12-08 通过） |

| C-15 | 旧书媒体票据 | 书架封面、TXT 阅读器、EPUB 阅读器 | 所有媒体 URL 带 `t=`、不含 `token=`；封面 200、音频播放、EPUB 正文显示 | `auth.svelte.ts::mediaUrl` | manual（2026-12-08，本地栈） |

| C-16 | 框架升级全页面巡检 | 本地栈 + 种子数据（TXT、EPUB、真实小视频） | 登录跳转、书架、阅读器、EPUB、播放全部、HearYoutube N+M 和聆听模式全部正常；6 个页面无 JS 错误、无失败请求 | 全部页面 | manual（2026-12-08，SvelteKit 3 升级时通过） |

## Abnormal｜异常
| ID | Name | Expected | Test |
|---|---|---|---|
| A-01 | 媒体加载超时（20 s） | 抛错，页面不崩 | not automated |
| A-02 | 包未完成（409） | 显示错误和返回链接 | not automated |
| A-03 | 未登录 | 跳转登录页 | manual |
| A-04 | iPhone 锁屏 + 方向盘按键 | 继续 N+M；上/下一首 = 上/下一段 | not automated — 作者实测 |
