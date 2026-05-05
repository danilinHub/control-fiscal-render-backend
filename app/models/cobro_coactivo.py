from __future__ import annotations

from decimal import Decimal
from typing import TYPE_CHECKING

from sqlalchemy import BigInteger, Date, ForeignKey, Numeric, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base


class CobroCoactivo(Base):
    __tablename__ = "cobros_coactivos"

    proceso_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("procesos.id"),
        primary_key=True,
    )
    numero_proceso: Mapped[str | None] = mapped_column(String(100), nullable=True)
    fecha_mandamiento_pago: Mapped[object | None] = mapped_column(Date, nullable=True)
    fecha_notificacion: Mapped[object | None] = mapped_column(Date, nullable=True)
    fecha_excepciones: Mapped[object | None] = mapped_column(Date, nullable=True)
    fecha_resolucion: Mapped[object | None] = mapped_column(Date, nullable=True)
    valor_total: Mapped[Decimal | None] = mapped_column(Numeric(18, 2), nullable=True)
    valor_recaudado: Mapped[Decimal | None] = mapped_column(Numeric(18, 2), nullable=True)
    estado: Mapped[str | None] = mapped_column(String(100), nullable=True)

    proceso: Mapped["Proceso"] = relationship(back_populates="cobro_coactivo")


if TYPE_CHECKING:
    from app.models.process import Proceso
