/**
 * Binds the pure N+M engine to real media elements.
 *
 * One <audio> element carries the sound (its src switches between en.m4a and the Chinese
 * track); an optional muted <video> only shows the picture and follows the audio clock.
 * One audio element on purpose: iOS lets an element that the user started keep playing
 * and switching src with the screen locked (car use), which a second element could not.
 */
import {
  jumpTo, secondsToBoundary, seekTo, segmentAt, sourceFor, tick, videoTimeFor,
  type Action, type PlayState, type Segment, type Settings, type Source,
} from './engine';

export interface DriverSnapshot {
  state: PlayState;
  t: number; // position on the current source
  source: Source;
  playing: boolean;
  ended: boolean;
}

export class HytDriver {
  private timer: ReturnType<typeof setTimeout> | null = null;
  private raf = 0;
  private busy = false;
  private wantPlay = false;
  private disposed = false;
  state: PlayState = { k: 0, phase: 'normal', rep: 0 };
  source: Source = 'en';
  ended = false;

  constructor(
    private audio: HTMLAudioElement,
    private video: HTMLVideoElement | null,
    private segs: Segment[],
    private zhKind: 'dub' | 'tts',
    private urls: Record<Source, string>,
    public settings: Settings,
    private onChange: (snap: DriverSnapshot) => void,
  ) {
    audio.preload = 'auto';
    audio.addEventListener('timeupdate', this.onTime);
    audio.addEventListener('ended', this.onEnded);
    audio.addEventListener('play', this.onPlayPause);
    audio.addEventListener('pause', this.onPlayPause);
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
    this.wantPlay = true;
    if (this.ended) {
      this.ended = false;
      await this.applyResult(seekTo(0, this.segs, this.settings));
    }
    try {
      await this.audio.play();
    } catch (e) {
      console.warn('play() refused', e);
      this.wantPlay = false;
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
    if (this.video) this.video.playbackRate = rate;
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
    this.disposed = true;
    this.pause();
    if (this.timer) clearTimeout(this.timer);
    cancelAnimationFrame(this.raf);
    this.audio.removeEventListener('timeupdate', this.onTime);
    this.audio.removeEventListener('ended', this.onEnded);
    this.audio.removeEventListener('play', this.onPlayPause);
    this.audio.removeEventListener('pause', this.onPlayPause);
    document.removeEventListener('visibilitychange', this.onVisibility);
  }

  // ---------------------------------------------------------------- internals

  private onTime = () => this.step();
  private onPlayPause = () => {
    // The OS (lock screen, headset button) may pause or play us: follow it.
    // Pause/play events fired by our own src switch (busy) are not user intent.
    if (this.busy) return;
    this.wantPlay = !this.audio.paused;
    this.syncVideo(true);
    this.emit();
  };
  private onVisibility = () => {
    if (document.visibilityState === 'visible') {
      this.syncVideo(true);
      this.startLoop();
    }
  };
  private onEnded = () => {
    if (this.source === 'zh') {
      this.step(Number.POSITIVE_INFINITY); // TTS file ended at the last clip: leave the phase
      return;
    }
    this.ended = true;
    this.wantPlay = false;
    this.video?.pause();
    this.emit();
  };

  private step(forceT?: number): void {
    if (this.busy || this.disposed) return;
    const t = forceT ?? this.audio.currentTime;
    const r = tick(this.state, t, this.segs, this.settings, this.zhKind);
    const changed = r.state !== this.state;
    this.state = r.state;
    if (r.action) {
      void this.apply(r.action, this.wantPlay);
    } else if (changed) {
      this.schedule();
      this.emit();
    }
  }

  private async applyResult(r: { state: PlayState; action: Action | null }): Promise<void> {
    this.state = r.state;
    if (r.action) await this.apply(r.action, this.wantPlay);
    else this.emit();
  }

  private async apply(action: Action, resume: boolean): Promise<void> {
    this.busy = true;
    try {
      if (action.source !== this.source || !this.audio.src) {
        this.source = action.source;
        this.audio.src = this.urls[action.source];
        await waitFor(this.audio, 'loadedmetadata', 20000);
      }
      if (action.seek !== null) this.audio.currentTime = action.seek;
      this.audio.defaultPlaybackRate = action.rate;
      this.audio.playbackRate = action.rate;
      if (resume) {
        try {
          await this.audio.play();
        } catch (e) {
          console.warn('play() after switch refused', e);
        }
      }
    } finally {
      this.busy = false;
    }
    this.syncVideo(true);
    this.schedule();
    this.emit();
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
    if (!v || document.visibilityState !== 'visible') return;
    const target = videoTimeFor(this.state, this.audio.currentTime, this.segs, this.zhKind);
    if (v.playbackRate !== this.audio.playbackRate) v.playbackRate = this.audio.playbackRate;
    const drift = Math.abs((v.currentTime || 0) - target);
    if (drift > (hard ? 0.08 : 0.35) && v.readyState >= 1) v.currentTime = target;
    const shouldPlay = this.wantPlay && !this.audio.paused;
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
