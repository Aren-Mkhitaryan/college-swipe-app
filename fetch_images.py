"""
fetch_images.py
---------------
Uses Wikipedia's REST API (page summary) which returns the main/hero image
for any article — much more reliable than the image list approach.

Run: python fetch_images.py
Requires: pip install requests
"""

import csv
import requests
import time
import re

INPUT  = "data/colleges.csv"
OUTPUT = "data/colleges.csv"

HEADERS = {
    "User-Agent": "CollegeSwipeApp/1.0 (student project; python requests)"
}

NAME_OVERRIDES = {
    "UCLA":             "University of California, Los Angeles",
    "UC Berkeley":      "University of California, Berkeley",
    "UC San Diego":     "University of California, San Diego",
    "UC Davis":         "University of California, Davis",
    "UC Santa Barbara": "University of California, Santa Barbara",
    "UC Irvine":        "University of California, Irvine",
    "UNC":              "University of North Carolina at Chapel Hill",
    "NYU":              "New York University",
    "USC":              "University of Southern California",
    "BU":               "Boston University",
    "CMU":              "Carnegie Mellon University",
    "MIT":              "Massachusetts Institute of Technology",
    "Georgia Tech":     "Georgia Institute of Technology",
}


def wiki_summary(title):
    encoded = title.replace(" ", "_")
    url = f"https://en.wikipedia.org/api/rest_v1/page/summary/{encoded}"
    try:
        r = requests.get(url, headers=HEADERS, timeout=10)
        if r.status_code == 200:
            return r.json()
    except:
        pass
    return None


def search_wiki_title(name):
    url = "https://en.wikipedia.org/w/api.php"
    params = {
        "action": "query",
        "list": "search",
        "srsearch": name,
        "srlimit": 3,
        "format": "json",
    }
    try:
        r = requests.get(url, params=params, headers=HEADERS, timeout=10)
        results = r.json().get("query", {}).get("search", [])
        name_words = set(name.lower().split())
        for result in results:
            title_words = set(result["title"].lower().split())
            if name_words & title_words:
                return result["title"]
        if results:
            return results[0]["title"]
    except:
        pass
    return None


def get_page_images(title):
    url = "https://en.wikipedia.org/w/api.php"
    params = {
        "action": "query",
        "titles": title,
        "prop": "images",
        "imlimit": 50,
        "format": "json",
    }
    try:
        r = requests.get(url, params=params, headers=HEADERS, timeout=10)
        pages = r.json().get("query", {}).get("pages", {})
        for page in pages.values():
            return [img["title"] for img in page.get("images", [])]
    except:
        pass
    return []


def get_image_url(filename):
    url = "https://en.wikipedia.org/w/api.php"
    params = {
        "action": "query",
        "titles": filename,
        "prop": "imageinfo",
        "iiprop": "url",
        "iiurlwidth": 900,
        "format": "json",
    }
    try:
        r = requests.get(url, params=params, headers=HEADERS, timeout=10)
        pages = r.json().get("query", {}).get("pages", {})
        for page in pages.values():
            info = page.get("imageinfo", [])
            if info:
                return info[0].get("thumburl") or info[0].get("url", "")
    except:
        pass
    return ""


def hero_from_thumb(thumb_src):
    """Convert Wikipedia thumbnail URL to full-size image URL."""
    if not thumb_src:
        return ""
    full = re.sub(r'/\d+px-[^/]+$', '', thumb_src)
    full = full.replace('/thumb/', '/')
    return full if full else thumb_src


def fetch_for_college(college_name):
    search_name = NAME_OVERRIDES.get(college_name, college_name)

    # Try direct REST summary first (fastest)
    data = wiki_summary(search_name)
    if not data or data.get("type") == "disambiguation":
        title = search_wiki_title(search_name)
        if title:
            data = wiki_summary(title)

    if not data:
        return "", "", ""

    wiki_title = data.get("title", search_name)
    hero = hero_from_thumb(
        data.get("thumbnail", {}).get("source", "")
    )

    # Scan page for logo and a second campus photo
    time.sleep(0.2)
    images = get_page_images(wiki_title)

    logo_url    = ""
    campus_urls = []

    logo_kw = ["seal", "logo", "crest", "shield", "emblem", "insignia"]
    skip_kw = ["map", "flag", "diagram", "portrait", "headshot", "graph",
               "chart", "button", "commons", "wikidata", "icon", "signature",
               "logo", "seal", "crest"]

    for img in images:
        n = img.lower()
        # Logo pass
        if not logo_url and any(k in n for k in logo_kw):
            u = get_image_url(img)
            if u:
                logo_url = u
                time.sleep(0.1)
            continue
        # Campus pass
        if any(k in n for k in skip_kw):
            continue
        if not (n.endswith(".jpg") or n.endswith(".jpeg") or n.endswith(".png")):
            continue
        u = get_image_url(img)
        if u and u != hero:
            campus_urls.append(u)
            time.sleep(0.1)
        if len(campus_urls) >= 1:
            break

    img1 = hero
    img2 = campus_urls[0] if campus_urls else ""
    return logo_url, img1, img2


def run():
    with open(INPUT, newline="", encoding="utf-8") as f:
        rows = list(csv.DictReader(f))

    if not rows:
        print("No colleges in CSV.")
        return

    fieldnames = list(rows[0].keys())
    for field in ["logo_url", "img1", "img2", "img3", "img4"]:
        if field not in fieldnames:
            fieldnames.append(field)

    total = len(rows)
    print(f"Fetching images for {total} colleges...\n")

    for i, row in enumerate(rows):
        name = row.get("name", "").strip()
        if not name:
            continue

        if row.get("img1", "").strip():
            print(f"  [{i+1}/{total}] {name} — already has image, skipping")
            continue

        print(f"  [{i+1}/{total}] {name}...", end=" ", flush=True)

        try:
            logo, img1, img2 = fetch_for_college(name)
            row["logo_url"] = logo
            row["img1"]     = img1
            row["img2"]     = img2
            row["img3"]     = ""
            row["img4"]     = ""
            found = sum(1 for x in [logo, img1, img2] if x)
            print(f"✓ {found} image(s)")
        except Exception as e:
            print(f"✗ {e}")

        if (i + 1) % 10 == 0:
            with open(OUTPUT, "w", newline="", encoding="utf-8") as f:
                writer = csv.DictWriter(f, fieldnames=fieldnames)
                writer.writeheader()
                writer.writerows(rows)
            print(f"\n  >> Progress saved ({i+1}/{total})\n")

        time.sleep(0.5)

    with open(OUTPUT, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)

    filled = sum(1 for r in rows if r.get("img1", "").strip())
    print(f"\nDone! {filled}/{total} colleges have images.")
    print("Restart Flask to see updates.")


if __name__ == "__main__":
    run()