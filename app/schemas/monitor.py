from datetime import datetime
from typing import Annotated

from pydantic import AfterValidator, BaseModel, Field, HttpUrl

# Limits match the column widths in the monitors table.
MAX_URL_LENGTH = 2048


def _fits_column(url: HttpUrl) -> HttpUrl:
    if len(str(url)) > MAX_URL_LENGTH:
        raise ValueError(f"URL must be at most {MAX_URL_LENGTH} characters")
    return url


MonitorName = Annotated[str, Field(max_length=100)]
MonitorURL = Annotated[HttpUrl, AfterValidator(_fits_column)]


class MonitorCreate(BaseModel):
    name: MonitorName
    url: MonitorURL


class MonitorResponse(BaseModel):
    id: int
    name: str
    url: str
    is_active: bool
    created_at: datetime


class MonitorUpdate(BaseModel):
    name: MonitorName | None = None
    url: MonitorURL | None = None
    is_active: bool | None = None
