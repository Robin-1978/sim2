"""Structured facts an offer may expose in a decision view."""

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, PositiveInt, TypeAdapter, ValidationError


Identifier = Annotated[str, Field(min_length=1)]
Number = Annotated[int | float, Field(allow_inf_nan=False)]
Price = Annotated[int | float, Field(gt=0, allow_inf_nan=False)]
WorldPrice = Annotated[str, Field(pattern=r"^world\.[A-Za-z_][A-Za-z0-9_]*$")]


class DecisionFacts(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    public_stocks: list[Identifier] = Field(default_factory=list)


class FreightRoute(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    origin: Identifier = Field(alias="from")
    destination: Identifier = Field(alias="to")


class FreightFacts(DecisionFacts):
    kind: Literal["freight"]
    stage: Literal["load", "receive", "return"]
    route: FreightRoute
    units: PositiveInt
    unit_label: Identifier
    payment: Number
    wage: Number
    supplier_payment: Number
    stock: Identifier | None = None
    receiving_stock: Identifier | None = None
    payer: Identifier | None = None
    supplier: str | None = None
    dispatch_limit: Number | None = None
    receive_limit: Number | None = None
    return_limit: Number | None = None


class RetailFacts(DecisionFacts):
    kind: Literal["retail"]
    location: Identifier
    item: Identifier
    stock: Identifier
    price: Price | WorldPrice
    pack: PositiveInt = 1


_FACTS = TypeAdapter(Annotated[FreightFacts | RetailFacts, Field(discriminator="kind")])


def parse_decision_facts(value: object) -> FreightFacts | RetailFacts:
    return _FACTS.validate_python(value)


def decision_facts_errors(value: object) -> list[str]:
    try:
        parse_decision_facts(value)
    except ValidationError as error:
        return [
            "decision_facts" + "".join(f".{part}" for part in issue["loc"]) + f": {issue['msg']}"
            for issue in error.errors(include_url=False, include_context=False, include_input=False)
        ]
    return []


def projectable_decision_facts(value: object) -> FreightFacts | RetailFacts | None:
    if value is None:
        return None
    try:
        return parse_decision_facts(value)
    except ValidationError:
        # An older save can contain unvalidated optional display data.
        return None
