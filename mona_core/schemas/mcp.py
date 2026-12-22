from pydantic import BaseModel, StrictBool


class ApiKeyCreate(BaseModel):
    name: str
    write_access: StrictBool = False
