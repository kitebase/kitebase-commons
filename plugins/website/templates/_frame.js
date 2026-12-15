// What the header does while the page scrolls; without it the menu is a list of
// links that works on its own, and a header over an image stays with the image.
const header = document.querySelector('[data-site-header]');
const menu = document.querySelector('#site-menu');

// The links of the menu to a section of this page, in the order of the sections.
const here = (link) => link.hash && link.pathname === location.pathname;
const links = menu ? [...menu.querySelectorAll('a[href*="#"]')].filter(here) : [];
const sections = links
  .map((link) => ({ link, section: document.getElementById(decodeURIComponent(link.hash.slice(1))) }))
  .filter(({ section }) => section);
const page = menu?.querySelector('a[aria-current=page]');

function follow() {
  if (header) header.toggleAttribute('data-scrolled', scrollY > 8);
  if (!sections.length) return;
  // The section being read: the last one that has come up to a third of the
  // screen, or the last of all where the page cannot scroll any further.
  const end = scrollY > 0 && innerHeight + scrollY >= document.documentElement.scrollHeight - 2;
  const top = ({ section }) => section.getBoundingClientRect().top;
  const reached = sections.filter((s) => top(s) <= (end ? innerHeight : innerHeight / 3));
  const current = reached.sort((a, b) => top(a) - top(b)).at(-1);
  for (const { link } of sections) link.removeAttribute('aria-current');
  // One item at a time: the page is the current one until a section is.
  if (current) {
    page?.removeAttribute('aria-current');
    current.link.setAttribute('aria-current', 'location');
  } else {
    page?.setAttribute('aria-current', 'page');
  }
}

let waiting = false;
function soon() {
  if (waiting) return;
  waiting = true;
  requestAnimationFrame(() => {
    waiting = false;
    follow();
  });
}

if (header) header.setAttribute('data-live', '');
addEventListener('scroll', soon, { passive: true });
addEventListener('resize', soon);
follow();

// A link to this same page loads nothing that would close what it was chosen from.
for (const link of links) {
  link.addEventListener('click', () => {
    if (menu.matches(':popover-open')) menu.hidePopover();
    const group = link.closest('details');
    if (group && getComputedStyle(group.querySelector('ul')).position === 'absolute') group.open = false;
  });
}
