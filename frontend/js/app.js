import { clinic, hasSession, setSession } from './api.js';
import { brand, dialog, esc, icon, notify } from './ui.js';
import { mountDashboard, routesFor } from './dashboard.js';
import { mascot, mountMascots, loadShifuMotion } from './shifu.js';
import { mountShifuPopup } from './popup.js';

const app = document.querySelector('#app');
const demoGroups = {
  Patients: ['bilal', 'usama', 'rabia', 'hira'],
  Reception: ['reception'],
  Doctors: ['nadia', 'kashif', 'amna'],
};
const featuredDemos = [
  ['bilal', 'Patient demo', 'Appointments and Shifu chat', 'user'],
  ['nadia', 'Doctor demo', 'My schedule and availability', 'medical'],
  ['reception', 'Reception demo', 'Clinic schedule and changes', 'calendar'],
];
const demoPassword = 'Demo123!';
let user = null;
let config = null;
let cleanup = null;
let loginNotice = '';
let configRequest;
let currentRender = 0;
let restoring = hasSession();
let viewInteractions;
let reopenChat = false;
let signInRequest;

function getConfig() {
  if (config) return Promise.resolve(config);
  configRequest ??= clinic.config().then(value => { config = value; return value; })
    .finally(() => { configRequest = null; });
  return configRequest;
}

function setView(content, theme = 'public') {
  viewInteractions?.abort();
  viewInteractions = new AbortController();
  document.body.dataset.theme = theme;
  app.innerHTML = content;
  app.setAttribute('aria-busy', 'false');
  document.title = theme === 'dashboard' ? 'ShifaCare Portal' : 'ShifaCare Family Clinic';
}

function enhanceView({ chatIsOpen = false } = {}) {
  const { signal } = viewInteractions;
  const popup = chatIsOpen ? null : mountShifuPopup(app, { user, signal, startDemo });
  mountMascots(app, { signal });
  if (popup && reopenChat && user?.role === 'patient') {
    reopenChat = false;
    popup.open();
  }
  const text = app.querySelectorAll('[data-text-reveal]');
  if (text.length && !matchMedia('(prefers-reduced-motion: reduce)').matches) {
    loadShifuMotion().then(gsap => {
      if (!gsap || signal.aborted) return;
      const animation = gsap.fromTo(text, { y: 8 }, {
        y: 0, duration: .48, stagger: .06, ease: 'power2.out', clearProps: 'transform',
      });
      signal.addEventListener('abort', () => animation.kill(), { once: true });
    }).catch(() => {});
  }
}

function acceptLogin(result) {
  if (!routesFor(result.user.role)) throw new Error('This account has no supported portal role.');
  setSession(result.token);
  user = result.user;
  go('overview');
}

async function authenticate(credentials, signal) {
  if (signInRequest && !signInRequest.aborted) throw new Error('A sign-in is already in progress.');
  signInRequest = signal;
  try {
    return await clinic.login(credentials, signal);
  } finally {
    if (signInRequest === signal) signInRequest = null;
  }
}

async function startDemo(account, { reopenChat: openChat = false, signal = viewInteractions.signal } = {}) {
  const result = await authenticate({ email: `${account}@shifacare.example`, password: demoPassword }, signal);
  if (signal.aborted) return;
  reopenChat = openChat;
  acceptLogin(result);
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
          <h1 data-text-reveal>A simpler way<br>to see <em>your doctor.</em></h1>
          <p class="hero-intro" data-text-reveal>Book, reschedule or cancel a clinic visit online. Tell Shifu what works for you and review the appointment before you confirm.</p>
          <div class="actions"><a class="button dark" href="${access}">Book an appointment ${icon('arrow')}</a>
            <a class="quiet-link" href="${user ? '#overview' : '#login'}">${user ? 'Open my portal' : 'Explore demos'} ${icon('diagonal')}</a></div>
        </div>
        <button type="button" class="hero-art reveal" data-shifu-track data-open-shifu aria-label="Start a chat with Shifu">
          <span class="art-corner">Meet <strong>Shifu</strong></span>
          <span class="art-stage" aria-hidden="true"></span>
          ${mascot('greeting', 'hero-bot')}
          <span class="art-caption"><span><strong>Start a chat</strong><small>ShifaCare appointment assistant</small></span><span class="feature-icon">${icon('diagonal')}</span></span>
        </button>
      </section>
      <div class="clinic-strip"><span>${icon('pin')} Islamabad, Pakistan</span><span>${icon('calendar')} Monday to Friday</span><span>${icon('shield')} You confirm every change</span></div>
      <section class="public-section" id="specialties" aria-labelledby="specialties-title">
        <div class="section-intro"><h2 id="specialties-title">Find the right care.</h2></div>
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
  enhanceView();
  if (route !== 'home') document.getElementById(route)?.scrollIntoView({ block: 'start' });
  else window.scrollTo(0, 0);
}

