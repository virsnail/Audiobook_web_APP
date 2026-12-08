# C3 hearyoutube-worker · Workflow｜流程

## Lifecycle｜生命周期
```mermaid
flowchart TD
  C[cron 每 2 分钟] --> M["main.py::cmd_run"]
  M --> L{"work/.lock 拿到?"}
  L -- 否 --> X[退出：上一轮还在跑]
  L -- 是 --> CL["api.py::ApiClient.claim"]
  CL -- 204 --> X2[退出：没有任务]
  CL -- job --> P["main.py::process_job"]
  P --> D["download.py::download_all<br/>video.mp4 / en.m4a / zh.m4a / json3 / thumb"]
  D -- "DownloadError (机器人校验)" --> FN["api.fail retryable=False"]
  D --> S["captions.py::parse_json3 → segment.py::split_sentences → group_chunks → chunk_bounds"]
  S --> K["keywords.py::KeywordPicker.pick"]
  K --> LL{"配置了 LLM key?"}
  LL -- 是 --> L["llm.py::LlmLesson.run：译文 + 关键词语境义"]
  LL -- 否 --> T
  L -- "未完成的段" --> T["translate.py::CachedTranslator → FallbackTranslator（段落 + 关键词词元）"]
  L --> Z
  T -- "全部被限流 RateLimited" --> RL["api.fail rate_limited, retry_after 3 h"]
  T --> Z{"有 zh.m4a?"}
  Z -- 否 --> TTS["tts.py::synthesize → zh_tts.mp3 + 每段 tts 区间"]
  Z -- 是 --> W
  TTS --> W["pipeline.py::build_package 写 segments.json"]
  W --> U["api.py::ApiClient.upload × 每个文件 (8 MiB 块, 409 续传)"]
  U --> CP["api.py::ApiClient.complete"]
  CP --> R[删除 work/&lt;video_id&gt;]
  R --> CL
  P -- 其他异常 --> FR["api.fail retryable=True（后端退避重排）"]
```

## Sequence: one job｜一个任务的时序
```mermaid
sequenceDiagram
  participant W as C3 worker (NAS)
  participant Y as YouTube
  participant G as Google translate / Edge-TTS
  participant B as C1 backend (VPS)
  W->>B: POST /hyt/worker/claim
  B-->>W: {job_id, url, video_id, max_height}
  W->>Y: yt-dlp formats + 3 streams + captions
  W->>B: POST progress (downloading / segmenting / translating …)
  W->>G: translate_batch (≈10–20 requests)
  opt no Chinese dub
    W->>G: Edge-TTS per segment
  end
  loop each file, 8 MiB chunks
    W->>B: PUT files/{name}?offset=N
    B-->>W: 200 {size} | 409 {size} (resume)
  end
  W->>B: POST complete {files: size+sha256, title, …}
  B-->>W: 200 (Book ready) | 409 (re-upload that file)
```
