# ShifaCare web portal

The public site and the patient, doctor, and reception workspaces use HTML, CSS, and ES modules. The FastAPI backend owns authentication, appointment rules, provider calls, and conversation history.

## Run locally

From the repository root, configure a development PostgreSQL database using the variables in `backend/.env.example`. Set `DATABASE_URL` and `JWT_SECRET` in `backend/.env`. Supply `AI_API_KEY` or `GROQ_API_KEY` there to enable natural-language booking.

In the backend terminal:

```powershell
Set-Location backend
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

In a second terminal, from the repository root:

```powershell
python -m http.server 5173 --bind 127.0.0.1 --directory frontend
```

Open [the local portal](http://127.0.0.1:5173/). The sign-in page lists the original demo accounts with the shared demo password. **Reset demo data** restores the clinic seed appointments and clears demo chat history, so use it with a disposable or designated demo database.

The frontend uses same-origin `/api` by default when deployed. The local preview on port 5173 talks to FastAPI on port 8000. For a separately hosted frontend and backend, set the `clinic-api-base` meta value in `index.html` to the API origin and allow the frontend origin in the backend's `CORS_ORIGINS`.

## Files

| File | Purpose |
| --- | --- |
| `index.html` | Static entry point, API origin configuration, dialog, and status region |
| `styles.css` | Public and dashboard design tokens, responsive layouts, and reduced-motion rules |
| `assets/mark.svg` | Original clinic mark and favicon |
| `js/app.js` | Public views, login, session restoration, and role routing |
| `js/dashboard.js` | Patient appointment actions, doctor availability, and reception filters and changes |
| `js/chat.js` | Conversation UI, suggested prompts, progress, retry, and mascot state |
| `js/api.js` | Bearer-token requests, appointment and availability adapters, NDJSON chat transport |
| `js/ui.js` | Shared icon paths, mascot, dialogs, status labels, and appointment cards |

## API integration

| Feature | FastAPI routes |
| --- | --- |
| Clinic clock and doctors | `GET /api/config` |
| Session and identity | `POST /api/auth/login`, `GET /api/auth/me` |
| Patient visits and pending requests | `GET /api/appointments/mine`, `GET /api/proposals/pending` |
| Structured booking actions | `POST /api/proposals`, `POST /api/proposals/{id}/confirm`, `POST /api/proposals/{id}/discard` |
| Doctor dashboard and availability | `GET /api/doctor/appointments`, `GET /api/doctors/{id}/availability?date=YYYY-MM-DD` |
| Reception | `GET /api/admin/appointments`, `GET /api/admin/changes`, `POST /api/admin/appointments/{id}/cancel`, `POST /api/admin/reset` |
| Assistant | `POST /api/chat` with `{message}` and an NDJSON response, `GET /api/chat/history` |

The browser stores the demo bearer token for the current tab session and revalidates its identity with the backend after reload. The same backend issues proposals for structured forms and chat. The UI renders the API's availability, alternatives, and confirmation status. Reception refetches when the window regains focus and at 20-second intervals while visible.

The chat adapter handles `status`, `message`, `appointments_changed`, `error`, and `done` events. The backend persists chat history and interprets follow-ups. The browser also lets patients book and manage appointments through structured forms when the AI provider is unavailable.

## Design and motion

`minimalist-ui.md` informs the public pages' warm paper, Georgia display headings, slim dividers, and split hero. `dashboard-ui.md` informs the navy sidebar, cool gray workspace, white panels, compact filters, and blue, green, and amber controls. Both use system fonts. The linked robot references informed an original, compact SVG character with an opaque visor, mint expressions, and a floating silhouette.

The web app uses inline line icons and CSS transitions. The mascot responds to greetings, hover, input focus, backend progress, success, error, and emergency replies. Emergency replies use a neutral face and hide booking suggestions. Reduced-motion settings keep content visible and suppress animation.

## Integration follow-up

- Verify open-ended follow-ups against the team's configured provider in the target environment. The local browser can verify live emergency, confirmation, and provider-error paths with a disposable database.
- Use explicit dates with doctor availability. The current backend returns HTTP 500 for a blank date. The availability adapter validates the date before making a request.
- Review concurrent additions under `frontend/` when integrating the branch. The feature files live under that directory, so the FastAPI sources require no frontend patch.
