# My Calendar

A full-stack calendar web app for personal and professional scheduling. It has its own interface, REST API, database, authentication and reminder engine.

**Version 1.0, Phase 1 (MVP)** includes:
- Authentication.
- A dashboard.
- Day, week, month and year calendar views.
- Events, with categories, attendees and reminders.
- Tasks.
- In-app and browser notifications.
- Search.
- Settings.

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
| `localhost:5433` | PostgreSQL (user/password `calendar`) for local tools |

`docker compose up` starts six services: `db`, `redis`, `backend`, `worker`, `beat` and `frontend`. The backend runs `alembic upgrade head` on start. The backend and frontend source folders are bind-mounted, so code changes reload automatically.

### Running the tests

```bash
# Backend: API, authorization, reminder and timezone tests (separate calendar_test database)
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
| GET | `/events?start=&end=[&type=][&calendar_id=][&category_id=]` | Events overlapping a window (max 400 days) |
| POST · GET / PUT / DELETE | `/events` · `/events/{id}` | Event CRUD. The body includes `reminders` and `attendees`. |
| GET | `/tasks?status=&priority=&due_before=&due_after=&limit=&offset=` | Paginated tasks |
| POST · GET / PUT / PATCH / DELETE | `/tasks` · `/tasks/{id}` | Task CRUD |
| GET · POST | `/notifications` · `/notifications/unread-count` · `/notifications/{id}/read` · `/notifications/read-all` | Notifications |
| GET | `/search?q=` | Search event titles, locations and descriptions, and task titles and descriptions |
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

---

## Roadmap

- **Phase 2:**
  - Recurring events (an `rrule` column is already reserved on `events`) with exceptions.
  - Drag-and-drop rescheduling.
  - Conflict detection.
  - Email notifications.
  - ICS import and export.
  - Advanced filtering.
- **Phase 3:**
  - Scheduling assistant.
  - Analytics.
  - Calendar sharing and permissions.
  - Offline support, PWA and sync.
  - Advanced notification preferences.
