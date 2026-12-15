import { appointments, availability, reception } from './api.js';
import { mountChat } from './chat.js';
import { mascot, mountMascots } from './shifu.js';
import {
  alternatives, brand, dialog, empty, esc, formatDate, icon, notify,
  openDialog, problem, proposalCard, skeleton, statusChip, toTime,
} from './ui.js';

const navigation = {
  patient: [['overview', 'Overview', 'grid'], ['appointments', 'My appointments', 'calendar'],
    ['assistant', 'AI assistant', 'chat'], ['profile', 'My profile', 'user']],
  doctor: [['overview', 'Overview', 'grid'], ['schedule', 'My schedule', 'calendar'], ['profile', 'My profile', 'user']],
  reception: [['overview', 'Overview', 'grid'], ['appointments', 'Appointments', 'calendar'],
    ['activity', 'Change history', 'history'], ['profile', 'My profile', 'user']],
};
const roleLabels = { patient: 'Patient portal', doctor: 'Doctor portal', reception: 'Reception desk' };
export function routesFor(role) {
  return Object.hasOwn(navigation, role) ? navigation[role].map(([route]) => route) : null;
}

function initials(name) {
  return name.replace(/^Dr\.\s/, '').split(/\s+/).slice(0, 2).map(word => word[0]).join('').toUpperCase();
}

function doctorOptions(doctors) {
  return doctors.map(doctor => `<option value="${doctor.id}">${esc(doctor.name)} · ${esc(doctor.speciality)}</option>`).join('');
}

function panel(title, inner, action = '') {
  return `<section class="panel"><header class="panel-header"><h2>${title}</h2>${action}</header><div class="panel-body">${inner}</div></section>`;
}

function stat(label, value, glyph, note = '') {
  return `<div class="panel stat"><span class="feature-icon">${icon(glyph)}</span><div><span>${label}</span>
    <strong>${esc(value)}</strong>${note ? `<small>${note}</small>` : ''}</div></div>`;
}

function renderHistory(rows) {
  return rows.length ? `<ol class="history-list">${rows.map(row => `<li><span class="feature-icon">
    ${icon(row.action === 'CANCELLED' ? 'close' : 'history')}</span><div>
    ${row.patient_name ? `<strong>${esc(row.patient_name)} · ${esc(row.doctor_name)}</strong>` : ''}
    <span>${esc(row.text)}</span></div></li>`).join('')}</ol>`
    : empty('No changes recorded', 'Appointment updates will appear here.', 'history');
}

function renderTable(rows, role, direction = 'asc') {
  if (!rows.length) return empty('No appointments found', role === 'patient'
    ? 'Your clinic visits will appear here.' : 'Try a different date or status.');
  const doctor = role === 'doctor';
  const patient = role === 'patient';
  const sorted = [...rows].sort((a, b) => a.start.localeCompare(b.start) * (direction === 'asc' ? 1 : -1));
  return `<table class="appointment-table"><thead><tr><th scope="col">${patient || !doctor ? 'Doctor' : 'Patient'}</th>
    ${role === 'reception' ? '<th scope="col">Patient</th>' : ''}
    <th scope="col" aria-sort="${direction === 'asc' ? 'ascending' : 'descending'}"><button type="button" data-action="sort">Date & time ${icon('down', direction === 'asc' ? 'sort-up' : '')}</button></th>
    <th scope="col">Status</th><th scope="col">${doctor ? 'Reason' : 'Actions'}</th></tr></thead><tbody>
    ${sorted.map(row => `<tr>
      <td data-label="${doctor ? 'Patient' : 'Doctor'}"><strong>${esc(doctor ? row.patient_name : row.doctor_name)}</strong>
        ${doctor ? '' : `<small>${esc(row.speciality)}</small>`}</td>
      ${role === 'reception' ? `<td data-label="Patient">${esc(row.patient_name)}</td>` : ''}
      <td data-label="Date & time"><strong>${esc(formatDate(row.date))}</strong><small>${toTime(row.time)} PKT</small></td>
      <td data-label="Status">${statusChip(row.status)}</td>
      <td data-label="${doctor ? 'Reason' : 'Actions'}">${doctor ? esc(row.reason || '—') : `<div class="row-actions">
        ${patient && row.is_upcoming ? `<button type="button" data-action="reschedule" data-id="${row.id}">Reschedule</button>` : ''}
        ${row.history?.length ? `<button type="button" data-action="history" data-id="${row.id}">History</button>` : ''}
        ${(patient && row.is_upcoming) || (role === 'reception' && row.status === 'BOOKED') ? `<button type="button" class="danger-link" data-action="cancel" data-id="${row.id}">Cancel</button>` : ''}
      </div>`}</td></tr>`).join('')}
  </tbody></table>`;
}

