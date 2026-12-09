/**
 * Binds the pure N+M engine to real media elements.
 *
 * Sound: two <audio> elements, one per track (English, Chinese). While the page is visible the
 * idle one waits paused at the exact spot where its track will be needed next, with its data
 * already buffered, so an English <-> Chinese switch is "pause one, play the other": no new
 * download, no decoder restart, no gap. (Before 2026-12-09 one element switched `src` at every
 * switch, which threw its buffer away each time: the root cause of the stutter.)
 *
 * iOS with a locked screen / hidden page: iOS only lets an element the user started keep making
 * sound in the background, so there the active element switches `src` as before (car use). When
 * the page is visible again the second element is prepared again. Other systems keep using the
 * two elements in the background.
 *
 * Picture: an optional muted <video> follows the English clock; in the Chinese phase it replays
 * the segment at the English speed (engine.ts::videoTimeFor). It never follows a clock that is
 * being switched or is still loading.
 */
import {
  jumpTo, secondsToBoundary, seekTo, segmentAt, sourceFor, tick, videoTimeFor, zhRange,
  type Action, type PlayState, type Segment, type Settings, type Source,
} from './engine';

export interface DriverSnapshot {
  state: PlayState;
  t: number; // position on the current source
  source: Source;
  playing: boolean;
  ended: boolean;
}

const NEAR = 0.05; // seconds: a standby element this close to its entry point needs no seek

// iPhone/iPad (iPadOS reports itself as a Mac with touch).
const IOS = typeof navigator !== 'undefined' &&
  (/iP(hone|ad|od)/.test(navigator.userAgent) || (navigator.platform === 'MacIntel' && navigator.maxTouchPoints > 1));

export class HytDriver {
  private timer: ReturnType<typeof setTimeout> | null = null;
  private raf = 0;
  private busy = false;
  private wantPlay = false;
  private disposed = false;
  private audio: HTMLAudioElement; // the element whose sound is heard
  private standby: HTMLAudioElement | null; // the other track, paused and buffered (visible page only)
  private track = new Map<HTMLAudioElement, Source | null>();
  private primary: HTMLAudioElement; // the element the user's own tap started (iOS background)
  private primed = false;
  private priming = false;
  private waitingMeta = false;
  private queue: Promise<void> = Promise.resolve(); // applies run one after another
  state: PlayState = { k: 0, phase: 'normal', rep: 0 };
  source: Source = 'en';
  ended = false;

  constructor(
    audio: HTMLAudioElement | HTMLAudioElement[],
    private video: HTMLVideoElement | null,
    private segs: Segment[],
    private zhKind: 'dub' | 'tts',
    private urls: Record<Source, string>,
    public settings: Settings,
    private onChange: (snap: DriverSnapshot) => void,
  ) {
    const els = Array.isArray(audio) ? audio : [audio];
    this.audio = els[0];
    this.primary = els[0];
    this.standby = els[1] ?? null;
    for (const el of els) {
      el.preload = 'auto';
      this.track.set(el, null);
      el.addEventListener('timeupdate', this.onTime);
      el.addEventListener('ended', this.onEnded);
      el.addEventListener('play', this.onPlayPause);
      el.addEventListener('pause', this.onPlayPause);
    }
    document.addEventListener('visibilitychange', this.onVisibility);
  }

  /** Put the player at a saved position (does not start playback). */
  async restore(state: PlayState, t: number, source: Source): Promise<void> {
    this.state = state;
    const { rate } = sourceFor(state, this.settings);
    await this.apply({ source, seek: t, rate }, false);
  }

  snapshot(): DriverSnapshot {
    return { state: this.state, t: this.audio.currentTime || 0, source: this.source, playing: this.wantPlay, ended: this.ended };
  }

  async play(): Promise<void> {
    this.prime(); // must run inside the user's tap, before any await
    this.wantPlay = true;
    if (this.ended) {
      this.ended = false;
      await this.applyResult(seekTo(0, this.segs, this.settings));
    }
    try {
      await this.audio.play();
    } catch (e) {
      // AbortError = our own switch interrupted this play(); the switch resumes playback itself.
      if ((e as DOMException)?.name !== 'AbortError') {
        console.warn('play() refused', e);
        this.wantPlay = false;
      }
    }
    this.syncVideo(true);
    this.startLoop();
    this.emit();
  }

