(() => {
  'use strict';
  const form = document.querySelector('#ask-form'), input = document.querySelector('#question');
  const submit = document.querySelector('#submit'), response = document.querySelector('#response');
  const counter = document.querySelector('#counter'), config = window.LIBERTAD_CONFIG || {};
  const storageKey = 'plan-estonia-pending';
  let busy = false, current = null;
  const el = (tag, text) => { const node = document.createElement(tag); node.textContent = text; return node; };
  const update = () => { counter.textContent = `${[...input.value].length} / 2000`; };
  const save = () => { try { sessionStorage.setItem(storageKey, JSON.stringify(current)); } catch {} };
  const clear = () => { current = null; try { sessionStorage.removeItem(storageKey); } catch {} };
  const sleep = ms => new Promise(resolve => setTimeout(resolve, ms));
  input.addEventListener('input', () => { update(); input.setCustomValidity(''); });
  document.querySelectorAll('[data-question]').forEach(button => button.addEventListener('click', () => {
    input.value = button.dataset.question; update();
    document.querySelector('#consulta').scrollIntoView({ behavior: 'smooth' }); input.focus({ preventScroll: true });
  }));
  function message(title, text) {
    response.replaceChildren(el('h3', title), el('p', text)); response.hidden = false;
  }
  function pageLink(page) {
    const link = el('a', `Fuente: página ${page}`);
    link.href = `${config.pdfUrl}#page=${page}`; link.target = '_blank'; link.rel = 'noopener'; return link;
  }
  function render(data) {
    if (data.status === 'abstained' && data.answerable === false) {
      message('Sobre tu pregunta', 'No encontré evidencia suficiente en los fragmentos recuperados para responder completamente esta pregunta. Puedes reformularla o consultar el documento completo.'); return;
    }
    if (data.status !== 'answered' || data.answerable !== true || typeof data.answer !== 'string' || !data.answer.trim()
      || !Array.isArray(data.physical_pages) || !Array.isArray(data.citations) || !data.citations.length) throw new Error('contract');
    response.replaceChildren(el('h3', 'Esto dice el Plan Estonia')); response.hidden = false;
    if (data.presentation === 'extractive_overview' && Array.isArray(data.summary_points)) {
      response.append(el('p', 'Algunas propuestas principales del plan:'));
      const list = document.createElement('ul'); list.className = 'answer-points';
      for (const point of data.summary_points) list.append(el('li', point.text));
      response.append(list);
      const expanded = document.createElement('details');
      expanded.append(el('summary', 'Ver la respuesta ampliada'));
      for (const paragraph of data.expanded_answer.split(/\n\s*\n/)) expanded.append(el('p', paragraph));
      response.append(expanded);
    } else {
      for (const paragraph of data.answer.split(/\n+/).filter(p => p.trim())) response.append(el('p', paragraph));
    }
    response.append(el('h4', 'Consulta las fuentes'));
    for (const page of [...new Set(data.physical_pages)].sort((a, b) => a - b)) {
      if (Number.isInteger(page) && page > 0 && page <= 159) response.append(pageLink(page));
    }
    const details = document.createElement('details'); details.append(el('summary', 'Ver los fragmentos citados'));
    const seenQuotes = new Set();
    for (const citation of data.citations) {
      if (typeof citation.quote !== 'string') continue;
      const quoteKey = citation.quote.normalize('NFKC').toLocaleLowerCase('es').replace(/\s+/g, ' ').trim();
      if (seenQuotes.has(quoteKey)) continue;
      seenQuotes.add(quoteKey);
      details.append(el('blockquote', citation.quote));
      for (const page of citation.physical_pages || []) {
        if (Number.isInteger(page) && page > 0 && page <= 159) details.append(pageLink(page));
      }
      for (const parent of citation.citation_context?.parents || []) details.append(el('p', parent.text));
      if (citation.adjacent_context?.source?.quote) {
        details.append(el('p', 'Contexto anterior en el documento'));
        details.append(el('blockquote', citation.adjacent_context.source.quote));
      }
    }
    response.append(details);
  }
  async function request(url, options = {}) {
    const controller = new AbortController(), timer = setTimeout(() => controller.abort(), 15000);
    try {
      const res = await fetch(url, { ...options, signal: controller.signal, credentials: 'same-origin' });
      const data = await res.json();
      if (!res.ok) {
        const error = new Error(data.error_code || 'request'); error.status = res.status;
        error.terminal = Boolean(current?.requestId) || !['SERVICE_STARTING', 'SERVICE_BUSY'].includes(data.error_code);
        throw error;
      }
      return { data, retry: Math.max(3, Number(res.headers.get('Retry-After')) || 3) };
    } finally { clearTimeout(timer); }
  }
  async function run() {
    if (busy || !current) return;
    busy = true; submit.disabled = true; submit.textContent = 'Consultando…'; response.setAttribute('aria-busy', 'true');
    message('Estamos consultando el plan', 'La respuesta aparecerá aquí. Puedes mantener esta página abierta mientras consultamos las fuentes.');
    try {
      let result;
      if (current.requestId) result = await request(`/api/requests/${encodeURIComponent(current.requestId)}`);
      else result = await request(config.apiUrl || '/api/ask', {
        method: 'POST', headers: { 'Content-Type': 'application/json', Accept: 'application/json', 'Idempotency-Key': current.key },
        body: JSON.stringify({ question: current.question })
      });
      while (result.data.status === 'pending') {
        current.requestId = result.data.request_id; save(); await sleep(result.retry * 1000);
        result = await request(`/api/requests/${encodeURIComponent(current.requestId)}`);
      }
      clear(); render(result.data);
    } catch (error) {
      if (error.terminal) clear();
      const texts = {
        SERVICE_STARTING: 'Estamos preparando la consulta del plan. Inténtalo de nuevo en unos momentos.',
        SERVICE_BUSY: 'Hay varias consultas en curso. Inténtalo de nuevo en unos momentos.',
        REQUEST_INTERRUPTED: 'La consulta se interrumpió al reiniciar el servicio. Puedes enviar una nueva pregunta.',
        GEMINI_DAILY_QUOTA_EXHAUSTED: 'Hemos alcanzado el límite diario de consultas. Vuelve a intentarlo más adelante. Mientras tanto, puedes leer el Plan Estonia completo y explorar sus propuestas.',
        GEMINI_QUOTA_EXHAUSTED: 'Hay un límite temporal de consultas. Espera unos minutos antes de volver a intentarlo. También puedes leer el plan completo.'
      };
      message(error.message === 'GEMINI_DAILY_QUOTA_EXHAUSTED' ? 'Límite diario de consultas alcanzado' : 'No pudimos completar tu consulta', texts[error.message] || (current
        ? 'Se perdió la conexión. Puedes volver a consultar el estado de esta misma pregunta.'
        : 'No se pudo completar la consulta. Puedes volver a intentarlo o leer el documento completo.'));
      if (error.message === 'GEMINI_DAILY_QUOTA_EXHAUSTED') {
        const documentLink = el('a', 'Leer el Plan Estonia completo');
        documentLink.href = config.pdfUrl;
        documentLink.target = '_blank';
        documentLink.rel = 'noopener';
        response.append(documentLink);
      }
      if (current) {
        const retry = el('button', 'Retomar consulta'); retry.className = 'retry'; retry.type = 'button';
        retry.addEventListener('click', run); response.append(retry);
      }
    } finally {
      busy = false; submit.disabled = false; submit.textContent = current ? 'Retomar consulta' : 'Consultar';
      response.removeAttribute('aria-busy');
    }
  }
  form.addEventListener('submit', event => {
    event.preventDefault(); if (busy) return;
    if (!input.value.trim() || [...input.value].length > 2000) {
      input.setCustomValidity('Escribe una pregunta de hasta 2000 caracteres.'); input.reportValidity(); return;
    }
    // Preserve exact text and idempotency key across transport retries.
    if (!current) current = { key: crypto.randomUUID(), question: input.value };
    else { input.value = current.question; update(); }
    save(); run();
  });
  try {
    const saved = JSON.parse(sessionStorage.getItem(storageKey));
    if (saved && typeof saved.key === 'string' && typeof saved.question === 'string') {
      current = saved; input.value = saved.question; update(); run();
    }
  } catch {}
})();
