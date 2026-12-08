from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from ..models import ReportInput

PeerID = Annotated[str, StringConstraints(pattern=r"^[a-z0-9][a-z0-9-]{0,31}$")]


class Envelope(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    version: Literal[1] = 1
    report_id: UUID
    source: PeerID
    destination: PeerID
    expires_at: Annotated[int, Field(strict=True, gt=0)]


class CheckIn(Envelope):
    kind: Literal["check_in"] = "check_in"
    report: ReportInput


class Receipt(Envelope):
    kind: Literal["receipt"] = "receipt"
    acknowledged: bool = Field(strict=True)
