from fastapi import APIRouter, Depends

from app.core.security import require_admin
from app.services.inventory_store import list_inventory

router = APIRouter(prefix="/inventory", tags=["Inventário"], dependencies=[Depends(require_admin)])


@router.get("")
def get_inventory() -> list[dict]:
    return list_inventory()
