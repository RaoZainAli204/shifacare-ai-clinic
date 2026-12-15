const paths = {
  arrow: '<path d="M4 12h15m-6-6 6 6-6 6"/>',
  diagonal: '<path d="M7 17 17 7M7 7h10v10"/>',
  calendar: '<rect x="3" y="5" width="18" height="16" rx="2"/><path d="M8 3v4m8-4v4M3 10h18m-13 5h2m4 0h2"/>',
  clock: '<circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/>',
  grid: '<rect x="4" y="4" width="6" height="6" rx="1"/><rect x="14" y="4" width="6" height="6" rx="1"/><rect x="4" y="14" width="6" height="6" rx="1"/><rect x="14" y="14" width="6" height="6" rx="1"/>',
  chat: '<path d="M5 17 3 21l5-2h9a4 4 0 0 0 4-4V8a4 4 0 0 0-4-4H7a4 4 0 0 0-4 4v7a3 3 0 0 0 2 2Z"/><path d="M8 11h8"/>',
  user: '<circle cx="12" cy="8" r="3.5"/><path d="M5 21v-2a7 7 0 0 1 14 0v2"/>',
  logout: '<path d="M10 4H5v16h5m4-12 4 4-4 4m-4-4h9"/>',
  menu: '<path d="M4 6h16M4 12h16M4 18h16"/>',
  close: '<path d="m6 6 12 12M6 18 18 6"/>',
  eye: '<path d="M2 12s3.6-6 10-6 10 6 10 6-3.6 6-10 6-10-6-10-6Z"/><circle cx="12" cy="12" r="2.5"/>',
  send: '<path d="m3 4 18 8-18 8 3-8-3-8Zm3 8h15"/>',
  plus: '<path d="M12 5v14M5 12h14"/>',
  check: '<path d="m5 12 4 4L19 6"/>',
  refresh: '<path d="M20 7v5h-5M4 17v-5h5m-4 0a7 7 0 0 1 12-5l3 5m-16 0 3 5a7 7 0 0 0 12-5"/>',
  medical: '<path d="M9 4h6v5h5v6h-5v5H9v-5H4V9h5Z"/>',
  dental: '<path d="M12 6c2-2 5-3 7 0 2 3 0 6-1 9s-1 5-3 5c-1 0-1-4-3-4s-2 4-3 4c-2 0-2-2-3-5S3 9 5 6c2-3 5-2 7 0Z"/>',
  child: '<circle cx="12" cy="12" r="8"/><path d="M12 4c2 2 1 4-1 4m-2 4h.01m6 0h.01m-6 3c2 2 4 2 6 0"/>',
  pin: '<path d="M19 10c0 5-7 10-7 10S5 15 5 10a7 7 0 0 1 14 0Z"/><circle cx="12" cy="10" r="2"/>',
  history: '<path d="M4 10a8 8 0 1 1 1 7M4 5v5h5m3-2v5l3 1"/>',
  shield: '<path d="m12 3 8 3v5c0 4-3 7-8 10-5-3-8-6-8-10V6z"/><path d="m9 12 2 2 4-4"/>',
  alert: '<path d="m12 4 9 16H3l9-16Zm0 6v4m0 3h.01"/>',
  down: '<path d="m6 9 6 6 6-6"/>',
};

export function icon(name, className = '') {
  return `<svg class="icon ${className}" viewBox="0 0 24 24" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round">${paths[name] ?? paths.medical}</svg>`;
}

