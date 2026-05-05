from __future__ import annotations

from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import BigInteger, Boolean, DateTime, ForeignKey, String, Text, text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base


class Observacion(Base):
    __tablename__ = "observaciones"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    proceso_id: Mapped[int] = mapped_column(ForeignKey("procesos.id"), index=True)
    etapa_proceso_id: Mapped[int | None] = mapped_column(
        ForeignKey("etapas_proceso.id"),
        nullable=True,
        index=True,
    )
    modulo: Mapped[str | None] = mapped_column(String(100), nullable=True)
    comentario: Mapped[str] = mapped_column(Text)
    tipo: Mapped[str | None] = mapped_column(String(100), nullable=True)
    usuario_id: Mapped[int | None] = mapped_column(ForeignKey("usuarios.id"), nullable=True, index=True)
    importante: Mapped[bool] = mapped_column(Boolean, default=False, server_default=text("0"))
    fecha: Mapped[datetime | None] = mapped_column(
        DateTime, nullable=True, server_default=text("CURRENT_TIMESTAMP"), index=True
    )

    proceso: Mapped["Proceso"] = relationship(back_populates="observaciones_rel")
    etapa_proceso: Mapped["EtapaProceso | None"] = relationship(back_populates="observaciones_rel")
    usuario: Mapped["Usuario | None"] = relationship(back_populates="observaciones")


class HistorialCambio(Base):
    __tablename__ = "historial_cambios"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    tabla_afectada: Mapped[str | None] = mapped_column(String(100), nullable=True)
    registro_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True, index=True)
    campo: Mapped[str | None] = mapped_column(String(100), nullable=True)
    valor_anterior: Mapped[str | None] = mapped_column(Text, nullable=True)
    valor_nuevo: Mapped[str | None] = mapped_column(Text, nullable=True)
    usuario_id: Mapped[int | None] = mapped_column(ForeignKey("usuarios.id"), nullable=True, index=True)
    fecha: Mapped[datetime | None] = mapped_column(
        DateTime, nullable=True, server_default=text("CURRENT_TIMESTAMP"), index=True
    )

    usuario: Mapped["Usuario | None"] = relationship(back_populates="historial_cambios")


if TYPE_CHECKING:
    from app.models.catalogs import Usuario
    from app.models.process import EtapaProceso, Proceso
