# Component C2: frontend｜前端（SvelteKit，路径 `/ar`）

Bookshelf, reader, upload; HearYoutube submit page (`/ar/hyt`) and N+M player (`/ar/hyt/<bookId>`).｜书架、阅读器、上传；HearYoutube 提交页和 N+M 播放器。完整资料在 `doc/`。

## 🚫 Red lines｜红线（唯一记录处）
| 对象 What | 规则 Rule | 原因 Reason | 起始 Since | 何时可重新评估 Revisit when |
|---|---|---|---|---|
| RL1 N+M 只靠播放逻辑 | 重复、切换中英文、倍速全部在 `src/lib/hyt/engine.ts` + `driver.ts` 里完成；不请求任何"拼接好的"媒体 | 作者要求（文件不变） | 2026-12-08 | 作者另有决定 |
| 单一 `<audio>` | 声音始终只用一个 `<audio>` 元素（切换 src），`<video>` 永远静音只出画面 | iOS 锁屏/开车时，只有用户启动过的同一个元素能继续播放和切换 | 2026-12-08 | 改用 MSE 或证明双元素在 iOS 锁屏可用时 |
| 暂停不改状态 | 播放状态只有 `{k, phase, rep}`；暂停/恢复不得修改它 | 作者要求：暂停多久回来都不乱 | 2026-12-08 | — |
| 聆听模式省流量 | 聆听模式不渲染 `<video>`、不请求字幕文本和关键词（`?lite=true`） | 作者要求（开车省流量） | 2026-12-08 | — |
| RL4 旧功能 | 书架、阅读器、上传、标签行为保持；HearYoutube 只做加法 | 作者要求 | 2026-12-08 | — |

## Reading order｜阅读顺序
1. `doc/backlog.md` 2. `doc/workflow-diagram.md` 3. `doc/architecture.md` 4. `doc/update-history.md` 5. `doc/test-suite.md`

## Interfaces｜接口
`../docs/contracts.md`：K-02（包格式，消费方）、K-03（用户 API，消费方）、K-06（词汇表 API，消费方）。
