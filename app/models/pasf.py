from __future__ import annotations

from decimal import Decimal
from typing import TYPE_CHECKING

from sqlalchemy import BigInteger, Date, ForeignKey, Numeric, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base


class Pasf(Base):
    __tablename__ = "pasf"

    proceso_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("procesos.id"),
        primary_key=True,
    )
    fecha_apertura: Mapped[object | None] = mapped_column(Date, nullable=True)
    fecha_pruebas: Mapped[object | None] = mapped_column(Date, nullable=True)
    fecha_alegatos: Mapped[object | None] = mapped_column(Date, nullable=True)
    fecha_decision: Mapped[object | None] = mapped_column(Date, nullable=True)
    tipo_sancion: Mapped[str | None] = mapped_column(String(100), nullable=True)
    cuantia: Mapped[Decimal | None] = mapped_column(Numeric(18, 2), nullable=True)

    proceso: Mapped["Proceso"] = relationship(back_populates="pasf")


if TYPE_CHECKING:
    from app.models.process import Proceso
