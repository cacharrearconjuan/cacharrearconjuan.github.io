/* Lo poco que se mueve en la web: botones de copiar y filtro de los Shorts. Sin dependencias.
 * Va en un archivo aparte porque la política de seguridad (CSP) no deja scripts dentro de la página. */
(function () {
  'use strict';

  // Copia y lo dice en el propio botón. Si el navegador no deja, selecciona el texto para copiarlo a mano.
  function copiar(boton, texto, alternativa) {
    var antes = boton.textContent;
    function aviso(t) {
      boton.textContent = t;
      boton.disabled = true;
      setTimeout(function () { boton.textContent = antes; boton.disabled = false; }, 2000);
    }
    function aMano() {
      aviso(alternativa && alternativa() ? 'Copiado' : 'No se ha podido copiar');
    }
    if (navigator.clipboard && window.isSecureContext) {
      navigator.clipboard.writeText(texto).then(function () { aviso('Copiado'); }, aMano);
    } else {
      aMano();
    }
  }

  function seleccionarYCopiar(nodo) {
    var r = document.createRange();
    r.selectNodeContents(nodo);
    var sel = window.getSelection();
    sel.removeAllRanges();
    sel.addRange(r);
    try { return document.execCommand('copy'); } catch (e) { return false; }
  }

  // «Copiar» en cada bloque de código
  document.querySelectorAll('.texto pre').forEach(function (pre) {
    var caja = document.createElement('div');
    caja.className = 'bloque-codigo';
    pre.parentNode.insertBefore(caja, pre);
    caja.appendChild(pre);
    var b = document.createElement('button');
    b.type = 'button';
    b.className = 'copiar-boton';
    b.textContent = 'Copiar';
    b.setAttribute('aria-live', 'polite');
    caja.appendChild(b);
    b.addEventListener('click', function () {
      copiar(b, pre.innerText.replace(/\n$/, ''), function () { return seleccionarYCopiar(pre); });
    });
  });

  // botones que copian una dirección (data-copiar); sin JavaScript no salen
  document.querySelectorAll('[data-copiar]').forEach(function (b) {
    b.hidden = false;
    b.setAttribute('aria-live', 'polite');
    b.addEventListener('click', function () {
      var texto = b.getAttribute('data-copiar');
      copiar(b, texto, function () {
        var t = document.createElement('span');
        t.className = 'visual-oculto';
        t.textContent = texto;
        document.body.appendChild(t);
        var bien = seleccionarYCopiar(t);
        t.remove();
        return bien;
      });
    });
  });

  // filtro por canal
  document.querySelectorAll('[data-filtro]').forEach(function (filtro) {
    var lista = document.getElementById(filtro.getAttribute('data-filtro'));
    if (!lista) return;
    var botones = filtro.querySelectorAll('button');
    filtro.hidden = false;
    filtro.addEventListener('click', function (ev) {
      var pulsado = ev.target.closest('button');
      if (!pulsado) return;
      var canal = pulsado.getAttribute('data-canal');
      botones.forEach(function (b) { b.setAttribute('aria-pressed', String(b === pulsado)); });
      Array.prototype.forEach.call(lista.children, function (li) {
        li.hidden = !!canal && li.getAttribute('data-canal') !== canal;
      });
      lista.scrollLeft = 0;
    });
  });
})();
