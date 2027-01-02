// The speaker's panel. Two frames draw the presentation itself, the slide that is shown and
// the next, so there is no second count of the slides to keep right; the window for the
// public, named `webslides`, is told where to go and says where it went (slide.js). The
// slides to skip are remembered in this browser, by their number and title: one that
// changed comes back.
class SlidesPanel extends HTMLElement {
  connectedCallback() {
    this.select = this.querySelector('select');
    this.frames = { current: this.querySelector('.panel-current'), next: this.querySelector('.panel-next') };
    this.list = this.querySelector('.panel-list');
    this.through = this.querySelector('[data-do=through]');
    this.channel = new BroadcastChannel('webslides');
    this.left = {};             // where each presentation was left
    this.at = 0;
    this.since = null;
    this.screen(false);

    this.channel.addEventListener('message', ({ data }) => this.heard(data));
    this.select.addEventListener('change', () => this.open(this.select.value, true));
    this.addEventListener('click', (event) => this.clicked(event));
    addEventListener('keydown', (event) => this.key(event));
    for (const frame of Object.values(this.frames)) frame.addEventListener('load', () => this.drawn());
    setInterval(() => this.tick(), 500);
    this.tick();

    const asked = new URLSearchParams(location.search).get('deck');
    if ([...this.select.options].some((o) => o.value === asked)) this.select.value = asked;
    this.open(this.select.value);
    this.channel.postMessage({ hello: true });
  }

  open(deck, tell = false) {
    if (this.deck) this.left[this.deck] = this.at;
    this.deck = this.select.value = deck;
    this.at = this.left[deck] ?? 0;
    this.skipped = new Set(JSON.parse(localStorage.getItem(`webslides:${deck}`) ?? '[]'));
    this.through.checked = !!localStorage.getItem(`webslides:${deck}:through`);
    this.show = null;
    for (const frame of Object.values(this.frames)) frame.contentWindow.location.replace(`${deck}?speaker=1`);
    if (tell && this.live) {
      this.sent = deck;
      this.channel.postMessage({ open: deck });
    }
  }

  // Both frames have to be there, each with the presentation that was asked last.
  drawn() {
    const [current, next] = Object.values(this.frames).map((f) => f.contentWindow);
    if (![current, next].every((w) => w.webslides && w.location.pathname === this.deck)) return;
    [this.show, this.after] = [current.webslides, next.webslides];
    this.toggleAttribute('data-classic', this.show.classic);
    this.titles = this.show.slides.map((slide) => {
      const title = slide.querySelector('h1, h2, h3')?.textContent
        ?? (slide.textContent.trim() || slide.querySelector('img')?.alt || '');
      return `${slide.dataset.number} ${title.trim().replace(/\s+/g, ' ').slice(0, 60)}`;
    });
    this.list.replaceChildren(...this.titles.map((title, i) => {
      const item = document.createElement('li');
      const check = Object.assign(document.createElement('input'), { type: 'checkbox', checked: !this.skipped.has(title) });
      const jump = Object.assign(document.createElement('button'), { type: 'button', textContent: title });
      check.dataset.skip = jump.dataset.to = i;
      check.setAttribute('aria-label', title);
      item.toggleAttribute('data-detail', this.show.slides[i].hasAttribute('data-detail'));
      item.append(check, jump);
      return item;
    }));
    this.path();
    this.move(Math.min(this.at, this.titles.length - 1));
  }

  skips() {
    return this.titles.flatMap((title, i) => (this.skipped.has(title) ? [i] : []));
  }

  // Which slides going on passes by, said to the frames and to the public's window.
  path() {
    const [skip, through] = [this.skips(), this.through.checked];
    this.show.path(skip, through);
    this.after.path(skip, through);
    this.channel.postMessage({ skip, through, deck: this.deck });
  }

  move(index, tell = true) {
    if (!this.show || index < 0) return;
    this.at = index;
    this.show.show(index);
    const next = this.show.target('right');
    this.frames.next.toggleAttribute('data-end', next < 0);
    if (next >= 0) this.after.show(next);
    const slide = this.show.slides[index];
    const notes = slide.querySelector('.slide-notes');
    this.querySelector('.panel-notes').replaceChildren(...(notes ? [document.importNode(notes.content, true)] : []));
    this.querySelector('output').textContent = `${slide.dataset.number} / ${this.show.total}`;
    for (const button of this.querySelectorAll('[data-go]')) button.disabled = this.show.target(button.dataset.go) < 0;
    [...this.list.children].forEach((item, i) => item.toggleAttribute('data-current', i === index));
    // Scrolled by hand: scrollIntoView would move the page with the list.
    const item = this.list.children[index];
    this.list.scrollTop = item.offsetTop - this.list.offsetTop - this.list.clientHeight / 2;
    if (tell) this.channel.postMessage({ go: index, deck: this.deck });
  }

  // What the public's window says: where it went by itself, or that it closed.
  heard(data) {
    if (data.gone) this.screen(false);
    if (data.deck === undefined || data.at === undefined) return;
    this.screen(true);
    if (data.deck !== this.deck) {
      if (![...this.select.options].some((o) => o.value === data.deck)) return;
      this.left[data.deck] = data.at;
      this.open(data.deck);
      return;
    }
    // A presentation sent from here starts where the panel is; otherwise the panel follows,
    // also when it is the panel that was just loaded, before its frames are there.
    const sent = data.opened && this.sent === data.deck;
    if (sent) this.sent = null;
    else this.at = data.at;
    if (!this.show) return;
    if (data.opened) this.path();
    this.move(this.at, sent);
  }

  clicked(event) {
    const { go, to, skip, do: what } = event.target.closest('[data-go], [data-to], [data-skip], [data-do]')?.dataset ?? {};
    if (what === 'start') this.start();
    if (what === 'reset') { this.since = Date.now(); this.tick(); }
    if (go && this.show) this.move(this.show.target(go));
    if (to) this.move(Number(to));
    if (skip) {
      const title = this.titles[skip];
      if (event.target.checked) this.skipped.delete(title);
      else this.skipped.add(title);
      localStorage.setItem(`webslides:${this.deck}`, JSON.stringify([...this.skipped]));
      this.path();
      this.move(this.at);
    }
    if (what === 'through' && this.show) {
      localStorage.setItem(`webslides:${this.deck}:through`, event.target.checked ? '1' : '');
      this.path();
      this.move(this.at);
    }
  }

  start() {
    if (!this.show) return;
    const number = this.show.slides[this.at].dataset.number;
    window.open(`${this.deck}#${number}`, 'webslides', 'popup,width=960,height=540')?.focus();
    this.since ??= Date.now();
  }

  key(event) {
    if (event.ctrlKey || event.metaKey || event.altKey || event.target.closest('select')) return;
    const way = this.show?.keys[event.key];
    if (!way || (event.key === ' ' && event.target.closest('button, input'))) return;
    event.preventDefault();
    this.move(this.show.target(way));
  }

  screen(live) {
    this.live = live;
    const state = this.querySelector('.panel-state');
    state.textContent = live ? state.dataset.on : state.dataset.off;
    state.toggleAttribute('data-live', live);
  }

  tick() {
    const seconds = this.since ? Math.floor((Date.now() - this.since) / 1000) : 0;
    this.querySelector('.panel-time').textContent = `${Math.floor(seconds / 60)}:${String(seconds % 60).padStart(2, '0')}`;
    this.querySelector('.panel-clock').textContent = new Date().toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' });
  }
}

if (document.querySelector('slides-panel')) customElements.define('slides-panel', SlidesPanel);
