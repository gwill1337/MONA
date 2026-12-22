from pydantic import BaseModel, ConfigDict


class DeviceOut(BaseModel):
    id: int
    ip: str
    port: int
    name: str
    is_active: bool = True

    model_config = ConfigDict(from_attributes=True)
