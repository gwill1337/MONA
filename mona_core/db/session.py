from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker

from mona_core.config import settings
from mona_core.db.events import invalidate_histories

engine = create_engine(settings.postgres_url)
SessionLocal = sessionmaker(bind=engine)
event.listen(SessionLocal, "before_flush", invalidate_histories)
