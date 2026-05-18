import csv
import re
import os

INPUT  = "data/colleges.csv"
OUTPUT = "data/colleges.csv"  # overwrites in place


def estimate_gpa(sat_str, act_str, acceptance_str):
    """
    Estimate avg GPA from SAT, ACT, and acceptance rate.
    Logic based on published correlations between test scores and GPA.

    SAT (out of 1600) → GPA scale:
        1550+  → ~4.2  (highly selective, weighted GPA)
        1450-1549 → ~4.0
        1350-1449 → ~3.85
        1250-1349 → ~3.70
        1150-1249 → ~3.50
        1050-1149 → ~3.30
        950-1049  → ~3.10
        850-949   → ~2.90
        below 850 → ~2.70

    ACT (out of 36) → similar scale
    Acceptance rate used as a secondary adjustment.
    """

    sat_score = None
    act_score = None

    # ── Parse SAT ──
    # handles "SAT 1400-1550", "SAT ~1450", "SAT 1400-1550 | ACT ~32"
    if sat_str:
        sat_match = re.search(r'SAT\s*[~]?(\d{3,4})(?:\s*[-–]\s*(\d{3,4}))?', sat_str)
        if sat_match:
            lo = int(sat_match.group(1))
            hi = int(sat_match.group(2)) if sat_match.group(2) else lo
            sat_score = (lo + hi) / 2

    # ── Parse ACT ──
    if act_str:
        act_match = re.search(r'ACT\s*[~]?(\d{1,2})(?:\s*[-–]\s*(\d{1,2}))?', act_str)
        if act_match:
            lo = int(act_match.group(1))
            hi = int(act_match.group(2)) if act_match.group(2) else lo
            act_score = (lo + hi) / 2

    # Convert ACT to SAT equivalent if no SAT available
    # (Using College Board concordance table approximation)
    if sat_score is None and act_score is not None:
        act_to_sat = {
            36: 1590, 35: 1540, 34: 1500, 33: 1460, 32: 1430,
            31: 1400, 30: 1370, 29: 1340, 28: 1310, 27: 1280,
            26: 1240, 25: 1210, 24: 1180, 23: 1140, 22: 1110,
            21: 1080, 20: 1040, 19: 1010, 18:  970, 17:  930,
            16:  890, 15:  850, 14:  800, 13:  760, 12:  710,
        }
        key = min(36, max(12, round(act_score)))
        sat_score = act_to_sat.get(key, 1000)

    # ── Parse acceptance rate ──
    acceptance = None
    if acceptance_str:
        try:
            acceptance = float(acceptance_str)
        except ValueError:
            pass

    # ── Base GPA from SAT ──
    if sat_score is not None:
        if sat_score >= 1550:
            gpa = 4.20
        elif sat_score >= 1500:
            gpa = 4.10
        elif sat_score >= 1450:
            gpa = 4.00
        elif sat_score >= 1400:
            gpa = 3.90
        elif sat_score >= 1350:
            gpa = 3.80
        elif sat_score >= 1300:
            gpa = 3.70
        elif sat_score >= 1250:
            gpa = 3.60
        elif sat_score >= 1200:
            gpa = 3.50
        elif sat_score >= 1150:
            gpa = 3.35
        elif sat_score >= 1100:
            gpa = 3.20
        elif sat_score >= 1050:
            gpa = 3.10
        elif sat_score >= 1000:
            gpa = 3.00
        elif sat_score >= 950:
            gpa = 2.85
        elif sat_score >= 900:
            gpa = 2.70
        else:
            gpa = 2.50
    else:
        # No test score data — use acceptance rate only
        if acceptance is not None:
            if acceptance <= 5:
                gpa = 4.15
            elif acceptance <= 10:
                gpa = 3.90
            elif acceptance <= 20:
                gpa = 3.70
            elif acceptance <= 35:
                gpa = 3.50
            elif acceptance <= 50:
                gpa = 3.20
            elif acceptance <= 70:
                gpa = 3.00
            else:
                gpa = 2.75
        else:
            gpa = 3.00  # default fallback

    # ── Acceptance rate adjustment (±0.1) ──
    # Very selective schools tend to have higher GPAs than test scores alone suggest
    if acceptance is not None:
        if acceptance <= 5:
            gpa = min(4.30, gpa + 0.10)
        elif acceptance <= 10:
            gpa = min(4.20, gpa + 0.05)
        elif acceptance > 70:
            gpa = max(2.40, gpa - 0.05)

    return round(gpa, 2)


def fill_gpas(input_path, output_path):
    with open(input_path, newline="", encoding="utf-8") as f:
        rows = list(csv.DictReader(f))

    if not rows:
        print("No data found in CSV.")
        return

    fieldnames = list(rows[0].keys())
    if "avg_gpa" not in fieldnames:
        fieldnames.append("avg_gpa")

    filled  = 0
    skipped = 0

    for row in rows:
        existing = row.get("avg_gpa", "").strip()
        if existing:
            skipped += 1
            continue  # already has a GPA, don't overwrite

        sat_str        = row.get("avg_act_sat", "")
        acceptance_str = row.get("acceptance_rate", "")

        gpa = estimate_gpa(sat_str, sat_str, acceptance_str)
        row["avg_gpa"] = gpa
        filled += 1

    with open(output_path, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)

    print(f"Done!")
    print(f"  GPAs filled:   {filled}")
    print(f"  GPAs kept:     {skipped}")
    print(f"  Total colleges: {len(rows)}")
    print(f"  Saved to: {output_path}")


if __name__ == "__main__":
    if not os.path.exists(INPUT):
        print(f"ERROR: {INPUT} not found.")
        print("Make sure you've run import_colleges.py first.")
    else:
        print(f"Reading {INPUT}...")
        fill_gpas(INPUT, OUTPUT)
        print("\nRestart your Flask app to load the updated data.")
