from datetime import datetime
from enum import StrEnum
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, StringConstraints


class Status(StrEnum):
    SAFE = "safe"
    NEED_HELP = "need_help"
    SOS = "sos"


class ReportInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80)]
    status: Status
    message: Annotated[str, StringConstraints(strip_whitespace=True, max_length=500)] = ""


class Classification(BaseModel):
    category: str
    model_version: str


class Report(ReportInput):
    id: int = Field(gt=0)
    created_at: datetime
    classification: Classification | None = None
