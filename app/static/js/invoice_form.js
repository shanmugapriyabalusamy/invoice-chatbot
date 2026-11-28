/* Shared invoice review / edit modal.  InvoiceForm.open(data, {title, onSave, onReference}) */
const InvoiceForm = (() => {
  const $ = id => document.getElementById(id);
  const FIELDS = ['invoice_type', 'invoice_number', 'invoice_date', 'due_date', 'customer_name', 'customer_gstin', 'status', 'subtotal', 'gst_amount', 'total', 'notes'];
  let modal, saveFn = null, refFn = null;

  function addRow(it = {}) {
    const tr = document.createElement('tr');
    tr.innerHTML = `<td><input class="form-control form-control-sm it-desc"></td>
      <td><input type="number" step="any" class="form-control form-control-sm it-qty" style="width:80px"></td>
      <td><input type="number" step="any" class="form-control form-control-sm it-rate" style="width:110px"></td>
      <td><input type="number" step="any" class="form-control form-control-sm it-gst" style="width:75px"></td>
      <td><input type="number" step="any" class="form-control form-control-sm it-amt" style="width:120px"></td>
      <td><button type="button" class="btn btn-sm btn-outline-danger it-del"><i class="bi bi-x"></i></button></td>`;
    tr.querySelector('.it-desc').value = it.description ?? '';
    tr.querySelector('.it-qty').value = it.quantity ?? 1;
    tr.querySelector('.it-rate').value = it.rate ?? 0;
    tr.querySelector('.it-gst').value = it.gst_rate ?? 0;
    tr.querySelector('.it-amt').value = it.amount ?? ((it.quantity ?? 1) * (it.rate ?? 0));
    $('itemsBody').appendChild(tr);
  }

  function alerts(errors = [], warnings = []) {
    $('invAlerts').innerHTML =
      (errors.length ? `<div class="alert alert-danger py-2"><b>Please fix:</b><ul class="mb-0">${errors.map(e => `<li>${esc(e)}</li>`).join('')}</ul></div>` : '') +
      (warnings.length ? `<div class="alert alert-warning py-2"><b>Check these:</b><ul class="mb-0">${warnings.map(e => `<li>${esc(e)}</li>`).join('')}</ul></div>` : '');
  }

  function read() {
    const o = {};
    FIELDS.forEach(f => o[f] = $('f_' + f).value);
    o.items = [...document.querySelectorAll('#itemsBody tr')].map(tr => ({
      description: tr.querySelector('.it-desc').value, quantity: tr.querySelector('.it-qty').value,
      rate: tr.querySelector('.it-rate').value, gst_rate: tr.querySelector('.it-gst').value, amount: tr.querySelector('.it-amt').value
    })).filter(i => i.description.trim());
    return o;
  }

  function recalc() {
    let sub = 0, gst = 0;
    document.querySelectorAll('#itemsBody tr').forEach(tr => {
      const a = parseFloat(tr.querySelector('.it-amt').value) || 0, g = parseFloat(tr.querySelector('.it-gst').value) || 0;
      sub += a; gst += a * g / 100;
    });
    $('f_subtotal').value = sub.toFixed(2); $('f_gst_amount').value = gst.toFixed(2); $('f_total').value = (sub + gst).toFixed(2);
  }

  function init() {
    modal = new bootstrap.Modal($('invoiceModal'));
    $('addItemBtn').onclick = () => addRow();
    $('recalcBtn').onclick = recalc;
    $('itemsBody').addEventListener('click', e => { const b = e.target.closest('.it-del'); if (b) b.closest('tr').remove(); });
    $('itemsBody').addEventListener('input', e => {
      if (e.target.matches('.it-qty, .it-rate')) {
        const tr = e.target.closest('tr');
        tr.querySelector('.it-amt').value = ((parseFloat(tr.querySelector('.it-qty').value) || 0) * (parseFloat(tr.querySelector('.it-rate').value) || 0)).toFixed(2);
      }
    });
    $('saveInvBtn').onclick = async () => {
      const btn = $('saveInvBtn'); btn.disabled = true;
      try { await saveFn(read()); modal.hide(); }
      catch (e) { alerts((e.data && e.data.errors) || [e.message], (e.data && e.data.warnings) || []); $('invoiceModal').querySelector('.modal-body').scrollTop = 0; }
      finally { btn.disabled = false; }
    };
    $('refOnlyBtn').onclick = async () => { try { await refFn(); modal.hide(); } catch (e) { alerts([e.message]); } };
  }

  function open(data = {}, opts = {}) {
    saveFn = opts.onSave; refFn = opts.onReference || null;
    $('invModalTitle').textContent = opts.title || 'Invoice';
    $('refOnlyBtn').classList.toggle('d-none', !refFn);
    FIELDS.forEach(f => { $('f_' + f).value = data[f] ?? (f === 'invoice_type' ? 'sales' : f === 'status' ? 'pending' : ''); });
    ['subtotal', 'gst_amount', 'total'].forEach(f => { if (data[f] === null || data[f] === undefined) $('f_' + f).value = ''; });
    $('itemsBody').innerHTML = '';
    (data.items || []).forEach(addRow);
    alerts(data.errors || [], data.warnings || []);
    modal.show();
  }

  document.addEventListener('DOMContentLoaded', init);
  return { open };
})();
