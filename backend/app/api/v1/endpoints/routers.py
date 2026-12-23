import ipaddress
import re
import sqlite3

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from app.core.security import require_admin
from app.schemas.router import RouterCreate, RouterPublic, RouterUpdate
from app.services.router_store import create_router, delete_router, get_router, list_routers, update_router, save_router_snapshot
from app.services.router_diagnostics import probe_host
from app.services.router_store import get_router_credentials
from app.services.huawei_ax2 import RouterLoginError, RouterProtocolError
from app.services import huawei_service, tplink_service
from app.services.inventory_store import save_snapshot, rename_inventory_device
from app.services.tplink_luci import TPLinkLoginError, TPLinkProtocolError

router = APIRouter(prefix="/routers", tags=["Roteadores"], dependencies=[Depends(require_admin)])


class DeviceAccess(BaseModel):
    blocked: bool


class DeviceName(BaseModel):
    name: str = Field(min_length=1, max_length=64)


class DeviceBandwidth(BaseModel):
    uploadKbps: int = Field(ge=0, le=1_000_000)
    downloadKbps: int = Field(ge=0, le=1_000_000)


class GuestChange(BaseModel):
    enabled: bool


class ReservationChange(BaseModel):
    mac: str | None = None
    ip: ipaddress.IPv4Address


def _credentials(router_id: str):
    entry = get_router_credentials(router_id)
    if entry is None:
        raise HTTPException(status_code=404, detail="Roteador não encontrado.")
    device, password = entry
    if device.brand.casefold() != "huawei":
        raise HTTPException(status_code=501, detail="Este modelo ainda não tem conector de controle.")
    return device, password


def _mac(value: str) -> str:
    if not re.fullmatch(r"(?:[0-9A-Fa-f]{2}:){5}[0-9A-Fa-f]{2}", value):
        raise HTTPException(status_code=422, detail="Endereço MAC inválido.")
    return value.upper()


def _apply(callback):
    try:
        return callback()
    except RouterLoginError as exc:
        raise HTTPException(status_code=401, detail=str(exc)) from exc
    except RouterProtocolError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@router.get("", response_model=list[RouterPublic])
def get_routers() -> list[RouterPublic]:
    return list_routers()


@router.post("", response_model=RouterPublic, status_code=201)
def post_router(data: RouterCreate) -> RouterPublic:
    try:
        return create_router(data)
    except sqlite3.IntegrityError:
        raise HTTPException(status_code=409, detail="Este host já está cadastrado.") from None


@router.get("/{router_id}", response_model=RouterPublic)
def get_router_by_id(router_id: str) -> RouterPublic:
    result = get_router(router_id)
    if result is None:
        raise HTTPException(status_code=404, detail="Roteador não encontrado.")
    return result


@router.get("/{router_id}/diagnostics")
def get_router_diagnostics(router_id: str) -> dict:
    result = get_router(router_id)
    if result is None:
        raise HTTPException(status_code=404, detail="Roteador não encontrado.")
    return probe_host(result.host)


@router.post("/{router_id}/connect")
def connect_router(router_id: str) -> dict:
    entry = get_router_credentials(router_id)
    if entry is None:
        raise HTTPException(status_code=404, detail="Roteador não encontrado.")
    device, password = entry
    if device.brand.casefold() == "tp-link":
        try:
            telemetry = tplink_service.connect(device.host, device.username, password)
        except TPLinkLoginError as exc:
            return {"status": "auth_failed", "message": str(exc)}
        except TPLinkProtocolError as exc:
            return {"status": "protocol_error", "message": str(exc)}
        save_snapshot(router_id, telemetry["devices"])
        save_router_snapshot(router_id, telemetry)
        return {"status": "authenticated", "message": "Autenticado na TP-Link. Dados lidos diretamente do equipamento.", "telemetry": telemetry}
    if device.brand.casefold() != "huawei":
        return {"status": "unsupported", "message": "Ainda não há conector de autenticação para este modelo."}
    try:
        result = huawei_service.connect(device.host, device.username, password)
    except RouterLoginError as exc:
        return {"status": "auth_failed", "message": str(exc)}
    except RouterProtocolError as exc:
        return {"status": "protocol_error", "message": str(exc)}
    telemetry = result
    save_snapshot(router_id, telemetry["devices"])
    save_router_snapshot(router_id, telemetry)
    return {
        "status": "authenticated",
        "message": "Autenticado no Huawei. Dados lidos diretamente do roteador.",
        "telemetry": telemetry,
    }


