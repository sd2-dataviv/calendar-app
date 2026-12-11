# My Calendar

A full-stack calendar web app for personal and professional scheduling. It has its own interface, REST API, database, authentication and reminder engine.

**Phase 1 (MVP)** includes:
- Authentication.
- A dashboard.
- Day, week, month and year calendar views.
- Events, with categories, attendees and reminders.
- Tasks.
- In-app and browser notifications.
- Search.
- Settings.

**Phase 2** adds:
- Recurring events (RFC 5545 rules), with "this event / this and following / all events" editing and deleting.
- Drag-and-drop moving and resizing.
- Conflict warnings.
- E-mail notifications (opt-in per user).
- iCalendar (.ics) import and export.
- Advanced search with filters, and multi-select filters on the Events page.

| Layer | Technology |
| --- | --- |
| Frontend | Next.js 16 (App Router) · React 19 · TypeScript · Tailwind CSS 4 · shadcn/ui · FullCalendar 6 · TanStack Query · react-hook-form + zod · Luxon |
| Backend | FastAPI · SQLAlchemy 2 · Alembic · Pydantic 2 |
| Database | PostgreSQL 17 |
| Auth | JWT access tokens + rotating refresh tokens (httpOnly cookie) · Argon2 password hashing |
| Background jobs | Celery worker + Celery beat · Redis |
| Deployment | Docker / docker-compose |

---

## Quick start

Prerequisite: Docker Desktop (or Docker Engine with the Compose plugin).

```bash
cp .env.example .env          # then set JWT_SECRET to a long random string
docker compose up --build
```

| URL | What |
| --- | --- |
| http://localhost:3000 | Web app (register an account to start) |
| http://localhost:8000/docs | Swagger UI (click **Authorize** and paste an `access_token`) |
| http://localhost:8000/redoc | ReDoc API reference |
| http://localhost:8025 | Mailpit: every e-mail the app sends in development lands here |
| `localhost:5433` | PostgreSQL (user/password `calendar`) for local tools |

`docker compose up` starts seven services: `db`, `redis`, `backend`, `worker`, `beat`, `mailpit` and `frontend`. The backend runs `alembic upgrade head` on start. The backend and frontend source folders are bind-mounted, so code changes reload automatically. The Celery `worker` and `beat` don't reload: run `docker compose restart worker beat` after changing task or reminder code.

### Running the tests

```bash
# Backend: API, authorization, recurrence, reminder, ICS, e-mail, search and timezone tests
# (separate calendar_test database)
docker compose exec backend pytest

# Frontend: unit and component tests, lint, type-check and production build
cd frontend
npm install
npm test
npm run lint
npm run build
```

The frontend commands can also run inside the container: `docker compose exec frontend npm test`.

---

## Architecture

```
Browser ── Next.js (React, FullCalendar) ──HTTPS/REST──▶ FastAPI ──▶ PostgreSQL
                    ▲                                       │
                    │ poll /notifications every 30 s       │ enqueue
                    │                                      ▼
                    └──────── notifications ◀── Celery worker ◀── Celery beat (every 30 s) via Redis
```

1. The user signs in. The API returns a 15-minute access token in the response body and sets a 7-day refresh token as an httpOnly cookie scoped to `/api/v1/auth`.
2. The frontend keeps the access token in memory only. When a request gets a 401, it refreshes once and retries. Concurrent refreshes share one request.
3. Every query is scoped to the authenticated owner. A resource that belongs to another user returns `404`.
4. Celery beat runs `dispatch_due_reminders` every 30 seconds. It turns due reminders into notification rows.
5. The frontend polls for unread notifications. It shows a toast and, if permission was granted, a native browser notification.

### Repository layout

```
backend/
  app/
    api/v1/        routers: auth, users, calendars (+ categories), events, tasks, notifications, misc (health, dashboard, search)
    core/          settings, security (Argon2, JWT), error envelope, rate limiting
    db/            declarative base, engine/session
    models/        SQLAlchemy models (users, user_preferences, refresh_tokens, calendars, event_categories,
                   events, event_attendees, tasks, reminders, notifications)
    schemas/       Pydantic request/response models
    repositories/  ownership-scoped queries
    services/      business logic (auth, events, tasks, reminders, dashboard, search, seeding)
    workers/       Celery app + beat schedule, reminder dispatch task
  alembic/         migrations (0001 = initial schema)
  tests/           pytest suite
frontend/
  app/             routes: /login, /register, /dashboard (overview), /dashboard/{calendar,events,tasks,notifications,settings}
  components/      layout (Sidebar, Header, SearchCommand) · calendar (CalendarView, CalendarToolbar, MiniCalendar)
                   events (EventModal, EventDetails, EventListItem) · tasks (TaskList, TaskDialog) · common · settings · ui (shadcn)
  hooks/           useAuth, React Query hooks, notification poller, event-modal context
  lib/             API client, date/time-zone utilities
  services/        typed API calls
  types/           shared TypeScript types
  tests/           vitest suite
docker/postgres/   init script that creates the test database
```

