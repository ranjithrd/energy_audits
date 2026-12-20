"""Numeric constraints used by the equipment calculators' internal input models."""

from typing import Annotated

from pydantic import Field

NonNegative = Annotated[float, Field(strict=True, ge=0, allow_inf_nan=False)]
Percentage = Annotated[float, Field(strict=True, ge=0, le=100, allow_inf_nan=False)]
Efficiency = Annotated[float, Field(strict=True, gt=0, le=100, allow_inf_nan=False)]
AnnualHours = Annotated[float, Field(strict=True, ge=0, le=8784, allow_inf_nan=False)]
NonBlankString = Annotated[str, Field(strict=True, min_length=1, pattern=r"\S")]
