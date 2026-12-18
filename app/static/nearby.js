// Nearby restaurants page: ask for the position, search OpenStreetMap, list the results.
(function () {
  var root = document.getElementById('nearby');
  if (!root) return;

  var button = document.getElementById('nearby-search');
  var openNow = document.getElementById('nearby-open');
  var status = document.getElementById('nearby-status');
  var list = document.getElementById('nearby-list');
  var csrf = document.querySelector('meta[name="csrf-token"]');
  var searched = false;
  var found = []; // everything the last search returned
  var radiusM = 0;

  function setStatus(text, isError) {
    status.textContent = text;
    status.className = isError ? 'message error' : 'meta';
  }

  function el(tag, className, text) {
    var node = document.createElement(tag);
    if (className) node.className = className;
    if (text !== undefined) node.textContent = text;
    return node;
  }

  // An error whose message is meant for the user. Any other error (for example
  // the browser's own "Failed to fetch") gets a general message instead.
  function userError(message) {
    var error = new Error(message);
    error.forUser = true;
    return error;
  }

  // The answer as an object, or null when it is not JSON (for example the login
  // page, after the session ended).
  async function readJson(response) {
    try {
      return await response.json();
    } catch (error) {
      return null;
    }
  }

  function renderList(restaurants) {
    list.replaceChildren();
    restaurants.forEach(function (r) {
      var card = el('article', 'item');

      var head = el('div', 'item-head');
      var title = el('h2');
      var link = el('a', '', r.name);
      link.href = 'https://www.google.com/maps?q=' + Number(r.latitude) + ',' + Number(r.longitude);
      link.target = '_blank';
      link.rel = 'noopener noreferrer';
      title.appendChild(link);
      head.appendChild(title);
      if (r.category) head.appendChild(el('span', 'tag', r.category));
      if (r.open_now === true) head.appendChild(el('span', 'badge', '營業中'));
      else head.appendChild(el('span', 'meta', r.open_now === false ? '已打烊' : '營業時間未知'));
      card.appendChild(head);

      card.appendChild(el('p', '', '🚶 距離' + r.distance_text));
      if (r.address) card.appendChild(el('p', '', '📍 ' + r.address));
      card.appendChild(el('p', 'meta',
        '經緯度：' + Number(r.latitude).toFixed(5) + ', ' + Number(r.longitude).toFixed(5)));

      var actions = el('div', 'actions');
      var add = el('button', '', r.already_added ? '已在我的清單中' : '＋ 加入我的餐廳');
      add.type = 'button';
      add.disabled = !!r.already_added;
      add.addEventListener('click', function () { addToMine(r, add); });
      actions.appendChild(add);
      card.appendChild(actions);

      list.appendChild(card);
    });
  }

  async function addToMine(r, addButton) {
    addButton.disabled = true;
    try {
      var response = await fetch(root.dataset.addUrl, {
        method: 'POST',
        credentials: 'same-origin',
        headers: {
          'Content-Type': 'application/json',
          'X-CSRFToken': csrf ? csrf.content : ''
        },
        body: JSON.stringify({
          name: r.name,
          address: r.address,
          category: r.category,
          latitude: r.latitude,
          longitude: r.longitude
        })
      });
      var data = await readJson(response);
      if (!data || data.ok !== true) throw new Error('add failed');
      r.already_added = true; // so a later redraw keeps the button disabled
      addButton.textContent = data.added ? '已加入我的餐廳' : '已在我的清單中';
      setStatus(data.added ? '已加入「' + r.name + '」' : '「' + r.name + '」已經在你的清單中');
    } catch (error) {
      addButton.disabled = false;
      setStatus('加入失敗，請再試一次（如果一直失敗，請重新整理頁面）', true);
    }
  }

  // Draw the list. "Only open" is applied here, on the results already found, so
  // ticking the box does not send another query to the (shared, busy) map server.
  function show() {
    var shown = openNow.checked
      ? found.filter(function (r) { return r.open_now === true; })
      : found;
    renderList(shown);
    var km = radiusM / 1000;
    if (!found.length) {
      setStatus('半徑 ' + km + ' 公里內沒有找到餐廳');
    } else if (!shown.length) {
      setStatus('找到 ' + found.length + ' 間餐廳，但沒有確定營業中的（很多店家沒有填營業時間）');
    } else if (openNow.checked) {
      setStatus('營業中的餐廳 ' + shown.length + ' 間（半徑 ' + km + ' 公里內共找到 ' + found.length + ' 間）');
    } else {
      setStatus('找到 ' + found.length + ' 間餐廳（半徑 ' + km + ' 公里內）');
    }
  }

  // Search with the position already saved in the session.
  async function load() {
    button.disabled = true;
    setStatus('搜尋中…');
    try {
      var response = await fetch(root.dataset.searchUrl, { credentials: 'same-origin' });
      var data = await readJson(response);
      if (!data) throw userError('請重新整理頁面，或重新登入後再試');
      if (!response.ok) throw userError(data.error || '搜尋失敗，請稍後再試');
      found = data.restaurants;
      radiusM = data.radius_m;
      show();
    } catch (error) {
      found = [];
      searched = false; // ticking the box has nothing to redraw until a search works
      list.replaceChildren();
      setStatus(error.forUser ? error.message : '搜尋失敗，請檢查網路後再試', true);
    } finally {
      button.disabled = false;
    }
  }

  button.addEventListener('click', async function () {
    button.disabled = true;
    list.replaceChildren();
    setStatus('定位中…');
    // location.js saves the position in the session, or clears it when it fails.
    var location = typeof requestUserLocation === 'function' ? await requestUserLocation() : null;
    if (!location) {
      button.disabled = false;
      setStatus('無法取得你的位置：請允許瀏覽器定位後再試一次', true);
      return;
    }
    searched = true;
    await load();
  });

  openNow.addEventListener('change', function () {
    if (searched) show();
  });
})();
