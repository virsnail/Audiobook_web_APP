# C3 hearyoutube-worker · Update history｜更新历史

## Era 1 — creation｜创建（2026-12-08）
- **What**：新组件。yt-dlp 下载三路原样媒体 + 字幕；规则切分语义段（1–5 句，目标 14 s，上限 26 s，长句 >20 s 按停顿拆）；批量翻译；NLTK 关键词；无配音时 Edge-TTS；分块上传。
- **Why｜为什么**：作者要求"给一个 URL，后台全自动"；VPS 被 YouTube 拒绝（L-01），所以放在家中 NAS（作者 2026-12-08 选择）。
- **Rejected alternatives｜放弃的方案**：VPS + YouTube cookies（封号风险，作者否决）；只在 Mac 上跑（Mac 不总开机）；spaCy（NAS glibc 2.23 装不了）；deno/node（同上）；用 YouTube 的 zh-Hans 自动字幕做中文（经常 429，且碎片化，段数无法与英文一一对应）——保留为 `zh_yt` 参考字段。
- **Do not revert because｜不要改回**：媒体不转码是红线 RL1；中文按"英文段"翻译保证段数一一对应（作者需求 3）。
- **Measured｜实测**：2 小时 3 分的 DOAC 视频在 Mac 上约 3.5 分钟出包：579 段，中位 14 s；有中文配音，三路时长一致（7379 s）。关键词三项齐全 67%（其余是很短的段）。
