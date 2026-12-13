// The arrows of a carousel: they scroll the track by a slide and switch off at
// the ends. The track scrolls natively, so a swipe works without them.
class SiteCarousel extends HTMLElement {
  connectedCallback() {
    this.track = this.querySelector('.site-carousel-track');
    this.buttons = [...this.querySelectorAll('[data-step]')];
    this.buttons.forEach((button) =>
      button.addEventListener('click', () => {
        const slide = this.track.firstElementChild;
        const step = slide ? slide.getBoundingClientRect().width + parseFloat(getComputedStyle(this.track).columnGap || 0) : this.track.clientWidth;
        this.track.scrollBy({ left: step * Number(button.dataset.step) });
      }));
    this.track.addEventListener('scroll', () => this.update(), { passive: true });
    this.update();
  }

  update() {
    const { scrollLeft, scrollWidth, clientWidth } = this.track;
    this.buttons[0].disabled = scrollLeft <= 1;
    this.buttons[1].disabled = scrollLeft + clientWidth >= scrollWidth - 1;
  }
}

customElements.define('site-carousel', SiteCarousel);
