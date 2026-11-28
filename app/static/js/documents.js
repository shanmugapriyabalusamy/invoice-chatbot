const dz = document.getElementById('dropzone'), fi = document.getElementById('fileInput');
const typeLabel = t => ({ invoice: 'Invoice', purchase_order: 'Purchase order', quotation: 'Quotation', receipt: 'Receipt', bank_statement: 'Bank statement', credit_note: 'Credit/Debit note', other: 'Other' }[t] || t);
const stBadge = s => `<span class="badge text-bg-${{ approved: 'success', review: 'warning', reference: 'secondary' }[s] || 'secondary'}">${s === 'review' ? 'needs review' : s}</span>`;

dz.addEventListener('click', () => fi.click());
['dragenter', 'dragover'].forEach(ev => dz.addEventListener(ev, e => { e.preventDefault(); dz.classList.add('drag'); }));
['dragleave', 'drop'].forEach(ev => dz.addEventListener(ev, e => { e.preventDefault(); dz.classList.remove('drag'); }));
dz.addEventListener('drop', e => { if (e.dataTransfer.files.length) upload(e.dataTransfer.files[0]); });
fi.addEventListener('change', () => { if (fi.files.length) upload(fi.files[0]); fi.value = ''; });

function reviewOpts(docId) {
  return {
    title: 'Review extracted information',
    onSave: async payload => { await api(`/api/documents/${docId}/approve`, { json: payload }); toast('Invoice saved'); load(); },
    onReference: async () => { await api(`/api/documents/${docId}/approve`, { json: { reference_only: true } }); toast('Kept as reference document'); load(); }
  };
}

async function upload(file) {
  const ext = file.name.split('.').pop().toLowerCase();
  if (!['pdf', 'docx', 'xlsx', 'xls', 'csv', 'jpg', 'jpeg', 'png'].includes(ext)) return toast('Unsupported file type', 'danger');
  if (file.size > 10 * 1024 * 1024) return toast('File is larger than 10 MB', 'danger');
  const st = document.getElementById('uploadStatus'); st.classList.remove('d-none');
  const fd = new FormData(); fd.append('file', file);
  try {
    const r = await api('/api/upload', { method: 'POST', body: fd });
    await load();
    InvoiceForm.open(Object.assign({}, r.extracted, { errors: [], warnings: r.warnings.concat(r.errors.length ? ['Some required details were not found automatically. Please complete them below.'] : []) }), reviewOpts(r.document.id));
  } catch (e) { toast(e.message, 'danger'); }
  finally { st.classList.add('d-none'); }
}

async function load() {
  const docs = await api('/api/documents');
  const tb = document.querySelector('#docTable tbody');
  document.getElementById('docEmpty').classList.toggle('d-none', docs.length > 0);
  tb.innerHTML = docs.map(d => `<tr>
    <td><i class="bi bi-file-earmark me-1"></i>${esc(d.filename)}${d.invoice_number ? `<div class="small text-muted">→ Invoice ${esc(d.invoice_number)}</div>` : ''}</td>
    <td>${typeLabel(d.doc_type)}</td><td><span class="badge text-bg-light border">${esc(d.method || '')}</span></td>
    <td>${stBadge(d.status)}</td><td class="small text-muted">${d.created_at}</td>
    <td class="text-end text-nowrap">
      <button class="btn btn-sm btn-outline-primary" data-act="review" data-id="${d.id}">${d.status === 'approved' ? 'Edit' : 'Review'}</button>
      <button class="btn btn-sm btn-outline-secondary" data-act="text" data-id="${d.id}" title="View extracted text"><i class="bi bi-card-text"></i></button>
      <a class="btn btn-sm btn-outline-secondary" href="/api/documents/${d.id}/file" title="Download original"><i class="bi bi-download"></i></a>
      <a class="btn btn-sm btn-outline-success" href="/chat?doc=${d.id}" title="Ask AI about this document"><i class="bi bi-chat-dots"></i></a>
      <button class="btn btn-sm btn-outline-danger" data-act="del" data-id="${d.id}"><i class="bi bi-trash"></i></button></td></tr>`).join('');
}

document.querySelector('#docTable tbody').addEventListener('click', async e => {
  const b = e.target.closest('button[data-act]'); if (!b) return;
  const id = b.dataset.id;
  try {
    if (b.dataset.act === 'del') {
      if (!confirm('Delete this document? The saved invoice (if any) is kept.')) return;
      await api(`/api/documents/${id}`, { method: 'DELETE' }); toast('Deleted'); load();
    } else {
      const r = await api(`/api/documents/${id}`);
      if (b.dataset.act === 'text') {
        document.getElementById('textTitle').textContent = r.document.filename;
        document.getElementById('textBody').textContent = r.text || '(no text extracted)';
        new bootstrap.Modal('#textModal').show();
      } else {
        InvoiceForm.open(Object.assign({}, r.extracted, { errors: r.errors, warnings: r.warnings }), reviewOpts(id));
      }
    }
  } catch (err) { toast(err.message, 'danger'); }
});

load().then(() => {
  const open = new URLSearchParams(location.search).get('open');
  if (open) document.querySelector(`button[data-act=text][data-id="${open}"]`)?.click();
});
