const faces = {
  idle: 'smile',
  greeting: 'grin',
  listening: 'attentive',
  thinking: 'dots',
  checking: 'attentive',
  'awaiting-confirmation': 'attentive',
  success: 'grin',
  error: 'worried',
  emergency: 'neutral',
};

const reducedMotion = globalThis.matchMedia?.('(prefers-reduced-motion: reduce)');
const mounted = new WeakMap();
let engineRequest;

export function loadShifuMotion() {
  if (reducedMotion?.matches) return Promise.resolve(null);
  engineRequest ??= new Promise(resolve => {
    const script = document.createElement('script');
    script.src = new URL('../vendor/gsap.min.js', import.meta.url);
    script.async = true;
    script.onload = () => resolve(globalThis.gsap ?? null);
    script.onerror = () => resolve(null);
    document.head.append(script);
  });
  return engineRequest;
}

function validState(state) {
  return Object.hasOwn(faces, state) ? state : 'idle';
}

export function mascot(state = 'idle', extra = '') {
  state = validState(state);
  const face = faces[state];
  const show = name => face === name ? 'visible' : 'hidden';
  const showBrow = face === 'worried' ? 'visible' : 'hidden';
  return /* html */ `
    <svg class="mascot ${extra}" data-shifu data-state="${state}" viewBox="0 0 240 220"
      fill="none" aria-hidden="true" focusable="false" xmlns="http://www.w3.org/2000/svg">
      <ellipse data-shifu-shadow cx="122" cy="198" rx="52" ry="7" fill="#41654A" opacity=".13"/>
      <g data-shifu-track-body>
        <g data-shifu-body stroke="#111111" stroke-linecap="round" stroke-linejoin="round">
          <path d="M94 166c-2 7-4 11-9 15-3 2-4 5-2 7 3 3 12 0 16-3 4-4 6-10 7-15m28-2c1 9 4 14 8 18 4 4 12 6 16 3 2-2 1-5-2-7-6-5-8-9-9-16"
            fill="#AACBB0" stroke-width="3.2"/>
          <path d="M78 135c-14 0-24-3-31-13-4-5-5-10-3-14m129 26c14-2 25-8 31-18 4-6 4-11 2-14"
            stroke-width="6.8"/>
          <path d="M77 134c-13 0-22-3-29-13-4-5-4-9-2-13m127 25c13-2 24-8 30-18 4-6 4-10 2-13"
            stroke="#CDE8D5" stroke-width="3"/>
          <g data-shifu-wave>
            <path d="M195 106c1-4 2-7 4-8 2-2 4-1 4 2l1 2 2-7c1-3 5-3 6 0 2 7-3 15-8 17-5 2-10-1-9-6Z"
              fill="#CDE8D5" stroke-width="2.7"/>
          </g>
          <path d="M38 105c1-3 4-4 6-1l1 2 2-6c1-3 4-3 6 0 3 6-2 15-7 17-6 2-10-5-8-12Z"
            fill="#CDE8D5" stroke-width="2.7"/>
          <path d="M71 125c4-26 16-54 35-65 29-17 54 6 67 33 13 26 17 57 0 72-13 11-33 13-53 13-26 1-47-5-55-19-5-8-3-22 6-34Z"
            fill="#A5C9AD"/>
          <path d="M69 123c4-26 15-53 34-65 27-17 52 4 65 31 13 26 17 55 0 70-11 10-30 14-50 15-24 1-45-4-53-18-6-8-4-22 4-33Z"
            fill="#CDE8D5" stroke="none"/>
          <path d="M76 144c13 18 40 22 62 17 16-3 25-10 32-19-3 14-15 24-39 27-25 4-51-1-55-25Z"
            fill="#B7D8BD" stroke="none"/>
          <path d="M88 93c4-9 10-17 17-21 8-5 15-5 19-4" stroke="#F4F6F2" stroke-width="4.1"/>
          <path d="M80 104c1-3 2-5 3-7" stroke="#F4F6F2" stroke-width="2.4"/>
          <path d="M79 144c1 5 5 10 10 13" stroke="#779982" stroke-width="1.6"/>
          <path d="M67 124c3-26 15-55 35-67 28-17 53 4 67 31 14 27 18 58 0 73-12 11-31 15-51 16-25 1-46-5-54-20-5-9-4-22 3-33Z"
            stroke-width="3.4"/>
          <g data-shifu-eyes>
            <g data-shifu-blink>
              <ellipse cx="100" cy="114" rx="7.3" ry="9.1" fill="#111111"/>
              <ellipse cx="136" cy="113" rx="7.3" ry="9.1" fill="#111111"/>
              <circle cx="102" cy="110" r="2.2" fill="#FFFFFF" stroke="none"/>
              <circle cx="138" cy="109" r="2.2" fill="#FFFFFF" stroke="none"/>
            </g>
          </g>
          <path data-shifu-brow d="M92 101l9 1m33 0 9-2" stroke-width="1.9" visibility="${showBrow}"/>
          <path data-shifu-face="smile" d="M108 130q10 13 20-1" stroke-width="2.9" visibility="${show('smile')}"/>
          <path data-shifu-face="grin" d="M106 128q13 5 24-1-3 10-12 10-8 0-12-9Z"
            fill="#111111" stroke-width="2.4" visibility="${show('grin')}"/>
          <path data-shifu-face="attentive" d="M111 130q6 6 13-1" stroke-width="2.7" visibility="${show('attentive')}"/>
          <path data-shifu-face="neutral" d="M110 131h13" stroke-width="2.7" visibility="${show('neutral')}"/>
          <path data-shifu-face="worried" d="M109 132q8-7 16-1" stroke-width="2.7" visibility="${show('worried')}"/>
          <g data-shifu-face="dots" fill="#111111" stroke="none" visibility="${show('dots')}">
            <circle cx="110" cy="131" r="1.8"/><circle cx="118" cy="131" r="1.8"/><circle cx="126" cy="131" r="1.8"/>
          </g>
          <path d="M87 125l3 1m55-1 3-2" stroke="#79A486" stroke-width="2"/>
        </g>
      </g>
    </svg>`;
}

