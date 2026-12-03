"""
Antibiogram calculation engine.

RULES TO VERIFY AGAINST CURRENT CLSI M39:
1. First-isolate de-duplication:
   Only the first isolate per patient code, per species, per analysis period is
   included in the cumulative antibiogram. Subsequent isolates of the same species
   from the same patient within the analysis period are excluded, regardless of
   specimen body site, antimicrobial profile, or ward.
2. Calculation of % Susceptible (%S):
   %S = (count of Susceptible isolates / total isolates tested [S + I + R]) * 100.
   Intermediate ('I') interpretations are NOT counted as susceptible.
3. Minimum isolate threshold:
   %S is reported only when total tested isolates (n) for the organism-antibiotic
   pair is >= 30 within the analysis period. For pairs where n < 30, the result is
   reported as "insufficient n" to prevent statistical distortion from small sample sizes.
4. Qualitative interpretation:
   The tool accepts categorical S/I/R interpretations as entered. No zone-diameter
   or MIC interpretation tables (CLSI/EUCAST) are embedded.

DISCLAIMER:
These calculation rules represent the author's understanding of CLSI M39 principles
and are UNVERIFIED. This software makes NO claim of CLSI compliance or clinical
certification. Prototype tool for educational and portfolio demonstration only.
"""

from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date
from typing import Optional


@dataclass(frozen=True)
class AntibiogramConfig:
    """Configurable rule parameters for antibiogram calculation and trends."""

    min_isolate_threshold: int = 30
    trend_flag_threshold: float = 10.0  # percentage points drop between consecutive quarters
    insufficient_n_label: str = "insufficient n"
    intermediate_as_susceptible: bool = False


@dataclass
class IsolateRecord:
    """Represents an isolate with test results for analysis."""

    patient_code: str
    organism_code: str
    collection_date: date
    results: dict[str, str] = field(default_factory=dict)  # antibiotic_code -> "S" | "I" | "R"
    isolate_id: Optional[int] = None


@dataclass
class CellStat:
    """Antibiogram cell summary for an organism-antibiotic pair."""

    organism_code: str
    antibiotic_code: str
    s_count: int = 0
    i_count: int = 0
    r_count: int = 0
    n: int = 0
    pct_s: Optional[float] = None
    display: str = "-"
    is_sufficient: bool = False


@dataclass
class AntibiogramMatrix:
    """Antibiogram grid table structure."""

    organisms: list[str]
    antibiotics: list[str]
    cells: dict[tuple[str, str], CellStat]  # (organism_code, antibiotic_code) -> CellStat
    total_isolates_analyzed: int = 0
    organism_counts: dict[str, int] = field(default_factory=dict)


@dataclass
class QuarterTrendPoint:
    """Summary of susceptibility for an organism-antibiotic pair in a calendar quarter."""

    quarter: str  # e.g., "2026-Q1"
    year: int
    quarter_num: int
    s_count: int = 0
    i_count: int = 0
    r_count: int = 0
    n: int = 0
    pct_s: Optional[float] = None
    display: str = "-"
    is_sufficient: bool = False
    is_flagged: bool = False
    drop_from_previous: Optional[float] = None
    prev_quarter: Optional[str] = None
    prev_n: Optional[int] = None
    flag_message: Optional[str] = None


@dataclass
class OrganismAntibioticTrend:
    """Longitudinal quarterly trend for an organism-antibiotic pair."""

    organism_code: str
    antibiotic_code: str
    points: list[QuarterTrendPoint] = field(default_factory=list)
    has_flags: bool = False


def deduplicate_first_isolate(
    isolates: list[IsolateRecord],
    start_date: Optional[date] = None,
    end_date: Optional[date] = None,
) -> list[IsolateRecord]:
    """
    De-duplicate isolates following the CLSI M39 first-isolate rule:
    Count only the first isolate per patient code, per species, per analysis period.

    Filters records within [start_date, end_date] if specified, then groups by
    (patient_code, organism_code) and retains the isolate with the earliest
    collection_date.
    """
    filtered: list[IsolateRecord] = []
    for iso in isolates:
        if start_date and iso.collection_date < start_date:
            continue
        if end_date and iso.collection_date > end_date:
            continue
        filtered.append(iso)

    # Group by (patient_code, organism_code)
    grouped: dict[tuple[str, str], list[IsolateRecord]] = defaultdict(list)
    for iso in filtered:
        grouped[(iso.patient_code, iso.organism_code)].append(iso)

    deduped: list[IsolateRecord] = []
    for group in grouped.values():
        sorted_group = sorted(
            group,
            key=lambda x: (x.collection_date, x.isolate_id if x.isolate_id is not None else 0),
        )
        deduped.append(sorted_group[0])

    return deduped


def calculate_cell_stat(
    organism_code: str,
    antibiotic_code: str,
    results: list[str],
    config: AntibiogramConfig = AntibiogramConfig(),
) -> CellStat:
    """
    Calculate %S and statistical summary for a set of test interpretations.

    %S = S / (S + I + R) * 100.
    Intermediate ('I') is excluded from the %S numerator.
    If n < config.min_isolate_threshold (default 30), returns "insufficient n".
    """
    s = results.count("S")
    i = results.count("I")
    r = results.count("R")
    n = s + i + r

    if n == 0:
        return CellStat(
            organism_code=organism_code,
            antibiotic_code=antibiotic_code,
            s_count=0,
            i_count=0,
            r_count=0,
            n=0,
            pct_s=None,
            display="-",
            is_sufficient=False,
        )

    if config.intermediate_as_susceptible:
        pct_s = ((s + i) / n) * 100.0
    else:
        pct_s = (s / n) * 100.0

    is_sufficient = n >= config.min_isolate_threshold
    display = f"{round(pct_s)}%" if is_sufficient else config.insufficient_n_label

    return CellStat(
        organism_code=organism_code,
        antibiotic_code=antibiotic_code,
        s_count=s,
        i_count=i,
        r_count=r,
        n=n,
        pct_s=pct_s,
        display=display,
        is_sufficient=is_sufficient,
    )


