"""
Unit tests for Antibiogram calculation engine (CLSI M39 unverified rules).

Includes hand-calculated test fixture with explicit arithmetic comments.
"""

from datetime import date

import pytest

from app.antibiogram.calc import (
    AntibiogramConfig,
    CellStat,
    IsolateRecord,
    OrganismAntibioticTrend,
    calculate_antibiogram_matrix,
    calculate_cell_stat,
    calculate_quarterly_trend,
    deduplicate_first_isolate,
)


@pytest.fixture
def hand_calculated_dataset() -> list[IsolateRecord]:
    """
    Hand-calculated test dataset.

    ARITHMETIC DERIVATIONS AND EXPECTATIONS:
    ----------------------------------------
    Analysis Period: 2026-01-01 to 2026-12-31

    Isolates provided:
    1. Patient 'PT-001':
       - Date 2026-01-05: Organism 'ECO' (E. coli).
         Results: CIP='S', GEN='R', AMK='I'
         [FIRST isolate for PT-001 + ECO -> MUST BE KEPT]
       - Date 2026-02-10: Organism 'ECO' (E. coli).
         Results: CIP='R', GEN='S'
         [SUBSEQUENT duplicate for PT-001 + ECO -> MUST BE EXCLUDED by de-duplication]
       - Date 2026-02-15: Organism 'KPN' (K. pneumoniae).
         Results: CIP='S'
         [FIRST isolate for PT-001 + KPN -> DIFFERENT SPECIES, MUST BE KEPT]

    2. Patient 'PT-002':
       - Date 2026-01-10: Organism 'ECO'.
         Results: CIP='S', GEN='S'
         [FIRST isolate for PT-002 + ECO -> KEPT]

    3. Patients 'PT-003' through 'PT-030' (28 patients):
       - Each has exactly one 'ECO' isolate in 2026.
       - Results across PT-003..PT-030:
         * PT-003 to PT-021 (19 patients): CIP='S', GEN='S'
         * PT-022 to PT-024 (3 patients):  CIP='I', GEN='R'
         * PT-025 to PT-029 (5 patients):  CIP='R', GEN='R'
         * PT-030 (1 patient):             CIP='R' (GEN not tested)

    SUMMARY FOR ECO (E. coli) AFTER DE-DUPLICATION:
    Total unique patients with ECO = 30 (PT-001 to PT-030).
    The 2nd isolate of PT-001 (where CIP='R', GEN='S') is EXCLUDED.

    Pair 1: ECO x CIP (Ciprofloxacin)
    ---------------------------------
    - Susceptible ('S'):
      PT-001 ('S') + PT-002 ('S') + PT-003..PT-021 (19 'S') = 21 'S'
    - Intermediate ('I'):
      PT-022..PT-024 = 3 'I'
    - Resistant ('R'):
      PT-025..PT-030 = 6 'R'
      (Notice: if PT-001's 2nd isolate were wrongly included, R would be 7, n would be 31)
    - Total tested n = S + I + R = 21 + 3 + 6 = 30.
    - Intermediate exclusion rule:
      Intermediate ('I') is NOT included in %S numerator.
      %S = S / (S + I + R) * 100
         = 21 / 30 * 100
         = 70.0%
    - Minimum n threshold rule:
      n = 30 >= 30, so %S IS reported.
      display = "70%", is_sufficient = True.

    Pair 2: ECO x GEN (Gentamicin)
    ------------------------------
    - PT-001 to PT-029 tested (PT-030 not tested for GEN).
    - Susceptible ('S'):
      PT-002 ('S') + PT-003..PT-021 (19 'S') = 20 'S'
    - Intermediate ('I'): 0
    - Resistant ('R'):
      PT-001 ('R') + PT-022..PT-024 (3 'R') + PT-025..PT-029 (5 'R') = 9 'R'
      (Notice: if PT-001's 2nd isolate where GEN='S' were wrongly included,
       it would corrupt S to 21 and n to 30)
    - Total tested n = 20 + 0 + 9 = 29.
    - Minimum n threshold rule:
      n = 29 < 30.
      Therefore, display MUST be "insufficient n", is_sufficient = False.

    Pair 3: ECO x AMK (Amikacin)
    ----------------------------
    - Only PT-001 tested (AMK='I').
    - Total tested n = 1 < 30.
      display MUST be "insufficient n", is_sufficient = False.
    """
    records: list[IsolateRecord] = []

    # Patient PT-001: 1st ECO isolate (2026-01-05) -> KEPT
    records.append(
        IsolateRecord(
            patient_code="PT-001",
            organism_code="ECO",
            collection_date=date(2026, 1, 5),
            results={"CIP": "S", "GEN": "R", "AMK": "I"},
            isolate_id=1,
        )
    )

    # Patient PT-001: 2nd ECO isolate (2026-02-10) -> DUPLICATE, MUST BE EXCLUDED!
    records.append(
        IsolateRecord(
            patient_code="PT-001",
            organism_code="ECO",
            collection_date=date(2026, 2, 10),
            results={"CIP": "R", "GEN": "S"},
            isolate_id=2,
        )
    )

    # Patient PT-001: 1st KPN isolate (2026-02-15) -> DIFFERENT SPECIES, KEPT
    records.append(
        IsolateRecord(
            patient_code="PT-001",
            organism_code="KPN",
            collection_date=date(2026, 2, 15),
            results={"CIP": "S"},
            isolate_id=3,
        )
    )

    # Patient PT-002: ECO isolate (2026-01-10) -> KEPT
    records.append(
        IsolateRecord(
            patient_code="PT-002",
            organism_code="ECO",
            collection_date=date(2026, 1, 10),
            results={"CIP": "S", "GEN": "S"},
            isolate_id=4,
        )
    )

    # Patients PT-003 to PT-021: 19 patients, CIP='S', GEN='S'
    for i in range(3, 22):
        records.append(
            IsolateRecord(
                patient_code=f"PT-{i:03d}",
                organism_code="ECO",
                collection_date=date(2026, 1, 10 + (i % 20)),
                results={"CIP": "S", "GEN": "S"},
                isolate_id=100 + i,
            )
        )

    # Patients PT-022 to PT-024: 3 patients, CIP='I', GEN='R'
    for i in range(22, 25):
        records.append(
            IsolateRecord(
                patient_code=f"PT-{i:03d}",
                organism_code="ECO",
                collection_date=date(2026, 2, i),
                results={"CIP": "I", "GEN": "R"},
                isolate_id=100 + i,
            )
        )

    # Patients PT-025 to PT-029: 5 patients, CIP='R', GEN='R'
    for i in range(25, 30):
        records.append(
            IsolateRecord(
                patient_code=f"PT-{i:03d}",
                organism_code="ECO",
                collection_date=date(2026, 3, i - 20),
                results={"CIP": "R", "GEN": "R"},
                isolate_id=100 + i,
            )
        )

    # Patient PT-030: 1 patient, CIP='R', GEN not tested
    records.append(
        IsolateRecord(
            patient_code="PT-030",
            organism_code="ECO",
            collection_date=date(2026, 3, 15),
            results={"CIP": "R"},
            isolate_id=130,
        )
    )

    return records


