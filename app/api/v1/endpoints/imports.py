from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile, status
from sqlalchemy.orm import Session

from app.api.deps.auth import get_current_user, require_permission
from app.db.session import get_db
from app.schemas.auth import AuthUserResponse
from app.schemas.imports import (
    CobroCoactivoCommitResponse,
    CobroCoactivoValidationResponse,
    HallazgoCommitResponse,
    HallazgoValidationResponse,
    IndagacionCommitResponse,
    IndagacionValidationResponse,
    PasfCommitResponse,
    PasfValidationResponse,
    PrfOrdinarioCommitResponse,
    PrfOrdinarioValidationResponse,
    PrfVerbalCommitResponse,
    PrfVerbalValidationResponse,
)
from app.services.imports.cobros_coactivos import CobrosCoactivosImportService
from app.services.imports.hallazgos import (
    ConfigurationError,
    HallazgosImportService,
    ImportValidationError,
)
from app.services.imports.indagaciones import IndagacionesImportService
from app.services.imports.pasf import PasfImportService
from app.services.imports.prf_ordinarios import PrfOrdinariosImportService
from app.services.imports.prf_verbales import PrfVerbalesImportService


router = APIRouter(
    prefix="/imports",
    tags=["imports"],
    dependencies=[Depends(require_permission("imports.manage"))],
)
service = HallazgosImportService()
cobros_coactivos_service = CobrosCoactivosImportService()
indagaciones_service = IndagacionesImportService()
pasf_service = PasfImportService()
prf_ordinarios_service = PrfOrdinariosImportService()
prf_verbales_service = PrfVerbalesImportService()


def _ensure_xlsx(file: UploadFile) -> None:
    if not file.filename or not file.filename.lower().endswith(".xlsx"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Solo se permiten archivos .xlsx para la importacion manual.",
        )


@router.post("/hallazgos/validate", response_model=HallazgoValidationResponse)
async def validate_hallazgos(file: UploadFile = File(...)) -> HallazgoValidationResponse:
    _ensure_xlsx(file)
    contents = await file.read()
    return service.validate(filename=file.filename or "hallazgos.xlsx", file_content=contents)


@router.post(
    "/cobros-coactivos/validate",
    response_model=CobroCoactivoValidationResponse,
)
async def validate_cobros_coactivos(
    file: UploadFile = File(...),
) -> CobroCoactivoValidationResponse:
    _ensure_xlsx(file)
    contents = await file.read()
    return cobros_coactivos_service.validate(
        filename=file.filename or "cobros_coactivos.xlsx",
        file_content=contents,
    )


@router.post(
    "/cobros-coactivos/commit",
    response_model=CobroCoactivoCommitResponse,
)
async def commit_cobros_coactivos(
    file: UploadFile = File(...),
    usuario_id: int | None = Form(default=None),
    overwrite_observations: bool = Form(default=False),
    current_user: AuthUserResponse = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> CobroCoactivoCommitResponse:
    _ensure_xlsx(file)
    contents = await file.read()
    try:
        return cobros_coactivos_service.commit(
            db=db,
            filename=file.filename or "cobros_coactivos.xlsx",
            file_content=contents,
            usuario_id=current_user.id,
            overwrite_observations=overwrite_observations,
        )
    except ImportValidationError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=exc.response.model_dump(mode="json"),
        ) from exc
    except ConfigurationError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(exc),
        ) from exc


@router.post(
    "/pasf/validate",
    response_model=PasfValidationResponse,
)
async def validate_pasf(
    file: UploadFile = File(...),
) -> PasfValidationResponse:
    _ensure_xlsx(file)
    contents = await file.read()
    return pasf_service.validate(
        filename=file.filename or "pasf.xlsx",
        file_content=contents,
    )


@router.post(
    "/pasf/commit",
    response_model=PasfCommitResponse,
)
async def commit_pasf(
    file: UploadFile = File(...),
    usuario_id: int | None = Form(default=None),
    overwrite_observations: bool = Form(default=False),
    current_user: AuthUserResponse = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> PasfCommitResponse:
    _ensure_xlsx(file)
    contents = await file.read()
    try:
        return pasf_service.commit(
            db=db,
            filename=file.filename or "pasf.xlsx",
            file_content=contents,
            usuario_id=current_user.id,
            overwrite_observations=overwrite_observations,
        )
    except ImportValidationError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=exc.response.model_dump(mode="json"),
        ) from exc
    except ConfigurationError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(exc),
        ) from exc


