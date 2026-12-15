import { chatbot } from './api.js';
import { alternatives, esc, icon, problem, proposalCard, skeleton } from './ui.js';
import { mascot, mountMascots, setMascotState } from './shifu.js';

const prompts = ['Book an appointment', 'Reschedule my appointment', 'Show my appointments', 'Find an available dentist', 'Cancel my appointment'];

function messageView(message, pendingId) {
  const fromUser = message.role === 'user';
  const payload = message.payload;
  const emergency = payload?.kind === 'emergency';
  const time = message.created_at ? new Intl.DateTimeFormat('en-PK', {
    timeZone: 'Asia/Karachi', hour: 'numeric', minute: '2-digit',
  }).format(new Date(message.created_at)) : '';
  const proposal = payload?.proposal;
  const current = proposal && proposal.status === 'PENDING' && proposal.id !== pendingId
    ? { ...proposal, status: 'SUPERSEDED' } : proposal;
  return `<article class="chat-message ${fromUser ? 'from-user' : 'from-assistant'} ${emergency ? 'emergency' : ''}">
    <div class="message-meta"><span>${fromUser ? 'You' : emergency ? `${icon('alert')} Urgent message` : 'Shifu'}</span>${time ? `<time datetime="${esc(message.created_at)}">${esc(time)}</time>` : ''}</div>
    <div class="message-text">${esc(message.content)}</div>
    ${current ? proposalCard(current) : ''}${alternatives(payload)}
  </article>`;
}

