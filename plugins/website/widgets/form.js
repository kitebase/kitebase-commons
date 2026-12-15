// A form sent without leaving the page. While the person writes, the browser does
// the small computation the server asks for (forms.py): nobody waits for it.

const K = new Uint32Array(64);
const START = new Uint32Array(8);
{
  // The constants of SHA-256: the fractions of the roots of the first primes.
  const fraction = (x) => Math.floor((x - Math.floor(x)) * 2 ** 32);
  let found = 0;
  for (let n = 2; found < 64; n++) {
    let prime = true;
    for (let d = 2; d * d <= n; d++) if (n % d === 0) prime = false;
    if (!prime) continue;
    if (found < 8) START[found] = fraction(Math.sqrt(n));
    K[found++] = fraction(Math.cbrt(n));
  }
}

// SHA-256 of a short ASCII text, in hexadecimal. The browser's own is there only
// under HTTPS, and answers one promise at a time.
export function sha256(text) {
  const size = ((text.length + 8) >> 6) + 1;
  const words = new Uint32Array(size * 16);
  for (let i = 0; i < text.length; i++) words[i >> 2] |= text.charCodeAt(i) << (24 - (i % 4) * 8);
  words[text.length >> 2] |= 0x80 << (24 - (text.length % 4) * 8);
  words[size * 16 - 1] = text.length * 8;
  const hash = START.slice();
  const w = new Uint32Array(64);
  const turn = (x, n) => (x >>> n) | (x << (32 - n));
  for (let block = 0; block < size; block++) {
    let [a, b, c, d, e, f, g, h] = hash;
    for (let i = 0; i < 64; i++) {
      if (i < 16) w[i] = words[block * 16 + i];
      else {
        const x = w[i - 15];
        const y = w[i - 2];
        w[i] = w[i - 16] + w[i - 7] + (turn(x, 7) ^ turn(x, 18) ^ (x >>> 3)) + (turn(y, 17) ^ turn(y, 19) ^ (y >>> 10));
      }
      const t1 = (h + (turn(e, 6) ^ turn(e, 11) ^ turn(e, 25)) + ((e & f) ^ (~e & g)) + K[i] + w[i]) | 0;
      const t2 = ((turn(a, 2) ^ turn(a, 13) ^ turn(a, 22)) + ((a & b) ^ (a & c) ^ (b & c))) | 0;
      h = g; g = f; f = e; e = (d + t1) | 0; d = c; c = b; b = a; a = (t1 + t2) | 0;
    }
    [a, b, c, d, e, f, g, h].forEach((v, i) => { hash[i] += v; });
  }
  return [...hash].map((v) => v.toString(16).padStart(8, '0')).join('');
}

// The number whose hash is the one asked, a few at a time to leave the page alive.
async function solve({ salt, hash, range, token }) {
  for (let number = 0; number < range; number++) {
    if (sha256(salt + number) === hash) return { token, number };
    if (number % 1000 === 999) await new Promise((next) => setTimeout(next));
  }
  throw new Error('no number has that hash');
}

class SiteForm extends HTMLElement {
  connectedCallback() {
    this.form = this.querySelector('form');
    if (!this.form) return;
    this.form.addEventListener('focusin', () => this.prove().catch(() => {}), { once: true });
    this.form.addEventListener('submit', (event) => {
      event.preventDefault();
      this.send();
    });
  }

  // One computation at a time, kept until it is spent or fails.
  prove() {
    this.proof ??= fetch(this.form.action)
      .then((r) => (r.ok ? r.json() : Promise.reject(new Error(r.status))))
      .then(solve)
      .catch((error) => {
        this.proof = null;
        throw error;
      });
    return this.proof;
  }

  async send() {
    if (this.busy) return;
    const button = this.form.querySelector('button');
    const status = this.querySelector('[data-status]');
    this.busy = button.disabled = true;
    status.textContent = this.dataset.sending;
    this.say({});
    try {
      let answer = await this.post();
      // The page stayed open longer than the computation is good for.
      if (answer.status === 'unproved') answer = await this.post();
      status.textContent = '';
      if (answer.status === 'done') this.done(answer.message);
      else if (answer.status === 'wrong') this.say(answer.fields);
      else status.textContent = answer.message || this.dataset.failed;
    } catch {
      status.textContent = this.dataset.failed;
    }
    this.busy = button.disabled = false;
  }

  async post() {
    const { token, number } = await this.prove();
    const body = new URLSearchParams(new FormData(this.form));
    body.set('token', token);
    body.set('number', number);
    const answer = await (await fetch(this.form.action, { method: 'POST', body })).json();
    if (answer.status === 'unproved') this.proof = null;
    return answer;
  }

  // What is wrong, under each field, with the first of them in focus.
  say(fields) {
    for (const said of this.querySelectorAll('[data-said]')) {
      const text = fields[said.dataset.said];
      said.textContent = text || '';
      said.hidden = !text;
      this.form.elements[said.dataset.said].toggleAttribute('aria-invalid', Boolean(text));
    }
    this.form.querySelector('[aria-invalid]')?.focus();
  }

  done(message) {
    const done = this.querySelector('[data-done]');
    done.textContent = message;
    done.hidden = false;
    this.form.hidden = true;
    done.focus();
  }
}

customElements.define('site-form', SiteForm);
