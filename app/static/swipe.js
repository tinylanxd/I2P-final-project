// Home page: swipe a restaurant card right (like) or left (dislike).
// Without this script the home page is just a list of cards.
(function () {
  var deck = document.getElementById('swipe-deck');
  if (!deck) return;

  var cards = Array.prototype.slice.call(deck.querySelectorAll('.swipe-card'));
  var buttons = document.getElementById('swipe-buttons');
  var status = document.getElementById('swipe-status');
  var done = document.getElementById('swipe-done');
  var left = document.getElementById('swipe-left');
  var csrf = document.querySelector('meta[name="csrf-token"]');
  var reduceMotion = window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches;

  var THRESHOLD = 80;     // pixels of sideways drag that count as a swipe
  var FLICK_PX = 30;      // a fast flick counts from this distance already
  var FLICK_SPEED = 0.4;  // pixels per millisecond
  var DECIDE_PX = 10;     // finger travel before choosing between swipe and scroll
  var busy = false;
  var drag = null;   // mouse or pen
  var touch = null;  // finger

  function show() {
    cards.forEach(function (card, index) { card.hidden = index !== 0; });
    buttons.hidden = cards.length === 0;
    done.hidden = cards.length !== 0;
    left.textContent = cards.length ? ' ' + t('還剩 {n} 間', { n: cards.length }) : '';
  }

  // Move the card sideways; the hint on the side it moves towards fades in.
  function place(card, dx) {
    card.style.transform = dx ? 'translateX(' + dx + 'px) rotate(' + dx / 20 + 'deg)' : '';
    var strength = Math.min(Math.abs(dx) / THRESHOLD, 1);
    card.querySelector('.swipe-hint.like').style.opacity = dx > 0 ? strength : 0;
    card.querySelector('.swipe-hint.dislike').style.opacity = dx < 0 ? strength : 0;
  }

  // Resolves to the server's answer, or null on any failure. An expired CSRF token
  // ends in an HTML page, which is not JSON, so it counts as a failure too.
  async function send(card, direction) {
    try {
      var response = await fetch(card.dataset.swipeUrl, {
        method: 'POST',
        credentials: 'same-origin',
        headers: {
          'Content-Type': 'application/json',
          'X-CSRFToken': csrf ? csrf.content : ''
        },
        body: JSON.stringify({ direction: direction })
      });
      var data = await response.json();
      return data && data.ok === true ? data : null;
    } catch (error) {
      return null;
    }
  }

  function wait(ms) {
    return new Promise(function (resolve) { setTimeout(resolve, ms); });
  }

  async function decide(direction) {
    var card = cards[0];
    if (!card || busy) return;
    busy = true;
    status.textContent = '';
    card.classList.remove('dragging');
    place(card, (direction === 'like' ? 1 : -1) * window.innerWidth); // fly out

    var results = await Promise.all([send(card, direction), wait(reduceMotion ? 0 : 220)]);
    var result = results[0];
    if (result) {
      cards.shift();
      card.remove();
      status.textContent = direction === 'dislike' ? t('之後不會再推薦這間')
        : result.saved ? t('已加入我的餐廳')
        : result.friends_only ? t('好友限定的餐廳不能存成副本，已放進我的收藏')
        : t('已在你的餐廳清單中');
      show();
    } else {
      place(card, 0); // slide back
      status.textContent = t('沒有成功，請再試一次（如果一直失敗，請重新整理頁面）');
    }
    busy = false;
  }

  // ---- finger: touch events ----
  // Pointer events are not enough here: the browser may take a finger over for
  // scrolling. Cancelling touchmove keeps a sideways swipe ours until it ends.

  function dropTouch() {
    if (!touch) return;
    touch.card.classList.remove('dragging');
    if (!busy) place(touch.card, 0); // a card already flying out keeps going
    touch = null;
  }

  deck.addEventListener('touchstart', function (event) {
    if (event.touches.length > 1) { dropTouch(); return; } // a pinch is not a swipe
    var card = cards[0];
    if (busy || !card || !card.contains(event.target)) return;
    var point = event.touches[0];
    touch = { card: card, x: point.clientX, y: point.clientY, dx: 0, start: event.timeStamp, swiping: false };
  }, { passive: true });

  deck.addEventListener('touchmove', function (event) {
    if (!touch) return;
    if (busy) { dropTouch(); return; } // a button or key already decided this card
    var dx = event.touches[0].clientX - touch.x;
    var dy = event.touches[0].clientY - touch.y;
    if (!touch.swiping) {
      if (Math.max(Math.abs(dx), Math.abs(dy)) < DECIDE_PX) return;
      if (Math.abs(dx) <= Math.abs(dy)) { touch = null; return; } // the page scrolls
      touch.swiping = true;
      touch.card.classList.add('dragging');
    }
    // Stops scrolling, and stops a link under the finger from being clicked.
    if (event.cancelable) event.preventDefault();
    touch.dx = dx;
    place(touch.card, dx);
  }, { passive: false });

  deck.addEventListener('touchend', function (event) {
    if (!touch) return;
    var distance = Math.abs(touch.dx);
    var speed = distance / Math.max(event.timeStamp - touch.start, 1);
    var direction = touch.dx > 0 ? 'like' : 'dislike';
    var far = distance >= THRESHOLD || (distance >= FLICK_PX && speed > FLICK_SPEED);
    if (busy || !touch.swiping || !far) { dropTouch(); return; }
    touch = null;
    decide(direction);
  });

  deck.addEventListener('touchcancel', dropTouch);

  // ---- mouse and pen: pointer events ----

  deck.addEventListener('pointerdown', function (event) {
    if (event.pointerType === 'touch') return; // handled above
    var card = cards[0];
    if (busy || !card || !card.contains(event.target)) return;
    if (event.pointerType === 'mouse' && event.button !== 0) return;
    if (event.target.closest('a, button, summary')) return; // links and buttons keep working
    drag = { id: event.pointerId, x: event.clientX, dx: 0, card: card, moved: false };
    try { card.setPointerCapture(event.pointerId); } catch (error) { /* not supported */ }
  });

  deck.addEventListener('pointermove', function (event) {
    if (!drag || event.pointerId !== drag.id) return;
    drag.dx = event.clientX - drag.x;
    if (!drag.moved && Math.abs(drag.dx) < 8) return; // a tiny wobble is not a drag
    drag.moved = true;
    drag.card.classList.add('dragging');
    place(drag.card, drag.dx);
  });

  function release(event) {
    if (!drag || event.pointerId !== drag.id) return;
    var finished = drag;
    drag = null;
    finished.card.classList.remove('dragging');
    if (event.type === 'pointercancel' || Math.abs(finished.dx) < THRESHOLD) {
      place(finished.card, 0); // not far enough: slide back
      return;
    }
    decide(finished.dx > 0 ? 'like' : 'dislike');
  }
  deck.addEventListener('pointerup', release);
  deck.addEventListener('pointercancel', release);

  document.getElementById('swipe-like').addEventListener('click', function () { decide('like'); });
  document.getElementById('swipe-dislike').addEventListener('click', function () { decide('dislike'); });

  document.addEventListener('keydown', function (event) {
    if (event.altKey || event.ctrlKey || event.metaKey) return;
    if (event.target.closest && event.target.closest('input, textarea, select')) return;
    if (event.key === 'ArrowRight') decide('like');
    if (event.key === 'ArrowLeft') decide('dislike');
  });

  show();
})();
