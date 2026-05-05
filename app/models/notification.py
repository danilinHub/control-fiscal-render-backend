from __future__ import annotations

from datetime import date, datetime
from typing import TYPE_CHECKING

from sqlalchemy import BigInteger, Date, DateTime, ForeignKey, Integer, String, Text, UniqueConstraint, text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base


class ReglaNotificacion(Base):
    __tablename__ = "reglas_notificacion"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    tipo_proceso_id: Mapped[int | None] = mapped_column(nullable=True, index=True)
    nombre_etapa: Mapped[str | None] = mapped_column(String(120), nullable=True)
    dias_antes: Mapped[int | None] = mapped_column(Integer, nullable=True)
    dias_despues: Mapped[int | None] = mapped_column(Integer, nullable=True)
    evento: Mapped[str | None] = mapped_column(String(50), nullable=True)
    activa: Mapped[bool] = mapped_column(default=True, server_default=text("1"))


class NotificacionEmail(Base):
    __tablename__ = "notificaciones_email"
    __table_args__ = (
        UniqueConstraint(
            "proceso_id",
            "etapa_proceso_id",
            "regla_notificacion_id",
            "fecha_referencia",
            name="uq_notificacion_unica",
        ),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    proceso_id: Mapped[int] = mapped_column(
        ForeignKey("procesos.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    etapa_proceso_id: Mapped[int | None] = mapped_column(
        ForeignKey("etapas_proceso.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    destinatario: Mapped[str | None] = mapped_column(String(255), nullable=True)
    asunto: Mapped[str | None] = mapped_column(String(255), nullable=True)
    cuerpo: Mapped[str | None] = mapped_column(Text, nullable=True)
    estado: Mapped[str | None] = mapped_column(
        String(30),
        nullable=True,
        default="PENDIENTE",
        server_default=text("'PENDIENTE'"),
    )
    fecha_programada: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    fecha_envio: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    error_envio: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime | None] = mapped_column(
        DateTime, nullable=True, server_default=text("CURRENT_TIMESTAMP")
    )
    regla_notificacion_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    fecha_referencia: Mapped[date | None] = mapped_column(Date, nullable=True)

    proceso: Mapped["Proceso | None"] = relationship("Proceso")
    etapa_proceso: Mapped["EtapaProceso | None"] = relationship("EtapaProceso")


class ConfiguracionNotificacionEmail(Base):
    __tablename__ = "configuracion_notificaciones_email"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    correo_principal: Mapped[str | None] = mapped_column(String(255), nullable=True)
    correos_adicionales: Mapped[str | None] = mapped_column(Text, nullable=True)
    auto_envio_activo: Mapped[bool] = mapped_column(default=False, server_default=text("0"))
    auto_envio_dias_anticipacion: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=3,
        server_default=text("3"),
    )
    auto_envio_intervalo_minutos: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=15,
        server_default=text("15"),
    )
    ultimo_auto_envio_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    ultimo_auto_envio_ok: Mapped[bool | None] = mapped_column(nullable=True)
    ultimo_auto_envio_mensaje: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime | None] = mapped_column(
        DateTime, nullable=True, server_default=text("CURRENT_TIMESTAMP")
    )
    updated_at: Mapped[datetime | None] = mapped_column(
        DateTime, nullable=True, server_default=text("CURRENT_TIMESTAMP")
    )
    updated_by_user_id: Mapped[int | None] = mapped_column(
        ForeignKey("usuarios.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )

    updated_by: Mapped["Usuario | None"] = relationship("Usuario")


if TYPE_CHECKING:
    from app.models.catalogs import Usuario
    from app.models.process import EtapaProceso, Proceso
