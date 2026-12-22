// Phone menu for the shared button bar (see app/templates/_nav.html).
// The "☰ 選單" button opens and closes the list by toggling "open" on the header.

var navToggle = document.querySelector('.nav-toggle');

function setNavOpen(header, isOpen) {
  header.classList.toggle('open', isOpen);
  navToggle.setAttribute('aria-expanded', isOpen ? 'true' : 'false');
}

if (navToggle) {
  var navHeader = navToggle.closest('.site-nav');
  navToggle.addEventListener('click', function () {
    setNavOpen(navHeader, !navHeader.classList.contains('open'));
  });
  // A page restored by the Back button starts with the menu closed.
  window.addEventListener('pageshow', function (event) {
    if (event.persisted) setNavOpen(navHeader, false);
  });
}
