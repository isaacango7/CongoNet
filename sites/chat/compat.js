/* Compatibilité avec les moteurs web plus anciens (WebView d'Android non mis à jour).
   Écrit en JavaScript ancien exprès : ce fichier doit se lire partout. */
(function () {
  'use strict';
  var root = document.documentElement;

  function replaceChildren() {
    while (this.firstChild) this.removeChild(this.firstChild);
    for (var i = 0; i < arguments.length; i++) {
      var node = arguments[i];
      this.appendChild(node instanceof Node ? node : document.createTextNode(String(node)));
    }
  }
  [Element.prototype, Document.prototype, DocumentFragment.prototype].forEach(function (proto) {
    if (!proto.replaceChildren) proto.replaceChildren = replaceChildren;
  });
  if (!Array.prototype.at) {
    Object.defineProperty(Array.prototype, 'at', { configurable: true, writable: true, value: function (index) {
      index = Math.trunc(index) || 0;
      if (index < 0) index += this.length;
      return this[index];
    } });
  }
  if (!String.prototype.replaceAll) {
    String.prototype.replaceAll = function (search, replacement) {
      return search instanceof RegExp ? this.replace(search, replacement) : this.split(search).join(replacement);
    };
  }
  if (!Object.hasOwn) {
    Object.hasOwn = function (object, key) { return Object.prototype.hasOwnProperty.call(object, key); };
  }

  // Espacement « gap » des rangées flexibles : absent avant Chrome 84. Une feuille de secours le remplace.
  function flexGapWorks() {
    var box = document.createElement('div');
    box.style.cssText = 'display:flex;flex-direction:column;gap:1px;position:absolute;visibility:hidden';
    box.appendChild(document.createElement('div'));
    box.appendChild(document.createElement('div'));
    root.appendChild(box);
    var works = box.scrollHeight === 1;
    root.removeChild(box);
    return works;
  }
  function settle() {
    if (!flexGapWorks()) {
      root.classList.add('sans-gap');
      var sheet = document.createElement('link');
      sheet.rel = 'stylesheet';
      sheet.href = '/compat.css';
      document.head.appendChild(sheet);
    }
  }
  if (document.body) settle(); else document.addEventListener('DOMContentLoaded', settle);

  // Moteur trop ancien pour lire l'application : le dire plutôt que rester sur le logo.
  window.addEventListener('load', function () {
    setTimeout(function () {
      if (window.CongoChat || window.CC) return;
      var app = document.getElementById('app');
      if (!app) return;
      app.textContent = '';
      var box = document.createElement('div');
      box.style.cssText = 'max-width:320px;margin:22vh auto 0;padding:0 24px;text-align:center;font:16px/1.5 sans-serif;color:#1c2733';
      var title = document.createElement('h1');
      title.style.cssText = 'font-size:20px;margin:0 0 10px';
      title.textContent = 'Mise à jour nécessaire';
      var text = document.createElement('p');
      text.textContent = 'Le moteur web de cet appareil est trop ancien pour CongoChat. Mettez à jour « Android System WebView » (ou Chrome), puis rouvrez l’application.';
      box.appendChild(title);
      box.appendChild(text);
      app.appendChild(box);
    }, 1500);
  });
})();
