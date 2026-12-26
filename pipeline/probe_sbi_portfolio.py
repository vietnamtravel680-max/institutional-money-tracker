"""Read-only probe of SBI Mutual Fund's official all-schemes monthly workbook."""
from __future__ import annotations
from io import BytesIO
import requests
from openpyxl import load_workbook

URL = "https://www.sbimf.com/docs/default-source/scheme-portfolios/all-schemes-monthly-portfolio---as-on-30th-november-2026178a56e5-b4b8-4f5f-9e4d-94d0d77aaa7c.xlsx?sfvrsn=1891a80e_2"
HEADERS = {"User-Agent": "InstitutionalMoneyTracker/1.0 (public data research)"}

def clean(value):
    return " ".join(str(value).split()) if value is not None else ""

def main():
    response = requests.get(URL, headers=HEADERS, timeout=90)
    print("SOURCE:", URL)
    print("HTTP:", response.status_code, "BYTES:", len(response.content),
          "CONTENT_TYPE:", response.headers.get("content-type"))
    response.raise_for_status()
    wb = load_workbook(BytesIO(response.content), read_only=True, data_only=True)
    print("SHEET_COUNT:", len(wb.sheetnames))
    print("SHEETS:", wb.sheetnames[:160])
    for sheet_name in ["Index", "SFLEXI", "SMIDCAP", "SCF"]:
        if sheet_name in wb.sheetnames:
            ws = wb[sheet_name]
            print(f"DETAIL_SHEET: {sheet_name}")
            for ridx, row in enumerate(ws.iter_rows(min_row=1, max_row=15, values_only=True), 1):
                print(f"ROW[{sheet_name}:{ridx}]:", [clean(v) for v in row[:14]])
    found = 0
    for sheet_name in wb.sheetnames:
        ws = wb[sheet_name]
        candidate = None
        for idx, row in enumerate(ws.iter_rows(min_row=1, max_row=min(ws.max_row or 1, 80), values_only=True), 1):
            cells = [clean(v) for v in row]
            joined = " | ".join(cells).lower()
            if "isin" in joined and any(x in joined for x in ("market value", "value", "% to nav", "% of nav", "quantity", "qty")):
                candidate = (idx, cells)
                break
        if candidate:
            found += 1
            if found <= 5:
                print(f"HEADER_SAMPLE[{sheet_name}] row={candidate[0]}: {candidate[1][:24]}")
    print("SHEETS_WITH_POTENTIAL_HOLDINGS_HEADER:", found)
    wb.close()

if __name__ == "__main__":
    main()
