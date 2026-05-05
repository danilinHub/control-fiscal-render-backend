from __future__ import annotations

from typing import TYPE_CHECKING

from sqlalchemy import BigInteger, Boolean, Date, ForeignKey, String, text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base


class PrfOrdinario(Base):
    __tablename__ = "prf_ordinarios"

    proceso_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("procesos.id"),
        primary_key=True,
    )
    numero_indagacion_preliminar: Mapped[str | None] = mapped_column(String(100), nullable=True)
    fecha_auto_apertura: Mapped[object | None] = mapped_column(Date, nullable=True)
    fecha_notificacion: Mapped[object | None] = mapped_column(Date, nullable=True)
    fecha_imputacion: Mapped[object | None] = mapped_column(Date, nullable=True)
    fecha_pruebas: Mapped[object | None] = mapped_column(Date, nullable=True)
    fecha_descargos: Mapped[object | None] = mapped_column(Date, nullable=True)
    fecha_alegatos: Mapped[object | None] = mapped_column(Date, nullable=True)
    fecha_recursos: Mapped[object | None] = mapped_column(Date, nullable=True)
    fecha_decision: Mapped[object | None] = mapped_column(Date, nullable=True)
    traslado_coactiva: Mapped[bool] = mapped_column(
        Boolean,
        default=False,
        server_default=text("0"),
    )

    proceso: Mapped["Proceso"] = relationship(back_populates="prf_ordinario")


if TYPE_CHECKING:
    from app.models.process import Proceso
