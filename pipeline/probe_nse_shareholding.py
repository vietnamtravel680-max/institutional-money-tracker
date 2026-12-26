import requests,json
S=requests.Session()
H={"User-Agent":"Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/131.0.0.0 Safari/537.36","Accept":"application/json, text/plain, */*","Referer":"https://www.nseindia.com/companies-listing/corporate-filings-shareholding-pattern","Accept-Language":"en-US,en;q=0.9"}
for u in ["https://www.nseindia.com","https://www.nseindia.com/companies-listing/corporate-filings-shareholding-pattern"]:
 r=S.get(u,headers=H,timeout=30); print("WARM",r.status_code,r.url,len(r.content))
for params in [
 {"index":"equities","symbol":"RELIANCE"},
 {"index":"equities","from_date":"01-10-2026","to_date":"31-12-2026"}
]:
 try:
  r=S.get("https://www.nseindia.com/api/corporate-share-holdings-master",params=params,headers=H,timeout=45)
  print("API",r.status_code,r.url,r.headers.get("content-type"),len(r.content),repr(r.text[:3500]))
  if r.ok:
   data=r.json(); print("TYPE",type(data).__name__,"LEN",len(data) if isinstance(data,list) else list(data)[:10])
   if isinstance(data,list) and data:
    print("FIRST",json.dumps(data[0])[:2500])
    x=data[0].get("xbrl")
    if x:
     z=S.get(x,headers={**H,"Accept":"application/xml,*/*"},timeout=60)
     print("XBRL",z.status_code,z.url,len(z.content),z.text[:5000])
 except Exception as e: print("ERROR",repr(e))
