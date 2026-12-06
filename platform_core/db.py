import os
from datetime import datetime, timezone
from sqlalchemy import create_engine, event, text
from sqlalchemy.orm import sessionmaker
from platform_core.config import RUNTIME

def now():
    return datetime.now(timezone.utc).replace(tzinfo=None)

def database(name):
    url = os.environ.get(f'{name.upper()}_DATABASE_URL', f'sqlite:///{RUNTIME / (name + ".db")}')
    engine = create_engine(url, pool_pre_ping=True, **({'connect_args': {'check_same_thread': False, 'timeout': 60}} if url.startswith('sqlite') else {'pool_size': 5, 'max_overflow': 5}))
    if url.startswith('sqlite'):
        @event.listens_for(engine, 'connect')
        def pragmas(conn, _):
            conn.execute('PRAGMA journal_mode=WAL')
            conn.execute('PRAGMA foreign_keys=ON')
    return engine, sessionmaker(engine, expire_on_commit=False)

def check_database(engine):
    with engine.connect() as conn:
        conn.execute(text('SELECT 1'))
    return {'status': 'ok'}
