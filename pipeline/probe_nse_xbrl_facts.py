import requests,re
S=requests.Session()
H={"User-Agent":"Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/131.0.0.0 Safari/537.36","Accept":"application/json, text/plain, */*","Referer":"https://www.nseindia.in/companies-listing/corporate-filings-shareholding-pattern","Accept-Language":"en-US,en;q=0.9"}
S.get("https://www.nseindia.in/companies-listing/corporate-filings-shareholding-pattern",headers=H,timeout=30)
r=S.get("https://www.nseindia.in/api/corporate-share-holdings-master",params={"index":"equities","symbol":"RELIANCE"},headers=H,timeout=45); print("API",r.status_code)
rows=r.json(); item=next(x for x in rows if x.get("date")=="30-SEP-2026")
x=S.get(item["xbrl"],headers={**H,"Accept":"application/xml,*/*"},timeout=60); print("XML",x.status_code,len(x.content),item["date"],item["xbrl"])
txt=x.text
contexts={}
for cid,body in re.findall(r'<xbrli:context id="([^"]+)">(.*?)</xbrli:context>',txt,re.S):
 contexts[cid]=re.findall(r'<xbrldi:explicitMember[^>]*>([^<]+)</xbrldi:explicitMember>',body)
for tag,cid,val in re.findall(r'<in-bse-shp:([A-Za-z0-9]+) contextRef="([^"]+)"[^>]*>([-+0-9.eE]+)</in-bse-shp:',txt):
 if "Percentage" in tag or tag=="NumberOfShares":
  mem=contexts.get(cid,[])
  if any(z in " ".join(mem) for z in ["InstitutionsForeignMember","InstitutionsDomesticMember","PublicShareholdingMember","ShareholdingOfPromoterAndPromoterGroupMember"]):
   print("FACT",tag,cid,val,mem)