export function setMascotState(svg, state) {
  if (!svg) return;
  const next = validState(state);
  if (svg.dataset.state !== next) svg.dataset.state = next;
  const face = faces[next];
  svg.querySelectorAll('[data-shifu-face]').forEach(part => {
    part.setAttribute('visibility', part.dataset.shifuFace === face ? 'visible' : 'hidden');
  });
  svg.querySelector('[data-shifu-brow]')?.setAttribute('visibility', face === 'worried' ? 'visible' : 'hidden');
}

function animate(engine, svg, parts, state) {
  return engine.context(() => {
    const { body, blink, shadow, wave, dots } = parts;
    if (state === 'idle') {
      engine.to(body, { y: -3, repeat: 3, yoyo: true, duration: 1.05, ease: 'sine.inOut' });
      engine.to(blink, { scaleY: .13, transformOrigin: '50% 50%', repeat: 1, yoyo: true, duration: .08, delay: 1.6 });
    }
    if (state === 'greeting') {
      engine.fromTo(body, { y: 4 }, { y: 0, duration: .42, ease: 'power2.out' });
      engine.fromTo(wave, { rotation: -11, svgOrigin: '202 111' },
        { rotation: 9, repeat: 3, yoyo: true, duration: .18, ease: 'sine.inOut' });
    }
    if (state === 'listening' || state === 'awaiting-confirmation') {
      engine.to(body, { y: -3, duration: .28, ease: 'power2.out' });
    }
    if (state === 'thinking') {
      engine.fromTo(dots, { opacity: .3 },
        { opacity: 1, duration: .38, repeat: 3, yoyo: true, stagger: .13, ease: 'sine.inOut' });
    }
    if (state === 'checking') {
      engine.to(body, { y: -3, repeat: 3, yoyo: true, duration: .49, ease: 'sine.inOut' });
    }
    if (state === 'success') {
      engine.timeline().to(body, { y: -9, duration: .23, ease: 'power2.out' })
        .to(body, { y: 0, duration: .35, ease: 'power2.inOut' })
        .to(shadow, { opacity: .06, duration: .23, repeat: 1, yoyo: true }, 0);
    }
    if (state === 'error') {
      engine.to(body, { y: 3, duration: .25, ease: 'power2.out' });
    }
  }, svg);
}

