from enum import StrEnum


class RouterStatus(StrEnum):
    UNKNOWN = "unknown"
    ONLINE = "online"
    OFFLINE = "offline"
    AUTHENTICATION_FAILED = "authentication_failed"
    ERROR = "error"
