const $ = id => document.getElementById(id);
const docId = new URLSearchParams(location.search).get('doc');
if (docId) $('docBadge').innerHTML = `<span class="badge text-bg-info">Asking about document #${esc(docId)}</span> <a href="/chat" class="small">(all documents)</a>`;

const md = s => esc(s).replace(/\*\*(.+?)\*\*/g, '<strong>$1</strong>').replace(/\n/g, '<br>');

function render(m) {
  const box = $('messages');
  const row = document.createElement('div');
  row.className = 'msg ' + (m.role === 'user' ? 'user' : 'bot');
  let html = `<div class="bubble">${md(m.content || m.reply)}`;
  if (m.table && m.table.rows.length) {
    html += `<div class="table-responsive mt-2"><table class="table table-sm table-bordered bg-white mb-1"><thead><tr>${m.table.columns.map(c => `<th>${esc(c)}</th>`).join('')}</tr></thead><tbody>` +
      m.table.rows.map((r, i) => `<tr>${r.map((c, j) => j === 0 ? `<td><a href="${esc(m.table.links[i])}">${esc(c)}</a></td>` : `<td>${esc(c)}</td>`).join('')}</tr>`).join('') +
      `</tbody></table></div>` + (m.table.more ? `<div class="small text-muted">…and ${m.table.more} more. See the Invoices page.</div>` : '');
  }
  if (m.actions) html += `<div class="mt-2">${m.actions.map(a => `<a class="btn btn-sm btn-primary me-1" href="${esc(a.url)}"><i class="bi bi-box-arrow-up-right"></i> ${esc(a.label)}</a>`).join('')}</div>`;
  if (m.sources && m.sources.length) html += `<div class="sources">Sources: ${m.sources.map(s => `<a href="${esc(s.url)}" ${s.snippet ? `title="${esc(s.snippet)}"` : ''}>${esc(s.label)}</a>`).join(' · ')}</div>`;
  row.innerHTML = html + '</div>';
  box.appendChild(row);
  box.scrollTop = box.scrollHeight;
  return row;
}

async function send(text) {
  text = text.trim(); if (!text) return;
  render({ role: 'user', content: text });
  $('chatInput').value = '';
  const typing = render({ role: 'assistant', content: '…' });
  $('sendBtn').disabled = true;
  try {
    const r = await api('/api/chat', { json: { message: text, doc_id: docId } });
    typing.remove(); render(Object.assign({ role: 'assistant' }, r));
  } catch (e) { typing.remove(); render({ role: 'assistant', content: 'Sorry, something went wrong: ' + e.message }); }
  finally { $('sendBtn').disabled = false; $('chatInput').focus(); }
}

$('chatForm').addEventListener('submit', e => { e.preventDefault(); send($('chatInput').value); });
$('clearBtn').onclick = async () => {
  if (!confirm('Clear the whole conversation?')) return;
  await api('/api/chat/clear', { method: 'DELETE' }); $('messages').innerHTML = ''; welcome(); toast('Chat cleared');
};

function welcome() {
  render({ role: 'assistant', content: "Hi! I'm your invoice assistant. Ask me about totals, unpaid or overdue invoices, GST, customers or the contents of your uploaded documents. If something isn't in your data, I'll say so instead of guessing." });
}

(async () => {
  const [hist, sug] = await Promise.all([api('/api/chat/history'), api('/api/chat/suggestions')]);
  $('suggestions').innerHTML = sug.map(s => `<button type="button" class="chip">${esc(s)}</button>`).join('');
  $('suggestions').addEventListener('click', e => { if (e.target.matches('.chip')) send(e.target.textContent); });
  if (hist.length) hist.forEach(render); else welcome();
})();