function mountOne(svg, outerSignal) {
  const lifetime = new AbortController();
  const { signal } = lifetime;
  const track = svg.closest('[data-shifu-track]') || svg.closest('button, a') || svg;
  const parts = {
    body: svg.querySelector('[data-shifu-body]'),
    tracking: svg.querySelector('[data-shifu-track-body]'),
    eyes: svg.querySelector('[data-shifu-eyes]'),
    blink: svg.querySelector('[data-shifu-blink]'),
    shadow: svg.querySelector('[data-shifu-shadow]'),
    wave: svg.querySelector('[data-shifu-wave]'),
    dots: Array.from(svg.querySelectorAll('[data-shifu-face="dots"] circle')),
  };
  let visible = !('IntersectionObserver' in globalThis);
  let engine;
  let activePose;
  let pointerTweens;
  let bounds;

  function resetPointer() {
    if (svg.dataset.state !== 'emergency') pointerTweens?.forEach(tween => tween(0));
    bounds = undefined;
  }

  function applyState() {
    const state = validState(svg.dataset.state);
    setMascotState(svg, state);
    activePose?.revert();
    activePose = undefined;
    if (state === 'emergency' && pointerTweens) {
      pointerTweens.forEach(tween => tween.tween.pause());
      engine.set([parts.tracking, parts.eyes], { x: 0, y: 0 });
    }
    if (engine && visible && state !== 'emergency' && !reducedMotion?.matches) {
      activePose = animate(engine, svg, parts, state);
    }
  }

  async function startMotion() {
    if (engine || signal.aborted || !visible || reducedMotion?.matches) return;
    const library = await loadShifuMotion();
    if (engine || !library || signal.aborted || !visible || reducedMotion?.matches) return;
    engine = library;
    const timing = { duration: .34, ease: 'power2.out' };
    pointerTweens = [
      engine.quickTo(parts.tracking, 'x', timing),
      engine.quickTo(parts.tracking, 'y', timing),
      engine.quickTo(parts.eyes, 'x', timing),
      engine.quickTo(parts.eyes, 'y', timing),
    ];
    applyState();
  }

  function handlePointer(event) {
    if (!pointerTweens || event.pointerType === 'touch' || reducedMotion?.matches || svg.dataset.state === 'emergency') return;
    bounds ??= track.getBoundingClientRect();
    if (!bounds.width || !bounds.height) return;
    const clamp = value => Math.max(-1, Math.min(1, value));
    const x = clamp(2 * (event.clientX - bounds.left) / bounds.width - 1);
    const y = clamp(2 * (event.clientY - bounds.top) / bounds.height - 1);
    [x * 7, y * 4, x * 3, y * 2].forEach((value, index) => pointerTweens[index](value));
  }

  function stopMotion() {
    activePose?.revert();
    activePose = undefined;
    if (engine) {
      pointerTweens?.forEach(tween => tween.tween.kill());
      engine.set([parts.tracking, parts.eyes], { x: 0, y: 0, clearProps: 'transform' });
    }
    engine = undefined;
    pointerTweens = undefined;
    bounds = undefined;
  }

  const stateObserver = new MutationObserver(applyState);
  stateObserver.observe(svg, { attributes: true, attributeFilter: ['data-state'] });
  const viewportObserver = visible ? null : new IntersectionObserver(([entry]) => {
    visible = entry.isIntersecting;
    if (visible) startMotion();
    else stopMotion();
  });
  viewportObserver?.observe(svg);
  track.addEventListener('pointermove', handlePointer, { passive: true, signal });
  track.addEventListener('pointerleave', resetPointer, { passive: true, signal });
  reducedMotion?.addEventListener('change', () => {
    if (reducedMotion.matches) stopMotion();
    else startMotion();
  }, { signal });

  function unmount() {
    lifetime.abort();
    stateObserver.disconnect();
    viewportObserver?.disconnect();
    stopMotion();
    mounted.delete(svg);
  }
  outerSignal?.addEventListener('abort', unmount, { once: true, signal });
  applyState();
  startMotion();
  return unmount;
}

export function mountMascots(root = document, { signal } = {}) {
  if (signal?.aborted) return () => {};
  const mascots = root.matches?.('[data-shifu]') ? [root] : root.querySelectorAll('[data-shifu]');
  const teardown = [];
  mascots.forEach(svg => {
    if (mounted.has(svg)) return;
    const unmount = mountOne(svg, signal);
    mounted.set(svg, unmount);
    teardown.push(unmount);
  });
  return () => teardown.forEach(unmount => unmount());
}