def calculate_antibiogram_matrix(
    isolates: list[IsolateRecord],
    organisms: list[str],
    antibiotics: list[str],
    config: AntibiogramConfig = AntibiogramConfig(),
    start_date: Optional[date] = None,
    end_date: Optional[date] = None,
) -> AntibiogramMatrix:
    """
    Generate an organism x antibiotic antibiogram matrix from isolate records.

    Applies first-isolate de-duplication over the specified period, then evaluates
    susceptibility statistics for each requested organism-antibiotic pair.
    """
    deduped = deduplicate_first_isolate(isolates, start_date=start_date, end_date=end_date)

    org_isolates: dict[str, list[IsolateRecord]] = defaultdict(list)
    for iso in deduped:
        org_isolates[iso.organism_code].append(iso)

    cells: dict[tuple[str, str], CellStat] = {}
    org_counts: dict[str, int] = {}

    for org in organisms:
        org_list = org_isolates.get(org, [])
        org_counts[org] = len(org_list)

        for abx in antibiotics:
            abx_results = [
                iso.results[abx]
                for iso in org_list
                if abx in iso.results and iso.results[abx] in ("S", "I", "R")
            ]
            cells[(org, abx)] = calculate_cell_stat(
                organism_code=org,
                antibiotic_code=abx,
                results=abx_results,
                config=config,
            )

    return AntibiogramMatrix(
        organisms=organisms,
        antibiotics=antibiotics,
        cells=cells,
        total_isolates_analyzed=len(deduped),
        organism_counts=org_counts,
    )


def get_quarter_key(d: date) -> tuple[int, int, str]:
    """Return (year, quarter_number, 'YYYY-QX') for a given date."""
    quarter_num = (d.month - 1) // 3 + 1
    return d.year, quarter_num, f"{d.year}-Q{quarter_num}"


def calculate_quarterly_trend(
    isolates: list[IsolateRecord],
    organism_code: str,
    antibiotic_code: str,
    config: AntibiogramConfig = AntibiogramConfig(),
) -> OrganismAntibioticTrend:
    """
    Calculate quarterly %S trend and apply resistance alert flag rule:

    FLAG RULE:
    Mark a pair when %S falls by at least a configurable threshold (default 10 percentage points)
    between consecutive quarters, ONLY if BOTH quarters meet the minimum-n rule (n >= 30).
    Display n beside every flag.
    """
    # Group isolates by quarter
    quarter_groups: dict[tuple[int, int, str], list[IsolateRecord]] = defaultdict(list)
    for iso in isolates:
        if iso.organism_code == organism_code:
            key = get_quarter_key(iso.collection_date)
            quarter_groups[key].append(iso)

    sorted_quarter_keys = sorted(quarter_groups.keys(), key=lambda k: (k[0], k[1]))

    points: list[QuarterTrendPoint] = []
    has_flags = False

    for year, q_num, q_label in sorted_quarter_keys:
        q_raw_isolates = quarter_groups[(year, q_num, q_label)]

        # De-duplicate within this quarter analysis period
        q_deduped = deduplicate_first_isolate(q_raw_isolates)

        # Collect results for this antibiotic
        results = [
            iso.results[antibiotic_code]
            for iso in q_deduped
            if antibiotic_code in iso.results and iso.results[antibiotic_code] in ("S", "I", "R")
        ]

        stat = calculate_cell_stat(
            organism_code=organism_code,
            antibiotic_code=antibiotic_code,
            results=results,
            config=config,
        )

        point = QuarterTrendPoint(
            quarter=q_label,
            year=year,
            quarter_num=q_num,
            s_count=stat.s_count,
            i_count=stat.i_count,
            r_count=stat.r_count,
            n=stat.n,
            pct_s=stat.pct_s,
            display=stat.display,
            is_sufficient=stat.is_sufficient,
        )
        points.append(point)

    # Evaluate consecutive quarters for flag rule
    for idx in range(1, len(points)):
        prev = points[idx - 1]
        curr = points[idx]

        # Flag rule condition:
        # BOTH quarters must meet minimum-n rule (n >= 30)
        if prev.is_sufficient and curr.is_sufficient:
            assert prev.pct_s is not None and curr.pct_s is not None
            drop = prev.pct_s - curr.pct_s
            if drop >= config.trend_flag_threshold:
                curr.is_flagged = True
                curr.drop_from_previous = round(drop, 1)
                curr.prev_quarter = prev.quarter
                curr.prev_n = prev.n
                curr.flag_message = (
                    f"⚠️ Resistance Alert: %S dropped {drop:.1f} percentage points "
                    f"from {round(prev.pct_s)}% (n={prev.n}) in {prev.quarter} to "
                    f"{round(curr.pct_s)}% (n={curr.n}) in {curr.quarter}."
                )
                has_flags = True

    return OrganismAntibioticTrend(
        organism_code=organism_code,
        antibiotic_code=antibiotic_code,
        points=points,
        has_flags=has_flags,
    )