The spec's `MonthView`, `WeekView`, `DayView` and `YearView` are FullCalendar view configurations inside `CalendarView`: `dayGridMonth`, `timeGridWeek`, `timeGridDay` and `multiMonthYear`.

---

## Key design decisions

### Time zones
- All timestamps are stored as `timestamptz` in UTC.
- Each event also stores its IANA time zone, for example `Asia/Kolkata`.
- The user's preferred zone is detected at registration and can be changed in Settings. All views render in that zone. FullCalendar uses its Luxon plugin for this.
- The API rejects datetimes that have no UTC offset.

### All-day events
- All-day events are stored as *floating dates*: UTC midnights with an exclusive end. The UI sends and reads them as plain dates, so a holiday on 1 May stays on 1 May in every time zone.
- Their reminders are measured from local midnight in the event's zone.
- New all-day events get no reminder by default.

### Reminders
- Saving an event syncs its `reminders` rows (minutes before start).
- If only the reminder list changes, existing rows and their "already sent" state are kept.
- If the start time moves, all reminders are rebuilt.
- If a reminder's lead time has already passed but the event hasn't started, the reminder fires immediately.
- If the event has already started, its reminders never fire.
- A task with a due date gets a single reminder at the due time. The reminder is removed when the task is completed.
- Dispatch uses `SELECT … FOR UPDATE SKIP LOCKED` inside one transaction. It is idempotent and safe to run on several workers.

### Recurring events
- A series is one row (the *master*) with an RRULE, expanded in the event's own time zone, so "09:00 every Monday" stays at 09:00 across DST changes.
- Supported rule parts: `FREQ` (daily, weekly, monthly, yearly), `INTERVAL`, `COUNT` or `UNTIL`, `BYDAY`, `BYMONTHDAY`, `BYMONTH`, `BYSETPOS`, `WKST`. Rules are validated and normalized (`UNTIL` is always stored in UTC). `COUNT` is capped at 1000.
- Each occurrence is generated when a range is listed. It has a stable `occurrence_id` (`<series id>:<original start in UTC>`).
- **This event** creates an *override* row (`recurring_event_id` + `original_start_at`). Deleting one occurrence adds it to the master's `exdates`.
- **This and following** ends the old series just before the occurrence (`UNTIL`) and starts a new series there. If the rule is unchanged, a `COUNT` is split between the two.
- **All events** edits the master. When editing from an occurrence, the UI applies the same time shift to the series. Changing the series' timing or rule discards its overrides and deleted occurrences, because they no longer line up.
- A series' reminder rows *roll*. After firing for one occurrence, a row is re-armed for the next one. Deleted occurrences are skipped, and edited occurrences carry their own reminders.

### Conflicts
- `GET /events/conflicts` lists timed, non-cancelled events (including recurring occurrences) that overlap a window.
- The event form warns as you edit times, and the calendar shows a toast after a drag.
- Conflicts are advisory: saving is never blocked.

### E-mail
- E-mail is on when `SMTP_HOST` is set. Each user opts in under **Settings → E-mail notifications**.
- After the dispatcher commits a batch of notifications, it queues one `send_notification_email` task per notification. The task retries with backoff on SMTP errors.
- Sending is idempotent through `notifications.emailed_at`.

### iCalendar import and export
- **Export** (one calendar or all) writes:
  - an RRULE, EXDATE and RECURRENCE-ID for each series and its overrides;
  - VTIMEZONE blocks;
  - VALARMs, attendees, categories and status.
- **Import** accepts:
  - IANA or Windows time zone names, UTC, floating and date-only values;
  - `DTEND` or `DURATION`;
  - cancelled RECURRENCE-IDs, which are imported as deleted occurrences.
- Events are matched on UID, so re-importing a file updates the events it created. An event with an unsupported rule (for example, hourly) is imported as its first occurrence, and the import result explains why.
- Files are limited to 5 MB and 5000 events.

### Refresh tokens
- Refresh tokens are opaque. Only their SHA-256 hash is stored.
- A token is rotated each time it is used.
- Reusing a rotated token more than 30 seconds later looks like theft, so it revokes every session for that user. Within 30 seconds it is treated as a multi-tab race and simply rejected.
- Changing the password signs out all other sessions.

### Errors and pagination
- Every error uses the same shape: `{"error": {"code", "message", "details"}}`. Validation errors list `{field, message}` pairs in `details`.
- List endpoints for tasks and notifications return `{items, total, limit, offset}`.

### Rate limiting
- Login and register are limited per IP to 10 requests per minute by default.
- The limiter is in-process. Swap it for a Redis-backed one when running several API instances.

---

## API overview (`/api/v1`)

