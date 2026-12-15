import { icon } from './icons.js';
export { icon };

export function esc(value = '') {
  return String(value ?? '').replace(/[&<>"']/g, ch => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[ch]);
}

export function brand(target = '#home') {
  return `<a class="brand" href="${target}" aria-label="ShifaCare home"><img src="./assets/mark.svg" alt="" width="36" height="36"><span>ShifaCare<small>FAMILY CLINIC</small></span></a>`;
}

export function statusChip(status) {
  const label = { BOOKED: 'Booked', CANCELLED: 'Cancelled', PENDING: 'Pending', CONFIRMED: 'Confirmed',
    DISCARDED: 'Discarded', SUPERSEDED: 'Replaced', FAILED: 'Unavailable' }[status] ?? status;
  const tones = { BOOKED: 'green', CONFIRMED: 'green', PENDING: 'amber', CANCELLED: 'red', FAILED: 'red' };
  const tone = tones[status] ?? 'gray';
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
