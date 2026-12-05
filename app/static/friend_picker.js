// Friend checkboxes on the list and pick pages.
// Without JavaScript the checkboxes still work; this only adds the
// "全選／全不選" buttons and, on the pick page, shows the checkboxes only
// while "和好友一起" is selected.
(function () {
  document.querySelectorAll('.friend-picker').forEach(function (picker) {
    var tools = picker.querySelector('.friend-picker-tools');
    if (!tools) return;
    // The buttons are hidden in the HTML because they need this script.
    tools.hidden = false;
    tools.addEventListener('click', function (event) {
      var button = event.target.closest('button[data-check]');
      if (!button) return;
      var checked = button.dataset.check === 'all';
      picker.querySelectorAll('input[name="friend"]').forEach(function (box) {
        box.checked = checked;
      });
    });
  });

  // <select data-friend-picker="id">: show element #id only for scope "friends".
  var scope = document.querySelector('select[data-friend-picker]');
  if (!scope) return;
  var target = document.getElementById(scope.dataset.friendPicker);
  function sync() {
    target.hidden = scope.value !== 'friends';
  }
  scope.addEventListener('change', sync);
  // The Back button can restore an old choice in the select; match it.
  window.addEventListener('pageshow', sync);
})();
