from fastapi import APIRouter, Depends, HTTPException

from app.core.security import require_admin
from app.schemas.backup import BackupImport, BackupPassphrase
from app.services.backup_service import export_backup, import_backup

router = APIRouter(prefix="/backups", tags=["Backups"], dependencies=[Depends(require_admin)])


@router.post("/export")
def export_routers(request: BackupPassphrase) -> dict:
    return export_backup(request.passphrase)


@router.post("/import")
def import_routers(request: BackupImport) -> dict[str, int]:
    try:
        count = import_backup(request.passphrase, request.archive)
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error)) from None
    return {"routers": count}
