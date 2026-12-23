import logging
from datetime import datetime, timezone
from decimal import Decimal

from sqlalchemy import Numeric, String, create_engine, event
from sqlalchemy.orm import DeclarativeBase, sessionmaker
from sqlalchemy.types import TypeDecorator

from .config import DATABASE_URL

is_sqlite = DATABASE_URL.startswith("sqlite")
engine = create_engine(
    DATABASE_URL, pool_pre_ping=True,
    connect_args={"check_same_thread": False, "timeout": 60} if is_sqlite else {},
)
if is_sqlite:
    @event.listens_for(engine, "connect")
    def _pragma(conn, _):
        for p in ("journal_mode=WAL", "synchronous=NORMAL", "foreign_keys=ON", "cache_size=-64000"):
            conn.execute(f"PRAGMA {p}")

SessionLocal = sessionmaker(engine, expire_on_commit=False)


class Base(DeclarativeBase):
    pass


class Money(TypeDecorator):
    """Exact decimal. NUMERIC on PostgreSQL, TEXT on SQLite (SQLite would otherwise store a float)."""
    impl = Numeric(20, 6)
    cache_ok = True

    def load_dialect_impl(self, dialect):
        return dialect.type_descriptor(String(40) if dialect.name == "sqlite" else Numeric(20, 6))

    def process_bind_param(self, value, dialect):
        if value is None:
            return None
        value = value if isinstance(value, Decimal) else Decimal(str(value))
        return str(value) if dialect.name == "sqlite" else value

    def process_result_value(self, value, dialect):
        return None if value is None else Decimal(str(value))


def utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def get_db():
    with SessionLocal() as db:
        yield db


def init_db():
    from . import models  # noqa: F401
    Base.metadata.create_all(engine)
    if added := add_missing_columns(engine, Base.metadata):
        logging.getLogger("trademind.db").warning("database upgraded: %s", ", ".join(added))


def add_missing_columns(eng, meta) -> list[str]:
    """Additive upgrade for a database made by an older version. Never drops, renames or retypes anything."""
    from sqlalchemy import inspect, text
    insp, added = inspect(eng), []
    with eng.begin() as cx:
        for t in meta.sorted_tables:
            if not insp.has_table(t.name):
                continue
            have = {c["name"] for c in insp.get_columns(t.name)}
            for c in t.columns:
                if c.name in have:
                    continue
                dflt = c.default.arg if c.default is not None and c.default.is_scalar else None
                if not c.nullable and dflt is None:
                    raise RuntimeError(f"Database upgrade needs a manual step: {t.name}.{c.name} has no default")
                q = eng.dialect.identifier_preparer.quote
                sql = f"ALTER TABLE {q(t.name)} ADD COLUMN {q(c.name)} {c.type.compile(eng.dialect)}"
                if dflt is not None:
                    lit = ("true" if dflt else "false") if isinstance(dflt, bool) else str(dflt) if isinstance(dflt, int | float) else "'" + str(dflt).replace("'", "''") + "'"
                    sql += f" DEFAULT {lit}" + ("" if c.nullable else " NOT NULL")
                cx.execute(text(sql))
                added.append(f"{t.name}.{c.name}")
    return added


def upsert(db, model, rows: list[dict], keys: list[str]):
    """Insert-or-update in bulk on both supported databases."""
    if not rows:
        return
    from sqlalchemy.dialects import postgresql, sqlite
    ins = (sqlite if is_sqlite else postgresql).insert
    st = ins(model)
    cols = {c: st.excluded[c] for c in rows[0] if c not in keys}
    st = st.on_conflict_do_update(index_elements=keys, set_=cols) if cols else st.on_conflict_do_nothing()
    db.connection().execute(st, rows)          # one compiled statement, executemany
