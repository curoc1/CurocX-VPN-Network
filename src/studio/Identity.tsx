import {Wordmark} from './Desktop'
import { useCallback, useEffect, useLayoutEffect, useRef, useState } from 'react';
import type { ReactNode, RefObject } from 'react';
import './Identity.css';

type Phase = 'opening' | 'closing' | 'off' | 'active';
type Session = { phase: Phase; run: number; hostReady: boolean };
type Dock = { x: number; y: number; scale: number };

const motionPreference = '(prefers-reduced-motion: reduce)';
const frameWidth = 800;
const frameHeight = 340;
const filmFrames = 54;
const assetWait = 1400;
const maxFrameStep = 84;
const center: Dock = { x: 0, y: 0, scale: 1 };

function progress(time: number, from: number, to: number) {
  return Math.min(1, Math.max(0, (time - from) / (to - from)));
}

function ease(value: number) {
  return value * value * (3 - 2 * value);
}

function Identity({
  phase, finish, studio,
}: {
  phase: Exclude<Phase, 'active'>;
  finish: () => void;
  studio: RefObject<HTMLDivElement | null>;
}) {
  const section = useRef<HTMLElement>(null);
  const mark = useRef<HTMLDivElement>(null);
  const canvas = useRef<HTMLCanvasElement>(null);
  const action = useRef<HTMLButtonElement>(null);

  useLayoutEffect(() => {
    if (phase === 'off') {
      action.current?.focus({ preventScroll: true });
      return;
    }
    const preference = window.matchMedia(motionPreference);
    if (preference.matches) {
      finish();
      return;
    }
    const root = section.current;
    const signature = mark.current;
    if (!root || !signature) return;
    const context = canvas.current?.getContext('2d') ?? null;
    const opening = phase === 'opening';
    let sprite: HTMLImageElement | null = null;
    let loading = context !== null;
    let elapsed = 0;
    let waited = 0;
    let lastTimestamp: number | null = null;
    let animationFrame = 0;
    let paintedFrame = -1;
    let disposed = false;

    if (loading) {
      const word = signature.querySelector('img');
      void word?.decode().then(() => {
        if (disposed || !loading) return;
        sprite = word;
        loading = false;
      }).catch(() => { loading = false; });
    }

    function measureDock(): Dock | null {
      const target = studio.current?.querySelector<HTMLImageElement>('.top .brand img');
      const destination = target?.getBoundingClientRect();
      if (!destination?.width || !signature!.offsetWidth) return null;
      const bounds = root!.getBoundingClientRect();
      return {
        x: destination.left + destination.width / 2 - (bounds.left + bounds.width / 2),
        y: destination.top + destination.height / 2 - (bounds.top + bounds.height / 2),
        scale: destination.width / signature!.offsetWidth,
      };
    }

    function render(time: number) {
      const hasFilm = sprite !== null;
      const dockStarts = hasFilm ? 2150 : 550;
      const dockEnds = dockStarts + (hasFilm ? 780 : 690);
      const closingEnds = hasFilm ? 1650 : 750;
      const moving = opening ? ease(progress(time, dockStarts, dockEnds)) : 1 - ease(progress(time, 0, 480));
      const destination = moving > 0 ? measureDock() : null;
      const dock = destination ?? center;
      const ambient = opening ? 1 - ease(progress(time, dockStarts + 90, dockEnds - 70)) : ease(progress(time, 10, 410));
      const settle = opening ? 0 : ease(progress(time, closingEnds - 280, closingEnds));
      const offScale = settle ? Math.min(root!.clientWidth * 0.52, 310) / Math.max(1, signature!.offsetWidth) : 1;
      const present = opening ? 0.96 + 0.04 * ease(progress(time, 0, 340)) : 1 + (offScale - 1) * settle;
      const markOpacity = opening && !destination ? 1 - ease(progress(time, dockEnds - 150, dockEnds + 70)) : 1 - 0.3 * settle;
      const caption = opening
        ? ease(progress(time, 80, 380)) * (1 - ease(progress(time, dockStarts - 200, dockStarts + 90)))
        : ease(progress(time, 360, 610));

      root!.style.setProperty('--identity-background', String(ambient));
      root!.style.setProperty('--identity-mark', String(markOpacity));
      root!.style.setProperty('--identity-caption', String(caption));
      signature!.style.transform = `translate3d(${dock.x * moving}px,${dock.y * moving}px,0) scale(${present * (1 + (dock.scale - 1) * moving)})`;

      if (sprite && context && canvas.current) {
        const filmTime = opening ? time : time - 470;
        const filmDuration = opening ? 2080 : 1080;
        const playhead = progress(filmTime, 0, filmDuration);
        const frame = Math.min(filmFrames - 1, Math.floor(filmFrames * playhead));
        if (frame !== paintedFrame) {
          // Light follows the selected vector paths, including the second C.
          const width = 720;
          const height = width * 102 / 628;
          const y = height * 1.01;
          context.clearRect(0, 0, frameWidth, frameHeight);
          context.save();
          context.drawImage(sprite, 80, y, width, height);
          context.globalCompositeOperation = 'source-in';
          const x = 80 + width * playhead;
          const beam = context.createLinearGradient(x-220, 0, x+220, 0);
          beam.addColorStop(0, 'transparent');
          beam.addColorStop(.5, 'white');
          beam.addColorStop(1, 'transparent');
          context.fillStyle = beam;
          context.fillRect(0, 0, frameWidth, frameHeight);
          context.restore();
          paintedFrame = frame;
        }
        const fade = ease(progress(playhead, 0, 0.12)) * (1 - ease(progress(playhead, 0.74, 1)));
        canvas.current.style.opacity = String(fade);
      }

      return time >= (opening ? dockEnds + 80 : closingEnds);
    }

    function animate(now: number) {
      if (document.visibilityState === 'hidden') {
        resetClock();
        animationFrame = requestAnimationFrame(animate);
        return;
      }
      const delta = lastTimestamp === null ? 0 : Math.min(maxFrameStep, Math.max(0, now - lastTimestamp));
      lastTimestamp = now;
      if (loading && opening) {
        waited += delta;
        if (waited >= assetWait) loading = false;
      } else {
        elapsed += delta;
        if (!opening && loading && elapsed >= 470) loading = false;
      }
      if (render(elapsed)) finish();
      else animationFrame = requestAnimationFrame(animate);
    }

    function skip(event: KeyboardEvent) {
      if (event.key === 'Escape') finish();
    }
    function onPreferenceChange(event: MediaQueryListEvent) {
      if (event.matches) finish();
    }
    function resetClock() {
      lastTimestamp = null;
    }

    render(0);
    animationFrame = requestAnimationFrame(animate);
    window.addEventListener('keydown', skip);
    document.addEventListener('visibilitychange', resetClock);
    preference.addEventListener('change', onPreferenceChange);
    return () => {
      disposed = true;
      cancelAnimationFrame(animationFrame);
      window.removeEventListener('keydown', skip);
      document.removeEventListener('visibilitychange', resetClock);
      preference.removeEventListener('change', onPreferenceChange);
    };
  }, [phase, finish, studio]);

  return (
    <section ref={section} className={`identity ${phase}`} aria-label="CurocX Studio">
      <div className="signature" ref={mark}>
        <Wordmark/>
        {phase !== 'off' && <canvas ref={canvas} width={frameWidth} height={frameHeight} aria-hidden="true" />}
        <div className="studioLine">NETWORK STUDIO</div>
      </div>
      <button ref={action} type="button" onClick={finish}>{phase === 'off' ? 'Yeniden aç' : 'Atla'}</button>
    </section>
  );
}

