const $ = id => document.getElementById(id);
let timer;

async function load() {
  const p = new URLSearchParams();
  [['q', 'flt_q'], ['status', 'flt_status'], ['type', 'flt_type'], ['month', 'flt_month']].forEach(([k, id]) => { if ($(id).value) p.set(k, $(id).value); });
  const rows = await api('/api/invoices?' + p);
  $('invEmpty').classList.toggle('d-none', rows.length > 0);
  document.querySelector('#invTable tbody').innerHTML = rows.map(i => `<tr>
    <td><a href="#" data-act="edit" data-id="${i.id}" class="fw-semibold text-decoration-none">${esc(i.invoice_number)}</a></td>
    <td><span class="badge text-bg-${i.invoice_type === 'sales' ? 'primary' : 'dark'}">${i.invoice_type}</span></td>
    <td>${esc(i.customer_name)}</td><td>${i.invoice_date || '-'}</td><td>${i.due_date || '-'}</td>
    <td class="text-end">${inr(i.gst_amount)}</td><td class="text-end fw-semibold">${inr(i.total)}</td><td>${statusBadge(i.effective_status)}</td>
    <td class="text-end text-nowrap">
      <button class="btn btn-sm btn-outline-${i.status === 'paid' ? 'secondary' : 'success'}" data-act="toggle" data-id="${i.id}" data-st="${i.status}">${i.status === 'paid' ? 'Mark unpaid' : 'Mark paid'}</button>
      <a class="btn btn-sm btn-outline-primary" href="/api/invoices/${i.id}/pdf" title="Download PDF"><i class="bi bi-file-earmark-pdf"></i></a>
      <button class="btn btn-sm btn-outline-danger" data-act="del" data-id="${i.id}"><i class="bi bi-trash"></i></button></td></tr>`).join('');
}

function editor(inv) {
  const isNew = !inv.id;
  InvoiceForm.open(inv, {
    title: isNew ? 'New invoice' : 'Edit invoice ' + inv.invoice_number,
    onSave: async payload => {
      await api(isNew ? '/api/invoices' : `/api/invoices/${inv.id}`, { json: payload, method: isNew ? 'POST' : 'PUT' });
      toast('Invoice saved'); load();
    }
  });
}

document.querySelector('#invTable tbody').addEventListener('click', async e => {
  const b = e.target.closest('[data-act]'); if (!b) return;
  e.preventDefault();
  const id = b.dataset.id;
  try {
    if (b.dataset.act === 'edit') editor(await api('/api/invoices/' + id));
    else if (b.dataset.act === 'toggle') { await api(`/api/invoices/${id}/status`, { method: 'PATCH', json: { status: b.dataset.st === 'paid' ? 'pending' : 'paid' } }); load(); }
    else if (b.dataset.act === 'del' && confirm('Delete this invoice?')) { await api('/api/invoices/' + id, { method: 'DELETE' }); toast('Deleted'); load(); }
  } catch (err) { toast(err.message, 'danger'); }
});

$('newInvBtn').onclick = () => editor({ invoice_date: new Date().toISOString().slice(0, 10), items: [{ description: '', quantity: 1, rate: 0, gst_rate: 18, amount: 0 }] });
['flt_status', 'flt_type', 'flt_month'].forEach(id => $(id).addEventListener('change', load));
$('flt_q').addEventListener('input', () => { clearTimeout(timer); timer = setTimeout(load, 300); });
$('flt_reset').onclick = () => { ['flt_q', 'flt_status', 'flt_type', 'flt_month'].forEach(id => $(id).value = ''); load(); };

load().then(async () => {
  const qs = new URLSearchParams(location.search);
  try {
    if (qs.get('open')) editor(await api('/api/invoices/' + qs.get('open')));
    else if (qs.get('new')) {
      editor({ invoice_date: new Date().toISOString().slice(0, 10), customer_name: qs.get('customer') || '', items: [{ description: '', quantity: 1, rate: 0, gst_rate: 18, amount: 0 }] });
    }
  } catch (e) { toast(e.message, 'danger'); }
});
