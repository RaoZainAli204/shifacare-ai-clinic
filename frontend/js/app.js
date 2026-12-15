import { clinic, hasSession, setSession } from './api.js';
import { brand, dialog, esc, icon, mascot, notify } from './ui.js';
import { mountDashboard, routesFor } from './dashboard.js';

const app = document.querySelector('#app');
const demoGroups = {
  Patients: ['bilal', 'usama', 'rabia', 'hira'],
  Reception: ['reception'],
  Doctors: ['nadia', 'kashif', 'amna'],
};
let user = null;
let config = null;
let cleanup = null;
let loginNotice = '';
let configRequest;
let currentRender = 0;
let restoring = hasSession();

function getConfig() {
  if (config) return Promise.resolve(config);
  configRequest ??= clinic.config().then(value => { config = value; return value; })
    .finally(() => { configRequest = null; });
  return configRequest;
}

function setView(content, theme = 'public') {
  document.body.dataset.theme = theme;
  app.innerHTML = content;
  app.setAttribute('aria-busy', 'false');
  document.title = theme === 'dashboard' ? 'ShifaCare Portal' : 'ShifaCare Family Clinic';
}

function go(route) {
  if (location.hash.slice(1) === route) render();
  else location.hash = route;
}

function publicNav() {
  return `<header class="public-header"><div class="public-wrap public-nav">${brand()}
    <nav aria-label="Clinic"><a href="#specialties">Specialties</a><a href="#how-it-works">How it works</a></nav>
    <a class="button outline" href="${user ? '#overview' : '#login'}">${user ? 'My portal' : 'Sign in'} ${icon('diagonal')}</a>
  </div></header>`;
}

function home(route) {
  const access = user ? '#overview' : '#login';
  const specialties = [
    ['medical', 'General medicine', 'Routine checkups and consultations for everyday health needs.'],
    ['dental', 'Dental care', 'Appointments for dental concerns and routine oral care.'],
    ['child', 'Paediatrics', 'Care and consultations for children.'],
  ];
  setView(`${publicNav()}<main id="main" tabindex="-1">
    <div class="public-wrap">
      <section class="public-hero">
        <div class="hero-copy reveal">
          <p class="eyebrow clinic-eyebrow"><span></span> Family clinic · Islamabad</p>
          <h1>A simpler way<br>to see <em>your doctor.</em></h1>
          <p class="hero-intro">Book, reschedule or cancel a clinic visit online. Tell our assistant what works for you and review the appointment before you confirm.</p>
          <div class="actions"><a class="button dark" href="${access}">Book an appointment ${icon('arrow')}</a>
            <a class="quiet-link" href="#how-it-works">How it works ${icon('down')}</a></div>
        </div>
        <div class="hero-art reveal">
          <div class="art-corner"><img src="./assets/mark.svg" alt="" width="25" height="25"> Booking assistant</div>
          <div class="orbit orbit-outer"></div><div class="orbit orbit-inner"></div>
          <div class="orbit-center"></div>
          <span class="orbit-cross cross-left" aria-hidden="true">+</span><span class="orbit-cross cross-right" aria-hidden="true">+</span>
          ${mascot('greeting', 'hero-bot')}
          <div class="art-caption"><span class="feature-icon">${icon('chat')}</span><div><strong>“Can I move my visit to Friday?”</strong><small>Example booking request</small></div></div>
        </div>
      </section>
      <div class="clinic-strip"><span>${icon('pin')} Islamabad, Pakistan</span><span>${icon('calendar')} Monday to Friday</span><span>${icon('shield')} You confirm every change</span></div>
      <section class="public-section" id="specialties" aria-labelledby="specialties-title">
        <div class="section-intro"><h2 id="specialties-title">Find the right care.</h2><p>Choose from three clinic specialties.</p></div>
        <div class="specialties">${specialties.map(([glyph, title, copy]) =>
          `<article><span class="specialty-icon">${icon(glyph)}</span><h3>${title}</h3><p>${copy}</p></article>`).join('')}</div>
      </section>
      <section class="public-section steps" id="how-it-works" aria-labelledby="steps-title">
        <div class="section-intro"><h2 id="steps-title">From request to visit.</h2><a class="quiet-link" href="${access}">Open your portal ${icon('diagonal')}</a></div>
        <ol><li><strong>Tell us what you need</strong><p>Ask for a doctor, day or time in your own words.</p></li>
          <li><strong>Review your options</strong><p>The assistant checks the clinic schedule and shows available times.</p></li>
          <li><strong>Confirm your visit</strong><p>Review the details and confirm when you’re ready.</p></li></ol>
      </section>
    </div></main><footer class="public-footer"><div class="public-wrap">${brand()}<span>ShifaCare Family Clinic · Islamabad</span><a class="quiet-link" href="${access}">Clinic portal ${icon('diagonal')}</a></div></footer>`);
  if (route !== 'home') document.getElementById(route)?.scrollIntoView({ block: 'start' });
  else window.scrollTo(0, 0);
}

