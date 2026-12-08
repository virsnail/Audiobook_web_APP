# C1 backend · Workflow｜流程（HearYoutube 部分）

## Job lifecycle｜任务生命周期
```mermaid
flowchart TD
  S["hyt.py::submit_job"] --> V{parse_video_id?}
  V -- 否 --> E400[400 不是 YouTube 链接]
  V -- 是 --> EX{同一 video_id 已有 job?}
  EX -- "是, failed" --> RQ[重新排队] --> RET[返回 job]
  EX -- 是 --> RET
  EX -- 否 --> Q{"_storage(): 未满且磁盘 ≥ 20 GB?"}
  Q -- 否 --> E507[507 存储满]
  Q -- 是 --> NB["新建 Book(hyt, is_public) + HytJob(queued) + 标签 HearYoutube"] --> RET
  CL["hyt.py::claim"] --> PK["选最早的 queued（not_before 已到）或 30 分钟无心跳的 processing · SKIP LOCKED"]
  PK -- attempts ≥ 3 --> F[failed]
  PK --> PR[processing, attempts+1]
  PR --> UP["upload_chunk：offset 必须等于 .part 大小，否则 409 {size}"]
  UP --> CO["complete：校验 size + sha256 → _validate_package → 原子改名（segments.json 最后）"]
  CO --> RD["Book ready：标题、频道、时长、段数、封面"]
  PR --> FL["fail：可重试且 attempts<3 → queued + not_before=10×attempts 分钟；否则 failed"]
```

## Sequence: playback media｜播放时的媒体请求
```mermaid
sequenceDiagram
  participant P as C2 player (browser)
  participant N as C4 nginx
  participant B as C1 backend
  P->>N: GET /api/hyt/{book}/media/en.m4a?t=ticket (Range)
  N->>B: proxy /hyt/{book}/media/en.m4a
  B->>B: check_ticket → user, _ensure_book_access, name in whitelist, file exists
  B-->>N: 200 X-Accel-Redirect: /_hyt_media/hyt/{video_id}/en.m4a
  N-->>P: 206 Partial Content (file bytes, nginx sendfile)
```