def test_deduplication_first_isolate_per_patient_per_species(hand_calculated_dataset):
    """
    Rule 1: Count only the first isolate per patient code, per species, per analysis period.
    Arithmetic verification:
    - Initial dataset: 32 isolate records.
    - Deduplicated dataset: 31 records (30 ECO + 1 KPN).
    - PT-001 ECO isolate preserved is id=1 (2026-01-05), not id=2 (2026-02-10).
    """
    start = date(2026, 1, 1)
    end = date(2026, 12, 31)

    deduped = deduplicate_first_isolate(hand_calculated_dataset, start_date=start, end_date=end)

    assert len(deduped) == 31, f"Expected 31 isolates after de-duplication, got {len(deduped)}"

    pt1_eco = [r for r in deduped if r.patient_code == "PT-001" and r.organism_code == "ECO"]
    assert len(pt1_eco) == 1
    assert pt1_eco[0].isolate_id == 1
    assert pt1_eco[0].collection_date == date(2026, 1, 5)

    pt1_kpn = [r for r in deduped if r.patient_code == "PT-001" and r.organism_code == "KPN"]
    assert len(pt1_kpn) == 1


def test_intermediate_excluded_from_pct_s(hand_calculated_dataset):
    """
    Rule 2: %S = S / (S + I + R) * 100. Intermediate ('I') is NOT counted as susceptible.
    Arithmetic:
    - ECO x CIP: S=21, I=3, R=6.
    - Denominator = 21 + 3 + 6 = 30.
    - If I were counted as susceptible: (21 + 3) / 30 = 80.0%.
    - Since I is excluded: %S = 21 / 30 * 100 = 70.0%.
    """
    matrix = calculate_antibiogram_matrix(
        isolates=hand_calculated_dataset,
        organisms=["ECO"],
        antibiotics=["CIP"],
        config=AntibiogramConfig(min_isolate_threshold=30),
        start_date=date(2026, 1, 1),
        end_date=date(2026, 12, 31),
    )
    cell = matrix.cells[("ECO", "CIP")]
    assert cell.s_count == 21
    assert cell.i_count == 3
    assert cell.r_count == 6
    assert cell.n == 30
    assert cell.pct_s == pytest.approx(70.0, 0.01)
    assert cell.pct_s != pytest.approx(80.0, 0.01)


