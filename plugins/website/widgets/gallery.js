// The lightbox of a gallery: a click on a thumbnail opens the native dialog on
// that image; the arrows (buttons or keys) step through, Escape or a click on
// the dark area closes.
class SiteGallery extends HTMLElement {
  connectedCallback() {
    this.links = [...this.querySelectorAll('ul a')];
    this.dialog = this.querySelector('dialog');
    this.image = this.dialog.querySelector('img');
    this.caption = this.dialog.querySelector('figcaption');
    this.links.forEach((link, index) =>
      link.addEventListener('click', (event) => {
        event.preventDefault();
        this.show(index);
        this.dialog.showModal();
      }));
    this.dialog.addEventListener('click', (event) => {
      const button = event.target.closest('button');
      if (button?.dataset.step) this.show(this.index + Number(button.dataset.step));
      else if (button?.hasAttribute('data-close') || event.target.tagName !== 'IMG') this.dialog.close();
    });
    this.dialog.addEventListener('keydown', (event) => {
      if (event.key === 'ArrowRight') this.show(this.index + 1);
      if (event.key === 'ArrowLeft') this.show(this.index - 1);
    });
  }

  show(index) {
    const count = this.links.length;
    this.index = (index + count) % count;
    const link = this.links[this.index];
    this.image.src = link.href;
    this.image.alt = link.querySelector('img').alt;
    this.caption.textContent = link.dataset.caption;
  }
}

customElements.define('site-gallery', SiteGallery);
