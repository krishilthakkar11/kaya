from __future__ import annotations

from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator


class Record(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)


class Source(Record):
    document_id: str = Field(min_length=1)
    locator: str = Field(min_length=1)


class OrderLine(Record):
    line_id: str = Field(min_length=1)
    model: str = Field(min_length=1)
    quantity: int = Field(gt=0)
    unit: str = Field(min_length=1)
    previously_received: int = Field(default=0, ge=0)
    source: Source

    @model_validator(mode="after")
    def valid_receipt(self):
        if self.previously_received > self.quantity:
            raise ValueError("Previously received quantity exceeds the order.")
        return self


class ShipmentLine(Record):
    order_line_id: str
    expected_quantity: int = Field(gt=0)
    source: Source


class Shipment(Record):
    shipment_id: str = Field(min_length=1)
    lines: list[ShipmentLine] = Field(min_length=1)


class Allocation(Record):
    asset_id: str = Field(min_length=1)
    purpose: Literal["storage", "installation"]
    location_id: str = Field(min_length=1)
    source: Source


class DeliveryLookup(Record):
    client_name: str | None = Field(default=None, min_length=1, max_length=200)
    client_id: str | None = Field(default=None, min_length=1, max_length=160)
    project_id: str | None = Field(default=None, min_length=1, max_length=160)
    team_id: str | None = Field(default=None, min_length=1, max_length=160)
    shipment_id: str | None = Field(default=None, min_length=1, max_length=160)
    delivery_id: str | None = Field(default=None, min_length=1, max_length=160)
    delivery_date: date | None = None


class DeliveryReference(Record):
    client_name: str = Field(min_length=1, max_length=200)
    client_id: str = Field(min_length=1, max_length=160)
    project_id: str = Field(min_length=1, max_length=160)
    team_id: str | None = Field(default=None, min_length=1, max_length=160)
    shipment_id: str = Field(min_length=1, max_length=160)
    delivery_id: str = Field(min_length=1, max_length=160)
    delivery_date: date
    asset_ids: list[str] = Field(min_length=1)
    source: Source


class Requirement(Record):
    requirement_id: str = Field(min_length=1, max_length=160)
    project_id: str = Field(min_length=1, max_length=160)
    subject: str = Field(min_length=1, max_length=300)
    statement: str = Field(min_length=1, max_length=4000)
    asset_id: str | None = Field(default=None, max_length=160)
    source: Source


class Project(Record):
    project_id: str = Field(min_length=1)
    sample_data: bool
    order_id: str = Field(min_length=1)
    order_lines: list[OrderLine] = Field(min_length=1)
    shipments: list[Shipment] = Field(min_length=1)
    allocations: list[Allocation] = Field(default_factory=list)

    @model_validator(mode="after")
    def unique_and_linked(self):
        ids = [line.line_id for line in self.order_lines]
        if len(set(ids)) != len(ids):
            raise ValueError("Order line IDs must be unique.")
        shipment_ids = [s.shipment_id for s in self.shipments]
        if len(set(shipment_ids)) != len(shipment_ids):
            raise ValueError("Shipment IDs must be unique.")
        for shipment in self.shipments:
            line_ids = [line.order_line_id for line in shipment.lines]
            if len(set(line_ids)) != len(line_ids) or not set(line_ids) <= set(ids):
                raise ValueError("Shipment lines must be unique and link to the order.")
        allocation_keys = [(a.asset_id, a.purpose) for a in self.allocations]
        if len(set(allocation_keys)) != len(allocation_keys):
            raise ValueError("Use one allocation per asset and purpose in a snapshot.")
        return self


class Observation(Record):
    evidence_id: str = Field(min_length=1)
    provenance: Literal["manual", "synthetic_fixture", "vision_model"]
    source: Source
    model: str | None = None
    item_id: str | None = None
    visible_quantity: int | None = Field(default=None, ge=0)
    unit: str | None = None
    quantity_basis: Literal["individual_items", "package_label", "unknown"] = "unknown"
    confidence: float = Field(ge=0, le=1)
    possible_damage: list[str] = Field(default_factory=list)


class PlacementRequest(Record):
    asset_id: str
    purpose: Literal["storage", "installation"]
    observed_location_id: str | None
    source: Source
    confidence: float = Field(ge=0, le=1)


class Segment(Record):
    segment_id: str = Field(min_length=1)
    start_seconds: float = Field(ge=0)
    end_seconds: float = Field(ge=0)
    text: str = Field(min_length=1)

    @model_validator(mode="after")
    def ordered_time(self):
        if self.end_seconds < self.start_seconds:
            raise ValueError("Segment ends before it starts.")
        return self


class Decision(Record):
    decision_id: str = Field(min_length=1)
    asset_id: str = Field(min_length=1)
    topic: str = Field(min_length=1)
    value: str = Field(min_length=1)
    status: Literal["proposal", "recorded_decision"]
    segment_id: str
    quote: str = Field(min_length=1)
    supersedes: str | None = None


class Meeting(Record):
    meeting_id: str = Field(min_length=1)
    project_id: str
    occurred_at: datetime
    synthetic: Literal[True]
    extraction_method: Literal["manual_annotations", "model_extraction"]
    segments: list[Segment] = Field(min_length=1)
    decisions: list[Decision] = Field(default_factory=list)

    @model_validator(mode="after")
    def validate_evidence(self):
        if self.occurred_at.utcoffset() is None:
            raise ValueError("Meeting time must include its timezone.")
        segments = {s.segment_id: s for s in self.segments}
        if len(segments) != len(self.segments):
            raise ValueError("Segment IDs must be unique.")
        if len({d.decision_id for d in self.decisions}) != len(self.decisions):
            raise ValueError("Decision IDs must be unique.")
        for decision in self.decisions:
            segment = segments.get(decision.segment_id)
            if segment is None or decision.quote not in segment.text:
                raise ValueError("Every decision must cite an exact transcript passage.")
        return self
