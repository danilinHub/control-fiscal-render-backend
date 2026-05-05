from __future__ import annotations

from typing import TYPE_CHECKING

from sqlalchemy import BigInteger, Boolean, ForeignKey, String, text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base


class Hallazgo(Base):
    __tablename__ = "hallazgos"

    proceso_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("procesos.id"),
        primary_key=True,
    )
    numero_hallazgo: Mapped[str | None] = mapped_column(String(100), nullable=True, index=True)
    devolucion_a_auditor: Mapped[bool] = mapped_column(
        Boolean,
        default=False,
        server_default=text("0"),
    )
    archivo: Mapped[bool] = mapped_column(Boolean, default=False, server_default=text("0"))
    apertura_ip: Mapped[bool] = mapped_column(Boolean, default=False, server_default=text("0"))
    apertura_prf: Mapped[bool] = mapped_column(Boolean, default=False, server_default=text("0"))

    proceso: Mapped["Proceso"] = relationship(back_populates="hallazgo")


if TYPE_CHECKING:
    from app.models.process import Proceso