  pause(): void {
    this.wantPlay = false;
    this.audio.pause();
    this.video?.pause();
    this.emit();
  }

  toggle(): Promise<void> | void {
    return this.wantPlay ? this.pause() : this.play();
  }

  /** Settings changed: the current phase immediately uses the new rate. */
  setSettings(s: Settings): void {
    this.settings = s;
    const { rate } = sourceFor(this.state, s);
    this.audio.defaultPlaybackRate = rate;
    this.audio.playbackRate = rate;
    if (this.video) this.video.playbackRate = s.x0;
    this.prepareStandby();
    this.schedule();
  }

  jump(k: number): Promise<void> {
    this.ended = false;
    return this.applyResult(jumpTo(k, this.segs, this.settings, this.zhKind));
  }

  seekEnglish(t: number): Promise<void> {
    this.ended = false;
    return this.applyResult(seekTo(t, this.segs, this.settings));
  }

  /** Replay the current segment from its first English repeat. */
  replay(): Promise<void> {
    const k = Math.min(this.state.k, this.segs.length - 1);
    return this.jump(k);
  }

  next(): Promise<void> {
    return this.jump(Math.min(this.state.k + 1, this.segs.length - 1));
  }

  prev(): Promise<void> {
    // Inside a segment's repeats: go back to that segment's start; at its very start: previous one.
    const inside = this.state.phase !== 'normal';
    return this.jump(inside && this.state.rep > 1 ? this.state.k : Math.max(0, this.state.k - 1));
  }

  /** English-clock position (for progress saving and the timeline bar). */
  englishTime(): number {
    if (this.source === 'en') return this.audio.currentTime || 0;
    const seg = this.segs[Math.min(this.state.k, this.segs.length - 1)];
    return seg ? seg.start : 0;
  }

  destroy(): void {
    this.pause();
    this.disposed = true;
    this.standby?.pause();
    if (this.timer) clearTimeout(this.timer);
    cancelAnimationFrame(this.raf);
    for (const el of this.track.keys()) {
      el.removeEventListener('timeupdate', this.onTime);
      el.removeEventListener('ended', this.onEnded);
      el.removeEventListener('play', this.onPlayPause);
      el.removeEventListener('pause', this.onPlayPause);
      el.removeAttribute('src'); // stop downloading
      el.load();
    }
    document.removeEventListener('visibilitychange', this.onVisibility);
  }

  // ---------------------------------------------------------------- internals

  // Events from the idle element (its pre-seek, the pause when it hands over) are not ours.
  private mine = (e: Event) => e.target === this.audio;

  private onTime = (e: Event) => {
    if (this.mine(e)) this.step();
  };
  private onPlayPause = (e: Event) => {
    // The OS (lock screen, headset button) may pause or play us: follow it.
    // Pause/play events fired by our own switches (busy, or the idle element) are not user intent.
    if (this.busy || !this.mine(e)) return;
    this.wantPlay = !this.audio.paused;
    this.syncVideo(true);
    this.emit();
  };
  private onVisibility = () => {
    if (document.visibilityState === 'visible') {
      this.prepareStandby();
      this.syncVideo(true);
      this.startLoop();
    }
  };
  private onEnded = (e: Event) => {
    if (!this.mine(e)) return;
    if (this.source === 'zh') {
      this.step(Number.POSITIVE_INFINITY); // TTS file ended at the last clip: leave the phase
      return;
    }
    this.ended = true;
    this.wantPlay = false;
    this.video?.pause();
    this.emit();
  };

  /** iOS: an element may only play if a user tap started it once. Start the idle one silently
   *  inside the first tap so that it may take over later. */
  private prime(): void {
    const sb = this.standby;
    if (this.primed || this.priming || !sb) return;
    if (!sb.src) {
      // Give it a source even when M = 0, so that a later M > 0 can still hand over.
      const other: Source = this.source === 'en' ? 'zh' : 'en';
      this.track.set(sb, other);
      sb.src = this.urls[other];
    }
    this.priming = true;
    sb.muted = true;
    sb.play().then(
      () => {
        this.primed = true;
        if (this.standby === sb) sb.pause(); // it may already have taken over: then leave it playing
      },
      () => {}, // not unlocked: the next tap tries again
    ).finally(() => {
      this.priming = false;
      sb.muted = false;
      this.prepareStandby();
    });
  }

