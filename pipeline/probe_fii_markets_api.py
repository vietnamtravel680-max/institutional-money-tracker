import requests,json
BASE="https://fii.markets/api/v1"
for path in [
 "",
 "/openapi.json",
 "/docs",
 "/datasets",
 "/market-fii-dii-flow?from=2026-12-24&to=2026-12-24",
 "/market-fii-dii-flow?limit=10",
 "/fii-dii?from=2026-12-24&to=2026-12-24",
 "/fii-dii/daily?from=2026-12-01&to=2026-12-24",
 "/fpi/daily?from=2026-12-01&to=2026-12-24",
 "/dii/categories?from=2026-12-01&to=2026-12-24",
 "/latest",
]:
 try:
  r=requests.get(BASE+path,headers={"User-Agent":"InstitutionalMoneyTracker/1.0","Accept":"application/json"},timeout=45)
  print("\nENDPOINT",BASE+path,"STATUS",r.status_code,"TYPE",r.headers.get("content-type"),"LEN",len(r.content))
  print(r.text[:12000])
 except Exception as e: print("ERROR",path,repr(e))
