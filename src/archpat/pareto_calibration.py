"""ARP-011: Multi-criteria Pareto optimization and weight-sensitivity analysis."""

from __future__ import annotations

from typing import Literal

from pydantic import Field, field_validator

from .models import Model

MeasurementBasis = Literal["measured", "estimated", "assumed"]


class MetricMeasurement(Model):
    """Numeric metric paired with explicit empirical provenance."""

    value: float = Field(ge=0.0)
    basis: MeasurementBasis
    source: str = Field(min_length=1)
    unit: str = Field(min_length=1)


class HardConstraintSpec(Model):
    """Non-negotiable feasibility limits checked independently of preference weights."""

    max_ram_mb: float | None = Field(default=None, gt=0.0)
    max_latency_ms: float | None = Field(default=None, gt=0.0)
    max_cost: float | None = Field(default=None, gt=0.0)
    max_processes: int | None = Field(default=None, ge=1)
    require_fitness_ok: bool = True


class CalibratedVariantInput(Model):
    """One architectural candidate evaluated against hard limits and calibrated weights."""

    variant_id: str = Field(min_length=1)
    ram_mb: MetricMeasurement
    latency_ms: MetricMeasurement
    cost: MetricMeasurement
    process_count: int = Field(ge=1)
    fitness_ok: bool = True
    fitness_violations: list[str] = Field(default_factory=list)


class PreferenceWeights(Model):
    """Explicit objective weights (independent of hard constraints)."""

    ram: float = Field(default=1.0, ge=0.0)
    latency: float = Field(default=1.0, ge=0.0)
    cost: float = Field(default=1.0, ge=0.0)
    processes: float = Field(default=0.5, ge=0.0)

    @field_validator("processes")
    @classmethod
    def _ensure_positive_total(cls, value: float, info) -> float:
        total = value + float(info.data.get("ram", 0.0)) + float(info.data.get("latency", 0.0)) + float(info.data.get("cost", 0.0))
        if total <= 0.0:
            raise ValueError("At least one preference weight must be > 0.")
        return value


class EvaluatedVariant(Model):
    """Per-variant feasibility, normalized terms, score, and Pareto status."""

    variant_id: str
    feasible: bool
    hard_violations: list[str] = Field(default_factory=list)
    ram_mb: MetricMeasurement
    latency_ms: MetricMeasurement
    cost: MetricMeasurement
    process_count: int
    score: float | None = None
    pareto_optimal: bool = False


class WeightSensitivityEntry(Model):
    """Sensitivity analysis showing whether changing profile weights alters the winner."""

    profile_name: str
    weights: PreferenceWeights
    selected_id: str | None = None
    changed_from_baseline: bool = False
    explanation: str


class ParetoDecisionReport(Model):
    """Deterministic, non-global-optimum decision report over a finite candidate set."""

    status: Literal["feasible_selected", "no_feasible_candidate"]
    selected_id: str | None = None
    pareto_ids: list[str] = Field(default_factory=list)
    is_global_optimum: bool = False
    search_space_scope: str
    optimality_disclaimer: str
    variants: list[EvaluatedVariant] = Field(default_factory=list)
    sensitivity: list[WeightSensitivityEntry] = Field(default_factory=list)


def _check_hard_constraints(
    variant: CalibratedVariantInput,
    constraints: HardConstraintSpec,
) -> list[str]:
    violations: list[str] = []
    if constraints.require_fitness_ok and not variant.fitness_ok:
        reasons = "; ".join(variant.fitness_violations) or "fitness check failed"
        violations.append(f"fitness_ok: {reasons}")
    if constraints.max_ram_mb is not None and variant.ram_mb.value > constraints.max_ram_mb:
        violations.append(
            f"max_ram_mb: {variant.ram_mb.value} ({variant.ram_mb.basis}) > {constraints.max_ram_mb}"
        )
    if constraints.max_latency_ms is not None and variant.latency_ms.value > constraints.max_latency_ms:
        violations.append(
            f"max_latency_ms: {variant.latency_ms.value} ({variant.latency_ms.basis}) > {constraints.max_latency_ms}"
        )
    if constraints.max_cost is not None and variant.cost.value > constraints.max_cost:
        violations.append(
            f"max_cost: {variant.cost.value} ({variant.cost.basis}) > {constraints.max_cost}"
        )
    if constraints.max_processes is not None and variant.process_count > constraints.max_processes:
        violations.append(f"max_processes: {variant.process_count} > {constraints.max_processes}")
    return violations


def _dominates(left: CalibratedVariantInput, right: CalibratedVariantInput) -> bool:
    a = (left.ram_mb.value, left.latency_ms.value, left.cost.value, float(left.process_count))
    b = (right.ram_mb.value, right.latency_ms.value, right.cost.value, float(right.process_count))
    return all(x <= y for x, y in zip(a, b, strict=True)) and any(x < y for x, y in zip(a, b, strict=True))


