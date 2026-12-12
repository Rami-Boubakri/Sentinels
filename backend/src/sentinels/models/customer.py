from __future__ import annotations

from sqlalchemy import Boolean, Float, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from sentinels.db import Base


class Customer(Base):
    __tablename__ = "customers"

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    name: Mapped[str] = mapped_column(String(128), index=True)
    segment: Mapped[str] = mapped_column(String(16))  # GGEI (large corporate) | TPME (SME)
    sector: Mapped[str] = mapped_column(String(64), default="")
    region: Mapped[str] = mapped_column(String(64), default="")
    loan_size: Mapped[float] = mapped_column(Float)  # outstanding exposure, TND
    risk_stage: Mapped[int] = mapped_column(Integer, default=1)  # IFRS 9 stage 1..3
    provisioning_rate: Mapped[float] = mapped_column(Float, default=1.0)  # percent of exposure
    credit_limit: Mapped[float] = mapped_column(Float, default=0.0)
    collateral_value: Mapped[float] = mapped_column(Float, default=0.0)
    on_watchlist: Mapped[bool] = mapped_column(Boolean, default=False)
    recovery_status: Mapped[str] = mapped_column(String(32), default="none")
