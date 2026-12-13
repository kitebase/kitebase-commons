// A lite video: the click puts the provider's player in place of the poster,
// so nothing of the provider loads before the reader asks for it.
class SiteVideo extends HTMLElement {
  connectedCallback() {
    this.querySelector('a').addEventListener('click', (event) => {
      event.preventDefault();
      const player = document.createElement('iframe');
      player.src = this.dataset.embed;
      player.title = this.dataset.title;
      player.allow = 'autoplay; fullscreen; picture-in-picture; encrypted-media';
      player.allowFullscreen = true;
      player.className = 'absolute inset-0 h-full w-full border-0';
      this.replaceChildren(player);
    });
  }
}

customElements.define('site-video', SiteVideo);
