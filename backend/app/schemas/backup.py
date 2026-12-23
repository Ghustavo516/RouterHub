from typing import Any

from pydantic import BaseModel, Field


class BackupPassphrase(BaseModel):
    passphrase: str = Field(min_length=12, max_length=500)


class BackupImport(BackupPassphrase):
    archive: dict[str, Any]
