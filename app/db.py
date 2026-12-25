import os
from datetime import UTC, datetime

from dotenv import load_dotenv
from sqlalchemy import JSON, BigInteger, String, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

load_dotenv()
URL = os.getenv("DATABASE_URL", "sqlite+aiosqlite:///recipes.db")
engine = create_async_engine(URL, pool_pre_ping=True)
Session = async_sessionmaker(engine, expire_on_commit=False)


class Base(DeclarativeBase):
    pass


class User(Base):
    __tablename__ = "users"
    id: Mapped[int] = mapped_column(primary_key=True)
    telegram_id: Mapped[int] = mapped_column(BigInteger, unique=True)
    name: Mapped[str]
    created_at: Mapped[datetime] = mapped_column(
        default=lambda: datetime.now(UTC).replace(tzinfo=None)
    )


class Recipe(Base):
    __tablename__ = "recipes"
    __table_args__ = (UniqueConstraint("owner", "source"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    owner: Mapped[int] = mapped_column(BigInteger, index=True)
    title: Mapped[str]
    collection: Mapped[str]
    minutes: Mapped[int]
    portions: Mapped[int]
    favorite: Mapped[bool] = mapped_column(default=False)
    source: Mapped[str | None] = mapped_column(String(2048))
    tile: Mapped[int | None]
    body: Mapped[dict] = mapped_column(
        JSON().with_variant(JSONB(), "postgresql"), deferred=True
    )


class Purchase(Base):
    __tablename__ = "purchases"
    __table_args__ = (UniqueConstraint("owner", "label"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    owner: Mapped[int] = mapped_column(BigInteger, index=True)
    label: Mapped[str]
    done: Mapped[bool] = mapped_column(default=False)
