// One slide at a time. Right and left follow the main path, down goes into the details of
// the slide that is shown and up comes back. The address says which one it is, #4 or #4.1,
// so a reload or a link opens there; #name is the slide with that `id:`. F is full screen.
const slides = [...document.querySelectorAll('.slides > .slide')];
const bar = document.querySelector('.slides-bar');

if (slides.length && bar) {
  const root = document.documentElement;
  // Each slide as [main, detail], the first of a deck being a main one whatever it says.
  const places = [];
  for (const slide of slides) {
    const last = places.at(-1);
    places.push(slide.hasAttribute('data-detail') && last ? [last[0], last[1] + 1] : [(last?.[0] ?? 0) + 1, 0]);
  }
  const find = (main, detail = 0) => places.findIndex(([m, d]) => m === main && d === detail);
  const label = ([main, detail]) => (detail ? `${main}.${detail}` : `${main}`);
  const total = places.at(-1)[0];
  slides.forEach((slide, i) => { slide.dataset.number = label(places[i]); });
  let current = -1;

  const asked = () => {
    const hash = decodeURIComponent(location.hash.slice(1));
    const [, main, detail] = /^(\d+)(?:\.(\d+))?$/.exec(hash) ?? [];
    if (main) return find(Number(main), Number(detail ?? 0));
    return hash ? slides.findIndex((s) => s.id === hash || s.querySelector(`#${CSS.escape(hash)}`)) : 0;
  };

  const target = (way) => {
    const [main, detail] = places[current];
    if (way === 'right') return find(main + 1);
    if (way === 'left') return detail ? find(main) : find(main - 1);
    if (way === 'down') return find(main, detail + 1);
    if (way === 'up') return detail ? find(main, detail - 1) : -1;
    return way === 'first' ? 0 : find(total);
  };

  const show = (index) => {
    if (index < 0 || index === current) return;
    slides[current]?.removeAttribute('data-current');
    current = index;
    const slide = slides[current];
    slide.setAttribute('data-current', '');
    history.replaceState(null, '', `#${label(places[current])}`);
    bar.querySelector('output').textContent = `${label(places[current])} / ${total}`;
    for (const button of bar.querySelectorAll('button')) button.disabled = target(button.dataset.go) < 0;
    const down = bar.querySelector('[data-go=down]');
    down.hidden = down.disabled;
    if (slide.scrollHeight > slide.clientHeight + 1) console.warn(`Slide ${label(places[current])} holds more than it shows`);
  };
  const go = (way) => show(target(way));

  const KEYS = {
    ArrowRight: 'right', PageDown: 'right', ' ': 'right', ArrowLeft: 'left', PageUp: 'left',
    ArrowDown: 'down', ArrowUp: 'up', Home: 'first', End: 'last',
  };
  addEventListener('keydown', (event) => {
    if (event.ctrlKey || event.metaKey || event.altKey) return;
    // What takes the keys for itself keeps them: a field, a button under Space.
    if (event.target.closest('input, textarea, select, [contenteditable], [role=tab]')) return;
    if (event.key === ' ' && event.target.closest('button, a, summary')) return;
    if (event.key.toLowerCase() === 'f') {
      if (document.fullscreenElement) document.exitFullscreen();
      else root.requestFullscreen?.();
    } else if (KEYS[event.key]) {
      event.preventDefault();
      go(KEYS[event.key]);
    }
  });
  bar.addEventListener('click', (event) => go(event.target.closest('button')?.dataset.go));

  let from = null;
  addEventListener('touchstart', (event) => { from = event.touches.length === 1 ? event.touches[0] : null; }, { passive: true });
  addEventListener('touchend', (event) => {
    if (!from) return;
    const x = event.changedTouches[0].clientX - from.clientX;
    const y = event.changedTouches[0].clientY - from.clientY;
    if (Math.max(Math.abs(x), Math.abs(y)) < 50) return;
    go(Math.abs(x) > Math.abs(y) ? (x < 0 ? 'right' : 'left') : (y < 0 ? 'down' : 'up'));
  }, { passive: true });
  addEventListener('hashchange', () => show(asked()));

  // The bar is for whoever holds the mouse: it goes when that rests.
  let rest;
  const stir = () => {
    root.removeAttribute('data-idle');
    clearTimeout(rest);
    rest = setTimeout(() => root.setAttribute('data-idle', ''), 2500);
  };
  for (const kind of ['pointermove', 'pointerdown']) addEventListener(kind, stir, { passive: true });
  stir();

  // A hidden picture would be fetched only when its slide shows, and never for the paper.
  for (const image of document.querySelectorAll('.slides img[loading=lazy]')) image.loading = 'eager';
  if (new URLSearchParams(location.search).get('details') === 'no') root.setAttribute('data-no-details', '');
  root.setAttribute('data-slides', '');
  bar.hidden = false;
  show(Math.max(asked(), 0));
}
