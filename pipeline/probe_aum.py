"""Diagnostic-only probe for AMFI's official scheme-wise Average AUM API.

This script performs GET requests only and prints response structure/sample rows.
It does not connect to Supabase or write project data.
"""
import json
import requests

BASE = "https://www.amfiindia.com"
HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/124.0.0.0 Safari/537.36",
    "Accept": "application/json, text/plain, */*",
    "Referer": f"{BASE}/aum-data/average-aum",
}

def get_json(path, params=None):
    response = requests.get(BASE + path, params=params, headers=HEADERS, timeout=60)
    print(f"GET {response.url} -> HTTP {response.status_code}; content-type={response.headers.get('content-type')}")
    response.raise_for_status()
    return response.json()

def main():
    years_raw = get_json("/api/average-aum-fundwise")
    years = years_raw.get("data", years_raw) if isinstance(years_raw, dict) else years_raw
    print("FINANCIAL_YEARS_TYPE:", type(years).__name__)
    print("FINANCIAL_YEARS_SAMPLE:", json.dumps(years[:5] if isinstance(years, list) else years, ensure_ascii=False)[:5000])
    if not isinstance(years, list) or not years:
        raise RuntimeError("No financial years returned from AMFI.")

    fy_id = years[0]["id"]
    periods_raw = get_json("/api/average-aum-fundwise", {"fyId": fy_id})
    periods_obj = periods_raw.get("data", periods_raw) if isinstance(periods_raw, dict) else periods_raw
    print("PERIODS_SAMPLE:", json.dumps(periods_obj, ensure_ascii=False)[:5000])
    periods = periods_obj.get("periods", []) if isinstance(periods_obj, dict) else []
    if not periods:
        raise RuntimeError("No periods returned for latest AMFI financial year.")

    period_id = periods[0]["id"]
    scheme_raw = get_json("/api/average-aum-schemewise", {
        "strType": "Categorywise", "fyId": fy_id, "periodId": period_id, "MF_ID": "0"
    })
    data = scheme_raw.get("data", scheme_raw) if isinstance(scheme_raw, dict) else scheme_raw
    print("SCHEME_RESPONSE_TYPE:", type(data).__name__)
    print("SCHEME_TOP_LEVEL_KEYS:", list(scheme_raw.keys()) if isinstance(scheme_raw, dict) else "list")
    print("SCHEME_CATEGORY_COUNT:", len(data) if isinstance(data, list) else "n/a")
    print("SCHEME_SAMPLE:", json.dumps(data[:3] if isinstance(data, list) else data, ensure_ascii=False)[:12000])

if __name__ == "__main__":
    main()
