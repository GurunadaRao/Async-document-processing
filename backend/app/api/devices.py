"""A signed-in user's own browsers that accept push."""

from typing import Annotated

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, ConfigDict, StringConstraints

from app.api.auth import CurrentUser
from app.domain.push import MAX_TOKEN
from app.services.push import Devices

router = APIRouter(prefix="/v1/devices")


class DeviceRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    token: Annotated[
        str, StringConstraints(min_length=1, max_length=MAX_TOKEN, pattern=r"^[A-Za-z0-9_:.\-]+$")
    ]


def get_devices(request: Request) -> Devices:
    service: Devices = request.app.state.devices
    return service


Service = Annotated[Devices, Depends(get_devices)]


@router.post("", status_code=204)
async def register(body: DeviceRequest, user: CurrentUser, devices: Service) -> None:
    await devices.register(user, body.token)


@router.delete("", status_code=204)
async def remove(body: DeviceRequest, user: CurrentUser, devices: Service) -> None:
    await devices.remove(user, body.token)
