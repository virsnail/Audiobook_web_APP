"""Entry point.

  hyt-worker run              claim queued jobs from the AR backend and process them (cron)
  hyt-worker local URL DIR    build a package into DIR without the backend (testing)
  hyt-worker job JSON         process one claimed job (run by `run` in a fresh interpreter)
  hyt-worker rekey FILE [OUT] pick the key words of an existing segments.json again (writes OUT, uploads nothing)

Before each job `run` upgrades the translation and Edge-TTS packages and self-tests them
(upgrade.py), then runs the job in a child process so it uses the versions now on disk.

Configuration comes from environment variables, optionally loaded from `.env` next to
pyproject.toml (see .env.example). The worker token is never logged.
"""

from __future__ import annotations

import argparse
import fcntl
import json
import logging
import os
import shutil
import subprocess
import sys
import time
import traceback
from logging.handlers import RotatingFileHandler
from pathlib import Path

from .api import ApiClient
from .download import DownloadError
from .pipeline import build_package, upload_files
from .keywords import MeaningCache, keyword_stage
from .llm import glosser_from_env
from .qc import QualityError
from .translate import DEFAULT_SPEC, CachedTranslator, RateLimited, make_translator

def _app_dir() -> Path:
    """The project folder (holds .env, work/, logs/, nltk_data/).

    Installed non-editable (as on the NAS), __file__ lives inside venv/site-packages, so the
    folder that holds the venv wins; running from a source checkout, it is the source root.
    HYT_HOME overrides both.
    """
    if os.environ.get("HYT_HOME"):
        return Path(os.environ["HYT_HOME"])
    venv_parent = Path(sys.prefix).resolve().parent
    if (venv_parent / "pyproject.toml").exists():
        return venv_parent
    return Path(__file__).resolve().parent.parent


ROOT = _app_dir()
MAX_JOBS_PER_RUN = 3
RATE_LIMIT_WAIT = 3 * 3600  # seconds to wait after HTTP 429 before the job is tried again


def load_env(path: Path) -> None:
    if not path.exists():
        return
    for line in path.read_text().splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


def js_runtimes_from_env() -> dict | None:
    """HYT_JS_RUNTIMES="node:/opt/bin/node,quickjs:/opt/bin/qjs" -> yt-dlp js_runtimes dict."""
    spec = os.environ.get("HYT_JS_RUNTIMES", "").strip()
    if not spec:
        return None
    out: dict = {}
    for item in spec.split(","):
        name, _, path = item.strip().partition(":")
        out[name] = {"path": path} if path else {}
    return out


def setup_logging(log_dir: Path) -> None:
    log_dir.mkdir(parents=True, exist_ok=True)
    fmt = logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s")
    fh = RotatingFileHandler(log_dir / "worker.log", maxBytes=2_000_000, backupCount=3)
    fh.setFormatter(fmt)
    sh = logging.StreamHandler()
    sh.setFormatter(fmt)
    root = logging.getLogger()
    root.setLevel(logging.INFO)
    root.handlers[:] = [fh, sh]
    logging.getLogger("httpx").setLevel(logging.WARNING)


def _settings() -> dict:
    work = Path(os.environ.get("HYT_WORK_DIR", ROOT / "work"))
    return {
        "work": work,
        "state": Path(os.environ.get("HYT_STATE_DIR", ROOT / "state")),  # outlives jobs: LLM budget, meanings
        "nltk": Path(os.environ.get("HYT_NLTK_DIR", ROOT / "nltk_data")),
        "max_height": int(os.environ.get("HYT_MAX_HEIGHT", "480")),
        "translators": os.environ.get("HYT_TRANSLATORS", DEFAULT_SPEC),
        "js": js_runtimes_from_env(),
    }


def process_job(api: ApiClient, job: dict, cfg: dict) -> None:
    log = logging.getLogger("job")
    job_id = job["job_id"]
    work = cfg["work"] / job["video_id"]
    log.info("job %s: %s", job_id, job["url"])

    def progress(stage: str, msg: str) -> None:
        log.info("[%s] %s", stage, msg)
        api.progress(job_id, stage, msg)

    try:
        package = build_package(
            job["url"], work, _translator(cfg, work), cfg["nltk"],
            max_height=int(job.get("max_height") or cfg["max_height"]),
            js_runtimes=cfg["js"], progress=progress, **_keyword_tools(cfg, work),
        )
        names = upload_files(package)
        total = sum((work / n).stat().st_size for n in names)
        done_before = 0
        manifest = {}
        last_report = 0.0
        for n in names:
            def on_chunk(sent: int, size: int, base=done_before, name=n) -> None:
                nonlocal last_report
                if time.time() - last_report > 20:
                    last_report = time.time()
                    pct = 100 * (base + sent) / max(total, 1)
                    progress("uploading", f"Uploading {name} · {pct:.0f}%｜上传中")
            manifest[n] = api.upload(job_id, work / n, on_chunk)
            done_before += manifest[n]["size"]
        api.complete(job_id, {
            "files": manifest,
            "title": package["title"],
            "channel": package["channel"],
            "duration": package["duration"],
            "segments": len(package["segments"]),
            "zh_audio": package["zh_audio"],
        })
        log.info("job %s done: %d segments", job_id, len(package["segments"]))
        shutil.rmtree(work, ignore_errors=True)
    except RateLimited as e:
        log.warning("job %s rate limited, backing off %ss: %s", job_id, RATE_LIMIT_WAIT, e)
        api.fail(job_id, str(e), retryable=True, retry_after=RATE_LIMIT_WAIT, rate_limited=True)
    except DownloadError as e:
        log.error("job %s download failed: %s", job_id, e)
        msg = str(e)
        # A bot check means YouTube now blocks this connection too: retrying will not help (RL2).
        api.fail(job_id, msg, retryable="confirm you" not in msg)
    except QualityError as e:  # Q19: English audio/captions unusable; retried, then e-mailed
        log.error("job %s failed the quality check: %s", job_id, e)
        api.fail(job_id, f"Quality check failed｜质检不通过: {e}", retryable=True)
    except Exception as e:  # noqa: BLE001 - report every failure to the backend, then go on
        log.error("job %s failed: %s\n%s", job_id, e, traceback.format_exc())
        api.fail(job_id, f"{type(e).__name__}: {e}", retryable=True)


