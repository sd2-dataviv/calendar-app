from fastapi import APIRouter

from app.api.v1 import auth, calendars, events, misc, notifications, planning, tasks, users

api_router = APIRouter()
api_router.include_router(misc.router)
api_router.include_router(auth.router)
api_router.include_router(users.router)
api_router.include_router(calendars.router)
api_router.include_router(events.router)
api_router.include_router(tasks.router)
api_router.include_router(notifications.router)
api_router.include_router(planning.router)
