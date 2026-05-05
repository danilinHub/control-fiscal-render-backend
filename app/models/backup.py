from __future__ import annotations

from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import BigInteger, DateTime, ForeignKey, Integer, Text, text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base


class ConfiguracionRespaldoBD(Base):
    __tablename__ = "configuracion_respaldos_bd"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    auto_respaldo_activo: Mapped[bool] = mapped_column(default=True, server_default=text("1"))
    intervalo_horas: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=24,
        server_default=text("24"),
    )
    retencion_archivos: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=14,
        server_default=text("14"),
    )
    ultimo_respaldo_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    ultimo_respaldo_ok: Mapped[bool | None] = mapped_column(nullable=True)
    ultimo_respaldo_mensaje: Mapped[str | None] = mapped_column(Text, nullable=True)
    ultimo_archivo_nombre: Mapped[str | None] = mapped_column(Text, nullable=True)
    ultimo_restore_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    ultimo_restore_ok: Mapped[bool | None] = mapped_column(nullable=True)
    ultimo_restore_mensaje: Mapped[str | None] = mapped_column(Text, nullable=True)
    ultimo_restore_archivo_nombre: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime | None] = mapped_column(
        DateTime,
        nullable=True,
        server_default=text("CURRENT_TIMESTAMP"),
    )
    updated_at: Mapped[datetime | None] = mapped_column(
        DateTime,
        nullable=True,
        server_default=text("CURRENT_TIMESTAMP"),
    )
    updated_by_user_id: Mapped[int | None] = mapped_column(
        ForeignKey("usuarios.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )

    updated_by: Mapped["Usuario | None"] = relationship("Usuario")


if TYPE_CHECKING:
    from app.models.catalogs import Usuario
