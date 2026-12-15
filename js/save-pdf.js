// "Save as PDF" button on the catalogue's object pages.
// The charts load lazily, so any the reader has not scrolled to would print
// blank. Load them all first, then open the browser's print window. The page
// layout of the PDF is in css/style.css, under @media print.
(function () {
  var btn = document.querySelector('.pdf-btn');
  if (!btn || !window.print) { if (btn) btn.hidden = true; return; }
  var label = btn.textContent;

  function images() {
    return Array.prototype.filter.call(
      document.querySelectorAll('.page-content img'),
      function (i) { return !i.closest('.aladin-viewer'); });
  }
  function loaded(img) {
    img.loading = 'eager';
    if (img.complete) return Promise.resolve();
    return new Promise(function (done) { img.onload = img.onerror = done; });
  }

  btn.addEventListener('click', function () {
    var imgs = images();
    // Nothing to wait for: print at once, while the click still counts as the
    // reader's own action (Safari can refuse a later call).
    if (imgs.every(function (i) { return i.complete && i.naturalWidth; })) {
      window.print();
      return;
    }
    btn.disabled = true;
    btn.textContent = 'Loading charts\u2026';
    var giveUp = new Promise(function (done) { setTimeout(done, 20000); });
    Promise.race([Promise.all(imgs.map(loaded)), giveUp]).then(function () {
      btn.disabled = false;
      btn.textContent = label;
      window.print();
    });
  });
})();
