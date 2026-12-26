"""Map disclosed portfolio ISINs to NSE symbols using NSE's official equity master."""
import csv, io, os, requests
from supabase import create_client

URL="https://archives.nseindia.com/content/equities/EQUITY_L.csv"
HEADERS={"User-Agent":"Mozilla/5.0 InstitutionalMoneyTracker/1.0","Referer":"https://www.nseindia.com/"}

def main():
    sb=create_client(os.environ["SUPABASE_URL"],os.environ["SUPABASE_SERVICE_ROLE_KEY"])
    latest=sb.table("portfolio_snapshots").select("report_month").order("report_month",desc=True).limit(1).execute().data
    if not latest: raise RuntimeError("No portfolio snapshots found.")
    month=latest[0]["report_month"]
    isins=set()
    for start in range(0,20000,1000):
        res=sb.table("portfolio_snapshots").select("isin,security_name_raw").eq("report_month",month).range(start,start+999).execute().data or []
        isins.update(str(x["isin"]).strip().upper() for x in res if x.get("isin"))
        if len(res)<1000: break
    print("REPORT_MONTH",month,"UNIQUE_ISINS",len(isins))
    r=requests.get(URL,headers=HEADERS,timeout=60); print("NSE_EQUITY_MASTER",r.status_code,len(r.content)); r.raise_for_status()
    reader=csv.DictReader(io.StringIO(r.content.decode("utf-8-sig",errors="replace")))
    headers=reader.fieldnames or []
    print("CSV_HEADERS",headers)
    def key(s): return "".join(ch for ch in s.upper() if ch.isalnum())
    def col(*needles):
        return next((h for h in headers if any(n in key(h) for n in needles)),None)
    symbol_col=col("SYMBOL")
    name_col=col("NAMEOFCOMPANY","COMPANYNAME")
    isin_col=col("ISINNUMBER","ISIN")
    series_col=col("SERIES")
    if not all([symbol_col,name_col,isin_col]): raise RuntimeError(f"Unexpected NSE equity master columns: {headers}")
    mapped={}
    for row in reader:
        isin=(row.get(isin_col) or "").strip().upper()
        symbol=(row.get(symbol_col) or "").strip().upper()
        if isin in isins and symbol and (not series_col or (row.get(series_col) or "").strip().upper()=="EQ"):
            mapped[isin]={"isin":isin,"security_name":(row.get(name_col) or "").strip(),"issuer_name":(row.get(name_col) or "").strip(),"nse_symbol":symbol,"instrument_type":"EQUITY"}
    print("MAPPED_ISINS",len(mapped),"UNMAPPED",len(isins-set(mapped)))
    if mapped:
        values=list(mapped.values())
        for start in range(0,len(values),500):
            sb.table("securities").upsert(values[start:start+500],on_conflict="isin").execute()
    print("UPSERTED_SECURITIES",len(mapped))

if __name__=="__main__": main()
