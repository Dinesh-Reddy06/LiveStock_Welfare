"""
Individual Triage Engine.

Pure, rule-based, explainable logic for turning a single health report into
an urgency category. No ML model and no LLM call — this is a plain function
of its inputs, so it can be unit tested in isolation (see tests/) and its
reasoning can always be shown to the farmer and the vet, per the project's
decision-support (not diagnostic) design.

`triage_level` values are intentionally limited to LOW / MEDIUM / HIGH /
URGENT to match the existing `health_reports_triage_level_check` constraint
in the database — do not introduce other values here without also updating
that constraint (which is out of scope for this milestone).
"""
from dataclasses import dataclass, field
from typing import List, Optional

LOW, MEDIUM, HIGH, URGENT = "LOW", "MEDIUM", "HIGH", "URGENT"
_LEVEL_ORDER = [LOW, MEDIUM, HIGH, URGENT]


@dataclass
class SymptomInput:
    code: str
    severity_weight: int  # 1-10, sourced from the `symptoms` reference table


@dataclass
class TriageInput:
    affected_count: int
    death_count: int
    symptoms: List[SymptomInput]
    condition_trend: Optional[str] = None  # IMPROVING / STABLE / WORSENING / UNKNOWN


@dataclass
class TriageOutcome:
    triage_level: str
    risk_score: float
    reasons: List[str] = field(default_factory=list)


def _bump(current: str, candidate: str) -> str:
    """Raise `current` to `candidate` only if `candidate` is more severe."""
    return candidate if _LEVEL_ORDER.index(candidate) > _LEVEL_ORDER.index(current) else current


def _escalate_one_step(level: str) -> str:
    idx = _LEVEL_ORDER.index(level)
    return _LEVEL_ORDER[min(idx + 1, len(_LEVEL_ORDER) - 1)]


def evaluate_triage(data: TriageInput) -> TriageOutcome:
    """Evaluate a single health report and return an explainable urgency level.

    Uses simple, inspectable thresholds rather than a black-box model: every
    resulting level is backed by one or more plain-language reasons, and the
    same input always produces the same output.
    """
    if data.affected_count <= 0:
        raise ValueError("affected_count must be at least 1")
    if data.death_count < 0 or data.death_count > data.affected_count:
        raise ValueError("death_count must be between 0 and affected_count")

    level = LOW
    reasons: List[str] = []

    mortality_rate = data.death_count / data.affected_count if data.affected_count else 0.0
    max_severity = max((s.severity_weight for s in data.symptoms), default=0)
    total_severity = sum(s.severity_weight for s in data.symptoms)

    # Rule 1/2: any death is at least a MEDIUM; a high mortality rate is URGENT.
    if data.death_count > 0:
        level = _bump(level, MEDIUM)
        reasons.append(
            f"{data.death_count} death(s) reported among {data.affected_count} affected animal(s)."
        )
        if mortality_rate >= 0.3:
            level = _bump(level, URGENT)
            reasons.append(f"Mortality rate is {mortality_rate:.0%}, which is high.")
        else:
            level = _bump(level, HIGH)
            reasons.append(f"Mortality rate is {mortality_rate:.0%}.")

    # Rule 3: scale — how many animals are affected.
    if data.affected_count >= 10:
        level = _bump(level, HIGH)
        reasons.append(f"{data.affected_count} animals affected — a large group.")
    elif data.affected_count >= 3:
        level = _bump(level, MEDIUM)
        reasons.append(f"{data.affected_count} animals affected.")

    # Rule 4: symptom severity, from the standardized symptoms reference table.
    #
    # POST-TEST BUG REPORT fix (issue #3): the real `symptoms` reference data
    # has severity_weight values like DIARRHEA=6, VOMITING=6, SKIN_LESIONS=6,
    # LAMENESS=5, SWELLING=5, COUGHING=5 -- eight of the seventeen configured
    # symptoms (roughly half) sat at or above the old ">= 5 => HIGH" cutoff,
    # so a single, ordinary report of one common symptom in one animal (e.g.
    # one diarrhea case, no deaths, no other symptoms) was classified HIGH on
    # its own. That contradicts this engine's own guidance text (HIGH means
    # "multiple animals or serious symptoms"), and it's what fed the
    # farmer-facing "pattern"/urgent messaging and the Official dashboard's
    # High/Urgent count for a single mild case. Genuinely severe symptoms
    # (PARALYSIS=10, DIFFICULTY_BREATHING=9, ABNORMAL_BEHAVIOR=8) still reach
    # URGENT on their own -- that threshold is unchanged. The HIGH/MEDIUM
    # cutoffs are raised so a single moderate symptom (5-6) lands at MEDIUM
    # ("monitor closely / consider contacting a vet"), matching that
    # guidance's own wording -- it can still reach HIGH via Rule 5 below
    # (several symptoms together) or in combination with affected_count/
    # mortality, which is the intended "compounding" behavior.
    if max_severity >= 8:
        level = _bump(level, URGENT)
        reasons.append("At least one reported symptom is marked as very high severity.")
    elif max_severity >= 7:
        level = _bump(level, HIGH)
        reasons.append("At least one reported symptom is marked as high severity.")
    elif max_severity >= 4:
        level = _bump(level, MEDIUM)
        reasons.append("Reported symptoms include moderate-severity signs.")

    # Rule 5: several moderate symptoms together compound concern.
    if len(data.symptoms) >= 3 and total_severity >= 12:
        level = _bump(level, HIGH)
        reasons.append(f"{len(data.symptoms)} different symptoms reported together, which raises concern.")

    # Rule 6: a worsening trend escalates whatever level the rules above reached
    # by exactly one step (it never *decreases* urgency on its own).
    if data.condition_trend == "WORSENING":
        level = _escalate_one_step(level)
        reasons.append("Condition is reported as worsening, which raises the urgency by one level.")

    if not reasons:
        reasons.append("No high-risk indicators identified from the information provided.")

    # risk_score: a simple 0-100 explainable composite, independent of (but
    # consistent with) the categorical triage_level — useful later for
    # sorting/prioritizing a vet's case list.
    risk_score = min(
        100.0,
        round(
            mortality_rate * 40
            + min(data.affected_count, 20) * 1.5
            + max_severity * 4
            + (10 if data.condition_trend == "WORSENING" else 0),
            1,
        ),
    )

    return TriageOutcome(triage_level=level, risk_score=risk_score, reasons=reasons)


GUIDANCE_TEXT = {
    LOW: (
        "Keep monitoring the animal(s) for any change. No urgent action is needed "
        "right now, but please submit a new report if symptoms worsen or spread "
        "to more animals."
    ),
    MEDIUM: (
        "Please monitor closely and consider contacting a veterinary professional "
        "if symptoms continue or new animals are affected."
    ),
    HIGH: (
        "Multiple animals or serious symptoms are involved. Please contact a "
        "veterinary professional and monitor other animals for similar symptoms."
    ),
    URGENT: (
        "This situation needs prompt veterinary attention. Please contact a "
        "veterinary professional as soon as possible, and isolate affected "
        "animals from the rest of the herd if practical."
    ),
}


def guidance_for(level: str) -> str:
    return GUIDANCE_TEXT.get(level, GUIDANCE_TEXT[MEDIUM])