def test_n_under_30_returns_insufficient_n(hand_calculated_dataset):
    """
    Rule 3: Report %S only where n >= 30; otherwise display "insufficient n".
    Arithmetic:
    - ECO x GEN: Tested on 29 isolates (PT-001 to PT-029).
      S=20, I=0, R=9. Total n = 29.
      Since 29 < 30, display MUST be "insufficient n".
    - ECO x AMK: Tested on 1 isolate (PT-001).
      S=0, I=1, R=0. Total n = 1.
      Since 1 < 30, display MUST be "insufficient n".
    """
    matrix = calculate_antibiogram_matrix(
        isolates=hand_calculated_dataset,
        organisms=["ECO"],
        antibiotics=["GEN", "AMK"],
        config=AntibiogramConfig(min_isolate_threshold=30),
        start_date=date(2026, 1, 1),
        end_date=date(2026, 12, 31),
    )

    cell_gen = matrix.cells[("ECO", "GEN")]
    assert cell_gen.n == 29
    assert cell_gen.is_sufficient is False
    assert cell_gen.display == "insufficient n"

    cell_amk = matrix.cells[("ECO", "AMK")]
    assert cell_amk.n == 1
    assert cell_amk.is_sufficient is False
    assert cell_amk.display == "insufficient n"


def test_n_equals_30_reports_percentage(hand_calculated_dataset):
    """
    Rule 3 (boundary check): n = 30 meets threshold and reports %S.
    Arithmetic:
    - ECO x CIP: exactly 30 deduplicated isolates tested.
      n = 30 >= 30 -> reports percentage.
      Display is "70%" and is_sufficient is True.
    """
    matrix = calculate_antibiogram_matrix(
        isolates=hand_calculated_dataset,
        organisms=["ECO"],
        antibiotics=["CIP"],
        config=AntibiogramConfig(min_isolate_threshold=30),
        start_date=date(2026, 1, 1),
        end_date=date(2026, 12, 31),
    )
    cell = matrix.cells[("ECO", "CIP")]
    assert cell.n == 30
    assert cell.is_sufficient is True
    assert cell.display == "70%"
    assert cell.pct_s == pytest.approx(70.0, 0.01)


def test_date_range_filtering():
    """Verify isolates outside analysis window are excluded."""
    isolates = [
        IsolateRecord(
            patient_code="P1",
            organism_code="ECO",
            collection_date=date(2025, 12, 31),
            results={"CIP": "S"},
        ),
        IsolateRecord(
            patient_code="P1",
            organism_code="ECO",
            collection_date=date(2026, 1, 15),
            results={"CIP": "R"},
        ),
        IsolateRecord(
            patient_code="P2",
            organism_code="ECO",
            collection_date=date(2027, 1, 1),
            results={"CIP": "S"},
        ),
    ]
    # Filter only 2026
    deduped = deduplicate_first_isolate(
        isolates, start_date=date(2026, 1, 1), end_date=date(2026, 12, 31)
    )
    assert len(deduped) == 1
    assert deduped[0].patient_code == "P1"
    assert deduped[0].collection_date == date(2026, 1, 15)


def test_zero_tested_antibiotic():
    """Verify antibiotic with 0 tests returns '-' and n=0."""
    stat: CellStat = calculate_cell_stat("ECO", "MEM", [])
    assert stat.n == 0
    assert stat.display == "-"
    assert stat.pct_s is None
    assert stat.is_sufficient is False


def test_custom_threshold_configuration():
    """Verify configurable threshold behaves correctly with custom value."""
    # 10 isolates: 8 S, 2 R
    results = ["S"] * 8 + ["R"] * 2
    # Default threshold 30 -> insufficient n
    default_stat = calculate_cell_stat("ECO", "CIP", results, AntibiogramConfig())
    assert default_stat.is_sufficient is False
    assert default_stat.display == "insufficient n"

    # Custom threshold 10 -> reports 80%
    custom_stat = calculate_cell_stat(
        "ECO", "CIP", results, AntibiogramConfig(min_isolate_threshold=10)
    )
    assert custom_stat.is_sufficient is True
    assert custom_stat.display == "80%"
    assert custom_stat.pct_s == 80.0