def _weighted_score(
    variant: CalibratedVariantInput,
    scales: dict[str, float],
    weights: PreferenceWeights,
) -> float:
    total_w = weights.ram + weights.latency + weights.cost + weights.processes
    score = (
        (variant.ram_mb.value / scales["ram"]) * weights.ram
        + (variant.latency_ms.value / scales["latency"]) * weights.latency
        + (variant.cost.value / scales["cost"]) * weights.cost
        + (variant.process_count / scales["processes"]) * weights.processes
    ) / total_w
    return round(score, 8)


def evaluate_pareto_and_sensitivity(
    variants: list[CalibratedVariantInput],
    *,
    hard_constraints: HardConstraintSpec | None = None,
    weights: PreferenceWeights | None = None,
    sensitivity_profiles: dict[str, PreferenceWeights] | None = None,
    search_space_scope: str = "finite_enumerated_catalog",
) -> ParetoDecisionReport:
    """Separate hard constraints from preferences, compute Pareto set, and analyze sensitivity."""
    limits = hard_constraints or HardConstraintSpec()
    base_weights = weights or PreferenceWeights()
    if not variants:
        return ParetoDecisionReport(
            status="no_feasible_candidate",
            selected_id=None,
            pareto_ids=[],
            is_global_optimum=False,
            search_space_scope=search_space_scope,
            optimality_disclaimer="No candidates provided; finite search space cannot claim a global optimum.",
        )

    scales = {
        "ram": max([v.ram_mb.value for v in variants] + [1.0]),
        "latency": max([v.latency_ms.value for v in variants] + [1.0]),
        "cost": max([v.cost.value for v in variants] + [1.0]),
        "processes": float(max([v.process_count for v in variants] + [1])),
    }

    feasible_inputs: list[CalibratedVariantInput] = []
    violations_map: dict[str, list[str]] = {}
    for item in variants:
        violations = _check_hard_constraints(item, limits)
        violations_map[item.variant_id] = violations
        if not violations:
            feasible_inputs.append(item)

    pareto_ids = [
        item.variant_id
        for item in feasible_inputs
        if not any(_dominates(other, item) for other in feasible_inputs if other.variant_id != item.variant_id)
    ]

    evaluated: list[EvaluatedVariant] = []
    for item in variants:
        violations = violations_map[item.variant_id]
        is_feasible = len(violations) == 0
        evaluated.append(
            EvaluatedVariant(
                variant_id=item.variant_id,
                feasible=is_feasible,
                hard_violations=violations,
                ram_mb=item.ram_mb,
                latency_ms=item.latency_ms,
                cost=item.cost,
                process_count=item.process_count,
                score=_weighted_score(item, scales, base_weights) if is_feasible else None,
                pareto_optimal=item.variant_id in pareto_ids,
            )
        )

    feasible_evals = sorted(
        [ev for ev in evaluated if ev.feasible],
        key=lambda ev: (ev.score if ev.score is not None else float("inf"), ev.variant_id),
    )
    selected_id = feasible_evals[0].variant_id if feasible_evals else None

    profiles = sensitivity_profiles or {
        "low_ram_pc": PreferenceWeights(ram=3.0, latency=0.5, cost=1.0, processes=1.5),
        "low_latency": PreferenceWeights(ram=0.5, latency=4.0, cost=0.5, processes=0.25),
        "low_cost": PreferenceWeights(ram=0.5, latency=0.5, cost=4.0, processes=0.5),
    }

    sensitivity: list[WeightSensitivityEntry] = []
    for name, prof_weights in profiles.items():
        if not feasible_inputs:
            sensitivity.append(
                WeightSensitivityEntry(
                    profile_name=name,
                    weights=prof_weights,
                    selected_id=None,
                    changed_from_baseline=False,
                    explanation="No variant satisfies hard constraints under any weighting.",
                )
            )
            continue
        ranked = sorted(
            feasible_inputs,
            key=lambda item: (_weighted_score(item, scales, prof_weights), item.variant_id),
        )
        alt_winner = ranked[0].variant_id
        changed = alt_winner != selected_id
        explanation = (
            f"Weight profile {name!r} shifts selection from {selected_id!r} to {alt_winner!r}."
            if changed
            else f"Weight profile {name!r} keeps baseline selection {selected_id!r}."
        )
        sensitivity.append(
            WeightSensitivityEntry(
                profile_name=name,
                weights=prof_weights,
                selected_id=alt_winner,
                changed_from_baseline=changed,
                explanation=explanation,
            )
        )

    return ParetoDecisionReport(
        status="feasible_selected" if selected_id else "no_feasible_candidate",
        selected_id=selected_id,
        pareto_ids=pareto_ids,
        is_global_optimum=False,
        search_space_scope=search_space_scope,
        optimality_disclaimer=(
            f"Not a global optimum: selection is relative only to {len(variants)} candidate(s) "
            f"within search_space={search_space_scope!r} and depends on declared metric bases."
        ),
        variants=evaluated,
        sensitivity=sensitivity,
    )


__all__ = [
    "CalibratedVariantInput",
    "EvaluatedVariant",
    "HardConstraintSpec",
    "MeasurementBasis",
    "MetricMeasurement",
    "ParetoDecisionReport",
    "PreferenceWeights",
    "WeightSensitivityEntry",
    "evaluate_pareto_and_sensitivity",
]
