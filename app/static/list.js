// Restaurant list: sorting by distance needs the position, so ask for it before
// the form is sent. The server explains it when there is no position.
(function () {
  var form = document.getElementById('list-form');
  if (!form) return;
  var sort = form.elements.sort;
  var status = document.getElementById('list-status');

  async function send() {
    if (sort.value === 'distance' && typeof requestUserLocation === 'function') {
      status.textContent = t('定位中…');
      await requestUserLocation();
    }
    form.submit();
  }

  form.addEventListener('submit', function (event) {
    event.preventDefault();
    send();
  });
  sort.addEventListener('change', send);

  // Coming back with the browser's Back button restores the old page state.
  window.addEventListener('pageshow', function () { status.textContent = ''; });
})();
