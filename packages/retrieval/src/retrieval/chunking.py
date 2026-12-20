"""Turns DPR records and manual measures into CaseChunks. One chunk per measure, not per page: a chunk
is a whole precedent the agent can cite, with its inputs and results in one card."""

from contracts import CaseChunk, DPRRecord, ManualMeasure

KEY_INPUTS = 8


def _money(rupees: float | None) -> str:
    if rupees is None:
        return "n/a"
    return f"Rs {rupees / 1e5:.2f} lakh" if abs(rupees) >= 1e5 else f"Rs {rupees:,.0f}"


def _inputs(inputs) -> str:
    return "; ".join(f"{i.name.replace('_', ' ')} {i.value:g} {i.unit}" for i in inputs[:KEY_INPUTS])


def chunk_dpr(record: DPRRecord) -> list[CaseChunk]:
    payback = f"{record.payback_years:.2f} years" if record.payback_years is not None else "n/a"
    energy = (
        f"{record.annual_energy_savings_value:g} {record.annual_energy_savings_unit}"
        if record.annual_energy_savings_value is not None
        else "n/a"
    )
    text = (
        f"{record.measure_title}\n"
        f"Cluster: {record.cluster}. Family: {record.technology} (calculator {record.calculator_name}). "
        f"Energy source: {record.energy_source}.\n"
        f"Annual savings {_money(record.annual_savings_value)}, energy saved {energy}, "
        f"investment {_money(record.investment)}, payback {payback}.\n"
        f"Inputs: {_inputs(record.inputs)}"
    )
    return [
        CaseChunk(
            chunk_id=record.dpr_id,
            text=text,
            source_id=record.dpr_id,
            source_type="dpr",
            cluster=record.cluster,
            technology=record.technology,
            calculator_name=record.calculator_name,
            source_document=record.source_document,
            source_pages=sorted(
                {i.page for i in record.inputs} | ({record.source_page} if record.source_page else set())
            ),
        )
    ]


def chunk_manual(measure: ManualMeasure) -> list[CaseChunk]:
    def ranged(low, high, render) -> str:
        return f"{render(low)} to {render(high)}" if high else render(low)

    payback = (
        ranged(measure.payback_years, measure.payback_years_max, lambda v: f"{v:.2f} years")
        if measure.payback_years is not None
        else "n/a"
    )
    text = (
        f"{measure.title}\n"
        f"Cluster manual: {measure.cluster}. "
        f"Family: {measure.technology} (calculator {measure.calculator_name}). "
        f"Existing: {measure.existing_system or 'n/a'}. Proposed: {measure.proposed_system or 'n/a'}.\n"
        f"Figures are {'for one unit' if measure.scope == 'per_unit' else 'cluster-wide or unstated'}: "
        f"annual savings {ranged(measure.annual_savings_inr, measure.annual_savings_inr_max, _money)}, "
        f"investment {ranged(measure.investment_inr, measure.investment_inr_max, _money)}, "
        f"payback {payback}.\n"
        f"Inputs: {_inputs(measure.inputs)}"
    )
    return [
        CaseChunk(
            chunk_id=measure.measure_id,
            text=text,
            source_id=measure.measure_id,
            source_type="manual",
            cluster=measure.cluster,
            technology=measure.technology,
            calculator_name=measure.calculator_name,
            source_document=measure.source_document,
            source_pages=measure.source_pages,
        )
    ]
