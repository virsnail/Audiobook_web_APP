# C3 hearyoutube-worker · Workflow｜流程

## Lifecycle｜生命周期
```mermaid
flowchart TD
  C[cron 每 2 分钟] --> M["main.py::cmd_run"]
  M --> L{"work/.lock 拿到?"}
  L -- 否 --> X[退出：上一轮还在跑]
  L -- 是 --> CL["api.py::ApiClient.claim"]
  CL -- 204 --> X2[退出：没有任务]
  CL -- job --> UP["main.py::prepare → upgrade.py::ensure_latest<br/>pip 升级 → selftest.py → (失败) 试最新 → 回滚"]
  UP -- "回滚/自检失败" --> AL["api.alert → 后端发邮件"]
  UP --> CH["子进程 hyt-worker job → main.py::process_job"]
  CH --> P["main.py::process_job"]
  P --> D["download.py::download_all<br/>video.mp4 / en.m4a / json3 / thumb"]
  D --> ZX["download.py::_zh_extras<br/>中文配音、中文字幕各试 3 次"]
  D -- "DownloadError (机器人校验)" --> FN["api.fail retryable=False"]
  ZX --> Q1{"qc.py::check_english<br/>英文音频 + 英文字幕合格?"}
  Q1 -- 否 --> FQ["QualityError → api.fail retryable=True"]
  Q1 -- 是 --> S["captions.py::parse_json3 → segment.py::split_sentences → group_chunks → chunk_bounds"]
  S --> T["translate.py::CachedTranslator → FallbackTranslator<br/>整段翻译（只用免费翻译链，不用 LLM）"]
  T -- "全部被限流 RateLimited" --> RL["api.fail rate_limited, retry_after 3 h"]
  T --> K["keywords.py::keyword_stage → select_keywords<br/>每段最多 6 个：名次 3000–10000 × CEFR B2–C1，不够就少"]
  K --> KC{"释义已在 work/keywords.json<br/>或 state/kw_meanings.json?"}
  KC -- 是 --> Z
  KC -- 否 --> LL{"配置了 LLM key?"}
  LL -- 否 --> KT["translate.py：翻译词元（src: mt）"]
  LL -- 是 --> BG{"llm.py::Budget.refusal<br/>当天额度、本任务 45 %、未被 429 封锁?"}
  BG -- 否 --> KT
  BG -- 是 --> PC["Budget.wait_turn（每分钟 ≤ 7200 token / 27 请求）"]
  PC --> GL["llm.py::KeywordGlosser._ask<br/>一次约 65 个词 → 语境释义（src: llm）"]
  GL -- "下一批" --> BG
  GL -- "429 长等待 / 故障 / 超时 / 漏答的词" --> KT
  GL --> Z
  KT -- "全部被限流 RateLimited" --> RL
  KT --> Z{"有 zh.m4a?"}
  Z -- 否 --> TTS["tts.py::synthesize（Yunyang）→ zh_tts.mp3 + 每段 tts 区间"]
  Z -- 是 --> W
  TTS --> Q2{"qc.py::check_tts<br/>逐帧 48k CBR、区间首尾相接?"}
  Q2 -- 否 --> FQ
  Q2 -- 是 --> W["pipeline.py::build_package 写 segments.json（含 checks）"]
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
  participant L as LLM (Groq, optional)
  participant B as C1 backend (VPS)
  W->>B: POST /hyt/worker/claim
  B-->>W: {job_id, url, video_id, max_height}
  W->>W: pip upgrade (edge-tts, httpx, certifi) + self-test
  W->>G: self-test: one TTS sentence, one translation
  opt self-test failed / rolled back
    W->>B: POST /hyt/worker/alert → e-mail
  end
  W->>B: POST progress (preparing: package versions)
  W->>Y: yt-dlp formats + video/English streams + English captions
  loop up to 3 tries (re-probe between)
    W->>Y: Chinese dub + Chinese captions (whichever is still missing)
  end
  W->>B: POST progress (downloading / segmenting / translating …)
  W->>G: translate_batch: segments (≈10–20 requests)
  W->>W: select key words (offline: wordfreq rank × CEFR list)
  opt HYT_LLM_API_KEY set and budget left
    loop ≈9 requests for 600 segments, ≈2 per minute
      W->>L: POST chat/completions (≈65 words + context, JSON answer)
      L-->>W: meanings + usage + x-ratelimit-* → state/llm_budget.json
    end
  end
  W->>G: translate_batch: lemmas the LLM did not answer
  opt no Chinese dub
    W->>G: Edge-TTS per segment
  end
  loop each file, 8 MiB chunks
    W->>B: PUT files/{name}?offset=N
    B-->>W: 200 {size} | 409 {size} (resume)
  end
  W->>B: POST complete {files: size+sha256, title, …}
  B-->>W: 200 (Book ready) | 409 (re-upload that file)
  opt job fails (quality check, download, …)
    W->>B: POST fail {error, retryable}
    B->>B: retry later; after the last attempt: status failed + e-mail with the reason
  end
```
