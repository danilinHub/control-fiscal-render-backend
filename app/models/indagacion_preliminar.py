from __future__ import annotations

from typing import TYPE_CHECKING

from sqlalchemy import BigInteger, Date, ForeignKey
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base


class IndagacionPreliminar(Base):
    __tablename__ = "indagaciones_preliminares"

    proceso_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("procesos.id"),
        primary_key=True,
    )
    fecha_apertura_ip: Mapped[object | None] = mapped_column(Date, nullable=True)
    fecha_limite_decision_ip: Mapped[object | None] = mapped_column(Date, nullable=True)
    fecha_practica_pruebas: Mapped[object | None] = mapped_column(Date, nullable=True)
    fecha_decision: Mapped[object | None] = mapped_column(Date, nullable=True)

    proceso: Mapped["Proceso"] = relationship(back_populates="indagacion_preliminar")


if TYPE_CHECKING:
    from app.models.process import Proceso