  private step(forceT?: number): void {
    if (this.busy || this.disposed) return;
    const t = forceT ?? this.audio.currentTime;
    const r = tick(this.state, t, this.segs, this.settings, this.zhKind);
    const changed = r.state !== this.state;
    const newSegment = r.state.k !== this.state.k;
    this.state = r.state;
    if (r.action) {
      void this.apply(r.action, this.wantPlay);
    } else if (changed) {
      if (newSegment) this.prepareStandby();
      this.schedule();
      this.emit();
    }
  }

  private async applyResult(r: { state: PlayState; action: Action | null }): Promise<void> {
    this.state = r.state;
    if (r.action) await this.apply(r.action, this.wantPlay);
    else {
      this.prepareStandby();
      this.emit();
    }
  }

  private canHandOver(source: Source): boolean {
    const sb = this.standby;
    return !!sb && this.standbyAllowed() && this.track.get(sb) === source && sb.readyState >= 1 && (this.primed || !IOS);
  }

  /** iOS: background sound only from the element already playing (see header). */
  private standbyAllowed(): boolean {
    return !IOS || document.visibilityState === 'visible';
  }

  /** Applies run strictly one after another: a jump during a slow load must not interleave. */
  private apply(action: Action, resume: boolean): Promise<void> {
    const run = this.queue.then(() => this.applyNow(action, resume));
    this.queue = run.catch(() => {});
    return run;
  }

  private async applyNow(action: Action, resume: boolean): Promise<void> {
    if (this.disposed) return;
    this.busy = true;
    try {
      let handedOver = false;
      if (action.source !== this.source && this.canHandOver(action.source)) {
        // Hand over to the warm element: no reload, its data is already buffered.
        const next = this.standby!;
        const prev = this.audio;
        if (action.seek !== null && Math.abs(next.currentTime - action.seek) > NEAR) next.currentTime = action.seek;
        next.defaultPlaybackRate = action.rate;
        next.playbackRate = action.rate;
        next.muted = false;
        prev.pause();
        this.audio = next;
        this.standby = prev;
        this.source = action.source;
        handedOver = !(resume && this.wantPlay) || (await this.playOn(next));
        if (!handedOver) {
          // The system refused the warm element: go back to the old one and switch its src.
          this.audio = prev;
          this.standby = next;
        }
      }
      if (!handedOver && !this.standbyAllowed() && this.audio !== this.primary) {
        // iOS, hidden page: continue on the element the user's tap started, the only one iOS
        // reliably lets start sound in the background (same as the single-element design).
        this.audio.pause();
        this.standby = this.audio;
        this.audio = this.primary;
      }
      if (!handedOver) {
        const el = this.audio;
        if (this.track.get(el) !== action.source) {
          // Cold path (first load, iOS hidden page, or the other element not ready): switch src.
          this.track.set(el, action.source);
          el.src = this.urls[action.source];
          await waitFor(el, 'loadedmetadata', 20000);
        }
        this.source = action.source;
        if (action.seek !== null) el.currentTime = action.seek;
        el.defaultPlaybackRate = action.rate;
        el.playbackRate = action.rate;
        // Re-read wantPlay: the user may have paused while it loaded.
        if (resume && this.wantPlay) await this.playOn(el);
      }
    } finally {
      this.busy = false;
    }
    this.prepareStandby();
    this.syncVideo(true);
    this.schedule();
    this.emit();
  }

  private async playOn(el: HTMLAudioElement): Promise<boolean> {
    try {
      await el.play();
      return true;
    } catch (e) {
      console.warn('play() refused', e);
      return false;
    }
  }

