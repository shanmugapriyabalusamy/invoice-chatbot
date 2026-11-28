(async function () {
  let d;
  try { d = await api('/api/dashboard'); } catch (e) { toast(e.message, 'danger'); return; }
  const c = d.cards;
  const set = (id, v) => document.getElementById('card-' + id).textContent = v;
  set('total_invoices', c.total_invoices); set('revenue', inr(c.revenue)); set('expenses', inr(c.expenses));
  set('pending_amount', inr(c.pending_amount)); set('paid', c.paid); set('overdue', c.overdue);
  set('documents', c.documents); set('gst_net', inr(c.gst_net));
  if (!c.total_invoices) document.getElementById('emptyHint').classList.remove('d-none');

  const P = ['#4f46e5', '#10b981', '#f59e0b', '#ef4444', '#06b6d4', '#8b5cf6'];
  const money = { callbacks: { label: ctx => ` ${ctx.dataset.label ? ctx.dataset.label + ': ' : ''}${inr(ctx.parsed.y ?? ctx.parsed.x ?? ctx.parsed)}` } };
  const yAxis = { beginAtZero: true, ticks: { callback: v => '₹' + Number(v).toLocaleString('en-IN') } };
  const mk = (id, cfg) => new Chart(document.getElementById(id), Object.assign({ options: { responsive: true, maintainAspectRatio: false } }, cfg));
  const opt = (extra = {}) => Object.assign({ responsive: true, maintainAspectRatio: false, plugins: { tooltip: money, legend: { display: false } }, scales: { y: yAxis } }, extra);

  mk('chSales', { type: 'bar', data: { labels: d.months, datasets: [{ label: 'Sales', data: d.sales, backgroundColor: P[0], borderRadius: 6 }] }, options: opt() });
  mk('chExpenses', { type: 'bar', data: { labels: d.months, datasets: [{ label: 'Expenses', data: d.expenses, backgroundColor: P[2], borderRadius: 6 }] }, options: opt() });
  mk('chTrend', { type: 'line', data: { labels: d.months, datasets: [{ label: 'Cumulative revenue', data: d.revenue_trend, borderColor: P[1], backgroundColor: 'rgba(16,185,129,.15)', fill: true, tension: .3 }] }, options: opt() });
  mk('chGst', { type: 'bar', data: { labels: d.months, datasets: [{ label: 'GST collected', data: d.gst_collected, backgroundColor: P[0], borderRadius: 4 }, { label: 'GST paid', data: d.gst_paid, backgroundColor: P[3], borderRadius: 4 }] }, options: opt({ plugins: { tooltip: money, legend: { display: true } } }) });
  mk('chPaid', { type: 'bar', data: { labels: ['Paid', 'Unpaid'], datasets: [{ data: [d.paid_vs_unpaid.paid, d.paid_vs_unpaid.unpaid], backgroundColor: [P[1], P[3]], borderRadius: 6 }] }, options: opt() });
  mk('chStatus', { type: 'doughnut', data: { labels: ['Paid', 'Pending', 'Overdue'], datasets: [{ data: [d.status.paid, d.status.pending, d.status.overdue], backgroundColor: [P[1], P[2], P[3]] }] }, options: { responsive: true, maintainAspectRatio: false, plugins: { legend: { position: 'bottom' } } } });
  mk('chCust', { type: 'bar', data: { labels: d.top_customers.labels, datasets: [{ label: 'Sales', data: d.top_customers.values, backgroundColor: P[5], borderRadius: 6 }] },
    options: { indexAxis: 'y', responsive: true, maintainAspectRatio: false, plugins: { legend: { display: false }, tooltip: { callbacks: { label: ctx => ' ' + inr(ctx.parsed.x) } } }, scales: { x: { beginAtZero: true, ticks: { callback: v => '₹' + Number(v).toLocaleString('en-IN') } } } } });
})();
