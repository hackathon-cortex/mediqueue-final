"""Human-readable sequential ID generator backed by PostgreSQL sequences and per-day counters."""

import asyncio
from datetime import date

from sqlalchemy import Date, Integer, String, bindparam, text
from sqlalchemy.exc import OperationalError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base, ist_today

SEQUENCE_PREFIXES: dict[str, str] = {
    "PAT": "seq_pat_id",
    "VIS": "seq_vis_id",
    "RX": "seq_rx_id",
    "LAB": "seq_lab_id",
    "RAD": "seq_rad_id",
    "ADM": "seq_adm_id",
    "BILL": "seq_bill_id",
    "INV": "seq_inv_id",
    "STF": "seq_stf_id",
}

DAILY_PREFIXES: set[str] = {"PAT", "REG", "TMP"}


class IdSequenceCounter(Base):
    """Fallback counter table used only when running tests on non-PostgreSQL dialects."""

    __tablename__ = "id_sequence_counters"

    prefix: Mapped[str] = mapped_column(String(16), primary_key=True)
    current_value: Mapped[int] = mapped_column(Integer, nullable=False, default=0)


class DailyIdCounter(Base):
    """Per-day atomic counter table for PAT, REG, and TMP human-readable IDs."""

    __tablename__ = "daily_id_counters"

    prefix: Mapped[str] = mapped_column(String(16), primary_key=True)
    counter_date: Mapped[date] = mapped_column(Date, primary_key=True)
    current_value: Mapped[int] = mapped_column(Integer, nullable=False, default=0)


_DAILY_UPSERT_SQL = text(
    "INSERT INTO daily_id_counters (prefix, counter_date, current_value) "
    "VALUES (:prefix, :counter_date, 1) "
    "ON CONFLICT (prefix, counter_date) DO UPDATE "
    "SET current_value = daily_id_counters.current_value + 1 "
    "RETURNING current_value"
).bindparams(
    bindparam("prefix", type_=String(16)),
    bindparam("counter_date", type_=Date),
)


async def next_business_id(db: AsyncSession, prefix: str) -> str:
    """Generate the next sequential human-readable ID such as PAT-000001."""
    if prefix not in SEQUENCE_PREFIXES:
        raise ValueError(f"Unsupported ID prefix: {prefix}")

    seq_name = SEQUENCE_PREFIXES[prefix]
    dialect_name = db.bind.dialect.name if db.bind is not None else "postgresql"

    if dialect_name == "postgresql":
        await db.execute(text(f"CREATE SEQUENCE IF NOT EXISTS {seq_name} START WITH 1 INCREMENT BY 1"))
        result = await db.execute(text(f"SELECT nextval('{seq_name}')"))
        num = int(result.scalar_one())
    else:
        row = await db.get(IdSequenceCounter, prefix)
        if row is None:
            row = IdSequenceCounter(prefix=prefix, current_value=1)
            db.add(row)
            await db.flush()
            num = 1
        else:
            row.current_value += 1
            await db.flush()
            num = row.current_value

    return f"{prefix}-{num:06d}"


async def next_daily_business_id(
    db: AsyncSession, prefix: str, *, for_date: date | None = None
) -> str:
    """Generate the next per-day sequential ID such as PAT-261217-0001."""
    if prefix not in DAILY_PREFIXES:
        raise ValueError(f"Unsupported daily ID prefix: {prefix}")

    target_date = for_date or ist_today()
    dialect_name = db.bind.dialect.name if db.bind is not None else "postgresql"
    max_attempts = 5 if dialect_name == "sqlite" else 1

    num: int | None = None
    for attempt in range(max_attempts):
        try:
            result = await db.execute(
                _DAILY_UPSERT_SQL,
                {"prefix": prefix, "counter_date": target_date},
            )
            num = int(result.scalar_one())
            break
        except OperationalError as exc:
            if (
                dialect_name != "sqlite"
                or "locked" not in str(exc).lower()
                or attempt == max_attempts - 1
            ):
                raise
            await asyncio.sleep(0.02 * (attempt + 1))

    assert num is not None
    return f"{prefix}-{target_date.strftime('%y%m%d')}-{num:04d}"
