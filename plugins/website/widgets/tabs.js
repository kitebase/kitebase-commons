// Tabs as in the ARIA pattern: one panel shown, the others hidden; the arrow
// keys, Home and End move between the labels.
class SiteTabs extends HTMLElement {
  connectedCallback() {
    this.tabs = [...this.querySelector('[role=tablist]').children];
    this.panels = this.tabs.map((tab) => this.querySelector(`#${tab.getAttribute('aria-controls')}`));
    this.tabs.forEach((tab, index) => {
      tab.addEventListener('click', () => this.select(index));
      tab.addEventListener('keydown', (event) => {
        const last = this.tabs.length - 1;
        const to = { ArrowRight: index + 1, ArrowLeft: index - 1, Home: 0, End: last }[event.key];
        if (to === undefined) return;
        event.preventDefault();
        this.select((to + last + 1) % (last + 1), true);
      });
    });
    this.select(Math.max(0, this.tabs.findIndex((tab) => tab.getAttribute('aria-selected') === 'true')));
  }

  select(index, focus = false) {
    this.tabs.forEach((tab, i) => {
      tab.setAttribute('aria-selected', String(i === index));
      tab.tabIndex = i === index ? 0 : -1;
      this.panels[i].hidden = i !== index;
    });
    if (focus) this.tabs[index].focus();
  }
}

customElements.define('site-tabs', SiteTabs);
