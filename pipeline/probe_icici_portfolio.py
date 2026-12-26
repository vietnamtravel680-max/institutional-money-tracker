"""Inspect the official ICICI Prudential November 2026 monthly portfolio ZIP."""
from io import BytesIO
from zipfile import ZipFile
import requests
from openpyxl import load_workbook

URL = "https://www.icicipruamc.com/blob/downloads/Files/Monthly%20Portfolio%20Disclosures/2026/Nov/Monthly-Portfolio-Disclosure-November-2026.zip"

def main():
    r=requests.get(URL,timeout=180,headers={"User-Agent":"InstitutionalMoneyTracker/1.0"})
    print("HTTP",r.status_code,"BYTES",len(r.content),"CONTENT_TYPE",r.headers.get("content-type"))
    r.raise_for_status()
    z=ZipFile(BytesIO(r.content))
    names=z.namelist()
    print("ZIP_ENTRIES",len(names))
    for n in names[:150]:
        print("ENTRY",n)
    excel=[n for n in names if n.lower().endswith((".xlsx",".xlsm"))]
    print("OPENPYXL_FILES",len(excel))
    for n in excel[:5]:
        data=z.read(n)
        wb=load_workbook(BytesIO(data),read_only=True,data_only=True)
        print("WORKBOOK",n,"SHEETS",wb.sheetnames[:20])
        for sn in wb.sheetnames[:3]:
            ws=wb[sn]
            for rn,row in enumerate(ws.iter_rows(min_row=1,max_row=min(ws.max_row or 1,40),values_only=True),1):
                vals=[str(v or "").strip() for v in row]
                low=[v.lower() for v in vals]
                if any("isin" in x for x in low) and any("quantity" in x or "qty" in x for x in low) and any("market" in x and "value" in x for x in low):
                    print("HEADER",sn,rn,vals[:25])
                    for sample in ws.iter_rows(min_row=rn+1,max_row=rn+3,values_only=True):
                        print("SAMPLE",sn,[str(v or "") for v in list(sample)[:25]])
                    break
        wb.close()
if __name__=="__main__": main()
