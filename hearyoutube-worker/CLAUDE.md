# Component C3: hearyoutube-worker｜家中工作机

Polls the AR backend for HearYoutube jobs, builds the bilingual package from a YouTube URL and
uploads it.｜轮询 AR 后端的 HearYoutube 任务，从 YouTube 链接生成双语包并上传。完整资料在 `doc/`。

## 🚫 Red lines｜红线（唯一记录处）
| 对象 What | 规则 Rule | 原因 Reason | 起始 Since | 何时可重新评估 Revisit when |
|---|---|---|---|---|
| RL1 媒体文件 | 下载的视频/音频按 YouTube 原样保存：不转码、不剪切、不拼接、不复制成多份；N+M 重复全部由播放器逻辑实现 | 作者要求（文件大小不变，流量与存储可控） | 2026-12-08 | 作者另有决定 |
| RL2 YouTube 身份 | 不使用 cookies、不登录任何 Google 账户；被要求"确认不是机器人"时任务以不可重试失败结束，停下来问作者 | 账户封禁风险 | 2026-12-08 | 作者另有决定 |
| NAS 运行时 | 只用 QTS Python3 App 的 3.12 建 venv；JS 运行时用 Entware QuickJS；不引入需要 glibc > 2.23 的二进制依赖 | NAS glibc 2.23（见 docs/learnings.md L-02） | 2026-12-08 | NAS 固件升级到更新的 glibc 之后 |

碰到红线：引用这一行，说明后果，由作者决定；作者推翻的话，在同一个改动里更新这一行。

## Reading order｜阅读顺序
1. `doc/backlog.md` 2. `doc/workflow-diagram.md` 3. `doc/architecture.md` 4. `doc/update-history.md` 5. `doc/test-suite.md`

## Interfaces｜接口
`../docs/contracts.md`：K-01（任务 API，本组件是调用方）、K-02（成品包格式，本组件是生产方）。
