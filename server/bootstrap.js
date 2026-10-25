/* ES5 entry point: older TVs must not parse the modern app before fallback. */
(function () {
  var supported = false;
  try {
    new Function('const x={...{a:1}}; let y=x?.a ?? 0; async function f(){await Promise.resolve(y);}');
    supported = !!(window.fetch && window.Promise && window.HTMLDialogElement && Element.prototype.replaceChildren);
  } catch (ignore) {}
  if (!supported) { location.replace('/legacy.html'); return; }
  var script = document.createElement('script');
  script.src = '/app.js';
  script.onerror = function () { location.replace('/legacy.html'); };
  document.body.appendChild(script);
}());