  /** Point the idle element at the other track, at the spot where that track is needed next,
   *  so that the browser buffers it now (visible page only). */
  private prepareStandby(): void {
    const sb = this.standby;
    if (!sb || this.disposed || this.busy || this.priming || !this.standbyAllowed()) return;
    const other: Source = this.source === 'en' ? 'zh' : 'en';
    if (other === 'zh' && this.settings.M === 0) return; // Chinese never plays: nothing to warm
    if (this.track.get(sb) !== other) {
      this.track.set(sb, other);
      sb.src = this.urls[other];
    }
    if (!sb.paused) sb.pause();
    const k = Math.min(this.state.k, this.segs.length - 1);
    if (k < 0) return;
    // Chinese: the Chinese phase of the current (or next) segment. English: where it resumes
    // after the Chinese phase, the end of the current segment.
    const at = other === 'zh' ? zhRange(this.segs[k], this.zhKind)[0] : this.segs[k].end;
    const rate = other === 'zh' ? this.settings.xch : this.settings.x0;
    if (sb.readyState < 1) {
      if (!this.waitingMeta) {
        this.waitingMeta = true;
        sb.addEventListener('loadedmetadata', () => {
          this.waitingMeta = false;
          this.prepareStandby();
        }, { once: true });
      }
      return;
    }
    sb.defaultPlaybackRate = rate;
    sb.playbackRate = rate;
    if (Math.abs(sb.currentTime - at) > NEAR) sb.currentTime = at;
  }

  /** A precise timer for the next boundary: timeupdate alone fires only ~4 times a second. */
  private schedule(): void {
    if (this.timer) clearTimeout(this.timer);
    if (!this.wantPlay) return;
    const left = secondsToBoundary(this.state, this.audio.currentTime, this.segs, this.zhKind);
    if (!Number.isFinite(left)) return;
    const ms = Math.max(15, (left / (this.audio.playbackRate || 1)) * 1000 - 15);
    this.timer = setTimeout(() => {
      this.step();
      this.schedule();
    }, Math.min(ms, 1000));
  }

  private startLoop(): void {
    cancelAnimationFrame(this.raf);
    const loop = () => {
      if (this.disposed || document.visibilityState !== 'visible') return;
      this.syncVideo(false);
      this.emit();
      if (this.wantPlay) this.raf = requestAnimationFrame(loop);
    };
    this.raf = requestAnimationFrame(loop);
  }

  private syncVideo(hard: boolean): void {
    const v = this.video;
    // While a source loads or seeks its currentTime is meaningless (often 0): following it
    // made the picture jump to the start of the video and back (fixed 2026-12-09).
    if (!v || this.busy || document.visibilityState !== 'visible') return;
    const a = this.audio;
    const target = videoTimeFor(this.state, a.currentTime, this.segs, this.zhKind, this.settings);
    if (v.playbackRate !== this.settings.x0) v.playbackRate = this.settings.x0;
    const drift = Math.abs((v.currentTime || 0) - target);
    // Never re-seek while the previous seek is still landing: on a slow link that loop froze the
    // picture (each new seek cancelled the last one).
    if (drift > (hard ? 0.08 : 0.35) && v.readyState >= 1 && !v.seeking) v.currentTime = target;
    // The picture waits while the sound waits for data, instead of running ahead and being
    // pulled back (which looked like stutter).
    const shouldPlay = this.wantPlay && !a.paused && !a.seeking && a.readyState >= 3;
    if (shouldPlay && v.paused) void v.play().catch(() => {});
    if (!shouldPlay && !v.paused) v.pause();
  }

  private emit(): void {
    // While a source loads or seeks, currentTime is meaningless (often 0): never report it.
    if (this.busy) return;
    this.onChange(this.snapshot());
  }
}

function waitFor(el: HTMLMediaElement, event: string, timeoutMs: number): Promise<void> {
  return new Promise((resolve, reject) => {
    if (event === 'loadedmetadata' && el.readyState >= 1) return resolve();
    const done = () => {
      clearTimeout(timer);
      el.removeEventListener(event, done);
      el.removeEventListener('error', fail);
      resolve();
    };
    const fail = () => {
      clearTimeout(timer);
      el.removeEventListener(event, done);
      el.removeEventListener('error', fail);
      reject(new Error(`media error loading ${el.currentSrc}`));
    };
    const timer = setTimeout(fail, timeoutMs);
    el.addEventListener(event, done);
    el.addEventListener('error', fail);
  });
}

export { segmentAt };
