import csv
from datetime import date
from io import StringIO

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from sqlalchemy.orm import Session

from app.api.deps.auth import get_current_user, require_permission
from app.db.session import get_db
from app.schemas.auth import AuthUserResponse
from app.schemas.processes import (
    HallazgoToIndagacionRequest,
    IndagacionToPrfRequest,
    ProcessActionResponse,
    ProcessCatalogResponse,
    ProcessCreateRequest,
    ProcessDetailResponse,
    ProcessDeleteResponse,
    ProcessListResponse,
    ProcessObservationCreateRequest,
    ProcessRelationCreateRequest,
    ProcessRelationUpdateRequest,
    ResponsableWorkloadResponse,
    ProcessStageCloseRequest,
    ProcessStageCreateRequest,
    ProcessStageUpdateRequest,
    ProcessStatusUpdateRequest,
    PrfToCobroRequest,
    ProcessUpdateRequest,
)
from app.services.processes import ProcessManagementService
from app.services.processes.report_exports import (
    REPORT_COLUMNS,
    build_process_report_pdf,
    build_process_report_xlsx,
)


router = APIRouter(prefix="/procesos", tags=["procesos"], dependencies=[Depends(get_current_user)])
service = ProcessManagementService()


def _process_report_filters(
    *,
    q: str | None,
    tipo_proceso: str | None,
    estado_proceso_id: int | None,
    responsable_id: int | None,
    entidad_id: int | None,
    fecha_campo: str | None,
    fecha_desde: date | None,
    fecha_hasta: date | None,
    scope: str | None,
) -> dict[str, str | int | date | None]:
    return {
        "q": q,
        "tipo_proceso": tipo_proceso,
        "estado_proceso_id": estado_proceso_id,
        "responsable_id": responsable_id,
        "entidad_id": entidad_id,
        "fecha_campo": fecha_campo,
        "fecha_desde": fecha_desde,
        "fecha_hasta": fecha_hasta,
        "scope": scope,
    }


def _report_filename(scope: str | None, extension: str, default_scope: str) -> str:
    normalized_scope = (scope or default_scope).strip().lower() or default_scope
    return f"reporte_procesos_{normalized_scope}.{extension}"


def _with_actor(payload, user_id: int):
    return payload.model_copy(update={"usuario_id": user_id})


def _raise_bad_request(exc: ValueError) -> None:
    raise HTTPException(status_code=400, detail=str(exc)) from exc


def _require_process_result(result: ProcessActionResponse | ProcessDeleteResponse | None):
    if result is None:
        raise HTTPException(status_code=404, detail="Proceso no encontrado.")
    return result


@router.get("/catalogos", response_model=ProcessCatalogResponse)
def get_process_catalogs(
    _: AuthUserResponse = Depends(require_permission("processes.view")),
    db: Session = Depends(get_db),
) -> ProcessCatalogResponse:
    return service.list_catalogs(db)


@router.get("/responsables/carga", response_model=ResponsableWorkloadResponse)
def get_responsable_workload(
    q: str | None = Query(default=None),
    tipo_proceso: str | None = Query(default=None),
    estado_proceso_id: int | None = Query(default=None),
    responsable_id: int | None = Query(default=None),
    entidad_id: int | None = Query(default=None),
    fecha_campo: str | None = Query(default=None),
    fecha_desde: date | None = Query(default=None),
    fecha_hasta: date | None = Query(default=None),
    scope: str | None = Query(default=None),
    _: AuthUserResponse = Depends(require_permission("processes.view")),
    db: Session = Depends(get_db),
) -> ResponsableWorkloadResponse:
    return service.list_responsable_workload(
        db,
        q=q,
        tipo_proceso=tipo_proceso,
        estado_proceso_id=estado_proceso_id,
        responsable_id=responsable_id,
        entidad_id=entidad_id,
        fecha_campo=fecha_campo,
        fecha_desde=fecha_desde,
        fecha_hasta=fecha_hasta,
        scope=scope,
    )


@router.get("", response_model=ProcessListResponse)
def list_processes(
    q: str | None = Query(default=None),
    tipo_proceso: str | None = Query(default=None),
    estado_proceso_id: int | None = Query(default=None),
    responsable_id: int | None = Query(default=None),
    entidad_id: int | None = Query(default=None),
    fecha_campo: str | None = Query(default=None),
    fecha_desde: date | None = Query(default=None),
    fecha_hasta: date | None = Query(default=None),
    scope: str | None = Query(default=None),
    page: int = Query(default=1, ge=1),
    limit: int = Query(default=100, ge=1, le=500),
    _: AuthUserResponse = Depends(require_permission("processes.view")),
    db: Session = Depends(get_db),
) -> ProcessListResponse:
    return service.list_processes(
        db,
        q=q,
        tipo_proceso=tipo_proceso,
        estado_proceso_id=estado_proceso_id,
        responsable_id=responsable_id,
        entidad_id=entidad_id,
        fecha_campo=fecha_campo,
        fecha_desde=fecha_desde,
        fecha_hasta=fecha_hasta,
        scope=scope,
        page=page,
        limit=limit,
    )


