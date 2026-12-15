import { mountChat } from './chat.js';
import { mascot, mountMascots } from './shifu.js';
import { icon, notify } from './ui.js';

export function mountShifuPopup(app, { user, signal, startDemo }) {
  const launcher = document.createElement('button');
  launcher.type = 'button';
  launcher.className = 'shifu-launcher';
  launcher.setAttribute('data-open-shifu', '');
  launcher.setAttribute('aria-label', 'Chat with Shifu');
  launcher.innerHTML = `${mascot('idle', 'launcher-mascot')}<span>Chat with Shifu</span>`;

  const popup = document.createElement('dialog');
  popup.className = 'shifu-dialog';
  popup.id = 'shifu-popup';
  popup.setAttribute('aria-labelledby', 'shifu-popup-title');
  app.append(launcher, popup);

  app.querySelectorAll('[data-open-shifu]').forEach(button => {
    button.setAttribute('aria-haspopup', 'dialog');
    button.setAttribute('aria-controls', 'shifu-popup');
  });

  let conversation;
  let innerController;
  let opener;
  const patient = user?.role === 'patient';

  function open(trigger) {
    if (popup.open) return;
    opener = trigger ?? launcher;
    if (conversation) {
      popup.showModal();
      conversation.refresh();
      return;
    }
    innerController = new AbortController();
    const innerSignal = innerController.signal;
    popup.innerHTML = `<header class="shifu-popup-head">
      <div class="shifu-popup-face">${mascot('greeting')}</div>
      <div><h2 id="shifu-popup-title">Shifu</h2><p>Appointment assistant</p></div>
      <button type="button" class="icon-button" data-close-shifu aria-label="Close Shifu chat" autofocus>${icon('close')}</button>
    </header>
    <p class="shifu-welcome" data-shifu-welcome>Heyyy there! I’m Shifu.</p>
    ${patient ? '<div data-popup-chat></div>' : `<div class="shifu-guest">
      <p>${user ? 'I help patients book and manage their visits. Sign in with a patient account to chat.'
        : 'I can help you find a time, move a visit, or check your appointments. Sign in to start.'}</p>
      <div class="actions">
        ${user ? '' : `<a class="button primary" href="#login" data-shifu-signin>Sign in ${icon('arrow')}</a>
          <button type="button" class="button secondary" data-popup-demo>Try patient demo</button>`}
      </div><p class="form-feedback" role="alert" data-demo-error></p>
    </div>`}`;
    popup.showModal();
    mountMascots(popup, { signal: innerSignal });
    if (patient) {
      const welcome = popup.querySelector('[data-shifu-welcome]');
      conversation = mountChat(popup.querySelector('[data-popup-chat]'), {
        signal: innerSignal,
        compact: true,
        mascotElement: popup.querySelector('.mascot'),
        onChanged: () => {
          notify('Appointment change saved.');
          app.dispatchEvent(new Event('clinic-popup-updated'));
        },
        onPayload: payload => {
          if (['proposal', 'discarded'].includes(payload?.kind)) app.dispatchEvent(new Event('clinic-popup-updated'));
        },
        onState: state => {
          welcome.hidden = state === 'emergency';
        },
      });
    }
    popup.querySelector('[data-close-shifu]').onclick = dismiss;
    popup.querySelector('[data-shifu-signin]')?.addEventListener('click', () => popup.close());
    const demo = popup.querySelector('[data-popup-demo]');
    demo?.addEventListener('click', async () => {
      demo.disabled = true;
      demo.textContent = 'Opening patient demo…';
      try {
        await startDemo('bilal', { reopenChat: true, signal: innerSignal });
      } catch (error) {
        if (innerSignal.aborted) return;
        popup.querySelector('[data-demo-error]').textContent = error.message;
        demo.textContent = 'Try patient demo';
        demo.disabled = false;
      }
    });
  }

  function dismiss() {
    if (!patient) innerController?.abort();
    popup.close();
  }

  popup.addEventListener('cancel', event => {
    event.preventDefault();
    dismiss();
  }, { signal });

  popup.addEventListener('close', () => {
    if (!patient) {
      innerController?.abort();
      popup.replaceChildren();
    }
    if (opener?.isConnected) opener.focus({ preventScroll: true });
  }, { signal });

  app.addEventListener('click', event => {
    const trigger = event.target.closest('[data-open-shifu]');
    if (trigger) open(trigger);
  }, { signal });

  app.addEventListener('clinic-patient-refresh', () => conversation?.refresh(), { signal });
  signal.addEventListener('abort', () => {
    innerController?.abort();
    if (popup.open) popup.close();
  }, { once: true });
  return { open };
}