export function mountChat(container, { signal, onChanged, onPayload, onState, compact = false, mascotElement }) {
  const messageId = compact ? 'shifu-message' : 'message';
  const conversationHeading = `<header class="chat-head"><span class="feature-icon">${icon('chat')}</span>
    <div><h2>Conversation</h2><p>Appointment booking and changes</p></div></header>`;
  container.innerHTML = `<div class="chat-layout${compact ? ' compact-chat' : ''}">
    ${compact ? '' : `
    <aside class="panel assistant-aside">
      <div class="assistant-portrait">${mascot('greeting')}</div>
      <h2>Shifu</h2><p>Manage clinic appointments in your own words.</p>
      <div class="assistant-suggestions"><h3>Try asking</h3>${prompts.map(prompt =>
        `<button type="button" data-prompt="${prompt}">${icon('chat')}${prompt}${icon('diagonal')}</button>`).join('')}</div>
    </aside>`}
    <section class="panel conversation" aria-label="Shifu conversation">
      ${compact ? '' : conversationHeading}
      <div class="chat-log" role="log" aria-label="Messages" aria-live="polite" tabindex="0">${skeleton()}</div>
      <p class="chat-progress" role="status" hidden></p>
      <div class="chat-error" hidden></div>
      <form class="chat-form"><label class="sr-only" for="${messageId}">Message to Shifu</label>
        <input id="${messageId}" name="message" required maxlength="1000" autocomplete="off" placeholder="Ask about an appointment…">
        <button type="submit" class="button primary" aria-label="Send message">${icon('send')}</button></form>
    </section>
  </div>`;
  const log = container.querySelector('.chat-log');
  const robot = mascotElement ?? container.querySelector('.mascot');
  if (!mascotElement) mountMascots(container, { signal });
  const form = container.querySelector('.chat-form');
  const input = form.elements.message;
  const progress = container.querySelector('.chat-progress');
  const feedback = container.querySelector('.chat-error');
  const suggestions = container.querySelector('.assistant-suggestions');
  let messages = [];
  let pendingId = null;
  let sending = false;
  let retry = '';
  let loaded = false;
  let sessionLoad = 0;

  function assistantState(state) {
    setMascotState(robot, state);
    if (suggestions) suggestions.hidden = state === 'emergency';
    onState?.(state);
  }

  function paint(scroll = true) {
    log.innerHTML = messages.length ? messages.map(message => messageView(message, pendingId)).join('')
      : `<div class="chat-empty"><strong>How can I help with your next visit?</strong>${compact ? '' : '<p>Write a message or choose a suggested prompt.</p>'}</div>`;
    if (scroll) log.scrollTop = log.scrollHeight;
  }

  function displayError(error, action) {
    feedback.innerHTML = problem(error, action);
    feedback.hidden = false;
    assistantState('error');
  }

  async function load() {
    const id = ++sessionLoad;
    try {
      const data = await chatbot.history(signal);
      if (signal.aborted || id !== sessionLoad) return;
      messages = data.messages;
      pendingId = data.pending_proposal?.id ?? null;
      const last = messages.at(-1);
      if (last?.payload?.kind === 'emergency') assistantState('emergency');
      else if (pendingId) assistantState('awaiting-confirmation');
      else if (last?.payload?.kind === 'result') assistantState('success');
      else if (robot.dataset.state === 'awaiting-confirmation') assistantState('idle');
      loaded = true;
      paint();
    } catch (error) {
      if (signal.aborted || id !== sessionLoad) return;
      if (!loaded) paint();
      displayError(error, 'chat-load');
    }
  }

  async function send(value) {
    if (sending || !value.trim()) return;
    ++sessionLoad;
    sending = true;
    container.setAttribute('data-chat-busy', '');
    retry = value.trim();
    feedback.hidden = true;
    input.value = '';
    messages.push({ role: 'user', content: retry, created_at: new Date().toISOString() });
    paint();
    form.querySelector('button').disabled = true;
    assistantState('thinking');
    progress.hidden = false;
    progress.textContent = 'Reading your request…';
    let failed;
    // Events are played back in order, and each progress line stays on screen for a moment:
    // database checks finish in milliseconds, so "Checking Dr. Nadia's availability…" would
    // otherwise flash by before anyone can read it.
    let playback = Promise.resolve();
    const hold = text => new Promise(done => setTimeout(done, /check|finding|saving|looking/i.test(text) ? 900 : 300));
    try {
      await chatbot.send(retry, incoming => {
        playback = playback.then(() => {
          if (signal.aborted) return null;
          handle(incoming);
          return incoming.type === 'status' ? hold(incoming.text) : null;
        });
      }, signal);
      await playback;
    } catch (error) {
      if (!signal.aborted) failed = error;
    } finally {
      await playback.catch(() => {});
      sending = false;
      container.removeAttribute('data-chat-busy');
      if (!signal.aborted) {
        form.querySelector('button').disabled = false;
        progress.hidden = true;
        if (failed) displayError(failed, 'chat-retry');
        await load();
      }
    }

    function handle(event) {
      if (event.type === 'status') {
        progress.textContent = event.text;
        assistantState(/check|availab|schedule/i.test(event.text) ? 'checking' : 'thinking');
      }
      if (event.type === 'message') {
        const { message } = event;
        const kind = message.payload?.kind;
        messages.push(message);
        if (kind === 'proposal') pendingId = message.payload.proposal.id;
        assistantState(kind === 'emergency' ? 'emergency' : kind === 'error' ? 'error'
          : kind === 'result' ? 'success' : kind === 'proposal' ? 'awaiting-confirmation' : 'idle');
        if (kind === 'error') failed = new Error(message.content);
        if (!failed && kind !== 'emergency') onPayload?.(message.payload);
        paint();
      }
      if (event.type === 'appointments_changed') onChanged?.();
      if (event.type === 'error') failed = new Error(event.text);
    }
  }

  form.addEventListener('submit', event => { event.preventDefault(); send(input.value); });
  input.addEventListener('focus', () => {
    if (!sending && !['emergency', 'awaiting-confirmation'].includes(robot.dataset.state)) assistantState('listening');
  });
  input.addEventListener('blur', () => {
    if (robot.dataset.state === 'listening') assistantState('idle');
  });
  container.addEventListener('click', event => {
    const prompt = event.target.closest('[data-prompt]');
    const action = event.target.closest('[data-action]')?.dataset.action;
    if (prompt && !sending) {
      input.value = prompt.dataset.prompt;
      input.focus();
    }
    if (action === 'chat-retry') send(retry);
    if (action === 'chat-load') { feedback.hidden = true; load(); }
  });
  load();
  return {
    refresh() { if (!sending) { feedback.hidden = true; return load(); } },
    busy: () => sending,
  };
}
