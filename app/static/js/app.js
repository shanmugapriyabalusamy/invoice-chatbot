const CSRF = document.querySelector('meta[name=csrf-token]')?.content || '';

async function api(url, opts = {}) {
  opts.headers = Object.assign({ 'X-CSRFToken': CSRF }, opts.headers || {});
  if (opts.json !== undefined) {
    opts.body = JSON.stringify(opts.json);
    opts.headers['Content-Type'] = 'application/json';
    opts.method = opts.method || 'POST';
  }
  const r = await fetch(url, opts);
  let data = null;
  try { data = await r.json(); } catch (e) { /* non-JSON */ }
  if (r.status === 401) { window.location = '/login'; throw new Error('Session expired'); }
  if (!r.ok) {
    const err = new Error((data && data.error) || r.statusText || 'Request failed');
    err.data = data; err.status = r.status;
    throw err;
  }
  return data;
}

const inr = v => '₹' + Number(v || 0).toLocaleString('en-IN', { minimumFractionDigits: 2, maximumFractionDigits: 2 });
const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));

function toast(msg, type = 'success') {
  const el = document.createElement('div');
  el.className = `toast align-items-center text-bg-${type} border-0`;
  el.innerHTML = `<div class="d-flex"><div class="toast-body">${esc(msg)}</div><button class="btn-close btn-close-white me-2 m-auto" data-bs-dismiss="toast"></button></div>`;
  document.getElementById('toasts').appendChild(el);
  const t = new bootstrap.Toast(el, { delay: 3500 });
  t.show();
  el.addEventListener('hidden.bs.toast', () => el.remove());
}

const statusBadge = s => `<span class="badge text-bg-${{ paid: 'success', pending: 'warning', overdue: 'danger' }[s] || 'secondary'}">${esc(s)}</span>`;
