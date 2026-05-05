from __future__ import annotations

from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import BigInteger, DateTime, Integer, String, text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base


class TipoProceso(Base):
    __tablename__ = "tipos_proceso"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    codigo: Mapped[str] = mapped_column(String(50), unique=True, index=True)
    nombre: Mapped[str] = mapped_column(String(150))

    procesos: Mapped[list["Proceso"]] = relationship(back_populates="tipo_proceso")


class EstadoProceso(Base):
    __tablename__ = "estados_proceso"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    codigo: Mapped[str] = mapped_column(String(50), unique=True, index=True)
    nombre: Mapped[str] = mapped_column(String(150))

    procesos: Mapped[list["Proceso"]] = relationship(back_populates="estado_proceso")


class Usuario(Base):
    __tablename__ = "usuarios"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    nombre: Mapped[str] = mapped_column(String(150))
    email: Mapped[str] = mapped_column(String(150), unique=True, index=True)
    password_hash: Mapped[str | None] = mapped_column(String(255), nullable=True)
    rol: Mapped[str | None] = mapped_column(String(100), nullable=True)
    activo: Mapped[bool] = mapped_column(default=True, server_default=text("1"))
    failed_login_attempts: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default=text("0")
    )
    locked_until: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    last_failed_login_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    last_login_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    created_at: Mapped[datetime | None] = mapped_column(
        DateTime, nullable=True, server_default=text("CURRENT_TIMESTAMP")
    )

    procesos_responsables: Mapped[list["Proceso"]] = relationship(back_populates="responsable")
    observaciones: Mapped[list["Observacion"]] = relationship(back_populates="usuario")
    historial_cambios: Mapped[list["HistorialCambio"]] = relationship(back_populates="usuario")


class EntidadAfectada(Base):
    __tablename__ = "entidades_afectadas"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    nombre: Mapped[str] = mapped_column(String(255), unique=True, index=True)
    created_at: Mapped[datetime | None] = mapped_column(
        DateTime, nullable=True, server_default=text("CURRENT_TIMESTAMP")
    )
    activa: Mapped[bool] = mapped_column(default=True, server_default=text("1"), index=True)
    eliminado_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    merged_into_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    nit: Mapped[str | None] = mapped_column(String(50), nullable=True)
    dv: Mapped[str | None] = mapped_column(String(20), nullable=True)
    tipo_entidad: Mapped[str | None] = mapped_column(String(100), nullable=True)

    procesos: Mapped[list["Proceso"]] = relationship(back_populates="entidad_afectada")


if TYPE_CHECKING:
    from app.models.audit import HistorialCambio, Observacion
    from app.models.process import Proceso