@router.get("/reportes/export.csv", response_class=Response)
def export_process_report(
    q: str | None = Query(default=None),
    tipo_proceso: str | None = Query(default=None),
    estado_proceso_id: int | None = Query(default=None),
    responsable_id: int | None = Query(default=None),
    entidad_id: int | None = Query(default=None),
    fecha_campo: str | None = Query(default=None),
    fecha_desde: date | None = Query(default=None),
    fecha_hasta: date | None = Query(default=None),
    scope: str | None = Query(default=None),
    _: AuthUserResponse = Depends(require_permission("processes.reports.export")),
    db: Session = Depends(get_db),
) -> Response:
    report_filters = _process_report_filters(
        q=q,
        tipo_proceso=tipo_proceso,
        estado_proceso_id=estado_proceso_id,
        responsable_id=responsable_id,
        entidad_id=entidad_id,
        fecha_campo=fecha_campo,
        fecha_desde=fecha_desde,
        fecha_hasta=fecha_hasta,
        scope=scope,
    )
    rows = service.build_report_rows(db, **report_filters)
    buffer = StringIO()
    writer = csv.DictWriter(
        buffer,
        fieldnames=[key for key, _ in REPORT_COLUMNS],
    )
    writer.writeheader()
    writer.writerows(rows)
    filename = _report_filename(scope, "csv", "todos")
    return Response(
        content=buffer.getvalue(),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.get("/reportes/export.xlsx", response_class=Response)
def export_process_report_excel(
    q: str | None = Query(default=None),
    tipo_proceso: str | None = Query(default=None),
    estado_proceso_id: int | None = Query(default=None),
    responsable_id: int | None = Query(default=None),
    entidad_id: int | None = Query(default=None),
    fecha_campo: str | None = Query(default=None),
    fecha_desde: date | None = Query(default=None),
    fecha_hasta: date | None = Query(default=None),
    scope: str | None = Query(default=None),
    _: AuthUserResponse = Depends(require_permission("processes.reports.export")),
    db: Session = Depends(get_db),
) -> Response:
    report_filters = _process_report_filters(
        q=q,
        tipo_proceso=tipo_proceso,
        estado_proceso_id=estado_proceso_id,
        responsable_id=responsable_id,
        entidad_id=entidad_id,
        fecha_campo=fecha_campo,
        fecha_desde=fecha_desde,
        fecha_hasta=fecha_hasta,
        scope=scope,
    )
    rows = service.build_report_rows(db, **report_filters)
    filters = service.build_report_filters_summary(db, **report_filters)
    content = build_process_report_xlsx(rows=rows, filters=filters, scope=scope)
    filename = _report_filename(scope, "xlsx", "actual")
    return Response(
        content=content,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.get("/reportes/export.pdf", response_class=Response)
def export_process_report_pdf_endpoint(
    q: str | None = Query(default=None),
    tipo_proceso: str | None = Query(default=None),
    estado_proceso_id: int | None = Query(default=None),
    responsable_id: int | None = Query(default=None),
    entidad_id: int | None = Query(default=None),
    fecha_campo: str | None = Query(default=None),
    fecha_desde: date | None = Query(default=None),
    fecha_hasta: date | None = Query(default=None),
    scope: str | None = Query(default=None),
    _: AuthUserResponse = Depends(require_permission("processes.reports.export")),
    db: Session = Depends(get_db),
) -> Response:
    report_filters = _process_report_filters(
        q=q,
        tipo_proceso=tipo_proceso,
        estado_proceso_id=estado_proceso_id,
        responsable_id=responsable_id,
        entidad_id=entidad_id,
        fecha_campo=fecha_campo,
        fecha_desde=fecha_desde,
        fecha_hasta=fecha_hasta,
        scope=scope,
    )
    rows = service.build_report_rows(db, **report_filters)
    filters = service.build_report_filters_summary(db, **report_filters)
    content = build_process_report_pdf(rows=rows, filters=filters, scope=scope)
    filename = _report_filename(scope, "pdf", "actual")
    return Response(
        content=content,
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.post("", response_model=ProcessActionResponse)
def create_process(
    payload: ProcessCreateRequest,
    current_user: AuthUserResponse = Depends(require_permission("processes.create")),
    db: Session = Depends(get_db),
) -> ProcessActionResponse:
    try:
        return service.create_process(db, _with_actor(payload, current_user.id))
    except ValueError as exc:
        _raise_bad_request(exc)


@router.get("/{process_id}", response_model=ProcessDetailResponse)
def get_process_detail(
    process_id: int,
    _: AuthUserResponse = Depends(require_permission("processes.view")),
    db: Session = Depends(get_db),
) -> ProcessDetailResponse:
    detail = service.get_process_detail(db, process_id)
    if detail is None:
        raise HTTPException(status_code=404, detail="Proceso no encontrado.")
    return detail


@router.put("/{process_id}", response_model=ProcessActionResponse)
def update_process(
    process_id: int,
    payload: ProcessUpdateRequest,
    current_user: AuthUserResponse = Depends(require_permission("processes.edit")),
    db: Session = Depends(get_db),
) -> ProcessActionResponse:
    try:
        result = service.update_process(db, process_id, _with_actor(payload, current_user.id))
    except ValueError as exc:
        _raise_bad_request(exc)

    return _require_process_result(result)


@router.post("/{process_id}/estado", response_model=ProcessActionResponse)
def update_process_status(
    process_id: int,
    payload: ProcessStatusUpdateRequest,
    current_user: AuthUserResponse = Depends(require_permission("processes.status.manage")),
    db: Session = Depends(get_db),
) -> ProcessActionResponse:
    try:
        result = service.update_process_status(db, process_id, _with_actor(payload, current_user.id))
    except ValueError as exc:
        _raise_bad_request(exc)

    return _require_process_result(result)


@router.post("/{process_id}/observaciones", response_model=ProcessActionResponse)
def add_process_observation(
    process_id: int,
    payload: ProcessObservationCreateRequest,
    current_user: AuthUserResponse = Depends(require_permission("processes.observations.manage")),
    db: Session = Depends(get_db),
) -> ProcessActionResponse:
    try:
        result = service.add_process_observation(db, process_id, _with_actor(payload, current_user.id))
    except ValueError as exc:
        _raise_bad_request(exc)

    return _require_process_result(result)


@router.post("/{process_id}/relaciones", response_model=ProcessActionResponse)
def create_process_relation(
    process_id: int,
    payload: ProcessRelationCreateRequest,
    current_user: AuthUserResponse = Depends(require_permission("processes.edit")),
    db: Session = Depends(get_db),
) -> ProcessActionResponse:
    try:
        result = service.add_process_relation(db, process_id, _with_actor(payload, current_user.id))
    except ValueError as exc:
        _raise_bad_request(exc)

    return _require_process_result(result)


@router.put("/{process_id}/relaciones/{relation_id}", response_model=ProcessActionResponse)
def update_process_relation(
    process_id: int,
    relation_id: int,
    payload: ProcessRelationUpdateRequest,
    current_user: AuthUserResponse = Depends(require_permission("processes.edit")),
    db: Session = Depends(get_db),
) -> ProcessActionResponse:
    try:
        result = service.update_process_relation(
            db,
            process_id,
            relation_id,
            _with_actor(payload, current_user.id),
        )
    except ValueError as exc:
        _raise_bad_request(exc)

    return _require_process_result(result)


@router.delete("/{process_id}/relaciones/{relation_id}", response_model=ProcessActionResponse)
def delete_process_relation(
    process_id: int,
    relation_id: int,
    current_user: AuthUserResponse = Depends(require_permission("processes.edit")),
    db: Session = Depends(get_db),
) -> ProcessActionResponse:
    try:
        result = service.delete_process_relation(
            db,
            process_id,
            relation_id,
            usuario_id=current_user.id,
        )
    except ValueError as exc:
        _raise_bad_request(exc)

    return _require_process_result(result)


@router.post("/{process_id}/etapas", response_model=ProcessActionResponse)
def create_process_stage(
    process_id: int,
    payload: ProcessStageCreateRequest,
    current_user: AuthUserResponse = Depends(require_permission("processes.stages.manage")),
    db: Session = Depends(get_db),
) -> ProcessActionResponse:
    try:
        result = service.add_process_stage(
            db,
            process_id,
            nombre_etapa=payload.nombre_etapa,
            fecha_inicio=payload.fecha_inicio,
            fecha_limite=payload.fecha_limite,
            estado=payload.estado,
            dias_duracion=payload.dias_duracion,
            observaciones=payload.observaciones,
            usuario_id=current_user.id,
        )
    except ValueError as exc:
        _raise_bad_request(exc)

    return _require_process_result(result)


@router.put("/{process_id}/etapas/{stage_id}", response_model=ProcessActionResponse)
def update_process_stage(
    process_id: int,
    stage_id: int,
    payload: ProcessStageUpdateRequest,
    current_user: AuthUserResponse = Depends(require_permission("processes.stages.manage")),
    db: Session = Depends(get_db),
) -> ProcessActionResponse:
    try:
        result = service.update_process_stage(
            db,
            process_id,
            stage_id,
            nombre_etapa=payload.nombre_etapa,
            fecha_inicio=payload.fecha_inicio,
            fecha_limite=payload.fecha_limite,
            fecha_cierre=payload.fecha_cierre,
            estado=payload.estado,
            dias_duracion=payload.dias_duracion,
            observaciones=payload.observaciones,
            usuario_id=current_user.id,
        )
    except ValueError as exc:
        _raise_bad_request(exc)

    return _require_process_result(result)


@router.post("/{process_id}/etapas/{stage_id}/cerrar", response_model=ProcessActionResponse)
def close_process_stage(
    process_id: int,
    stage_id: int,
    payload: ProcessStageCloseRequest,
    current_user: AuthUserResponse = Depends(require_permission("processes.stages.manage")),
    db: Session = Depends(get_db),
) -> ProcessActionResponse:
    try:
        result = service.close_process_stage(
            db,
            process_id,
            stage_id,
            fecha_cierre=payload.fecha_cierre,
            observacion=payload.observacion,
            usuario_id=current_user.id,
        )
    except ValueError as exc:
        _raise_bad_request(exc)

    return _require_process_result(result)


@router.post(
    "/{process_id}/transiciones/hallazgo-a-indagacion",
    response_model=ProcessActionResponse,
)
def transition_hallazgo_to_indagacion(
    process_id: int,
    payload: HallazgoToIndagacionRequest,
    current_user: AuthUserResponse = Depends(require_permission("processes.transitions.manage")),
    db: Session = Depends(get_db),
) -> ProcessActionResponse:
    try:
        result = service.transition_hallazgo_to_indagacion(
            db,
            process_id,
            numero_expediente=payload.numero_expediente,
            fecha_apertura=payload.fecha_apertura,
            usuario_id=current_user.id,
            observacion=payload.observacion,
        )
    except ValueError as exc:
        _raise_bad_request(exc)

    return _require_process_result(result)


@router.post(
    "/{process_id}/transiciones/indagacion-a-prf",
    response_model=ProcessActionResponse,
)
def transition_indagacion_to_prf(
    process_id: int,
    payload: IndagacionToPrfRequest,
    current_user: AuthUserResponse = Depends(require_permission("processes.transitions.manage")),
    db: Session = Depends(get_db),
) -> ProcessActionResponse:
    try:
        result = service.transition_indagacion_to_prf(
            db,
            process_id,
            destino=payload.destino,
            numero_expediente=payload.numero_expediente,
            fecha_apertura=payload.fecha_apertura,
            usuario_id=current_user.id,
            observacion=payload.observacion,
        )
    except ValueError as exc:
        _raise_bad_request(exc)

    return _require_process_result(result)


@router.post(
    "/{process_id}/transiciones/prf-a-cobro",
    response_model=ProcessActionResponse,
)
def transition_prf_to_cobro(
    process_id: int,
    payload: PrfToCobroRequest,
    current_user: AuthUserResponse = Depends(require_permission("processes.transitions.manage")),
    db: Session = Depends(get_db),
) -> ProcessActionResponse:
    try:
        result = service.transition_prf_to_cobro(
            db,
            process_id,
            numero_expediente=payload.numero_expediente,
            fecha_apertura=payload.fecha_apertura,
            usuario_id=current_user.id,
            observacion=payload.observacion,
        )
    except ValueError as exc:
        _raise_bad_request(exc)

    return _require_process_result(result)


@router.delete("/{process_id}", response_model=ProcessDeleteResponse)
def delete_process(
    process_id: int,
    current_user: AuthUserResponse = Depends(require_permission("processes.delete")),
    db: Session = Depends(get_db),
) -> ProcessDeleteResponse:
    result = service.delete_process(db, process_id, usuario_id=current_user.id)
    return _require_process_result(result)


@router.post("/{process_id}/restaurar", response_model=ProcessActionResponse)
def restore_process(
    process_id: int,
    current_user: AuthUserResponse = Depends(require_permission("processes.restore")),
    db: Session = Depends(get_db),
) -> ProcessActionResponse:
    try:
        result = service.restore_process(db, process_id, usuario_id=current_user.id)
    except ValueError as exc:
        _raise_bad_request(exc)

    return _require_process_result(result)
