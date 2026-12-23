from pydantic import BaseModel, Field, field_validator, model_validator
import ipaddress
import re


class RouterCreate(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    brand: str = Field(min_length=1, max_length=40)
    model: str = Field(default="", max_length=100)
    host: str = Field(min_length=1, max_length=253)
    username: str = Field(default="", max_length=100)
    password: str = Field(min_length=1, max_length=1000)
    role: str = Field(default="Roteador", max_length=60)

    @model_validator(mode="after")
    def validate_credentials(self):
        if self.brand.casefold() in ("huawei", "tp-link") and not self.username.strip():
            self.username = "admin"
        elif not self.username.strip():
            raise ValueError("Informe o usuário administrativo deste roteador.")
        return self

    @field_validator("host")
    @classmethod
    def validate_host(cls, value: str) -> str:
        value = value.strip()
        try:
            ipaddress.ip_address(value)
        except ValueError:
            if not re.fullmatch(r"(?=.{1,253}$)([A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?\.)*[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?", value):
                raise ValueError("Host inválido.")
        return value


class RouterUpdate(RouterCreate):
    password: str | None = Field(default=None, min_length=1, max_length=1000)


class RouterPublic(BaseModel):
    id: str
    name: str
    brand: str
    model: str
    host: str
    username: str
    role: str
    status: str = "pending"
    clients: int | None = None
    cpu: int | None = None
    memory: int | None = None
    uptime: str = "—"
    wanIp: str = "—"
    guestEnabled: bool = False
    capabilities: list[str] = []
    wifiNetworks: list[str] = []
    lastReadAt: str | None = None
    snapshot: dict | None = None