def test_flag_rule_triggers_when_drop_ge_10_and_both_n_ge_30():
    """
    Scope 5 Flag rule:
    Mark a pair when %S falls by >= 10 percentage points between consecutive quarters,
    ONLY if both quarters meet the minimum-n rule (n >= 30).
    Display n beside every flag.
    """
    records: list[IsolateRecord] = []

    # 2026-Q1 (Jan-Mar): 40 isolates, 32 'S' (80% S, n=40 >= 30)
    for i in range(1, 41):
        interp = "S" if i <= 32 else "R"
        records.append(
            IsolateRecord(
                patient_code=f"P-Q1-{i:03d}",
                organism_code="ECO",
                collection_date=date(2026, 2, 10),
                results={"CIP": interp},
            )
        )

    # 2026-Q2 (Apr-Jun): 35 isolates, 21 'S' (60% S, n=35 >= 30)
    # Drop = 80.0 - 60.0 = 20.0 percentage points (>= 10.0 threshold)
    for i in range(1, 36):
        interp = "S" if i <= 21 else "R"
        records.append(
            IsolateRecord(
                patient_code=f"P-Q2-{i:03d}",
                organism_code="ECO",
                collection_date=date(2026, 5, 12),
                results={"CIP": interp},
            )
        )

    trend: OrganismAntibioticTrend = calculate_quarterly_trend(
        isolates=records,
        organism_code="ECO",
        antibiotic_code="CIP",
        config=AntibiogramConfig(min_isolate_threshold=30, trend_flag_threshold=10.0),
    )

    assert trend.has_flags is True
    assert len(trend.points) == 2
    q1, q2 = trend.points[0], trend.points[1]

    assert q1.quarter == "2026-Q1"
    assert q1.is_sufficient is True
    assert q1.n == 40
    assert q1.pct_s == pytest.approx(80.0)
    assert q1.is_flagged is False

    assert q2.quarter == "2026-Q2"
    assert q2.is_sufficient is True
    assert q2.n == 35
    assert q2.pct_s == pytest.approx(60.0)
    assert q2.is_flagged is True
    assert q2.drop_from_previous == pytest.approx(20.0)
    assert q2.prev_n == 40
    # Must display n beside every flag
    assert "n=40" in q2.flag_message and "n=35" in q2.flag_message


def test_flag_rule_does_not_trigger_if_either_quarter_under_30():
    """
    Flag rule constraint: Drop >= 10 MUST NOT be flagged if either quarter has n < 30.
    """
    records: list[IsolateRecord] = []

    # 2026-Q1: 40 isolates, 80% S (n=40 >= 30)
    for i in range(1, 41):
        interp = "S" if i <= 32 else "R"
        records.append(
            IsolateRecord(
                patient_code=f"P-Q1-{i:03d}",
                organism_code="ECO",
                collection_date=date(2026, 2, 10),
                results={"CIP": interp},
            )
        )

    # 2026-Q2: 25 isolates (n=25 < 30), 10 'S' (40% S)
    # Drop = 80 - 40 = 40 pp, but Q2 has n=25 < 30!
    for i in range(1, 26):
        interp = "S" if i <= 10 else "R"
        records.append(
            IsolateRecord(
                patient_code=f"P-Q2-{i:03d}",
                organism_code="ECO",
                collection_date=date(2026, 5, 12),
                results={"CIP": interp},
            )
        )

    trend: OrganismAntibioticTrend = calculate_quarterly_trend(
        isolates=records,
        organism_code="ECO",
        antibiotic_code="CIP",
        config=AntibiogramConfig(min_isolate_threshold=30, trend_flag_threshold=10.0),
    )

    assert trend.has_flags is False
    assert trend.points[1].is_flagged is False
    assert trend.points[1].display == "insufficient n"


def test_flag_rule_does_not_trigger_for_drop_under_threshold():
    """
    Drop < 10 percentage points should not trigger flag even when both n >= 30.
    """
    records: list[IsolateRecord] = []

    # 2026-Q1: 30 isolates, 24 'S' (80.0% S, n=30)
    for i in range(1, 31):
        records.append(
            IsolateRecord(
                patient_code=f"P-Q1-{i:03d}",
                organism_code="ECO",
                collection_date=date(2026, 1, 15),
                results={"CIP": "S" if i <= 24 else "R"},
            )
        )

    # 2026-Q2: 30 isolates, 22 'S' (73.3% S, n=30)
    # Drop = 80.0 - 73.3 = 6.7 pp (< 10 pp threshold)
    for i in range(1, 31):
        records.append(
            IsolateRecord(
                patient_code=f"P-Q2-{i:03d}",
                organism_code="ECO",
                collection_date=date(2026, 4, 15),
                results={"CIP": "S" if i <= 22 else "R"},
            )
        )

    trend: OrganismAntibioticTrend = calculate_quarterly_trend(
        isolates=records,
        organism_code="ECO",
        antibiotic_code="CIP",
        config=AntibiogramConfig(min_isolate_threshold=30, trend_flag_threshold=10.0),
    )

    assert trend.has_flags is False
    assert trend.points[1].is_flagged is False
