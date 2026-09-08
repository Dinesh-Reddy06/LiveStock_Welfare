"""
Individual Triage Engine — the FARMER-LEVEL half of this system's risk logic.

Scope, and why it is deliberately narrow
----------------------------------------
This engine answers exactly one question: "how urgent is the situation in
THIS farmer's own animals?" It looks only at the reporting farmer's own
report and their own herd. It never looks at anyone else's reports, never
looks at the village, and its output never propagates upward into a
community risk level.

The community half is a completely separate system with its own inputs,
its own scale and its own thresholds (see surveillance_engine.py). Keeping
them separate is a hard requirement, not a style choice: one farmer with a
serious problem in their own herd is a genuine individual emergency and a
legitimately HIGH individual triage, but it is NOT evidence of a village
outbreak. Anything that lets this engine's output raise a community level
on its own is a bug.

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

# --- Proportion-of-own-group thresholds -------------------------------------
# Only applied when the report is linked to an animal or a herd, so a real
# denominator exists. Rationale: half a herd showing symptoms is a different
# situation from the same absolute number inside a very large herd, and the
# absolute-count rules alone cannot tell those apart. Deliberately set at
# coarse, defensible fractions rather than fine-grained cutoffs — this is
# decision support, not a diagnostic instrument.
MAJOR_PROPORTION_AFFECTED = 0.5    # half or more of the group -> HIGH
NOTABLE_PROPORTION_AFFECTED = 0.25  # a quarter or more -> MEDIUM
# Below this group size a proportion is too noisy to act on: 1 of 2 animals
# is "50%" but is really just one sick animal.
MIN_GROUP_SIZE_FOR_PROPORTION = 3

# --- Duration -----------------------------------------------------------
# A problem still active after this long, and not reported as improving, is
# worth a professional look even if each individual sign is mild — that is
# the "duration/progression where data exists" input, kept conservative:
# it can lift LOW to MEDIUM but never manufactures HIGH on its own.
PERSISTENT_SYMPTOM_DAYS = 7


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
    # The size of the group these animals came from, when the report is
    # attached to a herd (herds.total_count) or to one individual animal
    # (1). `None` when the farmer reported without linking either, which is
    # allowed — the proportion rules below simply do not apply then, rather
    # than guessing a denominator.
    #
    # This is what makes "3 of 5 affected" read differently from "3 of 500
    # affected". Without it the engine could only see the numerator.
    herd_size: Optional[int] = None
    # How long the animals have been showing symptoms, derived from
    # health_reports.symptoms_started_at. `None` when the farmer did not
    # supply a start date.
    symptom_duration_days: Optional[int] = None


@dataclass
class TriageOutcome:
    triage_level: str
    risk_score: float
    reasons: List[str] = field(default_factory=list)
    # The share of the farmer's own group that is affected, when a
    # denominator was available — surfaced so the UI and the vet can see the
    # figure the proportion rules acted on, rather than just their verdict.
    affected_proportion: Optional[float] = None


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

    # Proportion of the farmer's OWN group that is affected. None when the
    # report was not linked to an animal or herd — in that case the
    # proportion rules below are skipped entirely rather than assuming a
    # denominator.
    group_size = data.herd_size if data.herd_size and data.herd_size > 0 else None
    affected_proportion = (
        min(1.0, data.affected_count / group_size) if group_size else None
    )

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

    # Rule 6: proportion of the farmer's own group affected.
    #
    # This is the "3 of 5 animals" signal from the requirements, and it is
    # the reason an individual farmer can legitimately reach HIGH on their
    # own. Note what it is NOT: nothing here feeds the community engine —
    # a high proportion inside one herd is one household's emergency, not a
    # village-level pattern (see surveillance_engine.py).
    if affected_proportion is not None and group_size >= MIN_GROUP_SIZE_FOR_PROPORTION:
        if affected_proportion >= MAJOR_PROPORTION_AFFECTED:
            level = _bump(level, HIGH)
            reasons.append(
                f"{data.affected_count} of {group_size} animals in this group are affected "
                f"({affected_proportion:.0%}), which is a large share of the herd."
            )
        elif affected_proportion >= NOTABLE_PROPORTION_AFFECTED:
            level = _bump(level, MEDIUM)
            reasons.append(
                f"{data.affected_count} of {group_size} animals in this group are affected "
                f"({affected_proportion:.0%})."
            )

    # Rule 7: how long this has been going on.
    #
    # Conservative by design — it can raise a quiet, lingering problem to
    # MEDIUM so it is not ignored, but never produces HIGH by itself, and
    # never applies when the farmer says things are improving.
    if (
        data.symptom_duration_days is not None
        and data.symptom_duration_days >= PERSISTENT_SYMPTOM_DAYS
        and data.condition_trend != "IMPROVING"
    ):
        level = _bump(level, MEDIUM)
        reasons.append(
            f"Symptoms have continued for about {data.symptom_duration_days} days without improving."
        )

    # Rule 8: a worsening trend escalates whatever level the rules above reached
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
            + (10 if data.condition_trend == "WORSENING" else 0)
            # Proportion contributes only when a real denominator exists, so
            # a report without a linked animal/herd scores exactly as it did
            # before this rule was added.
            + ((affected_proportion or 0.0) * 15 if group_size else 0.0),
            1,
        ),
    )

    return TriageOutcome(
        triage_level=level,
        risk_score=risk_score,
        reasons=reasons,
        affected_proportion=affected_proportion,
    )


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
