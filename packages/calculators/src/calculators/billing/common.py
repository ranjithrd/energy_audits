"""Input conventions shared by the four bill checks."""

from pydantic import BaseModel, ConfigDict

from calculators.validation import NonBlankString


class BillingInputs(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    billing_basis: NonBlankString
