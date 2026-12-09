# SCH · Scheduled tasks register｜定时任务登记表

Single place for every action that must happen later. Rule: a decision with a future date is
turned into an automatic task **the same day**, with a check that proves it worked and a record
of the result. Nothing waits on memory.｜凡是"以后要做"的事，当天就排成自动任务，并附验证和记录。

## How it works｜怎么运行
- `ops/run_due.sh` runs daily on the VPS at 03:17 UTC (deploy user's crontab). Each
  `ops/due/YYYY-MM-DD_<slug>.sh` runs once on or after its date; a missed day is caught up; a failure
  is retried the next day, 3 attempts at most, then marked failed for a person.
- Evidence: `logs/scheduled.log` (every run), `logs/scheduled-<slug>-<n>.log` (full output),
  `CHANGES.md` (one entry per run, written by the runner), `ops-state/` (done / failed / attempts /
  heartbeat; not in git).
- Check: `ssh <vps> ~/apps/Audiobook_web_APP/ops/run_due.sh --status`. **Every new session on this
  project starts with this check**, and the Status column below is brought up to date.
- Tasks that change the server run T01 + T02 before and after (`ops/due_lib.sh::server_tests`).
- A failed run is e-mailed at once with its reason (Q20, 2026-12-09), via the backend's SMTP.
- Recurring checks (not dated tasks) live in the crontab too: `ops/watch_hyt_queue.sh` every 10 min (Q24).

## Register｜登记
| ID | Due (UTC) | Task｜任务 | Decided | Proof of success｜验证 | Status｜状态 |
|---|---|---|---|---|---|
| SCH-01 | 2026-12-16 | Delete rollback images `backend:pre-r04`, `frontend:pre-r04`, `frontend:pre-kit3`, `backend:pre-q15`, `backend:pre-q19`, `frontend:pre-dualaudio`, `frontend:pre-layout6`, `backend:pre-vocab`, `frontend:pre-vocab` (added 2026-12-09)｜删除回退镜像 (Q16) | 2026-12-09 | T01/T02 + AR health before and after; each tag removed or reported kept | ⏳ scheduled · dry run on the server 2026-12-09 ✅ (also under cron env) |
| SCH-02 | 2026-12-22 | Verify `?token=` media URLs are refused｜确认旧链接已停用 (Q15; the switch itself is `LEGACY_URL_TOKEN_UNTIL`, deployed 2026-12-09) | 2026-12-09 | chapter audio: `?token=` → 401, `?t=` ticket → 200/206 | ⏳ scheduled · rehearsed 2026-12-09: today `?token=` 206 (still on, as planned) |
| SCH-03 | after SCH-02 passes | Remove the dead legacy-token code (backend backlog G-03)｜删除旧链接兼容代码 | 2026-12-09 | code change, needs a session: tests + deploy | ⏳ waits for SCH-02 |
| SCH-04 | 2026-12-16 | Purge media of the two deleted HearYoutube videos (`pjFlVc-EDzc`, `RYn8d5hmKgw`) from `media/trash-20261209/`｜彻底删除两个已删视频的媒体文件 (author 2026-12-09: keep only `4Unch--PmW0`) | 2026-12-09 | T01/T02 + AR health before and after; video absent from DB, folder gone | ⏳ scheduled |

## Closed｜已关闭
_(none yet)_