@router.post("/hallazgos/commit", response_model=HallazgoCommitResponse)
async def commit_hallazgos(
    file: UploadFile = File(...),
    usuario_id: int | None = Form(default=None),
    overwrite_observations: bool = Form(default=False),
    current_user: AuthUserResponse = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> HallazgoCommitResponse:
    _ensure_xlsx(file)
    contents = await file.read()
    try:
        return service.commit(
            db=db,
            filename=file.filename or "hallazgos.xlsx",
            file_content=contents,
            usuario_id=current_user.id,
            overwrite_observations=overwrite_observations,
        )
    except ImportValidationError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=exc.response.model_dump(mode="json"),
        ) from exc
    except ConfigurationError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(exc),
        ) from exc


@router.post(
    "/indagaciones-preliminares/validate",
    response_model=IndagacionValidationResponse,
)
async def validate_indagaciones(file: UploadFile = File(...)) -> IndagacionValidationResponse:
    _ensure_xlsx(file)
    contents = await file.read()
    return indagaciones_service.validate(
        filename=file.filename or "indagaciones_preliminares.xlsx",
        file_content=contents,
    )


@router.post(
    "/indagaciones-preliminares/commit",
    response_model=IndagacionCommitResponse,
)
async def commit_indagaciones(
    file: UploadFile = File(...),
    usuario_id: int | None = Form(default=None),
    overwrite_observations: bool = Form(default=False),
    current_user: AuthUserResponse = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> IndagacionCommitResponse:
    _ensure_xlsx(file)
    contents = await file.read()
    try:
        return indagaciones_service.commit(
            db=db,
            filename=file.filename or "indagaciones_preliminares.xlsx",
            file_content=contents,
            usuario_id=current_user.id,
            overwrite_observations=overwrite_observations,
        )
    except ImportValidationError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=exc.response.model_dump(mode="json"),
        ) from exc
    except ConfigurationError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(exc),
        ) from exc


@router.post(
    "/prf-ordinarios/validate",
    response_model=PrfOrdinarioValidationResponse,
)
async def validate_prf_ordinarios(
    file: UploadFile = File(...),
) -> PrfOrdinarioValidationResponse:
    _ensure_xlsx(file)
    contents = await file.read()
    return prf_ordinarios_service.validate(
        filename=file.filename or "prf_ordinarios.xlsx",
        file_content=contents,
    )


@router.post(
    "/prf-ordinarios/commit",
    response_model=PrfOrdinarioCommitResponse,
)
async def commit_prf_ordinarios(
    file: UploadFile = File(...),
    usuario_id: int | None = Form(default=None),
    overwrite_observations: bool = Form(default=False),
    current_user: AuthUserResponse = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> PrfOrdinarioCommitResponse:
    _ensure_xlsx(file)
    contents = await file.read()
    try:
        return prf_ordinarios_service.commit(
            db=db,
            filename=file.filename or "prf_ordinarios.xlsx",
            file_content=contents,
            usuario_id=current_user.id,
            overwrite_observations=overwrite_observations,
        )
    except ImportValidationError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=exc.response.model_dump(mode="json"),
        ) from exc
    except ConfigurationError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(exc),
        ) from exc


@router.post(
    "/prf-verbales/validate",
    response_model=PrfVerbalValidationResponse,
)
async def validate_prf_verbales(
    file: UploadFile = File(...),
) -> PrfVerbalValidationResponse:
    _ensure_xlsx(file)
    contents = await file.read()
    return prf_verbales_service.validate(
        filename=file.filename or "prf_verbales.xlsx",
        file_content=contents,
    )


@router.post(
    "/prf-verbales/commit",
    response_model=PrfVerbalCommitResponse,
)
async def commit_prf_verbales(
    file: UploadFile = File(...),
    usuario_id: int | None = Form(default=None),
    overwrite_observations: bool = Form(default=False),
    current_user: AuthUserResponse = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> PrfVerbalCommitResponse:
    _ensure_xlsx(file)
    contents = await file.read()
    try:
        return prf_verbales_service.commit(
            db=db,
            filename=file.filename or "prf_verbales.xlsx",
            file_content=contents,
            usuario_id=current_user.id,
            overwrite_observations=overwrite_observations,
        )
    except ImportValidationError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=exc.response.model_dump(mode="json"),
        ) from exc
    except ConfigurationError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(exc),
        ) from exc
