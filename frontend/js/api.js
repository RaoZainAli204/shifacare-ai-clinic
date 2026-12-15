const configuredBase = document.querySelector('meta[name="clinic-api-base"]').content.trim();
const local = ['localhost', '127.0.0.1', '[::1]'].includes(location.hostname);
const base = (configuredBase || (local && location.port === '5173'
  ? `${location.protocol}//${location.hostname}:8000` : '')).replace(/\/$/, '');
const tokenKey = 'shifacare.session';
let token = sessionStorage.getItem(tokenKey) || '';

export function hasSession() { return Boolean(token); }

export function setSession(value = '') {
  token = value;
  if (value) sessionStorage.setItem(tokenKey, value);
  else sessionStorage.removeItem(tokenKey);
}

export class ApiError extends Error {
  constructor(message, status = 0, fields = null) {
    super(message);
    this.status = status;
    this.fields = fields; // per-field messages from the API, e.g. { email: '...' }
  }
}

async function request(path, { body, method = body === undefined ? 'GET' : 'POST', signal, auth = true, stream = false } = {}) {
  const session = token;
  const headers = { Accept: stream ? 'application/x-ndjson' : 'application/json' };
  if (auth && session) headers.Authorization = `Bearer ${session}`;
  if (body !== undefined) headers['Content-Type'] = 'application/json';
  let response;
  try {
    response = await fetch(`${base}/api${path}`, {
      method, headers, signal, cache: 'no-store', body: body === undefined ? undefined : JSON.stringify(body),
    });
  } catch (error) {
    if (signal?.aborted) throw signal.reason;
    throw new ApiError('The clinic server could not be reached. Check your connection and try again.');
  }
  if (response.ok && stream) return response;
  const result = await response.json().catch(() => null);
  if (response.ok && result !== null) return result;
  if (response.status === 401 && auth && session && token === session) {
    setSession();
    document.dispatchEvent(new Event('clinic-session-expired'));
  }
  const detail = result?.detail;
  const message = typeof detail === 'string' ? detail
    : Array.isArray(detail) ? detail.map(item => item.msg).join(' ') : null;
  throw new ApiError(message || (response.status === 403
    ? 'Your account does not have access to this feature.'
    : response.status === 429 ? 'Too many attempts. Please wait a minute and try again.'
    : 'The clinic server could not complete this request. Try again.'), response.status, result?.fields ?? null);
}

function query(path, values) {
  const entries = Object.entries(values).filter(([, value]) => value !== '' && value != null);
  return entries.length ? `${path}?${new URLSearchParams(entries)}` : path;
}

export const clinic = {
  config: () => request('/config', { auth: false }),
  login: (body, signal) => request('/auth/login', { body, signal, auth: false }),
  signup: (body, signal) => request('/auth/signup', { body, signal, auth: false }),
  logout: () => request('/auth/logout', { method: 'POST' }),
  me: () => request('/auth/me'),
};

export const appointments = {
  mine: signal => request('/appointments/mine', { signal }),
  pending: signal => request('/proposals/pending', { signal }),
  propose: body => request('/proposals', { body }),
  resolve: (id, action) => request(`/proposals/${id}/${action}`, { method: 'POST' }),
  doctor: signal => request('/doctor/appointments', { signal }),
};

export const availability = {
  forDoctor(id, date, signal) {
    if (!id || !/^\d{4}-\d{2}-\d{2}$/.test(date)) throw new ApiError('Choose a doctor and a date first.');
    return request(query(`/doctors/${id}/availability`, { date }), { signal });
  },
};

export const reception = {
  appointments: (filters, signal) => request(query('/admin/appointments', filters), { signal }),
  changes: signal => request('/admin/changes?limit=24', { signal }),
  cancel: id => request(`/admin/appointments/${id}/cancel`, { method: 'POST' }),
  reset: () => request('/admin/reset', { method: 'POST' }),
};

export const chatbot = {
  history: signal => request('/chat/history', { signal }),
  async send(message, onEvent, signal) {
    const response = await request('/chat', { body: { message }, signal, stream: true });
    if (!response.body || !response.headers.get('Content-Type')?.includes('application/x-ndjson')) {
      throw new ApiError('The assistant returned an unexpected response.');
    }
    const reader = response.body.pipeThrough(new TextDecoderStream()).getReader();
    let pending = '';
    let finished = false;
    function handle(line) {
      if (!line.trim()) return;
      const event = JSON.parse(line);
      if (event.type === 'done') finished = true;
      onEvent(event);
    }
    try {
      while (!finished) {
        const { value, done } = await reader.read();
        if (done) break;
        const lines = (pending + value).split('\n');
        pending = lines.pop();
        lines.forEach(handle);
      }
      if (!finished && pending) handle(pending);
      if (!finished) throw new ApiError('The assistant connection ended early. You can try again.');
    } finally {
      await reader.cancel().catch(() => {});
      reader.releaseLock();
    }
  },
};
