import requests
import csv
import os
import time

API_KEY = "yLhTOsxAxh2rCpHrpEPneLrSmpdzWJseOj0HT8VG"
BASE_URL = "https://api.data.gov/ed/collegescorecard/v1/schools"

# Fields to fetch from the API
FIELDS = ",".join([
    "school.name",
    "school.city",
    "school.state",
    "school.school_url",
    "school.ownership",
    "school.carnegie_size_setting",
    "latest.admissions.admission_rate.overall",
    "latest.admissions.sat_scores.average.overall",
    "latest.admissions.act_scores.midpoint.cumulative",
    "latest.admissions.sat_scores.25th_percentile.critical_reading",
    "latest.admissions.sat_scores.75th_percentile.critical_reading",
    "latest.cost.tuition.in_state",
    "latest.cost.tuition.out_of_state",
    "latest.student.size",
    "latest.academics.program_percentage.education",
])

def fetch_colleges():
    colleges = []
    page = 0
    per_page = 100
    total = None

    print("Fetching colleges from College Scorecard API...")

    while True:
        params = {
            "api_key": API_KEY,
            "fields": FIELDS,
            "per_page": per_page,
            "page": page,
            # Only include schools that are currently operating
            "school.operating": 1,
            # Only 4-year institutions
            "school.degrees_awarded.predominant": 3,
        }

        try:
            r = requests.get(BASE_URL, params=params, timeout=30)
            r.raise_for_status()
            data = r.json()
        except Exception as e:
            print(f"Error on page {page}: {e}")
            break

        results = data.get("results", [])
        meta    = data.get("metadata", {})

        if total is None:
            total = meta.get("total", 0)
            print(f"Total colleges found: {total}")

        if not results:
            break

        for school in results:
            name     = school.get("school.name", "")
            city     = school.get("school.city", "")
            state    = school.get("school.state", "")
            location = f"{city}, {state}" if city and state else city or state

            # Acceptance rate
            rate = school.get("latest.admissions.admission_rate.overall")
            acceptance = f"{round(rate * 100, 1)}" if rate is not None else ""

            # SAT / ACT
            sat_avg = school.get("latest.admissions.sat_scores.average.overall")
            act_mid = school.get("latest.admissions.act_scores.midpoint.cumulative")
            sat_25  = school.get("latest.admissions.sat_scores.25th_percentile.critical_reading")
            sat_75  = school.get("latest.admissions.sat_scores.75th_percentile.critical_reading")

            test_str = ""
            if sat_25 and sat_75:
                test_str += f"SAT {int(sat_25*2)}-{int(sat_75*2)}"
            elif sat_avg:
                test_str += f"SAT ~{int(sat_avg)}"
            if act_mid:
                if test_str:
                    test_str += f" | ACT ~{int(act_mid)}"
                else:
                    test_str = f"ACT ~{int(act_mid)}"

            # Tuition — prefer out-of-state for private, in-state for public
            ownership = school.get("school.ownership")
            tuition_in  = school.get("latest.cost.tuition.in_state")
            tuition_out = school.get("latest.cost.tuition.out_of_state")

            if ownership == 1:  # public
                tuition = tuition_in or tuition_out or ""
            else:               # private
                tuition = tuition_out or tuition_in or ""

            # Student size
            size = school.get("latest.student.size", "")

            website = school.get("school.school_url", "")
            if website and not website.startswith("http"):
                website = "https://" + website

            if not name:
                continue

            colleges.append({
                "name":            name,
                "location":        location,
                "tuition":         tuition,
                "acceptance_rate": acceptance,
                "avg_act_sat":     test_str,
                "avg_gpa":         "",   # not in API — would need separate source
                "description":     f"{name} is located in {location}.",
                "website":         website,
                "application_url": website,
                "logo_url":        "",
                "img1":            "",
                "img2":            "",
                "img3":            "",
                "img4":            "",
            })

        fetched_so_far = (page + 1) * per_page
        print(f"  Page {page + 1}: fetched {min(fetched_so_far, total)} / {total}")

        if fetched_so_far >= total:
            break

        page += 1
        time.sleep(0.2)  # be polite to the API

    return colleges


def save_csv(colleges, path="data/colleges.csv"):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    fieldnames = [
        "name", "location", "tuition", "acceptance_rate",
        "avg_act_sat", "avg_gpa", "description",
        "website", "application_url",
        "logo_url", "img1", "img2", "img3", "img4"
    ]
    with open(path, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(colleges)
    print(f"\nSaved {len(colleges)} colleges to {path}")


if __name__ == "__main__":
    colleges = fetch_colleges()
    if colleges:
        save_csv(colleges)
        print("Done! Restart your Flask app to load the new data.")
    else:
        print("No colleges fetched — check your API key and internet connection.")
