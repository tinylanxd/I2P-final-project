// t() for the other scripts, the same idea as t() in app/i18n.py: the Chinese text
// is the key. base.html puts the English texts on the page only in English.

var i18nTexts = (function () {
  var data = document.getElementById('i18n-texts');
  return data ? JSON.parse(data.textContent) : {};
})();

function t(text, values) {
  var result = i18nTexts[text] || text;
  // [singular, plural], chosen by the value n
  if (Array.isArray(result)) result = result[values && values.n === 1 ? 0 : 1];
  return result.replace(/\{(\w+)\}/g, function (match, name) {
    return values && name in values ? values[name] : match;
  });
}