function login() {
  setView(`${publicNav()}<main id="main" class="public-wrap login-layout" tabindex="-1">
    <section class="login-story reveal"><a class="quiet-link" href="#home">${icon('arrow', 'back-icon')} Back to clinic</a>
      <h1 data-text-reveal>Welcome<br><em>back.</em></h1><p>Sign in to manage your ShifaCare appointments.</p>
      <button type="button" class="login-art" data-open-shifu data-shifu-track aria-label="Start a chat with Shifu">${mascot('greeting')}</button>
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
        <p class="auth-switch">New to ShifaCare? <a href="#signup">Create an account</a></p>
      </form>
      <section class="demo" aria-labelledby="demo-title"><h3 id="demo-title">Try a demo dashboard</h3>
      <div class="demo-shortcuts">${featuredDemos.map(([account, title, description, glyph]) =>
        `<button type="button" data-demo-login="${account}"><span class="feature-icon">${icon(glyph)}</span>
        <span><strong>${title}</strong><small>${description}</small></span>${icon('arrow')}</button>`).join('')}</div>
      <p class="form-feedback" role="alert" data-demo-feedback></p>
      <details><summary>Other demo accounts</summary><p>Use <code>${demoPassword}</code> for all demo accounts.</p>
      ${Object.entries(demoGroups).map(([group, accounts]) => `<div class="demo-group"><strong>${group}</strong><div>${accounts.map(name => `<button type="button" data-demo="${name}">${name}</button>`).join('')}</div></div>`).join('')}
      </details></section>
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
  app.querySelector('.demo').addEventListener('click', async event => {
    const quick = event.target.closest('[data-demo-login]');
    if (quick) {
      const controls = app.querySelectorAll('[data-demo-login]');
      const feedback = app.querySelector('[data-demo-feedback]');
      feedback.textContent = '';
      controls.forEach(button => { button.disabled = true; });
      quick.setAttribute('aria-busy', 'true');
      try {
        await startDemo(quick.dataset.demoLogin);
      } catch (error) {
        if (quick.isConnected) feedback.textContent = error.message;
      } finally {
        controls.forEach(button => { button.disabled = false; });
        quick.removeAttribute('aria-busy');
      }
      return;
    }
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
      const result = await authenticate({
        email: form.elements.email.value.trim(), password: password.value,
      }, viewInteractions.signal);
      if (!form.isConnected) return;
      acceptLogin(result);
    } catch (error) {
      feedback.textContent = error.message;
    } finally {
      button.disabled = false;
      button.innerHTML = `Sign in ${icon('arrow')}`;
    }
  });
  enhanceView();
}

const passwordRule = 'At least 8 characters, with a letter and a number.';

function passwordToggle(form, input) {
  form.querySelectorAll('[data-visibility]').forEach(button => button.addEventListener('click', () => {
    const target = form.elements[button.dataset.visibility] ?? input;
    const show = target.type === 'password';
    target.type = show ? 'text' : 'password';
    button.setAttribute('aria-pressed', show);
    button.setAttribute('aria-label', show ? 'Hide password' : 'Show password');
  }));
}

function signup() {
  setView(`${publicNav()}<main id="main" class="public-wrap login-layout" tabindex="-1">
    <section class="login-story reveal"><a class="quiet-link" href="#login">${icon('arrow', 'back-icon')} Back to sign in</a>
      <h1 data-text-reveal>Join<br><em>ShifaCare.</em></h1><p>Create a patient account to book and manage your clinic visits with Shifu.</p>
      <button type="button" class="login-art" data-open-shifu data-shifu-track aria-label="Start a chat with Shifu">${mascot('greeting')}</button>
    </section>
    <section class="login-panel reveal" aria-labelledby="signup-title">
      <h2 id="signup-title">Create your account</h2>
      <form id="signup-form" class="auth-form" novalidate>
        <label>Full name <input name="full_name" autocomplete="name" placeholder="e.g. Sara Khan" maxlength="60" required aria-describedby="err-full_name"></label>
        <small class="field-error" id="err-full_name" data-error-for="full_name"></small>
        <label>Email <input name="email" type="email" autocomplete="email" placeholder="you@example.com" maxlength="254" required aria-describedby="err-email"></label>
        <small class="field-error" id="err-email" data-error-for="email"></small>
        <label for="signup-password">Password</label>
        <div class="password-field"><input id="signup-password" name="password" type="password" autocomplete="new-password" placeholder="Create a password" maxlength="128" required aria-describedby="password-hint err-password">
          <button class="icon-button" type="button" aria-label="Show password" aria-pressed="false" data-visibility="password">${icon('eye')}</button></div>
        <small class="field-hint" id="password-hint">${passwordRule}</small>
        <small class="field-error" id="err-password" data-error-for="password"></small>
        <label for="signup-confirm">Confirm password</label>
        <div class="password-field"><input id="signup-confirm" name="confirm_password" type="password" autocomplete="new-password" placeholder="Repeat your password" maxlength="128" required aria-describedby="err-confirm_password">
          <button class="icon-button" type="button" aria-label="Show password" aria-pressed="false" data-visibility="confirm_password">${icon('eye')}</button></div>
        <small class="field-error" id="err-confirm_password" data-error-for="confirm_password"></small>
        <p class="form-feedback" role="alert"></p>
        <button type="submit" class="button dark submit-login">Create account ${icon('arrow')}</button>
        <p class="auth-switch">Already have an account? <a href="#login">Sign in</a></p>
      </form>
    </section></main>`);
  window.scrollTo(0, 0);
  const form = document.querySelector('#signup-form');
  passwordToggle(form);
  const feedback = form.querySelector('[role="alert"]');
  const showErrors = (fields = {}) => {
    form.querySelectorAll('[data-error-for]').forEach(el => {
      const message = fields[el.dataset.errorFor] || '';
      el.textContent = message;
      form.elements[el.dataset.errorFor]?.setAttribute('aria-invalid', message ? 'true' : 'false');
    });
  };
  function localCheck(values) {
    const fields = {};
    if (values.full_name.trim().length < 2) fields.full_name = 'Please enter your full name.';
    if (!/^[^\s@]+@[^\s@]+\.[^\s@]{2,}$/.test(values.email.trim())) fields.email = 'Please enter a valid email address.';
    if (values.password.length < 8 || !/[A-Za-z]/.test(values.password) || !/\d/.test(values.password)) fields.password = passwordRule;
    if (values.confirm_password !== values.password) fields.confirm_password = 'Passwords do not match.';
    return fields;
  }
  form.addEventListener('submit', async event => {
    event.preventDefault();
    const values = Object.fromEntries(new FormData(form));
    const problems = localCheck(values);
    showErrors(problems);
    feedback.textContent = '';
    if (Object.keys(problems).length) {
      form.elements[Object.keys(problems)[0]].focus();
      return;
    }
    const button = form.querySelector('[type="submit"]');
    button.disabled = true;
    button.textContent = 'Creating account…';
    try {
      const result = await clinic.signup({
        full_name: values.full_name.trim(), email: values.email.trim(),
        password: values.password, confirm_password: values.confirm_password,
      }, viewInteractions.signal);
      if (!form.isConnected) return;
      notify(`Welcome to ShifaCare, ${result.user.first_name}!`);
      acceptLogin(result);
    } catch (error) {
      if (!form.isConnected) return;
      showErrors(error.fields ?? {});
      feedback.textContent = error.fields ? '' : error.message;
      const first = error.fields && Object.keys(error.fields)[0];
      if (first && form.elements[first]) form.elements[first].focus();
    } finally {
      if (form.isConnected) {
        button.disabled = false;
        button.innerHTML = `Create account ${icon('arrow')}`;
      }
    }
  });
  enhanceView();
}

function signOut(expired = false) {
  if (!expired && hasSession()) clinic.logout().catch(() => {}); // revoke this token on the server
  setSession();
  user = null;
  reopenChat = false;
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
    if (route === 'signup') { signup(); return; }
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
    enhanceView({ chatIsOpen: target === 'assistant' });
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
