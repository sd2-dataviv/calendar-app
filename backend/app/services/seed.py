from sqlalchemy.orm import Session

from app.models import Calendar, EventCategory, User
from app.models.enums import CalendarType

DEFAULT_CALENDARS = [
    ("Personal", "#10b981", CalendarType.personal, True),
    ("Work", "#4f46e5", CalendarType.professional, False),
]

DEFAULT_CATEGORIES = [
    ("Personal", "#10b981"),
    ("Work", "#4f46e5"),
    ("Meeting", "#f59e0b"),
    ("Holiday", "#ef4444"),
]


def seed_user_defaults(db: Session, user: User) -> None:
    for name, color, ctype, is_default in DEFAULT_CALENDARS:
        db.add(Calendar(user_id=user.id, name=name, color=color, type=ctype, is_default=is_default))
    for name, color in DEFAULT_CATEGORIES:
        db.add(EventCategory(user_id=user.id, name=name, color=color))