function login() {
  setView(`${publicNav()}<main id="main" class="public-wrap login-layout" tabindex="-1">
    <section class="login-story reveal"><a class="quiet-link" href="#home">${icon('arrow', 'back-icon')} Back to clinic</a>
      <h1>Welcome<br><em>back.</em></h1><p>Sign in to manage your ShifaCare appointments.</p>
      <div class="login-art" aria-hidden="true">${mascot('greeting')}</div>
    </section>
    <section class="login-panel reveal" aria-labelledby="login-title">
      <h2 id="login-title">Sign in</h2>
      <form id="login-form">
        <label>Email <input name="email" type="email" autocomplete="username" placeholder="you@example.com" required></label>
        <label for="login-password">Password</label>
        <div class="password-field"><input id="login-password" name="password" type="password" autocomplete="current-password" placeholder="Enter your password" required>
          <button class="icon-button" type="button" aria-label="Show password" aria-pressed="false" data-visibility>${icon('eye')}</button></div>
        <p class="form-feedback" role="alert">${esc(loginNotice)}</p>
        <button type="submit" class="button dark submit-login">Sign in ${icon('arrow')}</button>
      </form>
      <details class="demo"><summary>Demo accounts</summary><p>Password for all demo accounts is <code>Demo123!</code>.</p>
      ${Object.entries(demoGroups).map(([group, accounts]) => `<div class="demo-group"><strong>${group}</strong><div>${accounts.map(name => `<button type="button" data-demo="${name}">${name}</button>`).join('')}</div></div>`).join('')}
      </details>
    </section></main>`);
  loginNotice = '';
  window.scrollTo(0, 0);
  const form = document.querySelector('#login-form');
  const password = form.elements.password;
  form.querySelector('[data-visibility]').addEventListener('click', event => {
    const button = event.currentTarget;
    const show = password.type === 'password';
    password.type = show ? 'text' : 'password';
    button.setAttribute('aria-pressed', show);
    button.setAttribute('aria-label', show ? 'Hide password' : 'Show password');
  });
  app.querySelector('.demo').addEventListener('click', event => {
    const pick = event.target.closest('[data-demo]');
    if (!pick) return;
    form.elements.email.value = `${pick.dataset.demo}@shifacare.example`;
    password.focus();
  });
  form.addEventListener('submit', async event => {
    event.preventDefault();
    const button = form.querySelector('[type="submit"]');
    const feedback = form.querySelector('[role="alert"]');
    button.disabled = true;
    button.textContent = 'Signing in…';
    feedback.textContent = '';
    try {
      const result = await clinic.login({ email: form.elements.email.value.trim(), password: password.value });
      if (!form.isConnected) return;
      if (!routesFor(result.user.role)) throw new Error('This account has no supported portal role.');
      setSession(result.token);
      user = result.user;
      go('overview');
    } catch (error) {
      feedback.textContent = error.message;
    } finally {
      button.disabled = false;
      button.innerHTML = `Sign in ${icon('arrow')}`;
    }
  });
}

function signOut(expired = false) {
  setSession();
  user = null;
  if (dialog.open) dialog.close();
  if (expired) loginNotice = 'Your session expired. Sign in again to continue.';
  else notify('Signed out.');
  go('login');
}

async function render() {
  const version = ++currentRender;
  cleanup?.();
  cleanup = null;
  if (dialog.open) dialog.close();
  const route = location.hash.slice(1) || 'home';
  if (['home', 'specialties', 'how-it-works'].includes(route)) {
    home(route);
    return;
  }
  if (!user) {
    if (route !== 'login') history.replaceState(null, '', '#login');
    login();
    return;
  }
  const roleRoutes = routesFor(user.role);
  const authorized = roleRoutes.includes(route);
  const target = authorized ? route : 'overview';
  if (!authorized) history.replaceState(null, '', '#overview');
  app.setAttribute('aria-busy', 'true');
  setView('<main id="main" class="boot"><p role="status">Opening your workspace…</p></main>', 'dashboard');
  try {
    await getConfig();
    if (version !== currentRender) return;
    cleanup = mountDashboard(app, { user, config, route: target, go, signOut });
    window.scrollTo(0, 0);
    app.querySelector('#main').focus({ preventScroll: true });
  } catch (error) {
    if (version !== currentRender) return;
    setView(`<main id="main" class="boot"><p role="alert">${esc(error.message)}</p><div class="actions">
      <button type="button" class="button primary" data-retry>Try again</button><button type="button" class="button secondary" data-logout>Sign out</button>
      </div></main>`, 'dashboard');
    app.querySelector('[data-retry]').onclick = render;
    app.querySelector('[data-logout]').onclick = () => signOut();
  }
}

window.addEventListener('hashchange', render);
document.addEventListener('clinic-session-expired', () => {
  if (!restoring) signOut(true);
});
document.querySelector('[data-skip]').addEventListener('click', event => {
  event.preventDefault();
  document.querySelector('#main')?.focus();
});

if (restoring) {
  try {
    ({ user } = await clinic.me());
    if (!routesFor(user.role)) { setSession(); user = null; }
  } catch (error) {
    if (error.status === 401) loginNotice = 'Your session expired. Sign in again to continue.';
    else if (hasSession()) {
      setView(`<main id="main" class="boot"><p role="alert">${esc(error.message)}</p><button type="button" class="button dark" data-retry>Reconnect</button></main>`);
      app.querySelector('[data-retry]').onclick = () => location.reload();
    }
  } finally {
    restoring = false;
  }
}
if (user || !hasSession()) render();