export function StudioSession({ children }: { children: (close: () => void) => ReactNode }) {
  const [session, setSession] = useState<Session>({ phase: 'opening', run: 0, hostReady: false });
  const studio = useRef<HTMLDivElement>(null);
  const { phase, run, hostReady } = session;

  const startOpening = useCallback(() => {
    const reduced = window.matchMedia(motionPreference).matches;
    setSession((current) => ({
      phase: reduced ? 'active' : 'opening', run: current.run + 1, hostReady: reduced || current.hostReady,
    }));
  }, []);

  useEffect(() => {
    function restore(event: PageTransitionEvent) {
      if (event.persisted) startOpening();
    }
    window.addEventListener('pageshow', restore);
    return () => window.removeEventListener('pageshow', restore);
  }, [startOpening]);

  useEffect(() => {
    if (phase !== 'opening' || hostReady) return;
    // Allow the overlay to paint before the globe and its WebGL surfaces initialize.
    let nextFrame = 0;
    const firstFrame = requestAnimationFrame(() => {
      nextFrame = requestAnimationFrame(() => {
        setSession((current) => current.run === run && current.phase === 'opening'
          ? { ...current, hostReady: true } : current);
      });
    });
    return () => {
      cancelAnimationFrame(firstFrame);
      cancelAnimationFrame(nextFrame);
    };
  }, [phase, run, hostReady]);

  const finish = useCallback(() => {
    if (phase === 'off') {
      startOpening();
    } else {
      setSession((current) => {
        if (current.phase !== phase || current.run !== run) return current;
        return phase === 'opening'
          ? { ...current, phase: 'active', hostReady: true }
          : { ...current, phase: 'off', hostReady: false };
      });
    }
  }, [phase, run, startOpening]);

  const close = useCallback(() => {
    const reduced = window.matchMedia(motionPreference).matches;
    setSession((current) => current.phase === 'active'
      ? { ...current, phase: reduced ? 'off' : 'closing', hostReady: !reduced }
      : current);
  }, []);

  return (
    <>
      {hostReady && phase !== 'off' && <div ref={studio} className="studioHost" inert={phase !== 'active'}>{children(close)}</div>}
      {phase !== 'active' && <Identity key={`${run}-${phase}`} phase={phase} studio={studio} finish={finish} />}
    </>
  );
}