export function esc(value = '') {
  return String(value ?? '').replace(/[&<>"']/g, ch => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[ch]);
}

export function brand(target = '#home') {
  return `<a class="brand" href="${target}" aria-label="ShifaCare home"><img src="./assets/mark.svg" alt="" width="36" height="36"><span>ShifaCare<small>FAMILY CLINIC</small></span></a>`;
}

export function mascot(state = 'idle', extra = '') {
  return `<svg class="mascot ${extra}" data-state="${state}" viewBox="0 0 260 233" fill="none" aria-hidden="true">
    <ellipse class="bot-shadow" cx="129" cy="215" rx="55" ry="8" fill="#527f77" opacity=".18"/>
    <g class="bot-body">
      <path d="M92 142c-17 5-31 17-30 36 1 12 12 13 22 3l17-18m66-21c17 5 31 17 30 36-1 12-12 13-22 3l-17-18" stroke="#24384a" stroke-width="3" fill="#e0ebe8"/>
      <path class="bot-arm" d="M164 149c16 0 28-9 33-21 4-10 17-6 15 5-2 19-19 34-38 38z" stroke="#24384a" stroke-width="3" fill="#f2f8f5"/>
      <path d="M93 149c-14 13-13 36 4 45 18 12 47 12 64 0 18-10 18-33 5-45z" fill="#f2f8f5" stroke="#24384a" stroke-width="3"/>
      <path d="M96 194c20 10 48 10 67-2-6 12-15 19-33 19-16 0-27-5-34-17Z" fill="#25394b"/>
      <rect x="116" y="170" width="26" height="18" rx="5" fill="#25394b"/>
      <path d="M129 174v10m-5-5h10" stroke="#a6f0d5" stroke-width="2" stroke-linecap="round"/>
      <path d="M127 49V29" stroke="#24384a" stroke-width="3" stroke-linecap="round"/>
      <circle cx="127" cy="24" r="7" fill="#a6f0d5" stroke="#24384a" stroke-width="3"/>
      <path d="M55 85c-13 1-19 11-19 24 0 14 8 24 20 24m148-48c13 1 19 11 19 24 0 14-8 24-20 24" stroke="#24384a" stroke-width="3" fill="#b7dad0"/>
      <rect x="51" y="45" width="155" height="118" rx="48" fill="#fdfefd" stroke="#24384a" stroke-width="3"/>
      <path d="M64 91c2-23 20-35 37-37h55" stroke="#d5e6df" stroke-width="4" stroke-linecap="round"/>
      <rect x="64" y="65" width="129" height="83" rx="35" fill="#223447"/>
      <path d="M73 106c1-18 14-31 33-32h47c16 0 27 5 33 17" stroke="#3d5665" stroke-width="2" stroke-linecap="round"/>
      <g class="bot-eyes" fill="#a6f0d5"><ellipse cx="104" cy="104" rx="8" ry="11"/><ellipse cx="154" cy="104" rx="8" ry="11"/></g>
      <path class="bot-smile" d="M117 121q12 15 24 0" stroke="#a6f0d5" stroke-width="3.5" stroke-linecap="round"/>
      <path class="bot-neutral" d="M121 127h16" stroke="#a6f0d5" stroke-width="3" stroke-linecap="round"/>
      <g class="bot-dots" fill="#a6f0d5"><circle cx="119" cy="126" r="2"/><circle cx="129" cy="126" r="2"/><circle cx="139" cy="126" r="2"/></g>
    </g>
  </svg>`;
}

export function statusChip(status) {
  const label = { BOOKED: 'Booked', CANCELLED: 'Cancelled', PENDING: 'Pending', CONFIRMED: 'Confirmed',
    DISCARDED: 'Discarded', SUPERSEDED: 'Replaced', FAILED: 'Unavailable' }[status] ?? status;
  const tone = ['BOOKED', 'CONFIRMED'].includes(status) ? 'green' : status === 'PENDING' ? 'amber' : 'gray';
  return `<span class="status-chip ${tone}"><i></i>${esc(label)}</span>`;
}

export function formatDate(date) {
  return date ? new Intl.DateTimeFormat('en-PK', {
    weekday: 'short', month: 'short', day: 'numeric', year: 'numeric', timeZone: 'UTC',
  }).format(new Date(`${date}T12:00:00Z`)) : '—';
}

export function toTime(time) {
  if (!time) return '—';
  const [hours, minutes] = time.split(':').map(Number);
  return `${hours % 12 || 12}:${String(minutes).padStart(2, '0')} ${hours < 12 ? 'AM' : 'PM'}`;
}

export function empty(title, text, glyph = 'calendar') {
  return `<div class="empty">${icon(glyph)}<strong>${esc(title)}</strong><p>${esc(text)}</p></div>`;
}

export function skeleton() {
  return '<div class="skeleton" aria-hidden="true"><i></i><i></i><i></i></div><p class="sr-only" role="status">Loading clinic data…</p>';
}

export function problem(error, action = 'reload') {
  return `<div class="problem" role="alert">${icon('alert')}<span>${esc(error.message)}</span><button class="button small secondary" data-action="${action}">Try again</button></div>`;
}

let toastTimer;
export function notify(message) {
  const el = document.querySelector('#notice');
  el.textContent = message;
  el.hidden = false;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => { el.hidden = true; }, 5000);
}

export const dialog = document.querySelector('#task-dialog');
export function openDialog(title, content) {
  dialog.innerHTML = `<div class="dialog-head"><h2 id="dialog-title">${esc(title)}</h2>
    <button type="button" class="icon-button" aria-label="Close dialog" data-close>${icon('close')}</button></div>${content}`;
  if (!dialog.open) dialog.showModal();
  dialog.querySelector('[data-close]').addEventListener('click', () => dialog.close());
}

export function proposalCard(proposal) {
  const title = { BOOK: 'Confirm booking', RESCHEDULE: 'Confirm reschedule', CANCEL: 'Confirm cancellation' }[proposal.action];
  const active = proposal.status === 'PENDING';
  return `<article class="proposal"><div class="proposal-title"><span class="feature-icon">${icon('calendar')}</span>
    <div><strong>${title || 'Appointment request'}</strong><small>${esc(proposal.doctor_name)} · ${esc(proposal.speciality)}</small></div>
    ${statusChip(proposal.status)}</div>
    <dl>${proposal.old_label ? `<div><dt>${proposal.action === 'CANCEL' ? 'Appointment' : 'Previous time'}</dt><dd>${esc(proposal.old_label)}</dd></div>` : ''}
      ${proposal.new_label ? `<div><dt>${proposal.action === 'RESCHEDULE' ? 'New time' : 'Appointment'}</dt><dd>${esc(proposal.new_label)}</dd></div>` : ''}</dl>
    ${active ? `<div class="actions"><button type="button" class="button small primary" data-action="resolve" data-id="${Number(proposal.id)}" data-resolution="confirm">${title || 'Confirm'}</button>
    <button type="button" class="button small secondary" data-action="resolve" data-id="${Number(proposal.id)}" data-resolution="discard">${proposal.action === 'CANCEL' ? 'Keep appointment' : 'Discard request'}</button></div>` : ''}</article>`;
}

export function alternatives(payload) {
  const slots = payload?.alternatives;
  if (!slots?.length) return '';
  return `<div class="alternatives"><strong>Available alternatives</strong><div class="actions">${slots.map(slot =>
    `<button type="button" class="button small secondary" data-action="alternative" data-doctor="${Number(slot.doctor_id)}" data-start="${esc(slot.start)}" data-kind="${esc(payload.action)}" data-appointment="${Number(payload.appointment_id) || ''}">${esc(slot.label)}</button>`).join('')}</div></div>`;
}
