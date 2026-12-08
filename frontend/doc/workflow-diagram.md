# C2 frontend · Workflow｜流程（HearYoutube 播放器）

## N+M state machine｜状态机（`engine.ts::tick`）
```mermaid
stateDiagram-v2
  [*] --> normal: k = 0
  normal --> en: t ≥ seg[k].start (N > 0)
  normal --> zh: t ≥ seg[k].start (N = 0, M > 0) · 切到中文源, rate Xch
  en --> en: t ≥ end 且 rep < N · seek start
  en --> zh: t ≥ end 且 rep = N, M > 0 · 切到中文源, seek zhStart, rate Xch
  en --> normal: t ≥ end 且 rep = N, M = 0 · k+1
  zh --> zh: t ≥ zhEnd 且 rep < M · seek zhStart
  zh --> normal: t ≥ zhEnd 且 rep = M · 切回英文源, seek seg[k].end, rate X0, k+1
```
`zhStart/zhEnd` = 段的视频时间（YouTube 配音）或 `seg.tts`（TTS 文件内区间）。暂停只停媒体，不改 `{k, phase, rep}`。

## Driver loop｜驱动循环
```mermaid
flowchart TD
  E["timeupdate / 精确定时器 / rAF"] --> B{busy?}
  B -- 是 --> X[忽略]
  B -- 否 --> T["engine.tick(state, audio.currentTime)"]
  T -- "action" --> A["driver.apply：必要时换 src → 等 loadedmetadata → seek → 设倍速 → play（若用户在播）"]
  T -- "无 action" --> S[schedule 下一个边界定时器]
  A --> V["syncVideo：video 时间 = videoTimeFor(state, t)"]
  A --> P["emit → 页面 persist：阶段变化/暂停立即写 localStorage；服务器进度每 20 s 或暂停时"]
```

## Sequence: open the player｜打开播放器
```mermaid
sequenceDiagram
  participant U as User
  participant P as Player page
  participant B as C1 backend
  U->>P: /ar/hyt/{bookId}
  P->>B: GET /api/hyt/{id}/package (?lite=true in Listen mode)
  B-->>P: segments + files
  P->>P: new HytDriver(audio, video?, …)
  P->>P: restore from localStorage hyt_pos_{id}
  alt no local position
    P->>B: GET /api/books/{id}/progress
  end
  U->>P: ▶ (user gesture unlocks audio)
  P->>B: GET media en.m4a / video.mp4 (Range, via X-Accel)
```