@router.put("/{router_id}/devices/{mac}/access")
def put_device_access(router_id: str, mac: str, data: DeviceAccess) -> dict:
    device, password = _credentials(router_id)
    return _apply(lambda: huawei_service.set_blocked(device.host, device.username, password, _mac(mac), data.blocked))


@router.put("/{router_id}/devices/{mac}/name")
def put_device_name(router_id: str, mac: str, data: DeviceName) -> dict:
    if not data.name.strip():
        raise HTTPException(status_code=422, detail="Informe um nome para o dispositivo.")
    device, password = _credentials(router_id)
    result = _apply(lambda: huawei_service.rename_device(device.host, device.username, password, _mac(mac), data.name.strip()))
    rename_inventory_device(router_id, _mac(mac), data.name.strip())
    return result


@router.put("/{router_id}/devices/{mac}/bandwidth")
def put_device_bandwidth(router_id: str, mac: str, data: DeviceBandwidth) -> dict:
    if any(value not in (0,) and value < 100 for value in (data.uploadKbps, data.downloadKbps)):
        raise HTTPException(status_code=422, detail="Use 0 para sem limite ou pelo menos 100 Kbps.")
    device, password = _credentials(router_id)
    return _apply(lambda: huawei_service.set_bandwidth(device.host, device.username, password, _mac(mac), data.uploadKbps, data.downloadKbps))


@router.post("/{router_id}/reservations", status_code=201)
def post_reservation(router_id: str, data: ReservationChange) -> dict:
    if not data.mac:
        raise HTTPException(status_code=422, detail="Informe o MAC da reserva.")
    device, password = _credentials(router_id)
    return _apply(lambda: huawei_service.change_reservation(device.host, device.username, password, _mac(data.mac), str(data.ip), "create"))


@router.put("/{router_id}/reservations/{mac}")
def put_reservation(router_id: str, mac: str, data: ReservationChange) -> dict:
    device, password = _credentials(router_id)
    return _apply(lambda: huawei_service.change_reservation(device.host, device.username, password, _mac(mac), str(data.ip), "update"))


@router.delete("/{router_id}/reservations/{mac}")
def delete_reservation(router_id: str, mac: str) -> dict:
    device, password = _credentials(router_id)
    return _apply(lambda: huawei_service.change_reservation(device.host, device.username, password, _mac(mac), None, "delete"))


@router.put("/{router_id}/guest")
def put_guest(router_id: str, data: GuestChange) -> dict:
    entry = get_router_credentials(router_id)
    if entry is None:
        raise HTTPException(status_code=404, detail="Roteador não encontrado.")
    device, password = entry
    if device.brand.casefold() != "tp-link":
        raise HTTPException(status_code=501, detail="O controle de convidados ainda não foi implementado para este modelo.")
    try:
        return tplink_service.set_guest(device.host, device.username, password, data.enabled)
    except TPLinkLoginError as exc:
        raise HTTPException(status_code=401, detail=str(exc)) from exc
    except TPLinkProtocolError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@router.put("/{router_id}", response_model=RouterPublic)
def put_router(router_id: str, data: RouterUpdate) -> RouterPublic:
    try:
        result = update_router(router_id, data)
    except sqlite3.IntegrityError:
        raise HTTPException(status_code=409, detail="Este host já está cadastrado.") from None
    if result is None:
        raise HTTPException(status_code=404, detail="Roteador não encontrado.")
    return result


@router.delete("/{router_id}", status_code=204)
def remove_router(router_id: str) -> None:
    if not delete_router(router_id):
        raise HTTPException(status_code=404, detail="Roteador não encontrado.")
