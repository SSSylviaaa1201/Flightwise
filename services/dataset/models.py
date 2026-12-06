from datetime import datetime
from sqlalchemy import String, Integer, Float, Boolean, Date, DateTime, JSON, Index, ForeignKey, Text
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column
from platform_core.db import database, now

engine, Session = database('dataset')
class Base(DeclarativeBase): pass
class Dataset(Base):
    __tablename__ = 'datasets'
    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    owner_id: Mapped[str] = mapped_column(String(36), index=True)
    name: Mapped[str] = mapped_column(String(255))
    path: Mapped[str] = mapped_column(Text)
    sha256: Mapped[str] = mapped_column(String(64))
    size: Mapped[int] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String(20), default='queued', index=True)
    processed_rows: Mapped[int] = mapped_column(Integer, default=0)
    estimated_rows: Mapped[int] = mapped_column(Integer, default=0)
    quality: Mapped[dict] = mapped_column(JSON, default=dict)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)
    heartbeat: Mapped[datetime] = mapped_column(DateTime, default=now)

class FlightSearch(Base):
    """A quote snapshot, kept separate from the historical spreadsheet tables."""
    __tablename__ = 'flight_searches'
    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    owner_id: Mapped[str] = mapped_column(String(36), index=True)
    provider: Mapped[str] = mapped_column(String(30))
    source_type: Mapped[str] = mapped_column(String(20))
    requests: Mapped[list] = mapped_column(JSON)
    groups: Mapped[list] = mapped_column(JSON)
    notes: Mapped[list] = mapped_column(JSON)
    sha256: Mapped[str] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)

class Flight(Base):
    __tablename__ = 'flights'
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    dataset_id: Mapped[str] = mapped_column(String(36), ForeignKey('datasets.id'))
    source_row: Mapped[int] = mapped_column(Integer)
    origin: Mapped[str] = mapped_column(String(80))
    destination: Mapped[str] = mapped_column(String(80))
    airline: Mapped[str] = mapped_column(String(80))
    flight_number: Mapped[str] = mapped_column(String(40))
    aircraft: Mapped[str] = mapped_column(String(80))
    origin_airport: Mapped[str] = mapped_column(String(120))
    destination_airport: Mapped[str] = mapped_column(String(120))
    origin_province: Mapped[str | None] = mapped_column(String(80))
    destination_province: Mapped[str | None] = mapped_column(String(80))
    origin_lat: Mapped[float | None] = mapped_column(Float(53))
    origin_lon: Mapped[float | None] = mapped_column(Float(53))
    destination_lat: Mapped[float | None] = mapped_column(Float(53))
    destination_lon: Mapped[float | None] = mapped_column(Float(53))
    distance_km: Mapped[float | None] = mapped_column(Float(53))
    ontime: Mapped[float | None] = mapped_column(Float(53))
    delay_minutes: Mapped[float | None] = mapped_column(Float(53))
    departure_minute: Mapped[int | None] = mapped_column(Integer)
    arrival_minute: Mapped[int | None] = mapped_column(Integer)
    flight_date: Mapped[datetime | None] = mapped_column(Date)
    raw_date: Mapped[str] = mapped_column(String(80))
    price_cents: Mapped[int | None] = mapped_column(Integer)
    people_raw: Mapped[int | None] = mapped_column(Integer)
    schedule: Mapped[str] = mapped_column(String(7))
    flags: Mapped[int] = mapped_column(Integer, default=0)
    candidate_key: Mapped[str] = mapped_column(String(32))
    basic_valid: Mapped[bool] = mapped_column(Boolean, default=False)
    __table_args__ = (
        Index('ix_flight_route_date', 'dataset_id','origin','destination','flight_date'),
        Index('ix_flight_candidate', 'dataset_id','candidate_key'),
        Index('ix_flight_airline', 'dataset_id','airline'),
        Index('ix_flight_overview_airline','dataset_id','basic_valid','airline','origin','price_cents','ontime'),
        Index('ix_flight_overview_date','dataset_id','basic_valid','flight_date','price_cents','ontime'),
        Index('ix_flight_options','dataset_id','basic_valid','origin','destination','airline','flight_date'),
    )

Base.metadata.create_all(engine)
