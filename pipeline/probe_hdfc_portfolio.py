"""Read-only probe for official HDFC November 2026 portfolio workbooks."""
from io import BytesIO
import requests
from openpyxl import load_workbook

FILES = {
"HDFC Defence Fund":"https://files.hdfcfund.com/s3fs-public/2026-12/Monthly%20HDFC%20Defence%20Fund%20-%2030%20November%202026.xlsx?VersionId=s1ApH8OBVF4LwYI2.MaTGpkiyc1jmuOL",
"HDFC Flexi Cap Fund":"https://files.hdfcfund.com/s3fs-public/2026-12/Monthly%20HDFC%20Flexi%20Cap%20Fund%20-%2030%20November%202026.xlsx?VersionId=OpbPrKm0L08C5oQW55TJ2NkfODnlXdKn",
"HDFC Focused Fund":"https://files.hdfcfund.com/s3fs-public/2026-12/Monthly%20HDFC%20Focused%20Fund%20-%2030%20November%202026.xlsx?VersionId=I6YQTisTyHOGyQ36yx4ffTW0ppv4qql9",
"HDFC Mid Cap Fund":"https://files.hdfcfund.com/s3fs-public/2026-12/Monthly%20HDFC%20Mid%20Cap%20Fund%20-%2030%20November%202026.xlsx?VersionId=2JU5JAode9EkbVyx3ZNkl6gBWCPdFTOc",
"HDFC Pharma and Healthcare Fund":"https://files.hdfcfund.com/s3fs-public/2026-12/Monthly%20HDFC%20Pharma%20and%20Healthcare%20Fund%20-%2030%20November%202026.xlsx?VersionId=XFlkDeO7nn6bPMcj2QV1zYpEleyhfVx.",
"HDFC Transportation and Logistics Fund":"https://files.hdfcfund.com/s3fs-public/2026-12/Monthly%20HDFC%20Transportation%20and%20Logistics%20Fund%20-%2030%20November%202026.xlsx?VersionId=VDVw7gP2jkg7.z5Vh71AngKOp81hgcmq",
"HDFC Value Fund":"https://files.hdfcfund.com/s3fs-public/2026-12/Monthly%20HDFC%20Value%20Fund%20-%2030%20November%202026.xlsx?VersionId=3RTkRvWh0mnQ9AhroUL7bywv7byPIms0",
}
def main():
    for scheme,url in FILES.items():
        r=requests.get(url,timeout=90,headers={"User-Agent":"InstitutionalMoneyTracker/1.0"})
        print("FILE",scheme,"HTTP",r.status_code,"BYTES",len(r.content),"URL",url)
        r.raise_for_status()
        wb=load_workbook(BytesIO(r.content),read_only=True,data_only=True)
        print("SHEETS",scheme,wb.sheetnames)
        for sn in wb.sheetnames[:3]:
            ws=wb[sn]
            for rn,row in enumerate(ws.iter_rows(min_row=1,max_row=18,values_only=True),1):
                print("TOPROW",scheme,sn,rn,[str(v or "") for v in list(row)[:18]])
            ws=wb[sn]
            found=False
            for rn,row in enumerate(ws.iter_rows(min_row=1,max_row=min(ws.max_row or 1,60),values_only=True),1):
                vals=[str(v or "").strip() for v in row]
                joined=" | ".join(vals).lower()
                if "isin" in joined and ("quantity" in joined or "qty" in joined) and ("market value" in joined or "market val" in joined):
                    print("HEADER",scheme,sn,rn,vals[:16])
                    for sample in ws.iter_rows(min_row=rn+1,max_row=rn+4,values_only=True):
                        print("SAMPLE",scheme,sn,[str(v or "") for v in list(sample)[:16]])
                    found=True
                    break
            if found: break
        wb.close()
if __name__=="__main__": main()
