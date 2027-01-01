"""Typed responses for the Public Accounts transfer payments."""

from __future__ import annotations

from pydantic import BaseModel, Field

from maplestats_mcp.shared.models import Provenance


class TransferPayment(BaseModel):
    recipient: str | None = Field(
        default=None,
        description="As published. Before 2018-2019 the name also holds the place.",
    )
    city: str | None = None
    province: str | None = None
    country: str | None = None
    department: str | None = None
    program: str | None = Field(
        default=None, description="Transfer payment program; (S) marks a statutory one."
    )
    amount: float = Field(description="Dollars paid in the fiscal year. Negative: money recovered.")
    grouped: bool = Field(
        default=False,
        description="True for the line that adds up all payments under $100,000 of a program: "
        "many recipients, none named.",
    )


class TransferPaymentSearchResult(BaseModel):
    fiscal_year: str
    records: list[TransferPayment]
    total_matched: int
    returned_count: int
    offset: int
    limit: int
    total_amount: float = Field(
        description="Dollars, over every matching line and not only the ones returned."
    )
    grouped_amount: float = Field(
        description="Part of total_amount in the grouped lines of payments under $100,000."
    )
    filters: dict[str, str] = Field(default_factory=dict)
    dataset_url: str
    provenance: Provenance


class TransferProgram(BaseModel):
    program: str | None = None
    department: str | None = None
    portfolio: str | None = None
    total_expenditure: float = Field(
        description="The program's spending in the fiscal year, in dollars, as published."
    )


class TransferProgramList(BaseModel):
    fiscal_year: str
    programs: list[TransferProgram]
    total_matched: int
    returned_count: int
    offset: int
    limit: int
    total_expenditure: float = Field(
        description="Dollars, over every matching program and not only the ones returned."
    )
    filters: dict[str, str] = Field(default_factory=dict)
    dataset_url: str
    provenance: Provenance
