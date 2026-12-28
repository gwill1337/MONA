import logging
from typing import Sequence

from fastapi import Depends, HTTPException, Query, status
from sqlalchemy import delete, func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from mona_core.db.tables import Device
from mona_core.schemas.common import MessageResponse
from mona_core.schemas.devices import DeviceOut, DevicePage
from mona_core.security import (
    admin_router,
    get_db,
    user_router,
)
from mona_core.validators import DeviceCreate

# ─── Logger ─────────────────────────────────────────────────────────────────
logger = logging.getLogger(__name__)


@user_router.get("/devices", response_model=list[DeviceOut] | DevicePage)
def list_devices(
    limit: int = Query(default=100, ge=1, le=1000),
    offset: int = Query(default=0, ge=0),
    search: str = Query(default="", max_length=128),
    is_active: bool | None = None,
    include_meta: bool = False,
    db: Session = Depends(get_db),
) -> Sequence[Device] | DevicePage:
    """List devices by ID. With include_meta, total, active and inactive count all devices."""
    filters = []
    if term := search.strip():
        filters.append(
            or_(
                Device.name.icontains(term, autoescape=True),
                Device.ip.icontains(term, autoescape=True),
            )
        )
    if is_active is not None:
        filters.append(Device.is_active.is_(is_active))

    query = (
        select(Device).where(*filters).order_by(Device.id).limit(limit).offset(offset)
    )
    devices = db.scalars(query).all()
    if not include_meta:
        return devices

    counts = select(
        func.count(),
        func.count().filter(Device.is_active),
        func.count().filter(*filters),
    ).select_from(Device)
    total, active, filtered_total = db.execute(counts).one()
    return DevicePage(
        items=[DeviceOut.model_validate(device) for device in devices],
        total=total,
        filtered_total=filtered_total,
        active=active,
        inactive=total - active,
    )


@admin_router.post(
    "/devices", status_code=status.HTTP_201_CREATED, response_model=MessageResponse
)
def create_device(body: DeviceCreate, db: Session = Depends(get_db)) -> MessageResponse:
    logger.debug("Attempting to create device", extra={"payload": body.model_dump()})

    dev = Device(ip=body.ip, name=body.name, port=body.port, is_active=body.is_active)
    db.add(dev)
    try:
        db.commit()
        db.refresh(dev)
    except IntegrityError:
        db.rollback()
        logger.warning(
            "Device creating conflict error for device:",
            extra={
                "ip": body.ip,
                "port": body.port,
                "device": body.name,
                "is_active": body.is_active,
            },
        )
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Name already exists",
        )
    except Exception:
        db.rollback()
        logger.exception("Error during creating device")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail="Server error"
        )
    logger.info(
        "Device created",
        extra={
            "ip": body.ip,
            "port": body.port,
            "device": body.name,
            "is_active": body.is_active,
        },
    )
    return MessageResponse(message="Device created")


@admin_router.patch("/devices/{device_id}/status", response_model=MessageResponse)
def switch_device_activity(
    device_id: int, db: Session = Depends(get_db)
) -> MessageResponse:
    query = select(Device).where(Device.id == device_id)
    device = db.execute(query).scalar_one_or_none()

    if not device:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Device not found"
        )

    device.is_active = not device.is_active

    try:
        db.commit()
    except Exception:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Error during changing device status",
        )

    return MessageResponse(message="Device status changed")


@admin_router.delete("/devices/{device_id}", response_model=MessageResponse)
def delete_device(device_id: int, db: Session = Depends(get_db)) -> MessageResponse:
    logger.debug("Attempting to delete device", extra={"device": device_id})
    stmt = delete(Device).where(Device.id == device_id)
    try:
        result = db.execute(stmt)

        if result.rowcount == 0:  # type: ignore
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail="Device not found"
            )

        db.commit()

        logger.info("Device deleted", extra={"device_id": device_id})
        return MessageResponse(message="Device deleted")
    except HTTPException:
        raise
    except Exception:
        db.rollback()
        logger.exception("Error during deleting device")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Server error",
        )
