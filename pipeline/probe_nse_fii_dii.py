import requests
S=requests.Session()
H={"User-Agent":"Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/131.0.0.0 Safari/537.36","Accept":"text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8","Accept-Language":"en-US,en;q=0.9","Referer":"https://www.nseindia.com/"}
for u in ["https://www.nseindia.com/reports/fii-dii","https://www.nseindia.in/reports/fii-dii"]:
 try:
  r=S.get(u,headers=H,timeout=30); print("PAGE",u,r.status_code,r.url,len(r.content),"cookies",S.cookies.get_dict())
 except Exception as e: print("PAGE_ERROR",u,repr(e))
for u in ["https://www.nseindia.in/api/fiidiiTradeNse?csv=true","https://www.nseindia.in/api/fiidiiTradeReact?csv=true","https://www.nseindia.com/api/fiidiiTradeNse?csv=true","https://www.nseindia.com/api/fiidiiTradeReact?csv=true"]:
 try:
  h={**H,"Accept":"text/csv,application/json,*/*","X-Requested-With":"XMLHttpRequest","Referer":"https://www.nseindia.in/reports/fii-dii"}
  r=S.get(u,headers=h,timeout=30); print("API",u,r.status_code,r.url,r.headers.get("content-type"),len(r.content),repr(r.text[:1200]))
 except Exception as e: print("API_ERROR",u,repr(e))
