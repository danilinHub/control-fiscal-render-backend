from __future__ import annotations

from typing import TYPE_CHECKING

from sqlalchemy import BigInteger, Date, ForeignKey, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base


class PrfVerbal(Base):
    __tablename__ = "prf_verbales"

    proceso_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("procesos.id"),
        primary_key=True,
    )
    fecha_auto_apertura: Mapped[object | None] = mapped_column(Date, nullable=True)
    fecha_notificacion: Mapped[object | None] = mapped_column(Date, nullable=True)
    fecha_audiencia: Mapped[object | None] = mapped_column(Date, nullable=True)
    fecha_pruebas: Mapped[object | None] = mapped_column(Date, nullable=True)
    fecha_fallo: Mapped[object | None] = mapped_column(Date, nullable=True)
    resultado: Mapped[str | None] = mapped_column(String(100), nullable=True)

    proceso: Mapped["Proceso"] = relationship(back_populates="prf_verbal")


if TYPE_CHECKING:
    from app.models.process import Proceso
