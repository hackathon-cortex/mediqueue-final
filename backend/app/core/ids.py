"""Human-readable sequential ID generator backed by PostgreSQL sequences."""

from sqlalchemy import Integer, String, text
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base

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


class IdSequenceCounter(Base):
    """Fallback counter table used only when running tests on non-PostgreSQL dialects."""

    __tablename__ = "id_sequence_counters"

    prefix: Mapped[str] = mapped_column(String(16), primary_key=True)
    current_value: Mapped[int] = mapped_column(Integer, nullable=False, default=0)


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