def cmd_run() -> int:
    cfg = _settings()
    base = os.environ.get("HYT_API_BASE")
    token = os.environ.get("HYT_WORKER_TOKEN")
    if not base or not token:
        logging.error("HYT_API_BASE and HYT_WORKER_TOKEN must be set (.env)")
        return 2
    cfg["work"].mkdir(parents=True, exist_ok=True)
    lock = open(cfg["work"] / ".lock", "w")
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        return 0  # the previous run is still working
    api = ApiClient(base, token)
    for _ in range(MAX_JOBS_PER_RUN):
        job = api.claim()
        if not job:
            break
        prepare(api, job["job_id"])
        rc = subprocess.run([sys.executable, "-m", "hyt_worker.main", "job", json.dumps(job)]).returncode
        if rc != 0:  # the child reports its own failures; a non-zero exit means it died first
            logging.error("job %s: worker process exited %s", job["job_id"], rc)
            api.fail(job["job_id"], f"Worker process exited with code {rc}｜工作进程异常退出", retryable=True)
    return 0


def prepare(api: ApiClient, job_id: str) -> None:
    """Upgrade and self-test the translation/Edge-TTS packages; tell the job page and, on
    trouble, the admin by e-mail. Never stops the job."""
    from .upgrade import ensure_latest

    api.progress(job_id, "preparing", "Checking translation and TTS packages｜检查翻译和语音依赖")
    rep = ensure_latest(ROOT)
    api.progress(job_id, "preparing", rep.summary())
    if rep.alert:
        api.alert("HearYoutube worker: package self-test problem", rep.alert)


def cmd_job(job_json: str) -> int:
    base, token = os.environ.get("HYT_API_BASE"), os.environ.get("HYT_WORKER_TOKEN")
    if not base or not token:
        logging.error("HYT_API_BASE and HYT_WORKER_TOKEN must be set (.env)")
        return 2
    process_job(ApiClient(base, token), json.loads(job_json), _settings())
    return 0


def _translator(cfg: dict, work: Path) -> CachedTranslator:
    work.mkdir(parents=True, exist_ok=True)
    return CachedTranslator(make_translator(cfg["translators"]), work / "translations.json")


def _keyword_tools(cfg: dict, work: Path) -> dict:
    """The optional key word LLM (only when HYT_LLM_API_KEY is set) and the shared meaning file."""
    work.mkdir(parents=True, exist_ok=True)
    return {"glosser": glosser_from_env(cfg["state"], work),
            "meanings": MeaningCache(cfg["state"] / "kw_meanings.json")}


def cmd_rekey(src: str, out: str | None) -> int:
    """Pick the key words of an existing package again (new rules, or meanings from the LLM now
    that there is budget). Reads segments.json, writes a new file next to it; uploads nothing."""
    cfg = _settings()
    path = Path(src)
    package = json.loads(path.read_text(encoding="utf-8"))
    segments = package["segments"]
    work = cfg["work"] / f"rekey-{package.get('video_id', 'package')}"
    tools = _keyword_tools(cfg, work)
    kw, stats = keyword_stage([s["en"] for s in segments], cfg["nltk"], _translator(cfg, work), tools["glosser"],
                              work / "keywords.json", tools["meanings"],
                              progress=lambda m: logging.info("[keywords] %s", m))
    for seg, words in zip(segments, kw):
        seg["kw"] = words
    package.setdefault("checks", {})["keywords"] = stats
    dest = Path(out) if out else path.with_name(path.stem + ".rekeyed.json")
    dest.write_text(json.dumps(package, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    logging.info("re-keyed %d segments -> %s: %s", len(segments), dest, json.dumps(stats, ensure_ascii=False))
    return 0


def cmd_local(url: str, out: str) -> int:
    cfg = _settings()
    pkg = build_package(url, Path(out), _translator(cfg, Path(out)), cfg["nltk"],
                        max_height=cfg["max_height"], js_runtimes=cfg["js"],
                        progress=lambda s, m: logging.info("[%s] %s", s, m), **_keyword_tools(cfg, Path(out)))
    logging.info("built %d segments, zh audio: %s", len(pkg["segments"]), pkg["zh_audio"])
    return 0


def main() -> None:
    load_env(ROOT / ".env")
    setup_logging(Path(os.environ.get("HYT_LOG_DIR", ROOT / "logs")))
    p = argparse.ArgumentParser(prog="hyt-worker")
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("run")
    lp = sub.add_parser("local")
    lp.add_argument("url")
    lp.add_argument("out")
    jp = sub.add_parser("job")
    jp.add_argument("job_json")
    rp = sub.add_parser("rekey")
    rp.add_argument("segments_json")
    rp.add_argument("out", nargs="?")
    a = p.parse_args()
    if a.cmd == "rekey":
        sys.exit(cmd_rekey(a.segments_json, a.out))
    if a.cmd == "run":
        sys.exit(cmd_run())
    sys.exit(cmd_job(a.job_json) if a.cmd == "job" else cmd_local(a.url, a.out))


if __name__ == "__main__":
    main()