function filters(role, config) {
  return `<form class="filters" aria-label="Appointment filters">
    ${role === 'reception' ? `<label><span id="filter-doctor-label">Doctor</span><select name="doctor_id" aria-labelledby="filter-doctor-label"><option value="">All doctors</option>${doctorOptions(config.doctors)}</select></label>` : ''}
    <label>Date<input type="date" name="date"></label>
    <label><span id="filter-status-label">Status</span><select name="status" aria-labelledby="filter-status-label"><option value="">All statuses</option><option value="BOOKED">Booked</option><option value="CANCELLED">Cancelled</option></select></label>
    <button type="reset" class="button secondary small">Clear filters</button>
  </form>`;
}

export function mountDashboard(app, { user, config, route, go, signOut }) {
  const role = user.role;
  const controller = new AbortController();
  const { signal } = controller;
  const label = roleLabels[role];
  const title = route === 'overview' ? (role === 'reception' ? 'Clinic overview' : `Welcome, ${user.first_name}`)
    : navigation[role].find(([path]) => path === route)[1];
  const overviewText = {
    patient: 'Manage your clinic visits and see what’s coming up.',
    doctor: 'Review your appointments and clinic hours.',
    reception: 'Manage the clinic schedule and review appointment activity.',
  };
  app.innerHTML = `<div class="workspace">
    <aside class="sidebar" id="workspace-sidebar">
      <div class="sidebar-brand">${brand('#overview')}<button type="button" class="icon-button sidebar-toggle" aria-label="Toggle navigation" aria-controls="workspace-navigation" aria-expanded="false">${icon('menu')}</button></div>
      <div class="sidebar-links" id="workspace-navigation"><p class="sidebar-label">${label}</p>
        <nav aria-label="${label}">${navigation[role].map(([path, text, glyph]) =>
        `<a href="#${path}"${route === path ? ' aria-current="page"' : ''}>${icon(glyph)}<span>${text}</span></a>`).join('')}</nav>
        <button type="button" class="sidebar-logout" data-action="logout">${icon('logout')} Sign out</button>
      </div>
    </aside>
    <div class="work-area">
      <div class="workspace-bar"><span>${label}</span><a href="#profile" class="account-link"><span class="initials">${esc(initials(user.full_name))}</span><span>${esc(user.full_name)}</span></a></div>
      <main class="workspace-content" id="main" tabindex="-1">
        <header class="workspace-heading reveal"><div><p class="clinic-date">${icon('calendar')} ${esc(config.clinic_date_label)} · ${toTime(config.clinic_now.split('T')[1])} PKT</p>
          <h1>${esc(title)}</h1>${route === 'overview' ? `<p>${overviewText[role]}</p>` : ''}</div>
          ${role === 'patient' && ['overview', 'appointments'].includes(route) ? `<button type="button" class="button primary" data-action="book">${icon('plus')} Book appointment</button>` : ''}
          ${role === 'reception' && ['overview', 'appointments'].includes(route) ? `<button type="button" class="button secondary" data-action="reload">${icon('refresh')} Refresh</button>` : ''}
        </header>
        <div class="workspace-view" id="workspace-view"></div>
      </main>
    </div></div>`;
  const sidebar = app.querySelector('.sidebar');
  const toggle = sidebar.querySelector('.sidebar-toggle');
  toggle.addEventListener('click', () => {
    toggle.setAttribute('aria-expanded', sidebar.classList.toggle('expanded'));
  });
  const view = app.querySelector('#workspace-view');
  let rows = [];
  let direction = 'asc';
  let dataRead;
  let availabilityRead;
  let resolving = false;
  let busy = false;
  let chat;
  let refreshTimer;
  let doctorRecord;
  let presentation = null;

  function scopedRead(previous) {
    previous?.abort();
    const next = new AbortController();
    if (signal.aborted) next.abort();
    return next;
  }

  function refreshPatient() {
    app.dispatchEvent(new Event('clinic-patient-refresh'));
    if (route === 'assistant') return chat?.refresh();
    return load();
  }

  function refreshInBackground() {
    Promise.resolve(refreshPatient()).catch(() => {});
  }

  function profile() {
    view.innerHTML = panel('Account details', `<div class="profile-card"><span class="initials">${esc(initials(user.full_name))}</span>
      <dl><div><dt>Name</dt><dd>${esc(user.full_name)}</dd></div><div><dt>Email</dt><dd>${esc(user.email)}</dd></div>
      <div><dt>Workspace</dt><dd>${label}</dd></div></dl></div>`);
  }

  async function loadPatient(read) {
    const [{ appointments: items }, { proposal }] = await Promise.all([appointments.mine(read), appointments.pending(read)]);
    if (read.aborted) return;
    rows = items;
    const next = rows.find(row => row.is_upcoming);
    const upcoming = rows.filter(row => row.is_upcoming).length;
    const summary = route === 'overview' ? `<div class="patient-intro">
      <section class="panel next-card"><div><span class="feature-icon">${icon('calendar')}</span><h2>Next appointment</h2>
        ${next ? `<p class="next-name">${esc(next.doctor_name)}</p><p>${esc(next.speciality)} · ${esc(next.label)}</p>` : '<p>No upcoming visits. Choose a doctor and time when you’re ready.</p>'}</div>
        ${next ? statusChip(next.status) : '<button type="button" class="button small secondary" data-action="book">Find a time</button>'}</section>
      <section class="panel assistant-banner"><div><h2>Meet Shifu</h2><p>Ask to book, move or cancel a visit.</p>
        <button type="button" class="button small secondary" data-open-shifu aria-haspopup="dialog" aria-controls="shifu-popup">Start a chat ${icon('arrow')}</button></div>${mascot('greeting')}</section>
      </div><div class="stats two">${stat('Upcoming visits', upcoming, 'calendar')}${stat('Visits on record', rows.length, 'history')}</div>` : '';
    view.innerHTML = `${summary}${proposal ? panel('Pending request', proposalCard(proposal)) : ''}
      ${panel(route === 'overview' ? 'My appointments' : 'All appointments', '<div data-table></div>',
      route === 'overview' ? '<a class="quiet-link" href="#appointments">View all</a>' : '')}`;
    paintTable();
    mountMascots(view, { signal: read });
  }

  function paintTable() {
    const target = view.querySelector('[data-table]');
    if (target) target.innerHTML = renderTable(rows, role, direction);
  }

  function receptionShell() {
    view.innerHTML = `${route === 'overview' ? '<div data-stats></div>' : ''}
      ${panel('Clinic appointments', `${filters(role, config)}<div data-table>${skeleton()}</div>`,
      '<button type="button" class="button danger-outline small" data-action="reset">Reset demo data</button>')}
      ${route === 'overview' ? panel('Recent changes', `<div data-changes>${skeleton()}</div>`, '<a class="quiet-link" href="#activity">View history</a>') : ''}`;
  }

  async function loadReception(read, quiet) {
    const table = view.querySelector('[data-table]');
    const values = Object.fromEntries(new FormData(view.querySelector('.filters')));
    if (!quiet) table.innerHTML = skeleton();
    const changes = view.querySelector('[data-changes]');
    const requests = [reception.appointments(values, read), changes && reception.changes(read)];
    const [result, recent] = await Promise.allSettled(requests);
    if (read.aborted) return;
    if (result.status === 'fulfilled') {
      rows = result.value.appointments;
      paintTable();
      const metrics = view.querySelector('[data-stats]');
      if (metrics) {
        const booked = rows.filter(row => row.status === 'BOOKED').length;
        metrics.innerHTML = `<div class="stats">
          ${stat('Matching appointments', rows.length, 'calendar')}${stat('Booked', booked, 'check')}
          ${stat('Cancelled', rows.length - booked, 'close')}</div>`;
      }
    } else if (!quiet) table.innerHTML = problem(result.reason);
    if (changes && recent.status === 'fulfilled') changes.innerHTML = renderHistory(recent.value.changes.slice(0, 5));
    if (changes && recent.status === 'rejected' && !quiet) changes.innerHTML = problem(recent.reason);
  }

  function doctorShell() {
    view.innerHTML = `<div data-summary></div>${panel('Daily appointments', `${filters(role, config)}<div data-table>${skeleton()}</div>`)}
    ${panel('Daily availability', `<div data-availability aria-live="polite">${skeleton()}</div>`)}`;
    view.querySelector('.filters').elements.date.value = config.clinic_today;
  }

  function paintSlots(data, selectable = false) {
    const chips = (items, free) => items?.map(time => selectable && free
      ? `<button type="button" class="slot free" data-slot="${esc(time)}" aria-pressed="false">${toTime(time)}</button>`
      : `<span class="slot ${free ? 'free' : 'taken'}">${toTime(time)}${free ? '<span class="sr-only"> available</span>' : '<span class="sr-only"> booked</span>'}</span>`).join('') ?? '';
    if (!data.open) return empty('No slots on this date', data.reason || 'Choose another day.');
    return `<div class="slot-groups"><div><strong>Available · ${data.free_slots.length}</strong>
      ${data.free_slots.length ? `<div class="slot-grid">${chips(data.free_slots, true)}</div>` : '<p>No free slots on this date.</p>'}</div>
      ${data.booked_slots?.length ? `<div><strong>Booked · ${data.booked_slots.length}</strong><div class="slot-grid">${chips(data.booked_slots, false)}</div></div>` : ''}</div>`;
  }

  async function loadDoctorAvailability() {
    availabilityRead = scopedRead(availabilityRead);
    const read = availabilityRead.signal;
    const section = view.querySelector('[data-availability]');
    section.innerHTML = skeleton();
    const date = view.querySelector('.filters').elements.date.value || config.clinic_today;
    try {
      const data = await availability.forDoctor(user.doctor_id, date, read);
      if (!read.aborted) section.innerHTML = paintSlots(data);
    } catch (error) {
      if (!read.aborted) section.innerHTML = problem(error, 'reload-availability');
    }
  }

  function filterDoctor() {
    const form = view.querySelector('.filters');
    const date = form.elements.date.value || config.clinic_today;
    const status = form.elements.status.value;
    rows = doctorRecord.appointments.filter(row => row.date === date && (!status || row.status === status));
    const doctor = doctorRecord.doctor;
    const daily = doctorRecord.appointments.filter(row => row.date === date);
    const next = doctorRecord.appointments.find(row => row.is_upcoming);
    view.querySelector('[data-summary]').innerHTML = `<div class="stats">
      ${stat('Appointments on selected date', daily.length, 'calendar')}
      ${stat('Booked on selected date', daily.filter(row => row.status === 'BOOKED').length, 'check')}
      ${stat('Upcoming visits', doctorRecord.appointments.filter(row => row.is_upcoming).length, 'clock')}</div>
      ${route === 'overview' ? panel(esc(doctor.name), `<dl class="doctor-details"><div><dt>Specialty</dt><dd>${esc(doctor.speciality)}</dd></div>
        <div><dt>Working days</dt><dd>${esc(doctor.days_label)}</dd></div><div><dt>Working hours</dt><dd>${esc(doctor.hours_label)}</dd></div>
        <div><dt>Next visit</dt><dd>${esc(next?.label || 'No upcoming visits')}</dd></div></dl>`) : ''}`;
    paintTable();
    loadDoctorAvailability();
  }

  async function load(quiet = false) {
    if (route === 'profile') return profile();
    if (route === 'assistant') return chat?.refresh();
    dataRead = scopedRead(dataRead);
    const read = dataRead.signal;
    try {
      if (role === 'patient') await loadPatient(read);
      else if (role === 'reception' && route === 'activity') {
        const { changes } = await reception.changes(read);
        if (!read.aborted) view.innerHTML = panel('Appointment changes', renderHistory(changes), '<button type="button" class="button secondary small" data-action="reload">Refresh</button>');
      } else if (role === 'reception') await loadReception(read, quiet);
      else {
        doctorRecord = await appointments.doctor(read);
        if (!read.aborted) filterDoctor();
      }
    } catch (error) {
      if (read.aborted) return;
      if (role === 'doctor') view.querySelector('[data-table]').innerHTML = problem(error);
      else view.innerHTML = panel('Clinic data', problem(error));
    }
  }

  function setDialogFeedback(text) {
    dialog.querySelector('[data-dialog-feedback]').textContent = text;
  }

  async function book(appointment) {
    const reschedule = Boolean(appointment);
    openDialog(reschedule ? 'Find a new appointment time' : 'Book an appointment', `<form id="booking-form" class="dialog-content">
      <div class="form-grid"><label><span id="booking-doctor-label">Doctor</span><select name="doctor" aria-labelledby="booking-doctor-label" required ${reschedule ? 'disabled' : ''}>${doctorOptions(config.doctors)}</select></label>
        <label>Date<input type="date" name="date" required min="${esc(config.clinic_today)}" value="${esc(appointment?.date ?? config.clinic_today)}"></label></div>
      ${reschedule ? '' : '<label>Reason for visit (optional)<input name="reason" maxlength="240" placeholder="For example, routine checkup"></label>'}
      <div data-booking-slots aria-live="polite">${skeleton()}</div>
      <p class="form-feedback" data-dialog-feedback role="alert"></p>
      <button type="submit" class="button primary" disabled>Review appointment ${icon('arrow')}</button>
    </form>`);
    const form = dialog.querySelector('#booking-form');
    const slots = form.querySelector('[data-booking-slots]');
    const submit = form.querySelector('[type="submit"]');
    if (reschedule) form.elements.doctor.value = appointment.doctor_id;
    let time = null;
    let read;
    async function loadSlots() {
      time = null;
      submit.disabled = true;
      setDialogFeedback('');
      read?.abort();
      read = new AbortController();
      const current = read.signal;
      const date = form.elements.date.value;
      if (!date || !form.elements.date.validity.valid) {
        slots.innerHTML = empty('Choose a date', 'Select a valid clinic date to see available times.');
        return;
      }
      slots.innerHTML = skeleton();
      try {
        const result = await availability.forDoctor(form.elements.doctor.value, date, current);
        if (!current.aborted && form.isConnected) slots.innerHTML = paintSlots(result, true);
      } catch (error) {
        if (!current.aborted && form.isConnected) slots.innerHTML = problem(error, 'booking-slots');
      }
    }
    dialog.addEventListener('close', () => read?.abort(), { once: true });
    form.addEventListener('change', event => {
      if (['date', 'doctor'].includes(event.target.name)) loadSlots();
    });
    slots.addEventListener('click', event => {
      if (event.target.closest('[data-action="booking-slots"]')) { loadSlots(); return; }
      const slot = event.target.closest('[data-slot]');
      if (!slot || busy) return;
      time = slot.dataset.slot;
      slots.querySelectorAll('[data-slot]').forEach(button => button.setAttribute('aria-pressed', button === slot));
      submit.disabled = false;
    });
    form.addEventListener('submit', event => {
      event.preventDefault();
      if (!time) return;
      submitProposal({ action: reschedule ? 'RESCHEDULE' : 'BOOK',
        doctor_id: Number(form.elements.doctor.value), appointment_id: appointment?.id,
        start: `${form.elements.date.value}T${time}`, reason: form.elements.reason?.value.trim() || undefined }, submit);
    });
    await loadSlots();
  }

  function showOutcome(outcome) {
    const payload = outcome.payload;
    presentation = payload?.kind || null;
    if (payload?.kind === 'proposal') {
      openDialog('Review appointment request', `<div class="dialog-content">${proposalCard(payload.proposal)}
        <p class="form-feedback" data-dialog-feedback role="alert"></p></div>`);
    } else if (!outcome.ok) {
      openDialog('Appointment request update', `<div class="dialog-content"><p class="outcome-text">${esc(outcome.message)}</p>
        ${alternatives(payload)}<p class="form-feedback" data-dialog-feedback role="alert"></p></div>`);
    } else {
      if (dialog.open) dialog.close();
      notify(outcome.message);
    }
  }

  async function submitProposal(body, button) {
    if (busy || resolving || chat?.busy() || button.closest('[data-chat-busy]')) return;
    busy = true;
    button.disabled = true;
    try {
      const outcome = await appointments.propose(body);
      if (signal.aborted) return;
      // Unlock before the dialog appears: a Confirm click must never be swallowed while the
      // page behind the dialog is still refreshing (slow networks made this visible).
      busy = false;
      showOutcome(outcome);
      refreshInBackground();
    } catch (error) {
      if (!signal.aborted && dialog.open && dialog.querySelector('[data-dialog-feedback]')) setDialogFeedback(error.message);
      else if (!signal.aborted) notify(error.message);
    } finally {
      busy = false;
      button.disabled = false;
    }
  }

  async function resolveProposal(button) {
    if (resolving || busy || chat?.busy() || button.closest('[data-chat-busy]')) return;
    resolving = true;
    const group = button.closest('.proposal');
    group.querySelectorAll('button').forEach(control => { control.disabled = true; });
    try {
      const result = await appointments.resolve(button.dataset.id, button.dataset.resolution);
      if (signal.aborted) return;
      resolving = false;
      showOutcome(result);
      refreshInBackground();
    } catch (error) {
      if (!signal.aborted) notify(error.message);
    } finally {
      resolving = false;
      group.querySelectorAll('button').forEach(control => { control.disabled = false; });
    }
  }

  function confirmReception(title, copy, action, handler) {
    openDialog(title, `<div class="dialog-content"><p>${esc(copy)}</p><p class="form-feedback" data-dialog-feedback role="alert"></p>
      <div class="actions"><button class="button danger" type="button" data-commit>${action}</button>
      <button class="button secondary" type="button" data-dismiss>Go back</button></div></div>`);
    dialog.querySelector('[data-dismiss]').onclick = () => dialog.close();
    dialog.querySelector('[data-commit]').onclick = async event => {
      const button = event.currentTarget;
      if (busy) return;
      busy = true;
      button.disabled = true;
      try {
        const result = await handler();
        if (signal.aborted) return;
        if (!result.ok) { setDialogFeedback(result.message); return; }
        dialog.close();
        notify(result.message);
        await load();
      } catch (error) {
        if (!signal.aborted) setDialogFeedback(error.message);
      } finally {
        busy = false;
        button.disabled = false;
      }
    };
  }

  function handleClick(event) {
    const button = event.target.closest('button[data-action]');
    if (!button) return;
    const { action, id } = button.dataset;
    const appointment = rows.find(row => row.id === Number(id));
    if (action === 'logout') signOut();
    if (action === 'reload') load();
    if (action === 'reload-availability') loadDoctorAvailability();
    if (action === 'sort') {
      direction = direction === 'asc' ? 'desc' : 'asc';
      paintTable();
      view.querySelector('[data-action="sort"]')?.focus();
    }
    if (action === 'book' && !busy) book();
    if (action === 'reschedule' && appointment && !busy) book(appointment);
    if (action === 'resolve') resolveProposal(button);
    if (action === 'alternative') {
      const { kind, doctor, start, appointment: linked } = button.dataset;
      submitProposal({ action: kind || 'BOOK', doctor_id: Number(doctor), start, appointment_id: Number(linked) || undefined }, button);
    }
    if (action === 'history' && appointment) openDialog('Appointment history', `<div class="dialog-content">${renderHistory(appointment.history)}</div>`);
    if (action === 'cancel' && appointment && !busy) {
      if (role === 'patient') submitProposal({ action: 'CANCEL', appointment_id: appointment.id }, button);
      if (role === 'reception') confirmReception('Cancel this appointment?', `${appointment.patient_name} · ${appointment.doctor_name} · ${appointment.label}`, 'Cancel appointment', () => reception.cancel(appointment.id));
    }
    if (action === 'reset' && !busy) confirmReception('Reset demo data?', 'This removes current demo bookings and chat history and restores the original demo appointments.', 'Reset demo data', reception.reset);
  }

  app.addEventListener('click', handleClick, { signal });
  if (role === 'patient' && ['overview', 'appointments'].includes(route)) {
    app.addEventListener('clinic-popup-updated', () => load(), { signal });
  }
  dialog.addEventListener('click', handleClick, { signal });
  if (route === 'assistant') {
    chat = mountChat(view, {
      signal,
      onChanged: () => notify('Appointment change saved.'),
      onPayload: payload => {
        if (dialog.open && presentation === 'proposal' && payload?.kind === 'result') dialog.close();
      },
    });
  } else if (route === 'profile') profile();
  else {
    if (role === 'reception' && route !== 'activity') receptionShell();
    else if (role === 'doctor') doctorShell();
    else view.innerHTML = panel('Clinic data', skeleton());
    load();
  }

  const filterForm = view.querySelector('.filters');
  if (filterForm) {
    const update = () => {
      if (role === 'reception') load();
      else if (doctorRecord) filterDoctor();
    };
    filterForm.addEventListener('submit', event => { event.preventDefault(); update(); });
    filterForm.addEventListener('change', update);
    filterForm.addEventListener('reset', () => setTimeout(() => {
      if (signal.aborted) return;
      if (role === 'doctor') filterForm.elements.date.value = config.clinic_today;
      update();
    }, 0));
  }

  if (role === 'reception' && ['overview', 'appointments', 'activity'].includes(route)) {
    const sync = () => {
      if (!document.hidden && !busy && !dialog.open && !view.querySelector('[data-table]')?.contains(document.activeElement)) load(true);
    };
    window.addEventListener('focus', sync, { signal });
    document.addEventListener('visibilitychange', sync, { signal });
    refreshTimer = setInterval(sync, 20_000);
  }

  return () => {
    controller.abort();
    dataRead?.abort();
    availabilityRead?.abort();
    clearInterval(refreshTimer);
  };
}
