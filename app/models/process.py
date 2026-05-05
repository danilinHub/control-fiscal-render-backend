from __future__ import annotations

from datetime import date, datetime
from typing import TYPE_CHECKING

from sqlalchemy import BigInteger, Date, DateTime, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy import text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base


class Proceso(Base):
    __tablename__ = "procesos"
    __table_args__ = (
        UniqueConstraint(
            "tipo_proceso_id",
            "numero_expediente",
            name="uq_procesos_tipo_expediente",
        ),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    tipo_proceso_id: Mapped[int] = mapped_column(ForeignKey("tipos_proceso.id"), index=True)
    estado_proceso_id: Mapped[int | None] = mapped_column(
        ForeignKey("estados_proceso.id"),
        nullable=True,
        index=True,
    )
    numero_expediente: Mapped[str] = mapped_column(String(100), index=True)
    numero_expediente_relacionado: Mapped[str | None] = mapped_column(String(100), nullable=True)
    entidad_afectada_id: Mapped[int | None] = mapped_column(
        ForeignKey("entidades_afectadas.id"),
        nullable=True,
        index=True,
    )
    fecha_hecho: Mapped[date | None] = mapped_column(Date, nullable=True)
    fecha_inicio: Mapped[date | None] = mapped_column(Date, nullable=True)
    fecha_caducidad: Mapped[date | None] = mapped_column(Date, nullable=True, index=True)
    fecha_prescripcion: Mapped[date | None] = mapped_column(Date, nullable=True, index=True)
    responsable_id: Mapped[int | None] = mapped_column(
        ForeignKey("usuarios.id"),
        nullable=True,
        index=True,
    )
    observaciones: Mapped[str | None] = mapped_column(Text, nullable=True)
    eliminado: Mapped[bool] = mapped_column(default=False, server_default=text("0"), index=True)
    eliminado_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    created_at: Mapped[datetime | None] = mapped_column(
        DateTime, nullable=True, server_default=text("CURRENT_TIMESTAMP")
    )
    updated_at: Mapped[datetime | None] = mapped_column(
        DateTime,
        nullable=True,
        server_default=text("CURRENT_TIMESTAMP"),
        onupdate=datetime.now,
    )

    tipo_proceso: Mapped["TipoProceso"] = relationship(back_populates="procesos")
    estado_proceso: Mapped["EstadoProceso | None"] = relationship(back_populates="procesos")
    entidad_afectada: Mapped["EntidadAfectada | None"] = relationship(back_populates="procesos")
    responsable: Mapped["Usuario | None"] = relationship(back_populates="procesos_responsables")
    hallazgo: Mapped["Hallazgo | None"] = relationship(
        back_populates="proceso",
        uselist=False,
        cascade="all, delete-orphan",
    )
    indagacion_preliminar: Mapped["IndagacionPreliminar | None"] = relationship(
        back_populates="proceso",
        uselist=False,
        cascade="all, delete-orphan",
    )
    prf_ordinario: Mapped["PrfOrdinario | None"] = relationship(
        back_populates="proceso",
        uselist=False,
        cascade="all, delete-orphan",
    )
    prf_verbal: Mapped["PrfVerbal | None"] = relationship(
        back_populates="proceso",
        uselist=False,
        cascade="all, delete-orphan",
    )
    cobro_coactivo: Mapped["CobroCoactivo | None"] = relationship(
        back_populates="proceso",
        uselist=False,
        cascade="all, delete-orphan",
    )
    pasf: Mapped["Pasf | None"] = relationship(
        back_populates="proceso",
        uselist=False,
        cascade="all, delete-orphan",
    )
    etapas: Mapped[list["EtapaProceso"]] = relationship(
        back_populates="proceso",
        cascade="all, delete-orphan",
    )
    observaciones_rel: Mapped[list["Observacion"]] = relationship(
        back_populates="proceso",
        cascade="all, delete-orphan",
    )
    relaciones_salientes: Mapped[list["ProcesoRelacion"]] = relationship(
        "ProcesoRelacion",
        foreign_keys="ProcesoRelacion.proceso_id",
        back_populates="proceso",
        cascade="all, delete-orphan",
    )
    relaciones_entrantes: Mapped[list["ProcesoRelacion"]] = relationship(
        "ProcesoRelacion",
        foreign_keys="ProcesoRelacion.proceso_relacionado_id",
        back_populates="proceso_relacionado",
        cascade="all, delete-orphan",
    )


class EtapaProceso(Base):
    __tablename__ = "etapas_proceso"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    proceso_id: Mapped[int] = mapped_column(ForeignKey("procesos.id"), index=True)
    nombre_etapa: Mapped[str | None] = mapped_column(String(150), nullable=True)
    fecha_inicio: Mapped[date | None] = mapped_column(Date, nullable=True, index=True)
    fecha_limite: Mapped[date | None] = mapped_column(Date, nullable=True, index=True)
    fecha_cierre: Mapped[date | None] = mapped_column(Date, nullable=True, index=True)
    estado: Mapped[str | None] = mapped_column(
        String(50),
        nullable=True,
        default="PENDIENTE",
        server_default=text("'PENDIENTE'"),
        index=True,
    )
    dias_duracion: Mapped[int | None] = mapped_column(Integer, nullable=True)
    observaciones: Mapped[str | None] = mapped_column(Text, nullable=True)

    proceso: Mapped["Proceso"] = relationship(back_populates="etapas")
    observaciones_rel: Mapped[list["Observacion"]] = relationship(back_populates="etapa_proceso")


class ProcesoRelacion(Base):
    __tablename__ = "proceso_relaciones"
    __table_args__ = (
        UniqueConstraint(
            "proceso_id",
            "proceso_relacionado_id",
            "tipo_relacion",
            name="uq_proceso_relaciones_unica",
        ),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    proceso_id: Mapped[int] = mapped_column(ForeignKey("procesos.id"), index=True)
    proceso_relacionado_id: Mapped[int] = mapped_column(ForeignKey("procesos.id"), index=True)
    tipo_relacion: Mapped[str] = mapped_column(String(50), nullable=False, index=True)
    observaciones: Mapped[str | None] = mapped_column(Text, nullable=True)
    usuario_id: Mapped[int | None] = mapped_column(ForeignKey("usuarios.id"), nullable=True, index=True)
    created_at: Mapped[datetime | None] = mapped_column(
        DateTime, nullable=True, server_default=text("CURRENT_TIMESTAMP")
    )
    updated_at: Mapped[datetime | None] = mapped_column(
        DateTime,
        nullable=True,
        server_default=text("CURRENT_TIMESTAMP"),
        onupdate=datetime.now,
    )

    proceso: Mapped["Proceso"] = relationship(
        "Proceso",
        foreign_keys=[proceso_id],
        back_populates="relaciones_salientes",
    )
    proceso_relacionado: Mapped["Proceso"] = relationship(
        "Proceso",
        foreign_keys=[proceso_relacionado_id],
        back_populates="relaciones_entrantes",
    )
    usuario: Mapped["Usuario | None"] = relationship("Usuario")


if TYPE_CHECKING:
    from app.models.audit import Observacion
    from app.models.catalogs import EntidadAfectada, EstadoProceso, TipoProceso, Usuario
    from app.models.cobro_coactivo import CobroCoactivo
    from app.models.hallazgo import Hallazgo
    from app.models.indagacion_preliminar import IndagacionPreliminar
    from app.models.pasf import Pasf
    from app.models.prf_ordinario import PrfOrdinario
    from app.models.prf_verbal import PrfVerbal