| Method | Endpoint | Purpose |
| --- | --- | --- |
| POST | `/auth/register` · `/auth/login` · `/auth/refresh` · `/auth/logout` | Authentication |
| GET / PATCH | `/users/me` | Current user / update profile |
| GET / PUT | `/users/me/preferences` | Time zone, week start, default view, time format, default reminder, theme |
| POST | `/users/me/password` | Change password |
| GET / POST · PATCH / DELETE | `/calendars` · `/calendars/{id}` | Calendars (personal / professional). The default calendar can't be deleted. |
| GET / POST · PATCH / DELETE | `/categories` · `/categories/{id}` | Event categories and colors |
| GET | `/events?start=&end=[&type=][&calendar_id=…][&category_id=…][&status=…]` | Event instances overlapping a window (max 400 days), recurring series expanded. List filters can repeat. |
| POST · GET / PUT / DELETE | `/events` · `/events/{id}` | Event CRUD for a single event, a whole series or an edited occurrence. The body includes `reminders`, `attendees` and `rrule`. |
| PUT / DELETE | `/events/{id}/occurrences/{key}?scope=this\|following` | Edit or delete one occurrence of a series, or it and all later ones. `key` is the original start in UTC, `YYYYMMDDTHHMMSSZ`. |
| GET | `/events/conflicts?start=&end=[&exclude=…]` | Timed events overlapping a window |
| GET | `/calendars/export.ics` · `/calendars/{id}/export.ics` | iCalendar export (all calendars or one) |
| POST | `/calendars/{id}/import` | iCalendar import (multipart `file`). Returns `{created, updated, skipped, errors}`. |
| GET | `/tasks?status=&priority=&due_before=&due_after=&limit=&offset=` | Paginated tasks |
| POST · GET / PUT / PATCH / DELETE | `/tasks` · `/tasks/{id}` | Task CRUD |
| GET · POST | `/notifications` · `/notifications/unread-count` · `/notifications/{id}/read` · `/notifications/read-all` | Notifications |
| GET | `/search?q=&start=&end=&calendar_id=&category_id=&event_status=&task_status=&priority=&attendee=&types=&limit=&offset=` | Search events and tasks. Needs a term or a filter. With both `start` and `end`, recurring events are expanded into matching occurrences. |
| GET | `/meta` | Server capabilities, e.g. `{"email_enabled": true}` |
| GET | `/dashboard/summary` | Today's and upcoming events, overdue and due-today tasks, unread count |
| GET | `/health` | Liveness and database check |

The full request and response schemas are listed at `/docs`.

---

## Configuration

All settings come from `.env`. See [.env.example](.env.example).

| Variable | Default | Notes |
| --- | --- | --- |
| `DATABASE_URL` | `postgresql+psycopg://calendar:calendar@db:5432/calendar` | Used by the backend, worker and beat |
| `TEST_DATABASE_URL` | `…/calendar_test` | Used by pytest; the schema is recreated on each run |
| `REDIS_URL` | `redis://redis:6379/0` | Celery broker |
| `JWT_SECRET` | none | **Must** be changed for any real deployment |
| `ACCESS_TOKEN_TTL_MINUTES` / `REFRESH_TOKEN_TTL_DAYS` | `15` / `7` | |
| `COOKIE_SECURE` | `false` | Set to `true` behind HTTPS |
| `CORS_ORIGINS` | `http://localhost:3000` | Comma-separated |
| `REMINDER_POLL_SECONDS` | `30` | Beat schedule interval |
| `SMTP_HOST` / `SMTP_PORT` | `mailpit` / `1025` in `.env.example` | Empty `SMTP_HOST` turns e-mail off |
| `SMTP_USER` / `SMTP_PASSWORD` | empty | Login is skipped when `SMTP_USER` is empty |
| `SMTP_FROM` | `My Calendar <no-reply@…>` | Sender address |
| `SMTP_STARTTLS` / `SMTP_SSL` | `false` / `false` | Use one of them with a real provider (port 587 / 465) |
| `APP_URL` | `http://localhost:3000` | Base for links inside e-mails |
| `NEXT_PUBLIC_API_URL` | `http://localhost:8000/api/v1` | Inlined into the frontend at build time |

### Database migrations

```bash
docker compose exec backend alembic revision --autogenerate -m "describe change"
docker compose exec backend alembic upgrade head
```

---

## Production notes (Milestone 7, not yet done)

Both Dockerfiles have a `prod` target:
- Backend: gunicorn with uvicorn workers, running as a non-root user.
- Frontend: Next.js standalone server, running as a non-root user.

Before going live:
- Put both services behind a TLS-terminating reverse proxy (Caddy, Nginx or Traefik).
- Set `COOKIE_SECURE=true`.
- Set a strong `JWT_SECRET`.
- Set the real `CORS_ORIGINS`.
- Rebuild the frontend with the public `NEXT_PUBLIC_API_URL` build argument.

Still to do:
- Serving the frontend and API from one site, or configuring the refresh cookie's domain.
- Automated PostgreSQL backups.
- Log aggregation and monitoring.
- A Redis-backed rate limiter.
- A real SMTP provider in place of Mailpit (set the `SMTP_*` variables).

---

## Roadmap

- **Phase 2:** done (see the top of this file).
- **Phase 3:**
  - Scheduling assistant.
  - Analytics.
  - Calendar sharing and permissions.
  - Offline support, PWA and sync.
  - Advanced notification preferences.
