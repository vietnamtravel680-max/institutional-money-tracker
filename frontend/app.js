(() => {
  "use strict";
  const config = window.APP_CONFIG || {};
  const root = (config.supabaseUrl || "").replace(/\/$/, "") + "/rest/v1/";
  const headers = { apikey: config.supabasePublishableKey, Authorization: "Bearer " + config.supabasePublishableKey, Accept: "application/json" };
  const $ = (s) => document.querySelector(s);
  const state = { securities: [], securityByIsin: new Map(), latestOwnership: [], ownershipChanges: [], topFunds: [], allTopFunds: [], navRows: [], navFiltered: [], navPage: 0, stockRange: "3Y", flowRange: "3Y", stockInvestorView: "combined", stockHistoryRows: [], stockPriceRows: [], compareRows: [], selectedStock: null, selectedFund: null, currentFundPositions: [], currentFundChanges: [], portfolioChangeRows: [], portfolioLatestHoldings: [], portfolioChangeMonth: null, portfolioChangeFundCount: null, portfolioHoldingsPeriods: [], portfolioChangePeriods: [], portfolioHoldingMonth: null, fundRange: "3Y", screenSide: "all", screenInvestor: "net", screenRows: [], opportunityRows: [], opportunitySort: "score", monthlyCategoryAum: [], monthlyAumSelection: "__ALL__", rankingPoolDate: null, rankingPoolCount: null, rankingPoolLoading: false };
  const PAGE_SIZE = 50;
  const fmt = (v, digits=2) => v == null || !Number.isFinite(Number(v)) ? "—" : Number(v).toLocaleString("en-IN", {minimumFractionDigits:digits, maximumFractionDigits:digits});
  const compact = (v) => {
    if (v == null || !Number.isFinite(Number(v))) return "—";
    const n = Number(v), a = Math.abs(n);
    if (a >= 1e7) return (n/1e7).toLocaleString("en-IN",{maximumFractionDigits:2})+" Cr";
    if (a >= 1e5) return (n/1e5).toLocaleString("en-IN",{maximumFractionDigits:2})+" L";
    return n.toLocaleString("en-IN",{maximumFractionDigits:0});
  };
  const pct = (v) => v == null ? "—" : fmt(v,2)+"%";
  const pp = (v) => v == null ? "—" : (Number(v)>0?"+":"")+fmt(v,2)+" pp";
  const sharesCr = (v) => v == null ? "—" : (Number(v)/1e7).toLocaleString("en-IN",{maximumFractionDigits:2})+" Cr";
  const moneyCr = (v) => v == null ? "—" : (Number(v)/1e7).toLocaleString("en-IN",{maximumFractionDigits:2});
  const dateLabel = (s) => s ? new Date(s+"T00:00:00").toLocaleDateString("en-IN",{day:"2-digit",month:"short",year:"numeric"}) : "—";

  function downloadCsv(filename, rows) {
    if(!rows||!rows.length)return;
    const csv=rows.map(row=>row.map(value=>{
      const text=value==null?"":String(value);
      return '"'+text.replace(/"/g,'""')+'"';
    }).join(",")).join("\r\n");
    const blob=new Blob([String.fromCharCode(0xFEFF),csv],{type:"text/csv;charset=utf-8"});
    const url=URL.createObjectURL(blob),a=document.createElement("a");
    a.href=url;a.download=filename;document.body.append(a);a.click();a.remove();
    setTimeout(()=>URL.revokeObjectURL(url),1000);
  }

  function setStatus(mode, text) { const el=$("#connection-status"); if(!el)return; el.classList.remove("ok","error"); if(mode)el.classList.add(mode); el.textContent=""; const dot=document.createElement("i"); el.append(dot,document.createTextNode(" "+text)); }
  async function getJson(path) {
    const controller=new AbortController(), timer=setTimeout(()=>controller.abort(),45000);
    try {
      const res = await fetch(root+path,{headers,signal:controller.signal});
      if(!res.ok) throw new Error("Supabase "+res.status+" on "+path+": "+(await res.text()).slice(0,180));
      const data=await res.json(); return Array.isArray(data)?data:[];
    } catch(err) {
      if(err.name==="AbortError") throw new Error("Timed out after 45 seconds: "+path);
      throw err;
    } finally { clearTimeout(timer); }
  }
  async function postJson(path, body={}) {
    const controller=new AbortController(), timer=setTimeout(()=>controller.abort(),45000);
    try {
      const res=await fetch(root+path,{method:"POST",headers:{...headers,"Content-Type":"application/json"},body:JSON.stringify(body),signal:controller.signal});
      if(!res.ok)throw new Error("Supabase "+res.status+" on "+path+": "+(await res.text()).slice(0,180));
      const data=await res.json();return Array.isArray(data)?data:[];
    } catch(err) {
      if(err.name==="AbortError")throw new Error("Timed out after 45 seconds: "+path);
      throw err;
    } finally {clearTimeout(timer);}
  }
  async function getAll(path) {
    const all=[];
    for(let start=0; ;start+=1000){
      const res=await fetch(root+path,{headers:{...headers,Range:start+"-"+(start+999)}});
      if(!res.ok) throw new Error("Supabase "+res.status+" on "+path+": "+(await res.text()).slice(0,180));
      const batch=await res.json(); if(!Array.isArray(batch))throw new Error("Unexpected data for "+path);
      all.push(...batch); if(batch.length<1000)break;
    }
    return all;
  }
  function cell(text, cls) { const td=document.createElement("td"); td.textContent=text==null?"—":String(text); if(cls)td.className=cls; return td; }
  function emptyRow(body, cols, text) { if(!body)return; body.replaceChildren(); const tr=document.createElement("tr"),td=cell(text,"empty-cell"); td.colSpan=cols;tr.append(td);body.append(tr); }
  function appendRow(body, cells, className) { const tr=document.createElement("tr"); if(className)tr.className=className; for(const c of cells)tr.append(c instanceof Node?c:cell(c)); body.append(tr); return tr; }
  function svgEl(tag,attrs,text) { const el=document.createElementNS("http://www.w3.org/2000/svg",tag); Object.entries(attrs||{}).forEach(([k,v])=>el.setAttribute(k,String(v))); if(text!=null)el.textContent=text; return el; }
  function tickNum(v) { const a=Math.abs(v); if(a>=1e7)return (v/1e7).toFixed(1)+"Cr";if(a>=1e5)return (v/1e5).toFixed(1)+"L";if(a>=1000)return (v/1000).toFixed(1)+"k";return Number(v).toFixed(1); }


  function axisMonthLabel(label) {
    const value=String(label||"");
    const match=value.match(/(?:\d{1,2}\s+)?([A-Za-z]{3,4})\s+(\d{4})/);
    if(match)return match[1].slice(0,3)+" '"+match[2].slice(-2);
    const iso=value.match(/(\d{4})-(\d{2})-(\d{2})/);
    if(iso){const months=["Jan","Feb","Mar","Apr","May","Jun","Jul","Aug","Sep","Oct","Nov","Dec"];return months[Number(iso[2])-1]+" '"+iso[1].slice(-2);}
    return value;
  }
  function axisDayLabel(label) {
    const value=String(label||"");
    const iso=value.match(/(\d{4})-(\d{2})-(\d{2})/);
    if(iso){const months=["Jan","Feb","Mar","Apr","May","Jun","Jul","Aug","Sep","Oct","Nov","Dec"];return String(Number(iso[3])).padStart(2,"0")+" "+months[Number(iso[2])-1]+" '"+iso[1].slice(-2);}
    const match=value.match(/(\d{1,2})\s+([A-Za-z]{3,4})\s+(\d{4})/);
    if(match)return match[1].padStart(2,"0")+" "+match[2].slice(0,3)+" '"+match[3].slice(-2);
    return value;
  }
  function axisTickLabel(label,mode) {
    return mode==="day"?axisDayLabel(label):axisMonthLabel(label);
  }
  function axisMarks(labels, mode) {
    // Keep month/year axes readable and use fewer, full day-month-year ticks
    // on dense daily histories. First and last observations are always shown.
    const tickCount=mode==="day"?6:8;
    if(labels.length<=tickCount)return labels.map((_,i)=>i);
    return [...new Set(Array.from({length:tickCount},(_,i)=>Math.round(i*(labels.length-1)/(tickCount-1))))];
  }
  function drawGroupedBarChart(id, labels, series, options={}) {
    const svg=$("#"+id);if(!svg)return;svg.replaceChildren();
    const W=options.width||920,H=options.height||280,L=76,R=20,T=20,B=48,pw=W-L-R,ph=H-T-B;
    svg.setAttribute("viewBox","0 0 "+W+" "+H);
    const values=series.flatMap(s=>s.values.filter(v=>v!=null&&Number.isFinite(Number(v))).map(Number));
    if(!labels.length||!values.length){svg.append(svgEl("text",{x:W/2,y:H/2,"text-anchor":"middle",class:"chart-empty-text"},"No verified monthly values are available."));return;}
    let min=Math.min(0,...values),max=Math.max(0,...values);if(min===max){min-=1;max+=1;}
    const span=max-min||1,yAt=v=>T+(max-Number(v))/span*ph,zero=yAt(0);
    for(let i=0;i<=4;i++){
      const v=max-span*i/4,y=T+ph*i/4;
      svg.append(svgEl("line",{x1:L,x2:W-R,y1:y,y2:y,class:"gridline"}));
      svg.append(svgEl("text",{x:L-10,y:y+4,"text-anchor":"end",class:"axis-text"},options.valueFormat?options.valueFormat(v):tickNum(v)));
    }
    svg.append(svgEl("line",{x1:L,x2:W-R,y1:zero,y2:zero,class:"chart-zero"}));
    const groupW=pw/labels.length,seriesCount=series.length,available=groupW*.78,barW=Math.max(2,Math.min(24,available/Math.max(1,seriesCount)));
    labels.forEach((label,i)=>series.forEach((s,j)=>{
      const v=s.values[i];if(v==null||!Number.isFinite(Number(v)))return;
      const groupStart=L+i*groupW+(groupW-available)/2;
      const x=groupStart+j*barW+(available-seriesCount*barW)/2;
      const y=yAt(v),rectY=Math.min(y,zero),height=Math.max(1,Math.abs(zero-y));
      const bar=svgEl("rect",{x,y:rectY,width:barW*.88,height,rx:Math.min(3,barW/4),fill:s.color,class:"bar-mark"});
      bar.append(svgEl("title",{},axisTickLabel(label,options.axisMode)+" · "+s.name+": "+(options.valueFormat?options.valueFormat(v):fmt(v,2))));
      svg.append(bar);
    }));
    axisMarks(labels,options.axisMode).forEach(i=>svg.append(svgEl("text",{x:L+i*groupW+groupW/2,y:H-13,"text-anchor":"middle",class:"axis-text"},axisTickLabel(labels[i],options.axisMode))));
  }

  function drawLineChart(id, labels, series, options={}) {
    const svg=$("#"+id); if(!svg)return; svg.replaceChildren();
    const W=options.width||920,H=options.height||300,L=64,R=18,T=20,B=42, pw=W-L-R,ph=H-T-B;
    svg.setAttribute("viewBox","0 0 "+W+" "+H);
    const values=series.flatMap(s=>s.values.filter(v=>v!=null&&Number.isFinite(Number(v))).map(Number));
    if(!values.length||!labels.length){svg.append(svgEl("text",{x:W/2,y:H/2,"text-anchor":"middle",class:"chart-empty-text"},"No verified history is available for this stock yet."));return;}
    let min=Math.min(0,...values),max=Math.max(0,...values); if(min===max){min-=1;max+=1;} const spread=max-min||1;
    const xAt=i=>labels.length<=1?L+pw/2:L+i*pw/(labels.length-1);
    const yAt=v=>T+(max-Number(v))/spread*ph;
    for(let i=0;i<=4;i++){
      const val=max-spread*i/4,y=T+ph*i/4;
      svg.append(svgEl("line",{x1:L,x2:W-R,y1:y,y2:y,class:"gridline"}));
      svg.append(svgEl("text",{x:L-8,y:y+4,"text-anchor":"end",class:"axis-text"},options.valueFormat?options.valueFormat(val):tickNum(val)));
    }
    if(min<0&&max>0)svg.append(svgEl("line",{x1:L,x2:W-R,y1:yAt(0),y2:yAt(0),class:"chart-zero"}));
    const marks=axisMarks(labels,options.axisMode);
    for(const i of marks)svg.append(svgEl("text",{x:xAt(i),y:H-12,"text-anchor":i===0?"start":i===labels.length-1?"end":"middle",class:"axis-text"},axisTickLabel(labels[i],options.axisMode)));
    series.forEach(s=>{
      let d="", segment=false;
      s.values.forEach((v,i)=>{
        if(v==null||!Number.isFinite(Number(v))){segment=false;return;}
        const p=xAt(i)+","+yAt(v); d+=(segment?" L ":"M ")+p;segment=true;
      });
      svg.append(svgEl("path",{d, class:"series-line",stroke:s.color}));
      if(labels.length<=55) s.values.forEach((v,i)=>{
        if(v==null||!Number.isFinite(Number(v)))return;
        const dot=svgEl("circle",{cx:xAt(i),cy:yAt(v),r:3.3,fill:s.color,class:"series-dot"});
        dot.append(svgEl("title",{},labels[i]+" · "+s.name+": "+(options.valueFormat?options.valueFormat(v):fmt(v,2))));
        svg.append(dot);
      });
    });
  }

  function setStockEmpty(message) {
    state.stockHistoryRows=[];state.stockPriceRows=[];state.stockFundChanges=[];state.stockFundChangeHistory=[];
    $("#selected-stock-name").textContent="Select a stock"; $("#selected-stock-symbol").textContent="—";
    $("#selected-stock-meta").textContent=message||"Quarterly NSE shareholding-pattern disclosures";
    $("#selected-stock-date").textContent="No selected company";
    ["stock-fii-pct","stock-dii-pct","stock-fii-shares","stock-dii-shares","stock-mf-pct","stock-mf-value","stock-fii-value","stock-dii-value","stock-price-date","stock-fii-change","stock-dii-change","stock-fii-shares-change","stock-dii-shares-change","stock-mf-change","stock-net-change","stock-fii-net","stock-dii-net"].forEach(id=>{if($("#"+id))$("#"+id).textContent="—";});
    emptyRow($("#stock-history-body"),19,message||"No quarterly disclosures found.");
    emptyRow($("#stock-funds-body"),3,"No tracked fund portfolio rows found.");
    emptyRow($("#stock-fund-change-body"),8,message||"No monthly mutual-fund changes are available.");
    $("#stock-fund-changes-count").textContent="—";
    ["stock-funds-added","stock-funds-increased","stock-funds-reduced","stock-funds-exited","stock-fund-net-quantity"].forEach(id=>{if($("#"+id))$("#"+id).textContent="—";});
    renderOwnershipComposition({date:null,fiiPct:null,diiPct:null,mfPct:null});
    drawLineChart("stock-ownership-chart",[],[],{});drawLineChart("stock-shares-chart",[],[],{});drawGroupedBarChart("stock-value-chart",[],[],{});drawGroupedBarChart("stock-change-chart",[],[],{});drawGroupedBarChart("stock-fund-chart",[],[],{});drawGroupedBarChart("stock-fund-activity-chart",[],[],{});drawGroupedBarChart("stock-fund-quantity-chart",[],[],{});
  }
  function getRangeCutoff(range) { if(range==="MAX")return null;const d=new Date();d.setMonth(d.getMonth()-(range==="1Y"?12:36));return d.toISOString().slice(0,10); }
  function groupDisclosureRows(rows, prices) {
    const map=new Map();
    rows.forEach(r=>{if(!map.has(r.quarter_end))map.set(r.quarter_end,{date:r.quarter_end});map.get(r.quarter_end)[r.investor_type]=r;});
    const all=[...map.values()].sort((a,b)=>a.date.localeCompare(b.date));
    const priceByQuarter=new Map((prices||[]).map(p=>[p.quarter_end,p]));
    return all.map((q,i)=>{
      const prev=all[i-1]||{};
      const delta=(now,old,key)=>now&&old&&now[key]!=null&&old[key]!=null?Number(now[key])-Number(old[key]):null;
      q.fiiShares=q.FII?.shares_held??null;q.diiShares=q.DII?.shares_held??null;q.mfShares=q.MUTUAL_FUND?.shares_held??null;
      q.fiiPct=q.FII?.holding_pct??null;q.diiPct=q.DII?.holding_pct??null;q.mfPct=q.MUTUAL_FUND?.holding_pct??null;
      q.fiiDelta=delta(q.FII,prev.FII,"shares_held");q.diiDelta=delta(q.DII,prev.DII,"shares_held");q.mfDelta=delta(q.MUTUAL_FUND,prev.MUTUAL_FUND,"shares_held");
      q.fiiPp=delta(q.FII,prev.FII,"holding_pct");q.diiPp=delta(q.DII,prev.DII,"holding_pct");
      q.netDelta=q.fiiDelta==null||q.diiDelta==null?null:q.fiiDelta+q.diiDelta;
      const price=priceByQuarter.get(q.date);q.price=price?Number(price.close_price):null;q.priceDate=price?.price_date||null;q.priceSource=price?.source_url||null;
      q.fiiValue=q.fiiShares!=null&&q.price>0?q.fiiShares*q.price:null;q.diiValue=q.diiShares!=null&&q.price>0?q.diiShares*q.price:null;
      q.fiiValueCr=q.fiiValue==null?null:q.fiiValue/1e7;q.diiValueCr=q.diiValue==null?null:q.diiValue/1e7;
      q.mfValue=q.mfShares!=null&&q.price>0?q.mfShares*q.price:null;q.mfValueCr=q.mfValue==null?null:q.mfValue/1e7;
      q.fiiDeltaValueCr=q.fiiDelta==null||q.price==null?null:q.fiiDelta*q.price/1e7;
      q.diiDeltaValueCr=q.diiDelta==null||q.price==null?null:q.diiDelta*q.price/1e7;
      q.mfDeltaValueCr=q.mfDelta==null||q.price==null?null:q.mfDelta*q.price/1e7;
      q.netDeltaValueCr=q.fiiDeltaValueCr==null||q.diiDeltaValueCr==null?null:q.fiiDeltaValueCr+q.diiDeltaValueCr;
      q.source=q.FII?.source_url||q.DII?.source_url||q.MUTUAL_FUND?.source_url||null;
      return q;
    });
  }
  function renderOwnershipComposition(latest) {
    const svg=$("#ownership-composition-chart"),legend=$("#ownership-composition-legend"),date=$("#ownership-composition-date");
    if(!svg||!legend)return;
    svg.replaceChildren();legend.replaceChildren();
    const fii=latest.fiiPct==null?null:Math.max(0,Number(latest.fiiPct));
    const dii=latest.diiPct==null?null:Math.max(0,Number(latest.diiPct));
    const mf=latest.mfPct==null?null:Math.max(0,Number(latest.mfPct));
    if(fii==null||dii==null||!Number.isFinite(fii)||!Number.isFinite(dii)||fii+dii>100.5){
      svg.append(svgEl("text",{x:360,y:60,"text-anchor":"middle",class:"chart-empty-text"},"A complete FII and DII disclosure is not available."));
      legend.textContent="Ownership composition cannot be calculated from the available filing.";
      if(date)date.textContent="Latest disclosure: "+dateLabel(latest.date);
      return;
    }
    const otherDii=mf==null?null:Math.max(0,dii-mf);
    const remaining=Math.max(0,100-fii-dii);
    const parts=[
      {name:"FII / FPI",value:fii,color:"#3978d7",note:"Foreign institutional ownership"},
      {name:"Mutual funds",value:mf,color:"#a67ed4",note:"Subset of total DII"},
      {name:"Other DII",value:otherDii,color:"#159b82",note:"DII excluding separately reported MF"},
      {name:"Other shareholders",value:remaining,color:"#dce5ec",note:"Residual shareholding"}
    ];
    const known=parts.filter(p=>p.value!=null&&Number.isFinite(p.value));
    let x=8;
    known.forEach(p=>{
      const width=704*p.value/100;
      if(width>0)svg.append(svgEl("rect",{x,y:24,width,height:42,rx:Math.min(8,width/3),fill:p.color}));
      if(width>42)svg.append(svgEl("text",{x:x+width/2,y:50,"text-anchor":"middle",fill:p.color==="#dce5ec"?"#385064":"#ffffff","font-size":"12","font-weight":"800"},p.value.toFixed(1)+"%"));
      x+=width;
    });
    parts.forEach(p=>{
      if(p.value==null)return;
      const item=document.createElement("div");item.className="ownership-legend-item";
      const swatch=document.createElement("i");swatch.className="ownership-legend-swatch";swatch.style.background=p.color;
      const copy=document.createElement("span"),value=document.createElement("b"),note=document.createElement("small");
      value.textContent=p.name+" · "+p.value.toFixed(2)+"%";note.textContent=p.note;copy.append(value,note);item.append(swatch,copy);legend.append(item);
    });
    if(date)date.textContent="Latest disclosure: "+dateLabel(latest.date)+" · total FII + DII: "+(fii+dii).toFixed(2)+"%";
  }

  function renderStockHistory(rows, security, prices) {
    state.stockHistoryRows=rows||[];state.stockPriceRows=prices||[];
    state.stockHistoryRows=rows||[];state.stockPriceRows=prices||[];
    const grouped=groupDisclosureRows(rows,prices);
    const latest=grouped[grouped.length-1],previous=grouped[grouped.length-2];
    if(!latest){setStockEmpty("No stock-level filing is currently matched for this equity. Ownership is unknown here, not zero.");return;}
    const cut=getRangeCutoff(state.stockRange),visible=grouped.filter(q=>!cut||q.date>=cut);
    renderOwnershipComposition(latest);
    $("#selected-stock-name").textContent=security.security_name||security.issuer_name||"Tracked stock";
    $("#selected-stock-symbol").textContent=security.nse_symbol||security.isin;
    $("#selected-stock-meta").textContent=(security.issuer_name||security.security_name||"NSE-listed equity")+" · ownership reported at quarter end; monthly fund portfolios shown below";
    $("#selected-stock-date").textContent="Latest disclosure: "+dateLabel(latest.date);
    $("#stock-fii-pct").textContent=pct(latest.fiiPct);$("#stock-dii-pct").textContent=pct(latest.diiPct);
    $("#stock-fii-shares").textContent=sharesCr(latest.fiiShares);$("#stock-dii-shares").textContent=sharesCr(latest.diiShares);
    $("#stock-mf-pct").textContent=pct(latest.mfPct);
    $("#stock-fii-value").textContent=latest.fiiValue==null?"—":moneyCr(latest.fiiValue)+" Cr";
    $("#stock-dii-value").textContent=latest.diiValue==null?"—":moneyCr(latest.diiValue)+" Cr";
    $("#stock-mf-value").textContent=latest.mfValue==null?"—":moneyCr(latest.mfValue)+" Cr";
    $("#stock-price-date").textContent=latest.priceDate?"Price as of "+dateLabel(latest.priceDate):"Quarter close price unavailable";
    $("#stock-fii-change").textContent=previous&&latest.fiiPp!=null?"Latest disclosure change "+pp(latest.fiiPp):"Latest disclosed stake";
    $("#stock-dii-change").textContent=previous&&latest.diiPp!=null?"Latest disclosure change "+pp(latest.diiPp):"Includes mutual funds";
    $("#stock-fii-shares-change").textContent=latest.fiiDelta==null?"Reported share count":"Δ "+sharesCr(latest.fiiDelta)+" vs prior";
    $("#stock-dii-shares-change").textContent=latest.diiDelta==null?"Reported share count":"Δ "+sharesCr(latest.diiDelta)+" vs prior";
    const mfShareOfDii=latest.mfShares!=null&&latest.diiShares>0?(latest.mfShares/latest.diiShares)*100:null;
    $("#stock-mf-change").textContent=mfShareOfDii==null?"MF subset not separately disclosed":"MF = "+fmt(mfShareOfDii,1)+"% of total DII shares";
    const signedCr=v=>v==null?"—":(v>0?"+":"")+fmt(v,1)+" Cr";
    $("#stock-fii-net").textContent=signedCr(latest.fiiDeltaValueCr);
    $("#stock-dii-net").textContent=signedCr(latest.diiDeltaValueCr);
    $("#stock-net-change").textContent=signedCr(latest.netDeltaValueCr);
    $("#stock-fii-net-note").textContent="Δ "+(latest.fiiDelta==null?"—":sharesCr(latest.fiiDelta))+" × "+fmt(latest.price,2)+" close";
    $("#stock-dii-net-note").textContent="Δ "+(latest.diiDelta==null?"—":sharesCr(latest.diiDelta))+" × "+fmt(latest.price,2)+" close";
    $("#stock-history-count").textContent=visible.length+" disclosure periods";
    const body=$("#stock-history-body");body.replaceChildren();
    if(!visible.length)emptyRow(body,19,"No records in the selected time range.");
    [...visible].reverse().forEach(q=>{
      const source=document.createElement("a");source.className="source-link";source.href=q.source||"#";source.target="_blank";source.rel="noopener";source.textContent=q.source?"Open filing ↗":"—";
      const priceSource=document.createElement("a");priceSource.className="source-link";priceSource.href=q.priceSource||"#";priceSource.target="_blank";priceSource.rel="noopener";priceSource.textContent=q.priceSource?"Open bhavcopy ↗":"—";
      const deltaText=v=>v==null?"—":(v>0?"+":"")+fmt(v,0);
      const equivText=v=>v==null?"—":(v>0?"+":"")+fmt(v,1);
      appendRow(body,[dateLabel(q.date),dateLabel(q.priceDate),fmt(q.price,2),pct(q.fiiPct),fmt(q.fiiShares,0),deltaText(q.fiiDelta),equivText(q.fiiDeltaValueCr),q.fiiValue==null?"—":moneyCr(q.fiiValue),pct(q.diiPct),fmt(q.diiShares,0),deltaText(q.diiDelta),equivText(q.diiDeltaValueCr),q.diiValue==null?"—":moneyCr(q.diiValue),pct(q.mfPct),fmt(q.mfShares,0),q.mfValue==null?"—":moneyCr(q.mfValue),equivText(q.netDeltaValueCr),priceSource,source]);
    });
    const dates=visible.map(q=>q.date),view=state.stockInvestorView;
    const chooseSeries=all=>{
      if(view==="FII")return [all[0]];
      if(view==="DII")return [all[1]];
      if(view==="MUTUAL_FUND")return [all[2]];
      return all.slice(0,2);
    };
    drawLineChart("stock-ownership-chart",dates,chooseSeries([
      {name:"FII / FPI",color:"#3978d7",values:visible.map(q=>q.fiiPct)},
      {name:"Total DII (includes MF)",color:"#159b82",values:visible.map(q=>q.diiPct)},
      {name:"MF component (included in DII)",color:"#a67ed4",values:visible.map(q=>q.mfPct)}
    ]),{valueFormat:v=>Number(v).toFixed(1)+"%"});
    drawLineChart("stock-shares-chart",dates,chooseSeries([
      {name:"FII / FPI",color:"#3978d7",values:visible.map(q=>q.fiiShares==null?null:Number(q.fiiShares)/1e7)},
      {name:"Total DII (includes MF)",color:"#159b82",values:visible.map(q=>q.diiShares==null?null:Number(q.diiShares)/1e7)},
      {name:"MF component (included in DII)",color:"#a67ed4",values:visible.map(q=>q.mfShares==null?null:Number(q.mfShares)/1e7)}
    ]),{valueFormat:v=>Number(v).toFixed(1)});
    drawGroupedBarChart("stock-value-chart",dates,chooseSeries([
      {name:"FII / FPI position value",color:"#3978d7",values:visible.map(q=>q.fiiValueCr)},
      {name:"Total DII position value (includes MF)",color:"#159b82",values:visible.map(q=>q.diiValueCr)},
      {name:"MF component (included in DII)",color:"#a67ed4",values:visible.map(q=>q.mfValueCr)}
    ]),{height:280,valueFormat:v=>Number(v).toFixed(0)+" Cr"});
    drawGroupedBarChart("stock-change-chart",dates,chooseSeries([
      {name:"FII / FPI change equivalent",color:"#3978d7",values:visible.map(q=>q.fiiDeltaValueCr)},
      {name:"Total DII change equivalent",color:"#159b82",values:visible.map(q=>q.diiDeltaValueCr)},
      {name:"MF component of DII",color:"#a67ed4",values:visible.map(q=>q.mfDeltaValueCr)}
    ]),{height:280,valueFormat:v=>(v>0?"+":"")+Number(v).toFixed(0)+" Cr"});
    drawGroupedBarChart("stock-change-pp-chart",dates,chooseSeries([
      {name:"FII / FPI ownership change",color:"#3978d7",values:visible.map(q=>q.fiiPp)},
      {name:"Total DII ownership change (includes MF)",color:"#159b82",values:visible.map(q=>q.diiPp)},
      {name:"MF component ownership change",color:"#a67ed4",values:visible.map(q=>q.mfPp)}
    ]),{height:280,valueFormat:v=>(v>0?"+":"")+Number(v).toFixed(2)+" pp"});
    document.querySelectorAll("[data-owner-view]").forEach(button=>button.classList.toggle("active",button.dataset.ownerView===view));
    $("#stock-change-note").textContent="Each bar is the change between successive quarter-end disclosures, multiplied by that reporting month's NSE closing price. This is a value-equivalent estimate, not actual transaction cash flow.";
    $("#stock-value-note").textContent="Position value = reported institutional shares × NSE close on or before the reporting month end. Latest matched price: "+(latest.priceDate?dateLabel(latest.priceDate):"not available")+". This is not a flow figure.";
    $("#ownership-chart-note").textContent=visible.length+" company shareholding disclosures shown. NSE shareholding patterns are quarterly; labels show each reporting month, not monthly observations.";
  }
  async function loadStock(isin) {
    const security=state.securities.find(s=>s.isin===isin);if(!security)return;
    state.selectedStock=security;
    if($("#compare-stock-a"))$("#compare-stock-a").value=(security.nse_symbol?security.nse_symbol+" — ":"")+(security.security_name||security.issuer_name||security.isin);
    $("#selected-stock-name").textContent=security.security_name||"Loading stock…";
    $("#selected-stock-symbol").textContent=security.nse_symbol||security.isin;
    $("#selected-stock-meta").textContent="Loading published disclosures and fund portfolios…";
    emptyRow($("#stock-history-body"),19,"Loading quarterly disclosure history…");
    try{
      const rawPath="shareholding_disclosures?select=issuer_isin,issuer_name,quarter_end,investor_type,shares_held,holding_pct,source_url&issuer_isin=eq."+encodeURIComponent(isin)+"&order=quarter_end.asc";
      const [raw,prices]=await Promise.all([getAll(rawPath),getAll("security_quarter_prices?select=quarter_end,price_date,close_price,source_url&isin=eq."+encodeURIComponent(isin)+"&order=quarter_end.asc")]);renderStockHistory(raw,security,prices);
      await loadStockPortfolios(security);
    }catch(err){console.error(err);$("#selected-stock-meta").textContent="Could not load stock data: "+err.message;emptyRow($("#stock-history-body"),19,"The stock history query failed. Check the data connection.");}
  }
  function renderStockFundChangeTable() {
    const body=$("#stock-fund-change-body");if(!body)return;
    const selected=$("#stock-fund-change-filter")?.value||"ALL";
    const rows=state.stockFundChanges.filter(x=>selected==="ALL"||x.change_type===selected);
    body.replaceChildren();
    if(!rows.length){emptyRow(body,8,"No fund position changes match this filter in the latest report month.");$("#stock-fund-changes-count").textContent="0 funds";return;}
    rows.forEach(x=>{
      const signedCr=v=>v==null?"—":(Number(v)>0?"+":"")+moneyCr(v);
      const actionLabel=({NEW_ENTRY:"New entry",INCREASED:"Increased",REDUCED:"Reduced",EXIT:"Exited",UNCHANGED:"Unchanged",NOT_COMPARABLE:"Not comparable"})[x.change_type]||x.change_type||"—";
      const reviewLabel=x.corporate_action_review?"Possible split/bonus":x.change_type==="NOT_COMPARABLE"?"Not comparable":"—";
      const tr=appendRow(body,[x.scheme_name||"Tracked fund",x.amc_name||"—",actionLabel,
        x.quantity_change==null?"—":(Number(x.quantity_change)>0?"+":"")+fmt(x.quantity_change,0),
        x.quantity_change_pct==null?"—":(Number(x.quantity_change_pct)>0?"+":"")+fmt(x.quantity_change_pct,1)+"%",
        signedCr(x.value_change_inr),signedCr(x.current_value_inr),reviewLabel]);
      tr.className="stock-row";tr.dataset.schemeCode=x.scheme_code||"";tr.dataset.changeType=x.change_type||"";
      if(x.corporate_action_review)tr.title="Possible corporate-action review: quantity changed by at least 50% while the reported position value stayed within ±25%. This is a review signal, not proof.";
      else if(x.change_type==="NOT_COMPARABLE")tr.title="Source quantity is missing in one or both snapshots; no share-count comparison was calculated.";
    });
    $("#stock-fund-changes-count").textContent=rows.length+" funds";
  }

  function renderStockFundChangeHistory(rows) {
    state.stockFundChangeHistory=rows||[];
    const data=state.stockFundChangeHistory.slice().sort((a,b)=>a.report_month.localeCompare(b.report_month));
    if(!data.length){
      drawGroupedBarChart("stock-fund-activity-chart",[],[],{});
      drawGroupedBarChart("stock-fund-quantity-chart",[],[],{});
      ["stock-funds-added","stock-funds-increased","stock-funds-reduced","stock-funds-exited","stock-fund-net-quantity"].forEach(id=>{if($("#"+id))$("#"+id).textContent="—";});
      $("#stock-fund-activity-note").textContent="No monthly mutual-fund position-change history is available for this stock.";
      $("#stock-fund-quantity-note").textContent="No comparable monthly quantity history is available.";
      return;
    }
    const latest=data[data.length-1];
    $("#stock-funds-added").textContent=fmt(latest.funds_added,0);
    $("#stock-funds-increased").textContent=fmt(latest.funds_increased,0);
    $("#stock-funds-reduced").textContent=fmt(latest.funds_reduced,0);
    $("#stock-funds-exited").textContent=fmt(latest.funds_exited,0);
    $("#stock-fund-net-quantity").textContent=(Number(latest.net_quantity_change)>0?"+":"")+fmt(latest.net_quantity_change,0);
    const labels=data.map(x=>dateLabel(x.report_month));
    drawGroupedBarChart("stock-fund-activity-chart",labels,[
      {name:"New entries",color:"#3978d7",values:data.map(x=>Number(x.funds_added||0))},
      {name:"Increased",color:"#159b82",values:data.map(x=>Number(x.funds_increased||0))},
      {name:"Reduced",color:"#d58a35",values:data.map(x=>-Number(x.funds_reduced||0))},
      {name:"Exited",color:"#ba5966",values:data.map(x=>-Number(x.funds_exited||0))}
    ],{height:280,valueFormat:v=>fmt(v,0)});
    drawGroupedBarChart("stock-fund-quantity-chart",labels,[
      {name:"Net reported quantity change",color:"#3978d7",values:data.map(x=>Number(x.net_quantity_change||0))}
    ],{height:280,valueFormat:v=>fmt(v,0)});
    $("#stock-fund-activity-note").textContent="Latest fund report: "+dateLabel(latest.report_month)+" · "+(latest.review_rows||0)+" rows flagged for review. Increase and reduce counts are fund counts.";
    $("#stock-fund-quantity-note").textContent="Latest month net quantity change: "+fmt(latest.net_quantity_change,0)+" shares. Quantity change is not the same as cash invested.";
    $("#stock-fund-change-note").textContent="Latest report month "+dateLabel(latest.report_month)+". Change in reported value can reflect price movement as well as quantity changes.";
  }

  function renderStockPortfolioSignals(exposure,holders,actions) {
    const set=(id,value)=>{const el=$("#"+id);if(el)el.textContent=value;};
    const series=(exposure||[]).slice().sort((a,b)=>a.report_month.localeCompare(b.report_month));
    if(!series.length){["stock-signal-3m","stock-signal-6m","stock-signal-breadth","stock-signal-concentration"].forEach(id=>set(id,"—"));emptyRow($("#stock-signal-top-holders"),3,"No latest holdings available.");emptyRow($("#stock-signal-actions"),3,"No comparable fund changes available.");return;}
    const latest=series[series.length-1],value=Number(latest.market_value_inr||0),funds=Number(latest.fund_count||0);
    const changeAt=n=>{if(series.length<=n)return null;const prior=series[series.length-1-n],base=Number(prior.market_value_inr||0);return base>0?(value/base-1)*100:null;};
    const fmtChange=v=>v==null?"Insufficient history":(v>0?"+":"")+fmt(v,1)+"%";
    set("stock-signal-3m",fmtChange(changeAt(3)));set("stock-signal-6m",fmtChange(changeAt(6)));
    const breadthBase=series.length>3?Number(series[series.length-4].fund_count||0):null;
    set("stock-signal-breadth",breadthBase==null?"Insufficient history":(funds-breadthBase>0?"+":"")+(funds-breadthBase)+" funds");
    const ranked=(holders||[]).slice().sort((a,b)=>Number(b.market_value_inr||0)-Number(a.market_value_inr||0));
    const total=ranked.reduce((sum,x)=>sum+Number(x.market_value_inr||0),0);
    const top5=ranked.slice(0,5).reduce((sum,x)=>sum+Number(x.market_value_inr||0),0);
    set("stock-signal-concentration",total>0?fmt(top5/total*100,1)+"%":"—");
    const topBody=$("#stock-signal-top-holders");if(topBody){topBody.replaceChildren();if(!ranked.length)emptyRow(topBody,3,"No current fund positions.");ranked.slice(0,8).forEach(x=>appendRow(topBody,[x.scheme_name||"Tracked fund",pct(x.portfolio_weight_pct),moneyCr(x.market_value_inr)]));}
    const actionRows=(actions||[]).filter(x=>x.change_type==="NEW_ENTRY"||x.change_type==="INCREASED"||x.change_type==="REDUCED"||x.change_type==="EXIT").slice().sort((a,b)=>Math.abs(Number(b.value_change_inr||0))-Math.abs(Number(a.value_change_inr||0))).slice(0,10);
    const actionBody=$("#stock-signal-actions");if(actionBody){actionBody.replaceChildren();if(!actionRows.length)emptyRow(actionBody,3,"No comparable fund actions.");actionRows.forEach(x=>{const label=({NEW_ENTRY:"New entry",INCREASED:"Increased",REDUCED:"Reduced",EXIT:"Exited"})[x.change_type]||x.change_type;const v=x.value_change_inr==null?"—":(Number(x.value_change_inr)>0?"+":"")+moneyCr(x.value_change_inr);appendRow(actionBody,[x.scheme_name||"Tracked fund",label,v]);});}
    set("stock-signals-asof","PORTFOLIO · "+dateLabel(latest.report_month));
  }

  async function loadStockPortfolios(security) {
    const from=getRangeCutoff(state.stockRange);
    const exposurePath="rpc/get_stock_fund_exposure?p_isin="+encodeURIComponent(security.isin)+(from?"&p_from="+encodeURIComponent(from):"");
    const changePath="rpc/get_stock_fund_change_history?p_isin="+encodeURIComponent(security.isin)+(from?"&p_from="+encodeURIComponent(from):"");
    // Keep heavier stock-level RPCs sequential to reduce statement-timeout risk under load.
    const exposure=await getAll(exposurePath);
    const changeHistory=await getAll(changePath);
    const latestChanges=await getAll("rpc/get_stock_fund_latest_changes?p_isin="+encodeURIComponent(security.isin));
    let latestHolders=[];
    if(exposure.length){
      const dates=exposure.map(x=>x.report_month).sort();
      const byDate=new Map(exposure.map(x=>[x.report_month,x]));
      drawGroupedBarChart("stock-fund-chart",dates.map(dateLabel),[
        {name:"Combined value across tracked funds",color:"#3978d7",values:dates.map(d=>Number(byDate.get(d).market_value_inr||0)/1e7)}
      ],{height:280,valueFormat:v=>"₹"+Number(v).toFixed(0)+" Cr"});
      const latestDate=dates[dates.length-1],latestAgg=byDate.get(latestDate);
      $("#stock-fund-count").textContent=(latestAgg.fund_count||0)+" funds";
      $("#stock-fund-note").textContent="Latest portfolio month "+dateLabel(latestDate)+" · "+(latestAgg.fund_count||0)+" Top 100 funds · range "+dateLabel(dates[0])+" to "+dateLabel(latestDate);
      const holders=await getAll("rpc/get_stock_fund_latest_holders?p_isin="+encodeURIComponent(security.isin));
      latestHolders=holders;
      const holderBody=$("#stock-funds-body");holderBody.replaceChildren();
      holders.slice(0,30).forEach(h=>appendRow(holderBody,[h.scheme_name||"Tracked mutual fund",pct(h.portfolio_weight_pct),moneyCr(h.market_value_inr)]));
      if(!holders.length)emptyRow(holderBody,3,"No current Top 100 funds reported this stock in the latest portfolio month.");
    }else{
      drawGroupedBarChart("stock-fund-chart",[],[],{});
      emptyRow($("#stock-funds-body"),3,"No current Top 100 mutual-fund portfolio rows found for this stock.");
      $("#stock-fund-count").textContent="0 funds";
      $("#stock-fund-note").textContent="No matched monthly holdings in the selected range.";
    }
    renderStockFundChangeHistory(changeHistory);
    renderStockPortfolioSignals(exposure,latestHolders,latestChanges||[]);
    state.stockFundChanges=(latestChanges||[]).filter(x=>x.change_type!=="UNCHANGED");
    renderStockFundChangeTable();
  }

  async function runStockComparison() {
    const values=["#compare-stock-a","#compare-stock-b","#compare-stock-c","#compare-stock-d"]
      .map(id=>resolveStock($(id)?.value))
      .filter(Boolean);
    const unique=[...new Map(values.map(s=>[s.isin,s])).values()];
    const body=$("#stock-compare-body");if(!body)return;
    if(unique.length<2){
      emptyRow(body,8,"Choose at least two different NSE-listed companies to compare.");
      drawGroupedBarChart("stock-compare-chart",[],[],{});
      return;
    }
    const latestQuarter=state.latestOwnership.map(x=>x.quarter_end).sort().slice(-1)[0];
    $("#compare-period").textContent="Loading "+dateLabel(latestQuarter);
    const rows=await Promise.all(unique.map(async security=>{
      const disclosed=state.latestOwnership.find(x=>x.issuer_isin===security.isin&&x.quarter_end===latestQuarter);
      const priceRows=await getJson("security_quarter_prices?select=price_date,close_price&isin=eq."+encodeURIComponent(security.isin)+"&quarter_end=eq."+encodeURIComponent(latestQuarter)).catch(()=>[]);
      const price=priceRows[0]||null,close=price?Number(price.close_price):null;
      const fiiShares=disclosed?.fii_shares==null?null:Number(disclosed.fii_shares);
      const diiShares=disclosed?.dii_shares==null?null:Number(disclosed.dii_shares);
      const mfShares=disclosed?.mutual_fund_shares==null?null:Number(disclosed.mutual_fund_shares);
      return {
        security,disclosed,price,
        fiiValue:fiiShares!=null&&close>0?fiiShares*close:null,
        diiValue:diiShares!=null&&close>0?diiShares*close:null,
        mfValue:mfShares!=null&&close>0?mfShares*close:null
      };
    }));
    state.compareRows=rows;
    body.replaceChildren();
    rows.forEach(row=>{
      const x=row.disclosed||{};
      appendRow(body,[
        (row.security.nse_symbol||"")+" · "+(row.security.security_name||row.security.issuer_name||""),
        pct(x.fii_pct),pct(x.dii_pct),pct(x.mutual_fund_pct),
        row.fiiValue==null?"—":moneyCr(row.fiiValue),
        row.diiValue==null?"—":moneyCr(row.diiValue),
        row.mfValue==null?"—":moneyCr(row.mfValue),
        dateLabel(row.price?.price_date)
      ]);
    });
    drawGroupedBarChart("stock-compare-chart",rows.map(x=>x.security.nse_symbol||x.security.isin),[
      {name:"FII / FPI position value",color:"#3978d7",values:rows.map(x=>x.fiiValue==null?null:x.fiiValue/1e7)},
      {name:"Total DII position value",color:"#159b82",values:rows.map(x=>x.diiValue==null?null:x.diiValue/1e7)}
    ],{width:1100,height:310,valueFormat:v=>"₹"+Number(v).toFixed(0)+" Cr"});
    $("#compare-period").textContent="Disclosure month "+dateLabel(latestQuarter);
  }

  function renderScreener() {
    const sort=$("#screener-sort")?.value||"net_value";
    const investor=$("#screener-investor")?.value||state.screenInvestor||"net";
    state.screenInvestor=investor;
    const rows=state.screenRows.slice();
    rows.sort((a,b)=>Number(b[sort]??-Infinity)-Number(a[sort]??-Infinity));
    const selectedValue=x=>investor==="fii"?(x.fiiValue??x.fii):
      investor==="dii"?(x.diiValue??x.dii):
      investor==="mf"?(x.mfValue??x.mf):
      (x.netValue??x.net);
    const filtered=rows.filter(x=>state.screenSide==="all"||(state.screenSide==="buy"?selectedValue(x)>0:selectedValue(x)<0));
    const body=$("#screener-body");body.replaceChildren();
    if(!filtered.length){emptyRow(body,11,"No comparable shareholding change is available for this investor category and reporting month.");return;}
    filtered.slice(0,100).forEach(x=>{
      const crValue=v=>v==null?"—":(v>0?"+":"")+fmt(v,1);
      const tr=appendRow(body,[x.name,pp(x.fii),crValue(x.fiiValue),pp(x.dii),crValue(x.diiValue),pp(x.mf),crValue(x.mfValue),crValue(x.netValue),pct(x.latestFii),pct(x.latestDii),dateLabel(x.quarter)]);
      tr.className="stock-row "+(selectedValue(x)>=0?"positive":"negative");tr.dataset.isin=x.isin;
    });
    const periods=[...new Set(filtered.map(x=>x.quarter))].sort();
    const label=investor==="fii"?"FII / FPI":investor==="dii"?"Total DII":investor==="mf"?"mutual-fund component within DII":"combined FII + DII";
    $("#screener-period").textContent=periods.length?"Latest comparable disclosure month: "+dateLabel(periods[periods.length-1])+" · "+filtered.length+" stocks · increased/reduced filter: "+label+".":"No comparable disclosure month";
    renderOpportunityRadar(filtered);
    renderInstitutionalDisagreement(state.screenRows);
    renderInstitutionalSignalLab(state.screenRows);

  }


  function renderInstitutionalSignalLab(sourceRows) {
    if(!$("#signal-lab"))return;
    const rows=(sourceRows||[]).filter(x=>x.fii!=null&&x.dii!=null&&Number.isFinite(Number(x.fii))&&Number.isFinite(Number(x.dii)));
    const consensus=rows.filter(x=>x.fii>0&&x.dii>0&&x.netValue!=null&&x.netValue>0).sort((a,b)=>b.netValue-a.netValue);
    const quiet=rows.filter(x=>x.mf!=null&&x.mf>0&&x.fii<=0&&x.dii>0).sort((a,b)=>b.mf-a.mf);
    const exits=rows.filter(x=>x.fii<0&&x.dii<0).sort((a,b)=>(a.net??0)-(b.net??0));
    const value=rows.filter(x=>x.net>0&&x.netValue!=null&&x.netValue>0).sort((a,b)=>b.netValue-a.netValue);
    const fiiLed=rows.filter(x=>x.fii>0&&x.dii<0).sort((a,b)=>Number(b.fii)-Number(a.fii));
    const diiLed=rows.filter(x=>x.dii>0&&x.fii<0).sort((a,b)=>Number(b.dii)-Number(a.dii));
    const divergence=rows.filter(x=>x.fii*x.dii<0&&Math.abs(x.fii-x.dii)>=1).sort((a,b)=>Math.abs(b.fii-b.dii)-Math.abs(a.fii-a.dii));
    const mfLed=rows.filter(x=>x.mf!=null&&x.mf>0&&x.fii<0).sort((a,b)=>Number(b.mf)-Number(a.mf));
    const fiiStrong=rows.filter(x=>x.fii>=0.5&&x.fiiValue!=null&&x.fiiValue>0).sort((a,b)=>Number(b.fiiValue)-Number(a.fiiValue));
    const diiStrong=rows.filter(x=>x.dii>=0.5&&x.diiValue!=null&&x.diiValue>0).sort((a,b)=>Number(b.diiValue)-Number(a.diiValue));
    const mfStrong=rows.filter(x=>x.mf!=null&&x.mf>=0.25&&x.mfValue!=null&&x.mfValue>0).sort((a,b)=>Number(b.mfValue)-Number(a.mfValue));
    const highBase=rows.filter(x=>x.latestFii!=null&&x.latestDii!=null&&Number(x.latestFii)+Number(x.latestDii)>=20&&x.net>0).sort((a,b)=>(Number(b.latestFii)+Number(b.latestDii))-(Number(a.latestFii)+Number(a.latestDii)));
    const fiiExit=rows.filter(x=>x.fii<=-0.5&&x.fiiValue!=null&&x.fiiValue<0).sort((a,b)=>Number(a.fiiValue)-Number(b.fiiValue));
    const diiExit=rows.filter(x=>x.dii<=-0.5&&x.diiValue!=null&&x.diiValue<0).sort((a,b)=>Number(a.diiValue)-Number(b.diiValue));
    const mfExit=rows.filter(x=>x.mf!=null&&x.mf<=-0.25&&x.mfValue!=null&&x.mfValue<0).sort((a,b)=>Number(a.mfValue)-Number(b.mfValue));
    const jointExit=rows.filter(x=>x.fii<=-0.25&&x.dii<=-0.25&&x.netValue!=null&&x.netValue<0).sort((a,b)=>Number(a.netValue)-Number(b.netValue));
    const sets=[["consensus",consensus],["quiet",quiet],["exit",exits],["value",value],["fii-led",fiiLed],["dii-led",diiLed],["divergence",divergence],["mf-led",mfLed],["fii-strong",fiiStrong],["dii-strong",diiStrong],["mf-strong",mfStrong],["high-base",highBase],["fii-exit",fiiExit],["dii-exit",diiExit],["mf-exit",mfExit],["joint-exit",jointExit]];
    const set=(id,v)=>{const el=$("#"+id);if(el)el.textContent=String(v);};
    const latest=rows.map(x=>x.quarter).filter(Boolean).sort().slice(-1)[0];
    set("signal-lab-asof",latest?"DISCLOSURE · "+dateLabel(latest):"No comparable data");
    sets.forEach(([key,list])=>{
      set("signal-"+key+"-count",list.length.toLocaleString("en-IN"));
      const body=$("#signal-"+key+"-body");if(!body)return;body.replaceChildren();
      if(!list.length){emptyRow(body,4,"No stocks meet all conditions with available comparable data.");return;}
      list.slice(0,12).forEach(x=>{
        const sec=state.securityByIsin.get(x.isin),symbol=sec?.nse_symbol||"";
        const company=document.createElement("td");
        if(symbol){const a=document.createElement("a");a.href="/stocks/?symbol="+encodeURIComponent(symbol);a.textContent=(x.name||symbol)+" · "+symbol;company.append(a);}else company.textContent=x.name||x.isin;
        const cells=key==="quiet"||key==="mf-led"?[company,pp(x.fii),pp(x.dii),pp(x.mf)]:key==="value"?[company,pp(x.net),x.fiiValue==null?"—":moneyCr(x.fiiValue),x.diiValue==null?"—":moneyCr(x.diiValue)]:key==="dii-led"?[company,pp(x.dii),pp(x.fii),x.netValue==null?"—":moneyCr(x.netValue)]:key==="divergence"?[company,pp(x.fii),pp(x.dii),fmt(Math.abs(x.fii-x.dii),2)+" pp"]:key==="fii-strong"?[company,pp(x.fii),pp(x.dii),moneyCr(x.fiiValue)]:key==="dii-strong"?[company,pp(x.dii),pp(x.fii),moneyCr(x.diiValue)]:key==="mf-strong"?[company,pp(x.mf),pp(x.dii),moneyCr(x.mfValue)]:key==="high-base"?[company,pct(x.latestFii),pct(x.latestDii),pp(x.net)]:key==="fii-exit"?[company,pp(x.fii),pp(x.dii),moneyCr(x.fiiValue)]:key==="dii-exit"?[company,pp(x.dii),pp(x.fii),moneyCr(x.diiValue)]:key==="mf-exit"?[company,pp(x.mf),pp(x.dii),moneyCr(x.mfValue)]:key==="joint-exit"?[company,pp(x.fii),pp(x.dii),moneyCr(x.netValue)]:[company,pp(x.fii),pp(x.dii),x.netValue==null?"—":moneyCr(x.netValue)];
        const tr=document.createElement("tr");cells.forEach(c=>{const td=c instanceof HTMLElement?c:document.createElement("td");if(!(c instanceof HTMLElement))td.textContent=c;tr.append(td);});body.append(tr);
      });
    });
  }

  function renderOpportunityRadar(sourceRows) {
    const body=$("#opportunity-radar-body");
    if(!body)return;
    const rows=(sourceRows||state.screenRows||[]).map(x=>{
      const hasFii=x.fii!=null,hasDii=x.dii!=null,hasValue=x.netValue!=null;
      const consensus=hasFii&&hasDii&&x.fii>0&&x.dii>0;
      const score=(x.net>0?35:0)+(consensus?25:0)+(hasValue&&x.netValue>0?20:0)+(x.mf>0?10:0)+(hasFii&&hasDii?10:0);
      return {...x,signalScore:score,consensus,hasValue};
    }).filter(x=>x.signalScore>0).sort((a,b)=>b.signalScore-a.signalScore||Number(b.netValue||-Infinity)-Number(a.netValue||-Infinity));
    state.opportunityRows=rows.slice();
    const search=($("#opportunity-search")?.value||"").trim().toLowerCase();
    const sort=$("#opportunity-sort")?.value||state.opportunitySort||"score";
    state.opportunitySort=sort;
    const filtered=rows.filter(x=>!search||x.name.toLowerCase().includes(search)||(state.securityByIsin.get(x.isin)?.nse_symbol||"").toLowerCase().includes(search));
    filtered.sort((a,b)=>sort==="net_value"?Number(b.netValue??-Infinity)-Number(a.netValue??-Infinity):sort==="net_pp"?Number(b.net??-Infinity)-Number(a.net??-Infinity):b.signalScore-a.signalScore);
    const positive=rows.filter(x=>x.net>0).length;
    const consensus=rows.filter(x=>x.consensus).length;
    const valueBacked=rows.filter(x=>x.hasValue&&x.netValue>0).length;
    const set=(id,value)=>{const el=$("#"+id);if(el)el.textContent=String(value);};
    set("opportunity-positive-count",positive.toLocaleString("en-IN"));
    set("opportunity-consensus-count",consensus.toLocaleString("en-IN"));
    set("opportunity-value-count",valueBacked.toLocaleString("en-IN"));
    set("opportunity-asof",rows.length?dateLabel(rows.map(x=>x.quarter).filter(Boolean).sort().slice(-1)[0]):"No comparable data");
    body.replaceChildren();
    if(!filtered.length){emptyRow(body,7,"No positive, comparable institutional signals match this search.");return;}
    filtered.slice(0,30).forEach(x=>{
      const sec=state.securityByIsin.get(x.isin);
      const symbol=sec?.nse_symbol||"";
      const tr=document.createElement("tr");
      const company=document.createElement("td");
      if(symbol){const a=document.createElement("a");a.href="/stocks/?symbol="+encodeURIComponent(symbol);a.textContent=x.name+" · "+symbol;company.append(a);}
      else company.textContent=x.name;
      const score=document.createElement("td");score.className="opportunity-score-cell";
      const scoreWrap=document.createElement("div");scoreWrap.className="opportunity-score";
      const scoreBar=document.createElement("span");scoreBar.style.width=Math.min(100,x.signalScore)+"%";
      const scoreNum=document.createElement("b");scoreNum.textContent=String(x.signalScore)+"/100";
      scoreWrap.append(scoreBar,scoreNum);score.append(scoreWrap);
      const signal=document.createElement("td");signal.textContent=x.consensus?"FII + DII consensus":x.net>0?"Combined accumulation":x.mf>0?"MF-led increase":"Mixed / partial";
      signal.className=x.consensus?"positive":"";
      const fii=document.createElement("td");fii.textContent=pp(x.fii);
      const dii=document.createElement("td");dii.textContent=pp(x.dii);
      const net=document.createElement("td");net.textContent=x.netValue==null?"Not available":(x.netValue>0?"+":"")+moneyCr(x.netValue)+" Cr";
      net.className=x.netValue>0?"positive":x.netValue<0?"negative":"";
      const date=document.createElement("td");date.textContent=dateLabel(x.quarter);
      tr.append(company,score,signal,fii,dii,net,date);body.append(tr);
    });
    const note=$("#opportunity-radar-note");
    if(note)note.textContent="Evidence score is a transparent rule-based ranking of the latest available quarterly disclosed stake changes: positive combined stake change (35), FII and DII both increasing (25), positive rupee-equivalent disclosed position change (20), positive mutual-fund component change (10), and both FII/DII observations present (10). It is not a return forecast or buy recommendation. Mutual funds are part of DII.";
  }

  function renderInstitutionalDisagreement(sourceRows) {
    const body=$("#disagreement-body");
    if(!body)return;
    const rows=(sourceRows||state.screenRows||[]).filter(x=>x.fii!=null&&x.dii!=null&&Number.isFinite(Number(x.fii))&&Number.isFinite(Number(x.dii)));
    const fiiUpDiiDown=rows.filter(x=>Number(x.fii)>0&&Number(x.dii)<0);
    const diiUpFiiDown=rows.filter(x=>Number(x.dii)>0&&Number(x.fii)<0);
    const consensus=rows.filter(x=>Number(x.fii)>0&&Number(x.dii)>0);
    const divergence=x=>Math.abs(Number(x.fii)-Number(x.dii));
    const set=(id,value)=>{const el=$("#"+id);if(el)el.textContent=String(value);};
    set("disagree-fii-up",fiiUpDiiDown.length.toLocaleString("en-IN"));
    set("disagree-dii-up",diiUpFiiDown.length.toLocaleString("en-IN"));
    set("disagree-consensus",consensus.length.toLocaleString("en-IN"));
    const latest=rows.map(x=>x.quarter).filter(Boolean).sort().slice(-1)[0];
    set("disagreement-asof",latest?"LATEST · "+dateLabel(latest):"No comparable data");
    const search=($("#disagreement-search")?.value||"").trim().toLowerCase();
    const opposing=[...fiiUpDiiDown.map(x=>({...x,disagreement:"FII adding · DII reducing"})),
      ...diiUpFiiDown.map(x=>({...x,disagreement:"DII adding · FII reducing"}))]
      .sort((a,b)=>divergence(b)-divergence(a));
    const filtered=opposing.filter(x=>!search||(x.name||"").toLowerCase().includes(search)||(state.securityByIsin.get(x.isin)?.nse_symbol||"").toLowerCase().includes(search));
    body.replaceChildren();
    if(!filtered.length)emptyRow(body,7,"No opposing FII and DII ownership changes match this search.");
    filtered.slice(0,60).forEach(x=>{
      const sec=state.securityByIsin.get(x.isin),symbol=sec?.nse_symbol||"";
      const company=document.createElement("td");
      if(symbol){const a=document.createElement("a");a.href="/stocks/?symbol="+encodeURIComponent(symbol);a.textContent=(x.name||symbol)+" · "+symbol;company.append(a);}
      else company.textContent=x.name||x.isin;
      const fii=document.createElement("td");fii.textContent=(x.fii>0?"+":"")+pp(x.fii);fii.className=x.fii>0?"positive":"negative";
      const dii=document.createElement("td");dii.textContent=(x.dii>0?"+":"")+pp(x.dii);dii.className=x.dii>0?"positive":"negative";
      const fv=document.createElement("td");fv.textContent=x.fiiValue==null?"—":(x.fiiValue>0?"+":"")+moneyCr(x.fiiValue)+" Cr";
      const dv=document.createElement("td");dv.textContent=x.diiValue==null?"—":(x.diiValue>0?"+":"")+moneyCr(x.diiValue)+" Cr";
      const profile=document.createElement("td");profile.textContent=x.disagreement+" · "+fmt(divergence(x),2)+" pp";
      const date=document.createElement("td");date.textContent=dateLabel(x.quarter);
      const tr=document.createElement("tr");tr.append(company,fii,dii,fv,dv,profile,date);body.append(tr);
    });
    const chartRows=opposing.slice(0,8);
    drawGroupedBarChart("disagreement-chart",chartRows.map(x=>{
      const sec=state.securityByIsin.get(x.isin);return sec?.nse_symbol||x.name||x.isin;
    }),[
      {name:"FII stake change",color:"#159b82",values:chartRows.map(x=>Number(x.fii))},
      {name:"DII stake change",color:"#d49a45",values:chartRows.map(x=>Number(x.dii))}
    ],{width:1100,height:340,valueFormat:v=>(v>0?"+":"")+Number(v).toFixed(2)+" pp"});
  }

  async function loadRankingMovement() {
    const body=$("#ranking-history-body");
    if(!body)return;
    try{
      const rows=await getJson("fund_rankings?select=ranking_date,rank,fund_id,composite_score,methodology_version,funds!fund_rankings_fund_id_fkey(scheme_code,scheme_name,amc_name)&rank=lte.100&order=ranking_date.desc,rank.asc&limit=200");
      const dates=[...new Set(rows.map(r=>r.ranking_date).filter(Boolean))].sort((a,b)=>b.localeCompare(a));
      if(dates.length<2){
        body.innerHTML='<tr><td colspan="6" class="empty-cell">A second daily snapshot is needed before entry/exit comparisons can be shown.</td></tr>';
        $("#ranking-history-meta").textContent=dates[0]||"No snapshots";
        $("#ranking-history-note").textContent="Daily ranking snapshots are retained from the date the tracker began recording them. Older historical membership is not available.";
        return;
      }
      const latestDate=dates[0],priorDate=dates[1];
      const latest=rows.filter(r=>r.ranking_date===latestDate).sort((a,b)=>a.rank-b.rank);
      const prior=rows.filter(r=>r.ranking_date===priorDate);
      const priorById=new Map(prior.map(r=>[r.fund_id,r]));
      const latestById=new Map(latest.map(r=>[r.fund_id,r]));
      const entrants=latest.filter(r=>!priorById.has(r.fund_id));
      const exits=prior.filter(r=>!latestById.has(r.fund_id));
      const movedUp=latest.filter(r=>priorById.has(r.fund_id)&&priorById.get(r.fund_id).rank>r.rank);
      const movedDown=latest.filter(r=>priorById.has(r.fund_id)&&priorById.get(r.fund_id).rank<r.rank);
      const summary=$("#ranking-history-summary");
      if(summary){
        const items=[["New entrants",entrants.length],["Exited",exits.length],["Moved up",movedUp.length],["Moved down",movedDown.length]];
        summary.replaceChildren();
        items.forEach(([label,value])=>{
          const item=document.createElement("div"),name=document.createElement("span"),number=document.createElement("strong");
          name.textContent=label;number.textContent=String(value);item.append(name,number);summary.append(item);
        });
      }
      body.replaceChildren();
      latest.forEach(row=>{
        const relation=Array.isArray(row.funds)?row.funds[0]:row.funds;
        const previous=priorById.get(row.fund_id);
        const movement=!previous?"NEW":previous.rank>row.rank?"↑ "+(previous.rank-row.rank):previous.rank<row.rank?"↓ "+(row.rank-previous.rank):"—";
        const tr=document.createElement("tr");
        const values=[row.rank,relation?.scheme_name||relation?.scheme_code||"Unknown fund",relation?.amc_name||"—",previous?previous.rank:"—",movement,Number(row.composite_score).toFixed(1)];
        values.forEach((value,index)=>{
          const td=document.createElement("td");
          if(index===1&&relation?.scheme_code){
            const link=document.createElement("a");link.href="/funds/?scheme="+encodeURIComponent(relation.scheme_code);link.textContent=String(value);td.append(link);
          }else td.textContent=String(value);
          if(index===4)td.className=movement.startsWith("↑")||movement==="NEW"?"positive":movement.startsWith("↓")?"negative":"";
          tr.append(td);
        });
        body.append(tr);
      });
      exits.sort((a,b)=>a.rank-b.rank).forEach(row=>{
        const relation=Array.isArray(row.funds)?row.funds[0]:row.funds;
        const tr=document.createElement("tr");tr.className="ranking-exited-row";
        const values=["—",relation?.scheme_name||relation?.scheme_code||"Exited fund",relation?.amc_name||"—",row.rank,"EXIT",Number(row.composite_score).toFixed(1)];
        values.forEach((value,index)=>{
          const td=document.createElement("td");
          if(index===1&&relation?.scheme_code){
            const link=document.createElement("a");link.href="/funds/?scheme="+encodeURIComponent(relation.scheme_code);link.textContent=String(value);td.append(link);
          }else td.textContent=String(value);
          if(index===4)td.className="negative";
          tr.append(td);
        });
        body.append(tr);
      });
      $("#ranking-history-meta").textContent=latestDate+" vs "+priorDate;
      $("#ranking-history-note").textContent=latest.length+" funds ranked on "+latestDate+" compared with "+prior.length+" on "+priorDate+". Methodology version: "+(latest[0]?.methodology_version||"not recorded")+". Snapshots began on "+dates[dates.length-1]+"; no older historical Top 100 membership is available.";
    }catch(error){
      console.error("Top 100 ranking history failed:",error);
      body.innerHTML='<tr><td colspan="6" class="empty-cell">Daily membership history is temporarily unavailable. The current Top 100 ranking above remains available.</td></tr>';
      $("#ranking-history-meta").textContent="History unavailable";
    }
  }
  function renderFundOverlapOptions() {
    const a=$("#overlap-fund-a"),b=$("#overlap-fund-b");
    if(!a||!b)return;
    [a,b].forEach(select=>{
      select.replaceChildren();
      state.allTopFunds.forEach(fund=>{
        const option=document.createElement("option");
        option.value=fund.id;
        option.textContent=(fund.scheme_name||fund.scheme_code)+" · "+(fund.amc_name||"");
        select.append(option);
      });
    });
    if(state.allTopFunds.length>1)b.value=state.allTopFunds[1].id;
  }
  async function compareFundOverlap() {
    const body=$("#fund-overlap-body"),button=$("#compare-fund-overlap");
    if(!body)return;
    const fundA=state.allTopFunds.find(f=>f.id===$("#overlap-fund-a")?.value);
    const fundB=state.allTopFunds.find(f=>f.id===$("#overlap-fund-b")?.value);
    if(!fundA||!fundB||fundA.id===fundB.id){
      body.innerHTML='<tr><td colspan="6" class="empty-cell">Select two different funds to compare.</td></tr>';
      return;
    }
    const month=state.portfolioHoldingsPeriods[0]?.report_month;
    if(!month){
      body.innerHTML='<tr><td colspan="6" class="empty-cell">No monthly portfolio snapshot period is currently available.</td></tr>';
      return;
    }
    if(button){button.disabled=true;button.textContent="Comparing…";}
    body.innerHTML='<tr><td colspan="6" class="empty-cell">Loading both disclosed portfolios…</td></tr>';
    try{
      const path="portfolio_snapshots?select=fund_id,isin,security_name_raw,market_value_inr,portfolio_weight_pct&fund_id=in.("+fundA.id+","+fundB.id+")&report_month=eq."+encodeURIComponent(month)+"&order=market_value_inr.desc,isin.asc";
      const rows=await getAll(path);
      const maps=new Map([[fundA.id,new Map()],[fundB.id,new Map()]]);
      rows.forEach(row=>{
        if(!row.isin||!maps.has(row.fund_id))return;
        const map=maps.get(row.fund_id),prior=map.get(row.isin)||{isin:row.isin,name:row.security_name_raw||row.isin,value:null,weight:null};
        if(row.market_value_inr!=null)prior.value=(prior.value??0)+Number(row.market_value_inr);
        if(row.portfolio_weight_pct!=null)prior.weight=(prior.weight??0)+Number(row.portfolio_weight_pct);
        map.set(row.isin,prior);
      });
      const a=maps.get(fundA.id),b=maps.get(fundB.id);
      if(!a.size||!b.size)throw new Error("One or both funds do not have a disclosed portfolio for "+month+".");
      const shared=[...a.keys()].filter(isin=>b.has(isin)).map(isin=>({a:a.get(isin),b:b.get(isin)}));
      const weightsComplete=shared.every(x=>x.a.weight!=null&&x.b.weight!=null);
      const sharedWeight=weightsComplete?shared.reduce((sum,x)=>sum+Math.min(x.a.weight,x.b.weight),0):null;
      const aOnly=[...a.keys()].filter(isin=>!b.has(isin)).length;
      const bOnly=[...b.keys()].filter(isin=>!a.has(isin)).length;
      const summary=$("#fund-overlap-summary");
      if(summary){
        const values=[["Shared securities",shared.length],["Shared weight",sharedWeight==null?"—":fmt(sharedWeight,2)+"%"],["Fund A only",aOnly],["Fund B only",bOnly]];
        summary.replaceChildren();
        values.forEach(([label,value])=>{
          const item=document.createElement("div"),name=document.createElement("span"),number=document.createElement("strong");
          name.textContent=label;number.textContent=String(value);item.append(name,number);summary.append(item);
        });
      }
      const visual=$("#fund-overlap-visuals");
      if(visual){
        visual.replaceChildren();
        const card=(eyebrow,title,sub)=>{const el=document.createElement("article");el.className="overlap-visual-card";const k=document.createElement("span");k.className="overlap-visual-kicker";k.textContent=eyebrow;const h=document.createElement("h4");h.textContent=title;const p=document.createElement("p");p.textContent=sub;el.append(k,h,p);visual.append(el);return el;};
        const gauge=card("OVERLAP INTENSITY","Shared portfolio weight","Sum of the lower disclosed weight in each common security.");
        const track=document.createElement("div");track.className="overlap-gauge-track";const fill=document.createElement("div");fill.className="overlap-gauge-fill";fill.style.width=(sharedWeight==null?0:Math.max(0,Math.min(100,sharedWeight)))+"%";track.append(fill);const val=document.createElement("strong");val.className="overlap-gauge-value";val.textContent=sharedWeight==null?"Not available":fmt(sharedWeight,2)+"%";gauge.append(track,val);
        const split=card("PORTFOLIO COVERAGE","Shared vs unique holdings",a.size+" mapped holdings in Fund A · "+b.size+" in Fund B.");
        const maxCount=Math.max(a.size,b.size,1);[["Fund A",a.size,aOnly],["Fund B",b.size,bOnly]].forEach(([label,count,unique])=>{const line=document.createElement("div");line.className="overlap-split-line";const name=document.createElement("span");name.textContent=label;const bar=document.createElement("div");bar.className="overlap-split-track";const common=document.createElement("i");common.style.width=((count-unique)/maxCount*100)+"%";const solo=document.createElement("b");solo.style.width=(unique/maxCount*100)+"%";bar.append(common,solo);const number=document.createElement("strong");number.textContent=count+" total";line.append(name,bar,number);split.append(line);});
        const top=card("LARGEST COMMON POSITIONS","Where both funds overlap","Top shared securities by the smaller of the two reported position values.");
        const rankedShared=[...shared].sort((x,y)=>Math.min(y.a.value??-1,y.b.value??-1)-Math.min(x.a.value??-1,x.b.value??-1)).slice(0,5);
        const maxWeight=Math.max(1,...rankedShared.flatMap(x=>[Number(x.a.weight||0),Number(x.b.weight||0)]));
        rankedShared.forEach(x=>{const line=document.createElement("div");line.className="overlap-common-line";const label=document.createElement("span");label.textContent=x.a.name;const bars=document.createElement("div");bars.className="overlap-dual-bars";[["a",x.a.weight],["b",x.b.weight]].forEach(([side,w])=>{const bar=document.createElement("i");bar.className="overlap-bar-"+side;bar.style.width=(Number(w||0)/maxWeight*100)+"%";bars.append(bar);});const number=document.createElement("strong");number.textContent=(x.a.weight==null||x.b.weight==null)?"—":fmt(Math.min(x.a.weight,x.b.weight),2)+"%";line.append(label,bars,number);top.append(line);});
        const balance=card("DIVERSIFICATION CHECK","Exclusive holdings",aOnly+" securities appear only in Fund A · "+bOnly+" only in Fund B.");
        const totalUnique=aOnly+bOnly,uniqueA=document.createElement("div");uniqueA.className="overlap-unique-track";const partA=document.createElement("i");partA.style.width=(totalUnique?aOnly/totalUnique*100:50)+"%";const partB=document.createElement("b");partB.style.width=(totalUnique?bOnly/totalUnique*100:50)+"%";uniqueA.append(partA,partB);balance.append(uniqueA);const key=document.createElement("div");key.className="overlap-unique-key";key.textContent="Fund A only: "+aOnly+"     Fund B only: "+bOnly;balance.append(key);
      }
      body.replaceChildren();
      shared.sort((x,y)=>Math.min(y.a.value??-1,y.b.value??-1)-Math.min(x.a.value??-1,x.b.value??-1)).slice(0,25).forEach(item=>{
        const tr=document.createElement("tr");
        const values=[item.a.name,pct(item.a.weight),pct(item.b.weight),item.a.value==null?"—":fmt(item.a.value/1e7,2),item.b.value==null?"—":fmt(item.b.value/1e7,2),item.a.weight==null||item.b.weight==null?"—":pp(item.a.weight-item.b.weight)];
        values.forEach((value,index)=>{
          const td=document.createElement("td");
          if(index===0){
            const security=state.securityByIsin.get(item.a.isin);
            if(security){
              const link=document.createElement("a");link.href="/stocks/?symbol="+encodeURIComponent(security.nse_symbol||security.isin);link.textContent=String(value);td.append(link);
            }else td.textContent=String(value);
          }else td.textContent=String(value);
          if(index===5)td.className=item.a.weight>item.b.weight?"positive":item.a.weight<item.b.weight?"negative":"";
          tr.append(td);
        });
        tr.dataset.isin=item.a.isin;body.append(tr);
      });
      if(!shared.length)body.innerHTML='<tr><td colspan="6" class="empty-cell">No common ISIN-mapped holdings were found in these two portfolios.</td></tr>';
      $("#fund-overlap-month").textContent="Report month · "+month;
      $("#fund-overlap-note").textContent=fundA.scheme_name+" vs "+fundB.scheme_name+" · "+a.size+" mapped holdings in Fund A, "+b.size+" in Fund B. Shared-weight overlap sums the lower disclosed weight for each common ISIN; it does not measure future return correlation.";
    }catch(error){
      console.error("Fund portfolio overlap failed:",error);
      body.replaceChildren();
      const errorRow=document.createElement("tr"),errorCell=document.createElement("td");
      errorCell.colSpan=6;errorCell.className="empty-cell";errorCell.textContent="Portfolio comparison unavailable: "+String(error.message||error);
      errorRow.append(errorCell);body.append(errorRow);
      $("#fund-overlap-month").textContent="Comparison unavailable";
    }finally{
      if(button){button.disabled=false;button.textContent="Compare portfolios";}
    }
  }
  function renderFunds(items) {
    const body=$("#top-funds-body");body.replaceChildren();
    const fullList=state.allTopFunds.length?state.allTopFunds:items;
    const selectedCount=fullList.length;
    const rankingDate=fullList[0]?.ranking_date||items[0]?.ranking_date||"—";
    const meta=$("#ranking-date");
    const updateMeta=()=>{
      if(meta)meta.textContent="Updated "+rankingDate+" · "+selectedCount+" selected"+(state.rankingPoolCount!=null&&state.rankingPoolDate===rankingDate?" from "+state.rankingPoolCount+" eligible schemes":"");
    };
    updateMeta();
    if(!items.length){emptyRow(body,7,"No funds match this search. Clear the filter to see the Top 100.");return;}
    items.forEach((f,i)=>{const tr=appendRow(body,[i+1,f.scheme_name,f.amc_name||"—",f.latest_aum_inr==null?"—":fmt(Number(f.latest_aum_inr)/1e7,0),pct(f.return_1y_pct),pct(f.return_3y_cagr_pct),f.ranking_score==null?"—":fmt(f.ranking_score,2)]);tr.className="fund-row";tr.dataset.fundId=f.id;});
    if(rankingDate!=="—"&&state.rankingPoolDate!==rankingDate&&!state.rankingPoolLoading){
      state.rankingPoolLoading=true;
      getAll("fund_rankings?select=rank&ranking_date=eq."+encodeURIComponent(rankingDate))
        .then(rows=>{state.rankingPoolDate=rankingDate;state.rankingPoolCount=rows.length;updateMeta();})
        .catch(error=>console.warn("Ranking candidate count unavailable:",error))
        .finally(()=>{state.rankingPoolLoading=false;});
    }
  }
  function renderAumHistory(rows, coverage) {
    const body=$("#aum-history-body");
    if(!body)return;
    body.replaceChildren();
    if(!rows.length){emptyRow(body,3,"No quarterly AAUM history is available yet.");return;}
    rows.slice(0,16).forEach(r=>appendRow(body,[
      dateLabel(r.report_period),
      fmt(Number(r.total_aum_crore||0),0),
      fmt(Number(r.funds_reported??r.schemes_with_aum??r.scheme_count??0),0)
    ]));
    const latest=coverage[0]||rows[rows.length-1]||{};
    $("#aum-history-asof").textContent="Latest AMFI quarter: "+dateLabel(latest.report_period)+" · "+fmt(latest.scheme_count??latest.funds_reported??latest.schemes_with_aum,0)+" funds";
  }


  function renderMonthlyCategoryAum(rows) {
    const body=$("#amfi-monthly-category-body");if(!body)return;
    state.monthlyCategoryAum=rows||[];
    const totals=state.monthlyCategoryAum.filter(x=>x.row_type==="ALL_TOTAL").slice().sort((a,b)=>a.report_month.localeCompare(b.report_month));
    const groups=state.monthlyCategoryAum.filter(x=>x.row_type==="GROUP");
    const selector=$("#amfi-monthly-category-filter");
    if(!totals.length){
      $("#amfi-monthly-date").textContent="Monthly report not loaded";
      ["amfi-monthly-net-aum","amfi-monthly-aaum","amfi-monthly-net-flows","amfi-monthly-schemes"].forEach(id=>{if($("#"+id))$("#"+id).textContent="—";});
      drawLineChart("amfi-monthly-aum-chart",[],[],{});
      drawGroupedBarChart("amfi-monthly-flows-chart",[],[],{});
      emptyRow(body,5,"No official monthly category AUM report has been imported yet. The scheme-level chart above remains quarterly.");
      return;
    }
    const categoryMap=new Map();
    groups.forEach(x=>categoryMap.set(x.section_name+"||"+x.group_name,{section:x.section_name,group:x.group_name}));
    if(selector){
      const previous=state.monthlyAumSelection||selector.value||"__ALL__";
      selector.replaceChildren();
      const allOption=document.createElement("option");allOption.value="__ALL__";allOption.textContent="All mutual funds";selector.append(allOption);
      [...categoryMap.entries()].sort((a,b)=>a[1].section.localeCompare(b[1].section)||a[1].group.localeCompare(b[1].group)).forEach(([key,value])=>{
        const option=document.createElement("option");option.value=key;option.textContent=value.group+" · "+value.section;selector.append(option);
      });
      state.monthlyAumSelection=categoryMap.has(previous)?previous:"__ALL__";
      selector.value=state.monthlyAumSelection;
    }
    const selected=state.monthlyAumSelection||"__ALL__";
    const isAll=selected==="__ALL__";
    const seriesRows=isAll?totals:groups.filter(x=>x.section_name+"||"+x.group_name===selected).slice().sort((a,b)=>a.report_month.localeCompare(b.report_month));
    const rowByMonth=new Map(seriesRows.map(x=>[x.report_month,x]));
    const latestDate=seriesRows.length?seriesRows[seriesRows.length-1].report_month:totals[totals.length-1].report_month;
    const latest=rowByMonth.get(latestDate)||totals[totals.length-1];
    const formatLakhCr=v=>"₹"+(Number(v||0)/100000).toLocaleString("en-IN",{minimumFractionDigits:2,maximumFractionDigits:2})+" lakh Cr";
    const signed=v=>(Number(v)>0?"+":"")+fmt(v,0)+" Cr";
    const periodLabel=seriesRows.length+" monthly data points";
    $("#amfi-monthly-date").textContent=(isAll?"Industry total":"Selected category")+" · "+dateLabel(latestDate);
    const updateLabel=(id,value)=>{const el=$(id);if(el)el.textContent=value;};
    updateLabel("#amfi-monthly-net-aum-label",isAll?"Total net AUM at month-end":"Selected category net AUM");
    updateLabel("#amfi-monthly-aaum-label",isAll?"Average AUM for the month":"Selected category average AUM");
    updateLabel("#amfi-monthly-net-flows-label",isAll?"Industry net inflow / outflow":"Selected category net flows");
    updateLabel("#amfi-monthly-schemes-label",isAll?"Number of schemes":"Schemes in selected category");
    updateLabel("#amfi-monthly-net-aum",formatLakhCr(latest.net_aum_inr_cr));
    updateLabel("#amfi-monthly-aaum",formatLakhCr(latest.monthly_aaum_inr_cr));
    updateLabel("#amfi-monthly-net-flows",signed(latest.net_flows_inr_cr));
    updateLabel("#amfi-monthly-schemes",fmt(latest.scheme_count,0));
    const labels=totals.map(x=>dateLabel(x.report_month));
    const months=totals.map(x=>x.report_month);
    const valuesFor=key=>months.map(d=>rowByMonth.has(d)?Number(rowByMonth.get(d)[key]||0):null);
    drawGroupedBarChart("amfi-monthly-aum-chart",labels,[
      {name:"Net AUM at month end",color:"#3978d7",values:valuesFor("net_aum_inr_cr")},
      {name:"Monthly average AUM",color:"#159b82",values:valuesFor("monthly_aaum_inr_cr")}
    ],{height:300,valueFormat:v=>"₹"+(Number(v)/100000).toFixed(2)+"L Cr"});
    drawGroupedBarChart("amfi-monthly-flows-chart",labels,[
      {name:"Net monthly flows",color:"#3978d7",values:valuesFor("net_flows_inr_cr")}
    ],{height:300,valueFormat:v=>fmt(v,0)+" Cr"});
    const latestGroups=groups.filter(x=>x.report_month===totals[totals.length-1].report_month).slice().sort((a,b)=>Number(b.net_aum_inr_cr||0)-Number(a.net_aum_inr_cr||0));
    body.replaceChildren();
    latestGroups.forEach(x=>{
      const key=x.section_name+"||"+x.group_name;
      const tr=appendRow(body,[
        x.group_name+" · "+x.section_name,
        fmt(x.scheme_count,0),
        fmt(x.net_aum_inr_cr,0),
        fmt(x.monthly_aaum_inr_cr,0),
        (Number(x.net_flows_inr_cr)>0?"+":"")+fmt(x.net_flows_inr_cr,0)
      ]);
      tr.dataset.categoryKey=key;
      if(key===selected)tr.classList.add("selected-category-row");
    });
    if(!latestGroups.length)emptyRow(body,5,"No category breakdown for the latest monthly report.");
    $("#amfi-monthly-category-count").textContent=latestGroups.length+" categories";
    const selectedName=isAll?"All mutual funds":(categoryMap.get(selected)?.group+" · "+categoryMap.get(selected)?.section);
    $("#amfi-monthly-aum-note").textContent=selectedName+" · "+periodLabel+" · "+dateLabel(months[0])+" to "+dateLabel(months[months.length-1])+". Figures are industry/category values, not per-fund AUM.";
    $("#amfi-monthly-flows-note").textContent="Latest "+selectedName+" net flows: "+signed(latest.net_flows_inr_cr)+" · mobilised "+fmt(latest.funds_mobilized_inr_cr,0)+" Cr less redemptions "+fmt(latest.redemptions_inr_cr,0)+" Cr.";
  }

  function renderAumIntelligence(trend, amcs) {
    const rows=(trend||[]).slice().sort((a,b)=>a.report_period.localeCompare(b.report_period));
    const body=$("#aum-amc-body"); if(!body)return;
    body.replaceChildren();
    if(!rows.length){
      emptyRow(body,4,"No historical AUM is available for the current Top 100 cohort.");
      drawLineChart("top100-aum-chart",[],[],{});
      return;
    }
    const first=rows[0],latest=rows[rows.length-1];
    const firstAum=Number(first.total_aum_crore||0),latestAum=Number(latest.total_aum_crore||0);
    const growth=firstAum>0?(latestAum/firstAum-1)*100:null;
    const sortedAmcs=(amcs||[]).slice().sort((a,b)=>Number(b.total_aum_crore||0)-Number(a.total_aum_crore||0));
    const leader=sortedAmcs[0]||{};
    const leaderShare=latestAum>0?Number(leader.total_aum_crore||0)/latestAum*100:null;
    const lakhCr=v=>"₹"+(Number(v)/100000).toLocaleString("en-IN",{minimumFractionDigits:2,maximumFractionDigits:2})+" lakh Cr";
    $("#aum-total-latest").textContent=lakhCr(latestAum);
    $("#aum-growth-three-year").textContent=growth==null?"—":(growth>0?"+":"")+fmt(growth,1)+"%";
    $("#aum-growth-amount").textContent="Increase of "+lakhCr(latestAum-firstAum)+" since "+dateLabel(first.report_period);
    $("#aum-leading-amc").textContent=leader.amc_name||"—";
    $("#aum-leading-amc-note").textContent=leaderShare==null?"AMC breakdown unavailable":fmt(leaderShare,1)+"% of reported cohort AUM";
    $("#aum-funds-reported").textContent=String(latest.funds_reported??"—")+"/100";
    $("#aum-funds-note").textContent="Schemes with a report at "+dateLabel(latest.report_period);
    $("#aum-latest-date").textContent="Latest AAUM: "+dateLabel(latest.report_period);
    $("#aum-amc-date").textContent=dateLabel(sortedAmcs[0]?.report_period||latest.report_period);
    drawGroupedBarChart("top100-aum-chart",rows.map(x=>dateLabel(x.report_period)),[
      {name:"Combined AUM",color:"#3978d7",values:rows.map(x=>Number(x.total_aum_crore||0))}
    ],{height:300,valueFormat:v=>"₹"+(Number(v)/100000).toFixed(2)+"L Cr"});
    $("#aum-history-note").textContent="₹"+fmt(firstAum,0)+" Cr at "+dateLabel(first.report_period)+" → ₹"+fmt(latestAum,0)+" Cr at "+dateLabel(latest.report_period)+". Cohort is the current Top 100, held constant historically.";
    if(!sortedAmcs.length){emptyRow(body,4,"No AMC-level AUM split is available.");return;}
    sortedAmcs.forEach(a=>{
      const amount=Number(a.total_aum_crore||0),share=latestAum>0?amount/latestAum*100:0;
      const visual=document.createElement("div");visual.className="aum-share-cell";
      const bar=document.createElement("div");bar.className="aum-share-track";
      const fill=document.createElement("span");fill.style.width=Math.max(0,Math.min(100,share))+"%";bar.append(fill);
      const label=document.createElement("b");label.textContent=fmt(share,1)+"%";
      visual.append(bar,label);
      appendRow(body,[a.amc_name||"Unknown AMC",a.funds_reported??"—",fmt(amount,0),visual]);
    });
  }


  function renderFundDirectory() {
    const list=$("#fund-options");if(!list)return;list.replaceChildren();
    state.allTopFunds.forEach(f=>{
      const option=document.createElement("option");
      option.value=f.scheme_name||f.scheme_code;
      list.append(option);
    });
    $("#fund-universe-note").textContent=state.allTopFunds.length+" ranked funds · click a row in the ranking below to open its research view";
  }
  function resolveFund(value) {
    const q=(value||"").trim().toLowerCase();if(!q)return null;
    return state.allTopFunds.find(f=>(f.scheme_code||"").toLowerCase()===q)||
      state.allTopFunds.find(f=>(f.scheme_name||"").toLowerCase()===q)||
      state.allTopFunds.find(f=>(f.scheme_name||"").toLowerCase().includes(q));
  }
  async function loadFundDetail(fundOrId) {
    const fund=typeof fundOrId==="string"?state.allTopFunds.find(f=>f.id===fundOrId):fundOrId;
    if(!fund)return;
    if(!fund.scheme_code){$("#selected-fund-meta").textContent="This fund does not have a mapped scheme code.";return;}
    state.selectedFund=fund;
    $("#selected-fund-name").textContent=fund.scheme_name||"Selected scheme";
    $("#selected-fund-code").textContent=fund.scheme_code;
    $("#selected-fund-meta").textContent=[fund.amc_name,fund.category,fund.plan].filter(Boolean).join(" · ")+" · direct-plan ranking";
    $("#selected-fund-date").textContent="Loading historical NAV and portfolio…";
    const cutoff=state.fundRange==="MAX"?null:getRangeCutoff(state.fundRange);
    const navPath="scheme_nav_history?select=nav_date,nav&scheme_code=eq."+encodeURIComponent(fund.scheme_code)+(cutoff?"&nav_date=gte."+encodeURIComponent(cutoff):"")+"&order=nav_date.asc";
    const aumPath="scheme_aum_history?select=report_period,total_aum_crore&scheme_code=eq."+encodeURIComponent(fund.scheme_code)+"&order=report_period.asc";
    try {
      const [navs,aums,portfolioMonth,changeMonth]=await Promise.all([
        getAll(navPath),getAll(aumPath),
        getJson("portfolio_snapshots?select=report_month&fund_id=eq."+encodeURIComponent(fund.id)+"&order=report_month.desc&limit=1"),
        getJson("fund_holding_changes?select=report_month&fund_id=eq."+encodeURIComponent(fund.id)+"&order=report_month.desc&limit=1")
      ]);
      const navRows=navs.filter(x=>x.nav_date&&Number(x.nav)>0).sort((a,b)=>a.nav_date.localeCompare(b.nav_date));
      if(navRows.length){
        const base=Number(navRows[0].nav),last=Number(navRows[navRows.length-1].nav);
        const observed=base>0?(last/base-1)*100:null;
        $("#fund-nav-total-return").textContent=observed==null?"—":(observed>0?"+":"")+fmt(observed,2)+"%";
        $("#fund-nav-period").textContent=dateLabel(navRows[0].nav_date)+" to "+dateLabel(navRows[navRows.length-1].nav_date);
        drawLineChart("fund-nav-chart",navRows.map(x=>dateLabel(x.nav_date)),[
          {name:"NAV index",color:"#3978d7",values:navRows.map(x=>Number(x.nav)/base*100)}
        ],{height:300,axisMode:"day",valueFormat:v=>Number(v).toFixed(0)});
        $("#fund-nav-note").textContent="₹100 at "+dateLabel(navRows[0].nav_date)+" becomes ₹"+fmt(100*last/base,2)+" based on the scheme NAV. This excludes tax and exit load.";
      }else{
        $("#fund-nav-total-return").textContent="—";$("#fund-nav-period").textContent="No NAV history in this range";drawLineChart("fund-nav-chart",[],[],{});
        $("#fund-nav-note").textContent="No NAV observations were returned for this scheme.";
      }
      const latestNav=navRows[navRows.length-1];
      $("#fund-current-aum").textContent=fund.latest_aum_inr==null?"—":moneyCr(fund.latest_aum_inr)+" Cr";
      $("#fund-return-1y").textContent=pct(fund.return_1y_pct);
      $("#fund-return-3y").textContent=pct(fund.return_3y_cagr_pct);
      if(aums.length){
        const lastAum=aums[aums.length-1];
        drawGroupedBarChart("fund-aum-chart",aums.map(x=>dateLabel(x.report_period)),[
          {name:"Scheme AUM",color:"#159b82",values:aums.map(x=>Number(x.total_aum_crore||0))}
        ],{height:300,valueFormat:v=>"₹"+Number(v).toFixed(0)+" Cr"});
        $("#fund-aum-note").textContent="Latest scheme AUM: ₹"+fmt(lastAum.total_aum_crore,0)+" Cr at "+dateLabel(lastAum.report_period)+". AUM changes with market prices and net flows.";
      }else{drawLineChart("fund-aum-chart",[],[],{});$("#fund-aum-note").textContent="No scheme-level historical AUM found for this fund.";}
      const latestReport=portfolioMonth[0]?.report_month||null;
      const portfolioRows=latestReport?await getJson("portfolio_snapshots?select=isin,security_name_raw,quantity,market_value_inr,portfolio_weight_pct,source_url&fund_id=eq."+encodeURIComponent(fund.id)+"&report_month=eq."+encodeURIComponent(latestReport)+"&order=market_value_inr.desc&limit=300"):[];
      state.currentFundPositions=portfolioRows;
      $("#fund-positions-period").textContent=latestReport?"Report month "+dateLabel(latestReport):"No monthly portfolio report found.";
      $("#fund-position-count").textContent=portfolioRows.length+" positions shown";
      const pbody=$("#fund-positions-body");pbody.replaceChildren();
      portfolioRows.forEach(p=>{
        const tr=appendRow(pbody,[p.security_name_raw||p.isin,pct(p.portfolio_weight_pct),fmt(p.quantity,0),moneyCr(p.market_value_inr)]);
        if(p.isin){tr.className="stock-row";tr.dataset.isin=p.isin;}
      });
      if(!portfolioRows.length)emptyRow(pbody,4,"No latest monthly holdings for this fund.");
      const latestChange=changeMonth[0]?.report_month||null;
      const changes=latestChange?await getJson("fund_holding_changes?select=isin,quantity_change,quantity_change_pct,value_change_inr,current_value_inr,change_type,corporate_action_review&fund_id=eq."+encodeURIComponent(fund.id)+"&report_month=eq."+encodeURIComponent(latestChange)+"&limit=300"):[];
      state.currentFundChanges=changes;
      changes.sort((a,b)=>Math.abs(Number(b.quantity_change_pct||0))-Math.abs(Number(a.quantity_change_pct||0)));
      $("#fund-changes-period").textContent=latestChange?"Compared with prior portfolio at "+dateLabel(latestChange):"No holding-change records available.";
      $("#fund-change-count").textContent=changes.length+" changes";
      const cbody=$("#fund-changes-body");cbody.replaceChildren();
      changes.slice(0,30).forEach(c=>{
        const security=state.securityByIsin.get(c.isin);
        const signedValue=v=>v==null?"—":(Number(v)>0?"+":"")+moneyCr(v)+" Cr";
        const tr=appendRow(cbody,[(security&&(security.security_name||security.issuer_name))||c.isin,c.change_type||"—",fmt(c.quantity_change,0),c.quantity_change_pct==null?"—":fmt(c.quantity_change_pct,1)+"%",signedValue(c.value_change_inr),moneyCr(c.current_value_inr)+" Cr",c.corporate_action_review?"Review":"—"]);
        if(c.isin){tr.className="stock-row";tr.dataset.isin=c.isin;}
      });
      if(!changes.length)emptyRow(cbody,7,"No monthly changes found for this fund.");
      $("#selected-fund-date").textContent="NAV as of "+dateLabel(latestNav?.nav_date)+" · portfolio "+dateLabel(latestReport);
    }catch(err){
      console.error(err);$("#selected-fund-date").textContent="Fund detail error";
      $("#selected-fund-meta").textContent="Could not load all fund details: "+err.message;
    }
  }

  function populatePortfolioMonthSelect(selectorId, periods, selectedMonth) {
    const select=$(selectorId);if(!select)return;
    select.replaceChildren();
    (periods||[]).forEach(period=>{
      const option=document.createElement("option");
      option.value=period.report_month;
      option.textContent=dateLabel(period.report_month)+" · "+fmt(period.fund_count,0)+" funds";
      select.append(option);
    });
    if(selectedMonth)select.value=selectedMonth;
  }

  async function loadPortfolioHoldingsMonth(reportMonth,isHome=false,fundCount=100) {
    if(!reportMonth){renderPortfolioRows([],"holdings");return;}
    const [holdingRows,coverageRows]=await Promise.all([
      getJson("rpc/get_top100_holdings_summary?p_report_month="+encodeURIComponent(reportMonth)).catch(()=>[]),
      getJson("rpc/get_top100_holdings_coverage?p_report_month="+encodeURIComponent(reportMonth)).catch(()=>[])
    ]);
    state.portfolioHoldingMonth=reportMonth;
    state.portfolioLatestHoldings=holdingRows||[];
    renderPortfolioRows(holdingRows,"holdings");
    renderPortfolioIntelligence(holdingRows);
    if($("#portfolio-date"))$("#portfolio-date").textContent="Portfolio month "+dateLabel(reportMonth);
    if(isHome){
      $("#kpi-coverage").textContent=String(coverageRows[0]?.fund_count??"—")+"/"+(fundCount||100);
      $("#kpi-coverage-note").textContent="Funds reporting for "+dateLabel(reportMonth);
    }
  }

  async function loadPortfolioChangeMonth(reportMonth) {
    if(!reportMonth){renderPortfolioRows([],"changes");return;}
    const [changeRows,changeCoverage]=await Promise.all([
      getJson("rpc/get_top100_changes_summary?p_report_month="+encodeURIComponent(reportMonth)).catch(()=>[]),
      getJson("rpc/get_top100_changes_coverage?p_report_month="+encodeURIComponent(reportMonth)).catch(()=>[])
    ]);
    state.portfolioChangeMonth=reportMonth;
    state.portfolioChangeFundCount=changeCoverage[0]?.fund_count??null;
    renderPortfolioRows(changeRows,"changes");
    renderPortfolioIntelligence(state.portfolioLatestHoldings||[]);
    loadFavouriteMomentum();
    const coverageCount=Number(changeCoverage[0]?.fund_count??0);
    const coverageSummary=coverageCount===100
      ?"All 100 tracked funds have both adjacent-month snapshots."
      :coverageCount+"/100 tracked funds have both adjacent-month snapshots; funds missing either month are excluded, not treated as zero.";
    $("#portfolio-coverage-note").textContent="Month-on-month comparison: "+dateLabel(reportMonth)+" · "+
      coverageSummary+" Each fund is counted once per stock/ISIN. Possible split/bonus flags require a 50%+ quantity change while position value stays within ±25%; this is a review signal, not proof.";
  }

  function portfolioRadarMetrics(x, valueScale) {
    const up=Number(x.increased_funds||0),down=Number(x.reduced_funds||0);
    const active=Number(x.active_funds||0),netValue=Number(x.net_value_inr||0);
    const total=up+down;
    const breadth=total?((up-down)/total):0;
    const valueSignal=valueScale>0?Math.max(-1,Math.min(1,netValue/valueScale)):0;
    const score=total?Math.round(Math.max(0,Math.min(100,50+35*breadth+15*valueSignal))):50;
    const confidence=Math.max(0,Math.min(100,active));
    const signal=score>=75?"Strong accumulation":score>=60?"Positive breadth":score<=25?"Broad reduction":score<=40?"Negative breadth":"Mixed / watch";
    const added=Number(x.funds_added||0),exited=Number(x.funds_exited||0);
    return {up,down,added,exited,increased:Math.max(0,up-added),reduced:Math.max(0,down-exited),active,netValue,breadth,score,confidence,signal};
  }
  function renderMfAccumulationRadar(rows) {
    const body=$("#mf-radar-body");if(!body)return;
    const values=rows.map(x=>Math.abs(Number(x.net_value_inr||0))).filter(Number.isFinite).sort((a,b)=>a-b);
    const valueScale=values.length?values[Math.floor((values.length-1)*.9)]:0;
    const metrics=rows.map(x=>({...x,...portfolioRadarMetrics(x,valueScale)}));
    const positive=metrics.filter(x=>x.up>x.down);
    const high=metrics.filter(x=>x.score>=75&&x.up>x.down);
    const valuePositive=metrics.filter(x=>x.netValue>0);
    const set=(id,v)=>{const el=$("#"+id);if(el)el.textContent=String(v);};
    set("mf-radar-positive",positive.length.toLocaleString("en-IN"));
    set("mf-radar-high",high.length.toLocaleString("en-IN"));
    set("mf-radar-new",metrics.reduce((sum,x)=>sum+x.added,0).toLocaleString("en-IN"));
    set("mf-radar-exits",metrics.reduce((sum,x)=>sum+x.exited,0).toLocaleString("en-IN"));
    set("mf-radar-value",valuePositive.length.toLocaleString("en-IN"));
    set("mf-radar-coverage",state.portfolioChangeFundCount==null?"—":state.portfolioChangeFundCount+"/100");
    set("mf-radar-asof",state.portfolioChangeMonth?"REPORT MONTH · "+dateLabel(state.portfolioChangeMonth):"No monthly report");
    const query=($("#mf-radar-search")?.value||"").trim().toLowerCase();
    const sort=$("#mf-radar-sort")?.value||"score";
    const sorted=metrics.filter(x=>{
      const sec=state.securityByIsin.get(x.isin);
      const name=(sec?.security_name||sec?.issuer_name||x.security_name||"").toLowerCase();
      const symbol=(sec?.nse_symbol||"").toLowerCase();
      return !query||name.includes(query)||symbol.includes(query);
    });
    const sortValue=x=>sort==="breadth"?x.up-x.down:sort==="value"?x.netValue:sort==="funds"?x.active:sort==="quantity"?Math.abs(Number(x.net_quantity||0)):x.score;
    sorted.sort((a,b)=>sortValue(b)-sortValue(a));
    body.replaceChildren();
    if(!sorted.length){emptyRow(body,9,"No stocks match this search in the selected monthly report.");drawGroupedBarChart("mf-radar-chart",[],[],{});return;}
    sorted.slice(0,25).forEach(x=>{
      const sec=state.securityByIsin.get(x.isin);
      const name=(sec?.security_name||sec?.issuer_name||x.security_name||x.isin);
      const first=cell(name+(sec?.nse_symbol?" · "+sec.nse_symbol:""));first.style.fontWeight="800";
      const scoreCell=document.createElement("td");scoreCell.className="mf-score-cell";
      const meter=document.createElement("div");meter.className="mf-score-meter";
      const fill=document.createElement("span");fill.style.width=x.score+"%";
      const label=document.createElement("b");label.textContent=x.score+"/100";
      meter.append(fill,label);scoreCell.append(meter);
      const signal=cell(x.signal);signal.className=x.score>=60?"positive":x.score<=40?"negative":"";
      const value=x.netValue/1e7;
      const tr=document.createElement("tr");
      tr.append(first,scoreCell,signal,cell(x.added),cell(x.increased),cell(x.reduced),cell(x.exited),cell((value>0?"+":"")+fmt(value,1)),cell(x.active));
      tr.className="stock-row";tr.dataset.isin=x.isin;
      tr.title="Breadth score "+x.score+"/100 · "+x.up+" funds up, "+x.down+" funds down · "+x.active+" funds with a reported movement.";
      body.append(tr);
    });
    const chart=metrics.filter(x=>x.up>x.down).sort((a,b)=>(b.up-b.down)-(a.up-a.down)).slice(0,8);
    drawGroupedBarChart("mf-radar-chart",chart.map(x=>{
      const sec=state.securityByIsin.get(x.isin);return sec?.nse_symbol||sec?.security_name||x.security_name||x.isin;
    }),[
      {name:"Funds increasing / entering",color:"#159b82",values:chart.map(x=>x.up)},
      {name:"Funds reducing / exiting",color:"#d66b75",values:chart.map(x=>x.down)}
    ],{height:300,valueFormat:v=>fmt(v,0)});
  }

  function renderPortfolioChanges() {
    const body=$("#changes-body");if(!body)return;
    const rows=state.portfolioChangeRows||[];
    renderMfAccumulationRadar(rows);
    const filter=$("#portfolio-change-filter")?.value||"ALL";
    const sort=$("#portfolio-change-sort")?.value||"value";
    const filtered=rows.filter(x=>{
      const qty=Number(x.net_quantity||0),breadth=Number(x.increased_funds||0)-Number(x.reduced_funds||0);
      if(filter==="UP")return qty>0;
      if(filter==="DOWN")return qty<0;
      if(filter==="BUY_BREADTH")return breadth>0;
      if(filter==="SELL_BREADTH")return breadth<0;
      return true;
    });
    const score=x=>sort==="quantity"?Math.abs(Number(x.net_quantity||0)):
      sort==="breadth"?Math.abs(Number(x.increased_funds||0)-Number(x.reduced_funds||0)):
      Math.abs(Number(x.net_value_inr||0));
    filtered.sort((a,b)=>score(b)-score(a));
    body.replaceChildren();
    if(!filtered.length){
      emptyRow(body,5,"No stock changes match this filter for the latest monthly report.");
      drawGroupedBarChart("portfolio-consensus-chart",[],[],{});
      $("#portfolio-changes-month").textContent=(state.portfolioChangeMonth?dateLabel(state.portfolioChangeMonth)+" · ":"")+"0 stocks";
      return;
    }
    filtered.slice(0,50).forEach(x=>{
      const security=state.securityByIsin.get(x.isin),name=(security&&(security.security_name||security.issuer_name))||x.security_name||"Tracked stock";
      const first=cell(name);first.style.fontWeight="800";
      const value=Number(x.net_value_inr||0)/1e7;
      const tr=appendRow(body,[
        first,
        (x.increased_funds||0)+" up / "+(x.reduced_funds||0)+" down",
        (Number(x.net_quantity)>0?"+":"")+fmt(x.net_quantity,0),
        (value>0?"+":"")+fmt(value,1),
        fmt(x.review_funds,0)+" / "+fmt(x.active_funds,0)
      ]);
      tr.className="stock-row";tr.dataset.isin=x.isin;
      tr.title=(x.review_funds||0)+" fund positions flagged for corporate-action review out of "+(x.active_funds||0)+" funds with movement.";
    });
    const positive=filtered.filter(x=>Number(x.net_value_inr||0)>0).sort((a,b)=>Number(b.net_value_inr)-Number(a.net_value_inr)).slice(0,6);
    const negative=filtered.filter(x=>Number(x.net_value_inr||0)<0).sort((a,b)=>Number(a.net_value_inr)-Number(b.net_value_inr)).slice(0,6);
    const chartRows=[...positive,...negative];
    drawGroupedBarChart("portfolio-consensus-chart",chartRows.map(x=>{
      const sec=state.securityByIsin.get(x.isin);
      return (sec?.nse_symbol||sec?.security_name||x.security_name||x.isin);
    }),[
      {name:"Net change in reported market value",color:"#3978d7",values:chartRows.map(x=>Number(x.net_value_inr||0)/1e7)}
    ],{height:280,valueFormat:v=>(v>0?"+":"")+fmt(v,0)+" Cr"});
    $("#portfolio-changes-month").textContent=(state.portfolioChangeMonth?dateLabel(state.portfolioChangeMonth)+" · ":"")+filtered.length+" stocks";
    const date=state.portfolioChangeMonth;
    const fundCoverage=state.portfolioChangeFundCount==null?"—":state.portfolioChangeFundCount+"/100";
    $("#portfolio-coverage-note").textContent="Monthly comparison "+(date?dateLabel(date):"—")+" · "+filtered.length+" stocks shown · "+fundCoverage+" funds have comparable NSE-equity positions in adjacent months. Funds with only foreign or non-NSE holdings are outside this stock comparison, not treated as zero. Each fund is counted once per stock/ISIN. Possible split/bonus flags require a 50%+ quantity change with position value within ±25%; they are not proof of a corporate action.";
  }

  async function loadFavouriteMomentum() {
    const body=$("#mf-favourites-body");
    if(!body)return;
    try{
      const rows=await postJson("rpc/get_top100_favourite_momentum",{});
      const visible=(rows||[]).map(x=>({...x,
        positive:Number(x.positive_breadth_months||0),
        months:Number(x.report_months||0),
        value:Number(x.net_reported_value_change_inr||0)
      })).sort((a,b)=>b.positive-a.positive||b.value-a.value).slice(0,18);
      body.replaceChildren();
      const latest=visible[0]?.latest_report_month;
      const asof=$("#mf-favourites-asof");
      if(asof)asof.textContent=latest?"LATEST · "+dateLabel(latest):"No comparable history";
      if(!visible.length){
        emptyRow(body,8,"Not enough comparable monthly fund history is available yet.");
        drawGroupedBarChart("mf-favourites-chart",[],[],{});
        return;
      }
      visible.forEach(x=>{
        const sec=state.securityByIsin.get(x.isin);
        const name=(sec?.security_name||sec?.issuer_name||x.security_name||x.isin);
        const first=cell(name+(sec?.nse_symbol?" · "+sec.nse_symbol:""));
        first.style.fontWeight="800";
        const latestBreadth=Number(x.latest_up_funds||0)+" / "+Number(x.latest_down_funds||0);
        const valueCr=x.value/1e7;
        const tr=appendRow(body,[first,x.positive+" / "+x.months,latestBreadth,
          fmt(x.total_new_entries,0),fmt(x.total_exits,0),fmt(x.total_increases,0),
          fmt(x.total_reductions,0),(valueCr>0?"+":"")+fmt(valueCr,1)]);
        tr.className="stock-row";tr.dataset.isin=x.isin;
        tr.title="Positive breadth in "+x.positive+" of "+x.months+" available months. Movement counts are events across months.";
      });
      const chart=visible.slice(0,8);
      drawGroupedBarChart("mf-favourites-chart",chart.map(x=>{
        const sec=state.securityByIsin.get(x.isin);return sec?.nse_symbol||sec?.security_name||x.security_name||x.isin;
      }),[{name:"Months with positive breadth",color:"#159b82",values:chart.map(x=>x.positive)}],
      {height:280,valueFormat:v=>fmt(v,0)});
    }catch(error){
      console.error("Favourite momentum unavailable",error);
      emptyRow(body,8,"Three-month favourites could not be loaded. The monthly radar remains available.");
      const asof=$("#mf-favourites-asof");if(asof)asof.textContent="Temporarily unavailable";
    }
  }

  function renderOwnershipAtlas(holdings,changes) {
    const host=$("#ownership-atlas");if(!host)return;
    const rows=[...(holdings||[])].filter(x=>Number(x.market_value_inr||0)>0).sort((a,b)=>Number(b.market_value_inr||0)-Number(a.market_value_inr||0)).slice(0,30);
    if(!rows.length){host.innerHTML='<div class="atlas-loading">No verified portfolio values are available for this month.</div>';return;}
    const changeByIsin=new Map((changes||[]).map(x=>[x.isin,x]));
    const max=Math.max(...rows.map(x=>Number(x.market_value_inr||0)),1);
    const total=rows.reduce((sum,x)=>sum+Number(x.market_value_inr||0),0);
    const fragment=document.createDocumentFragment();
    rows.forEach((x,i)=>{
      const move=changeByIsin.get(x.isin),breadth=move?Number(move.increased_funds||0)+Number(move.funds_added||0)-Number(move.reduced_funds||0)-Number(move.funds_exited||0):0;
      const value=Number(x.market_value_inr||0),share=total?value/total*100:0;
      const sec=state.securityByIsin.get(x.isin),symbol=sec?.nse_symbol||sec?.security_name||x.security_name||x.isin;
      const tile=document.createElement("a");tile.className="atlas-tile "+(move&&breadth>0?"atlas-positive":move&&breadth<0?"atlas-negative":"atlas-neutral");
      tile.href=sec?"/stocks/?symbol="+encodeURIComponent(sec.nse_symbol||sec.isin):"#";
      tile.style.flexGrow=String(Math.max(1,Math.round(Math.sqrt(value/max)*9)));
      tile.style.minHeight=(72+Math.round(Math.sqrt(value/max)*78))+"px";
      tile.title=symbol+" · "+fmt(value/1e7,1)+" Cr reported value · "+fmt(x.fund_count,0)+" funds · "+(move?(breadth>0?"+":"")+fmt(breadth,0)+" net breadth":"no comparable monthly movement");
      const name=document.createElement("strong");name.textContent=symbol;
      const amount=document.createElement("b");amount.textContent="₹"+fmt(value/1e7,0)+" Cr";
      const meta=document.createElement("small");meta.textContent=fmt(x.fund_count,0)+" funds · "+fmt(share,1)+"% of mapped value";
      const signal=document.createElement("em");signal.textContent=move?(breadth>0?"+":"")+fmt(breadth,0)+" breadth":"—";
      tile.append(name,amount,meta,signal);fragment.append(tile);
    });
    host.replaceChildren(fragment);
    const asof=$("#ownership-atlas-asof");if(asof)asof.textContent=state.portfolioHoldingMonth?"REPORT MONTH · "+dateLabel(state.portfolioHoldingMonth).toUpperCase():"LATEST AVAILABLE";
  }
  function renderPortfolioIntelligence(holdingRows) {
    if(!$("#portfolio-intelligence"))return;
    const byValue=(a,b)=>Number(b.market_value_inr||0)-Number(a.market_value_inr||0);
    const holdings=(holdingRows||[]).filter(x=>x.isin);
    const show=(id,rows,cols,render)=>{const body=$("#"+id);if(!body)return;body.replaceChildren();if(!rows.length){emptyRow(body,cols,"No verified records for this report month.");return;}rows.slice(0,12).forEach(x=>body.append(render(x)));};
    const name=x=>{const sec=state.securityByIsin.get(x.isin);return sec?.nse_symbol||sec?.security_name||x.security_name||x.isin;};
    const stockLink=x=>{const td=cell(name(x));const sec=state.securityByIsin.get(x.isin);if(sec){const a=document.createElement("a");a.href="/stocks/?symbol="+encodeURIComponent(sec.nse_symbol||sec.isin);a.textContent=td.textContent;td.textContent="";td.append(a);}return td;};
    const top=[...holdings].sort((a,b)=>Number(b.fund_count||0)-Number(a.fund_count||0)||byValue(a,b));
    show("portfolio-breadth-body",top,3,x=>{const tr=document.createElement("tr");tr.append(stockLink(x),cell(fmt(x.fund_count,0)),cell(fmt(Number(x.market_value_inr||0)/1e7,1)));return tr;});
    const crowded=top.filter(x=>Number(x.fund_count||0)>=10).slice(0,12);
    show("portfolio-crowding-body",crowded,4,x=>{const tr=document.createElement("tr");tr.append(stockLink(x),cell(fmt(x.fund_count,0)),cell(fmt(Number(x.market_value_inr||0)/1e7,1)),cell(Number(x.fund_count)>=25?"Very crowded":Number(x.fund_count)>=15?"Crowded":"Broadly held"));return tr;});
    const amcs=new Map();
    state.allTopFunds.forEach(f=>{const key=f.amc_name||"Unclassified";const x=amcs.get(key)||{name:key,count:0,aum:0};x.count++;x.aum+=Number(f.latest_aum_inr||0);amcs.set(key,x);});
    const amcRows=[...amcs.values()].sort((a,b)=>b.aum-a.aum);
    show("portfolio-amc-body",amcRows,3,x=>{const tr=document.createElement("tr");tr.append(cell(x.name),cell(x.count),cell(fmt(x.aum/1e7,1)));return tr;});
    const changes=(state.portfolioChangeRows||[]).filter(x=>Number(x.increased_funds||0)+Number(x.funds_added||0)>Number(x.reduced_funds||0)+Number(x.funds_exited||0)).sort((a,b)=>(Number(b.increased_funds||0)+Number(b.funds_added||0)-Number(b.reduced_funds||0)-Number(b.funds_exited||0))-(Number(a.increased_funds||0)+Number(a.funds_added||0)-Number(a.reduced_funds||0)-Number(a.funds_exited||0)));
    show("portfolio-breadth-leaders-body",changes,3,x=>{const tr=document.createElement("tr");tr.append(stockLink(x),cell(fmt(x.increased_funds,0)+" / "+fmt(x.reduced_funds,0)),cell((Number(x.net_value_inr||0)>0?"+":"")+fmt(Number(x.net_value_inr||0)/1e7,1)));return tr;});
    const allChanges=[...(state.portfolioChangeRows||[])].filter(x=>x.isin);
    const netBreadth=x=>Number(x.increased_funds||0)+Number(x.funds_added||0)-Number(x.reduced_funds||0)-Number(x.funds_exited||0);
    const emerging=holdings.filter(x=>Number(x.fund_count||0)>=2&&Number(x.fund_count||0)<=9)
      .map(x=>({...x,move:allChanges.find(c=>c.isin===x.isin)}))
      .filter(x=>x.move&&netBreadth(x.move)>0)
      .sort((a,b)=>netBreadth(b.move)-netBreadth(a.move)||Number(b.fund_count)-Number(a.fund_count));
    show("portfolio-emerging-body",emerging,4,x=>{const tr=document.createElement("tr");tr.append(stockLink(x),cell(fmt(x.fund_count,0)),cell("+"+fmt(netBreadth(x.move),0)),cell(fmt(Number(x.market_value_inr||0)/1e7,1)));return tr;});
    const entries=allChanges.filter(x=>Number(x.funds_added||0)>0)
      .sort((a,b)=>Number(b.funds_added||0)-Number(a.funds_added||0)||netBreadth(b)-netBreadth(a));
    show("portfolio-new-entries-body",entries,4,x=>{const tr=document.createElement("tr");tr.append(stockLink(x),cell(fmt(x.funds_added,0)),cell(fmt(x.funds_exited,0)),cell((netBreadth(x)>0?"+":"")+fmt(netBreadth(x),0)));return tr;});
    const divergence=allChanges.filter(x=>netBreadth(x)!==0&&Number(x.net_value_inr||0)!==0&&Math.sign(netBreadth(x))!==Math.sign(Number(x.net_value_inr||0)))
      .sort((a,b)=>Math.abs(netBreadth(b))-Math.abs(netBreadth(a)));
    show("portfolio-divergence-body",divergence,4,x=>{const tr=document.createElement("tr");tr.append(stockLink(x),cell(netBreadth(x)>0?"More funds adding":"More funds reducing"),cell((Number(x.net_value_inr)>0?"+":"")+fmt(Number(x.net_value_inr||0)/1e7,1)),cell("Review price / size effects"));return tr;});
    const reversals=allChanges.filter(x=>Number(x.funds_exited||0)+Number(x.reduced_funds||0)>Number(x.funds_added||0)+Number(x.increased_funds||0))
      .sort((a,b)=>(Number(b.funds_exited||0)+Number(b.reduced_funds||0)-Number(b.funds_added||0)-Number(b.increased_funds||0))-(Number(a.funds_exited||0)+Number(a.reduced_funds||0)-Number(a.funds_added||0)-Number(a.increased_funds||0)));
    show("portfolio-reversal-body",reversals,4,x=>{const tr=document.createElement("tr");tr.append(stockLink(x),cell(fmt(x.reduced_funds,0)),cell(fmt(x.funds_exited,0)),cell(fmt(Number(x.net_value_inr||0)/1e7,1)));return tr;});

    // Additional decision-support panels: all metrics derive from disclosed monthly data.
    const totalValue=holdings.reduce((sum,x)=>sum+Math.max(0,Number(x.market_value_inr||0)),0);
    const concentration=[...holdings].sort(byValue).slice(0,10).map(x=>({...x,share:totalValue>0?Number(x.market_value_inr||0)/totalValue*100:null}));
    show("portfolio-concentration-body",concentration,4,x=>{const tr=document.createElement("tr");tr.append(stockLink(x),cell(fmt(x.fund_count,0)),cell(fmt(Number(x.market_value_inr||0)/1e7,1)),cell(x.share==null?"—":fmt(x.share,2)+"%"));return tr;});
    const conviction=[...allChanges].sort((a,b)=>Math.abs(netBreadth(b))-Math.abs(netBreadth(a))).slice(0,12);
    show("portfolio-conviction-body",conviction,4,x=>{const tr=document.createElement("tr");const n=netBreadth(x);tr.append(stockLink(x),cell(fmt(x.increased_funds,0)),cell(fmt(x.reduced_funds,0)),cell((n>0?"+":"")+fmt(n,0)));return tr;});
    const consensus=allChanges.filter(x=>Number(x.increased_funds||0)>=3&&Number(x.net_value_inr||0)>0&&netBreadth(x)>0)
      .sort((a,b)=>netBreadth(b)-netBreadth(a)||Number(b.net_value_inr||0)-Number(a.net_value_inr||0));
    show("portfolio-consensus-body",consensus,4,x=>{const tr=document.createElement("tr");tr.append(stockLink(x),cell(fmt(x.increased_funds,0)+" funds adding"),cell("+"+fmt(netBreadth(x),0)),cell("+"+fmt(Number(x.net_value_inr||0)/1e7,1)));return tr;});
    const cooling=[...allChanges].filter(x=>Number(x.reduced_funds||0)+Number(x.funds_exited||0)>0)
      .sort((a,b)=>(Number(b.reduced_funds||0)+Number(b.funds_exited||0))-(Number(a.reduced_funds||0)+Number(a.funds_exited||0)));
    show("portfolio-cooling-body",cooling,4,x=>{const tr=document.createElement("tr");tr.append(stockLink(x),cell(fmt(x.reduced_funds,0)),cell(fmt(x.funds_exited,0)),cell((Number(x.net_value_inr||0)>0?"+":"")+fmt(Number(x.net_value_inr||0)/1e7,1)));return tr;});

    renderOpportunityCockpit(holdings,allChanges);
    renderOwnershipAtlas(holdings,allChanges);
    const asof=$("#portfolio-intelligence-asof");if(asof)asof.textContent=state.portfolioHoldingMonth?"PORTFOLIO · "+dateLabel(state.portfolioHoldingMonth):"Latest available month";
  }

  function renderOpportunityCockpit(holdings,changes) {
    const host=$(".opportunity-cockpit-card");
    if(!host)return;
    const holdingByIsin=new Map((holdings||[]).map(h=>[h.isin,h]));
    const rawRows=(changes||[]).filter(x=>x.isin).map(x=>{
      const up=Number(x.increased_funds||0)+Number(x.funds_added||0);
      const down=Number(x.reduced_funds||0)+Number(x.funds_exited||0);
      const active=up+down;
      const breadth=active?(up-down)/active:0;
      const value=Number(x.net_value_inr||0);
      const holder=holdingByIsin.get(x.isin);
      return {...x,up,down,active,breadth,value,fundCount:Number(holder?.fund_count||0)};
    }).filter(x=>x.active>0);
    const valueMagnitudes=rawRows.map(x=>Math.abs(x.value)).filter(x=>x>0).sort((a,b)=>a-b);
    const valueScale=valueMagnitudes.length?valueMagnitudes[Math.floor((valueMagnitudes.length-1)*.9)]:1;
    const rows=rawRows.map(x=>({...x,score:Math.round(Math.max(0,Math.min(100,50+35*x.breadth+15*Math.tanh(x.value/valueScale))))}));
    const leaders=rows.filter(x=>x.breadth>0&&x.value>0).sort((a,b)=>b.score-a.score||b.value-a.value);
    const exits=rows.filter(x=>x.breadth<0).sort((a,b)=>a.score-b.score||a.breadth-b.breadth);
    const breadthPositive=rows.filter(x=>x.breadth>0).length;
    const valuePositive=rows.filter(x=>x.value>0).length;
    const el=id=>$("#"+id);
    const set=(id,value)=>{if(el(id))el(id).textContent=String(value);};
    set("opportunity-positive",breadthPositive.toLocaleString("en-IN"));
    set("opportunity-value-positive",valuePositive.toLocaleString("en-IN"));
    set("opportunity-confirmed",leaders.filter(x=>x.up>=3&&x.fundCount>=3).length.toLocaleString("en-IN"));
    set("opportunity-negative",exits.length.toLocaleString("en-IN"));
    set("opportunity-asof",state.portfolioChangeMonth?"MONTHLY DATA · "+dateLabel(state.portfolioChangeMonth):"WAITING FOR MONTHLY DATA");
    const name=x=>{const sec=state.securityByIsin.get(x.isin);return sec?.nse_symbol||sec?.security_name||x.security_name||x.isin;};
    const link=x=>{const sec=state.securityByIsin.get(x.isin);const a=document.createElement("a");a.textContent=name(x);if(sec)a.href="/stocks/?symbol="+encodeURIComponent(sec.nse_symbol||sec.isin);else a.href="#";return a;};
    const tbody=el("opportunity-ranked-body");
    if(tbody){tbody.replaceChildren();leaders.slice(0,12).forEach(x=>{const tr=document.createElement("tr");const td=document.createElement("td");td.append(link(x));tr.append(td,cell(x.score+"/100"),cell(x.up+" / "+x.down),cell(x.fundCount),cell((x.value>0?"+":"")+fmt(x.value/1e7,1)));tbody.append(tr);});if(!leaders.length)emptyRow(tbody,5,"No positive breadth and positive reported-value signals in this month.");}
    const chart=el("opportunity-scatter");
    if(chart){
      chart.replaceChildren();
      const W=900,H=330,L=58,R=24,T=22,B=48,pw=W-L-R,ph=H-T-B;
      chart.setAttribute("viewBox","0 0 "+W+" "+H);
      const maxBreadth=1,minBreadth=-1;
      const values=rows.map(x=>x.value/1e7);
      const maxValue=Math.max(1,...values.map(Math.abs));
      const xAt=v=>L+(v-minBreadth)/2*pw;
      const yAt=v=>T+(maxValue-v)/(2*maxValue)*ph;
      for(let i=0;i<=4;i++){const y=T+ph*i/4;chart.append(svgEl("line",{x1:L,x2:W-R,y1:y,y2:y,class:"gridline"}));}
      chart.append(svgEl("line",{x1:xAt(0),x2:xAt(0),y1:T,y2:H-B,class:"chart-zero"}));
      chart.append(svgEl("line",{x1:L,x2:W-R,y1:yAt(0),y2:yAt(0),class:"chart-zero"}));
      chart.append(svgEl("text",{x:L,y:H-12,class:"axis-text"},"More funds reducing"));
      chart.append(svgEl("text",{x:W-R,y:H-12,"text-anchor":"end",class:"axis-text"},"More funds adding"));
      chart.append(svgEl("text",{x:L,y:13,class:"axis-text"},"Positive reported value change ↑"));
      chart.append(svgEl("text",{x:L,y:H-30,class:"axis-text"},"Each dot = one stock · value change is price-affected, not cash flow"));
      rows.slice().sort((a,b)=>b.fundCount-a.fundCount).slice(0,180).forEach(x=>{
        const circle=svgEl("circle",{cx:xAt(x.breadth),cy:yAt(x.value/1e7),r:Math.max(3,Math.min(9,3+Math.sqrt(x.fundCount))),fill:x.breadth>0?"#159b82":"#d66b75",opacity:.78,stroke:"#fff","stroke-width":1});
        const sec=state.securityByIsin.get(x.isin);
        circle.append(svgEl("title",{},name(x)+" · "+x.up+" adding / "+x.down+" reducing · "+fmt(x.value/1e7,1)+" Cr reported value change"));
        if(sec)circle.addEventListener("click",()=>{location.href="/stocks/?symbol="+encodeURIComponent(sec.nse_symbol||sec.isin);});
        chart.append(circle);
      });
    }
    const topNote=el("opportunity-method");
    if(topNote)topNote.textContent="Screening score = 50 baseline + 35 × net fund breadth ratio, adjusted by a bounded reported-value direction term. It ranks disclosed portfolio breadth, not expected return. Market-price effects and corporate actions can move reported values.";
  }

  function renderPortfolioRows(rows, type) {
    if(type==="changes"){
      state.portfolioChangeRows=rows||[];
      renderPortfolioChanges();
      return;
    }
    const body=$("#holdings-body");body.replaceChildren();
    if(!rows.length){emptyRow(body,3,"No data is available for this report month.");return;}
    rows.slice(0,50).forEach(x=>{
      const security=state.securityByIsin.get(x.isin),name=(security&&(security.security_name||security.issuer_name))||x.security_name||"Tracked stock";
      const first=cell(name);first.style.fontWeight="800";
      const tr=appendRow(body,[first,x.fund_count,fmt(Number(x.market_value_inr||0)/1e7,1)]);
      tr.className="stock-row";tr.dataset.isin=x.isin;
    });
  }
  function renderNav() {
    const body=$("#live-funds-body");body.replaceChildren();
    const start=state.navPage*PAGE_SIZE, visible=state.navFiltered.slice(start,start+PAGE_SIZE);
    if(!visible.length)emptyRow(body,5,"No schemes match your search.");
    visible.forEach(x=>appendRow(body,[x.scheme_name||x.scheme_code,x.plan,x.option,x.nav==null?"—":fmt(x.nav,4),dateLabel(x.nav_date)]));
    $("#scheme-count").textContent=state.navFiltered.length.toLocaleString("en-IN")+" schemes";
    $("#scheme-page").textContent="Page "+(state.navPage+1)+" of "+Math.max(1,Math.ceil(state.navFiltered.length/PAGE_SIZE));
    $("#scheme-prev").disabled=state.navPage===0;$("#scheme-next").disabled=start+PAGE_SIZE>=state.navFiltered.length;
  }
  function renderFlows(rows) {
    const hist=rows.filter(x=>x.market_segment==="NSE-CATEGORY-HISTORICAL");
    const dates=[...new Set(hist.map(x=>x.flow_date))].sort();
    const byDate=new Map();hist.forEach(x=>{if(!byDate.has(x.flow_date))byDate.set(x.flow_date,{});byDate.get(x.flow_date)[x.investor_type]=Number(x.net_value_inr_cr);});
    const cut=getRangeCutoff(state.flowRange),visible=dates.filter(d=>!cut||d>=cut);
    drawLineChart("flows-chart",visible,[{name:"FII / FPI",color:"#3978d7",values:visible.map(d=>byDate.get(d)?.FII??null)},{name:"DII",color:"#159b82",values:visible.map(d=>byDate.get(d)?.DII??null)}],{width:1200,height:340,valueFormat:v=>fmt(v,0),axisMode:"day"});
    $("#flows-period").textContent=visible.length+" exchange sessions · "+(visible[0]?dateLabel(visible[0])+" to "+dateLabel(visible[visible.length-1]):"no historical sessions")+" · market-wide, not stock-specific.";
    renderFlowPulse(hist);
    const combined=rows.filter(x=>x.market_segment==="NSE+BSE+MSEI"),latestDate=combined.map(x=>x.flow_date).sort().slice(-1)[0];
    const latest=combined.filter(x=>x.flow_date===latestDate);
    const flowBody=$("#flow-body");flowBody.replaceChildren();
    if(!latest.length)emptyRow(flowBody,5,"No combined exchange flow report found.");
    latest.forEach(x=>appendRow(flowBody,[dateLabel(x.flow_date),x.investor_type==="FII"?"FII / FPI":"DII",fmt(x.buy_value_inr_cr,2),fmt(x.sell_value_inr_cr,2),fmt(x.net_value_inr_cr,2)]));
    $("#flow-latest-date").textContent=latestDate?dateLabel(latestDate):"—";
    if(latest.length){const total=latest.reduce((s,x)=>s+Number(x.net_value_inr_cr||0),0);$("#kpi-flow").textContent=(total>0?"+":"")+fmt(total,0);$("#kpi-flow-note").textContent="₹ Cr net · "+dateLabel(latestDate);}
    else{$("#kpi-flow").textContent="—";$("#kpi-flow-note").textContent="Latest combined report unavailable";}
  }

  function renderFlowPulse(histRows) {
    if(!$("#flow-pulse"))return;
    const map=new Map();
    (histRows||[]).forEach(x=>{if(!map.has(x.flow_date))map.set(x.flow_date,{});map.get(x.flow_date)[x.investor_type]=Number(x.net_value_inr_cr);});
    const dates=[...map.keys()].sort(),latest=dates.slice(-10),five=dates.slice(-5);
    const sum=type=>five.reduce((s,d)=>s+(map.get(d)?.[type]??0),0);
    const streak=type=>{let count=0,sign=0;for(let i=dates.length-1;i>=0;i--){const v=map.get(dates[i])?.[type];if(v==null||!Number.isFinite(v)||v===0)break;const next=v>0?1:-1;if(sign&&next!==sign)break;sign=next;count++;}return count?(sign>0?"Buying · ":"Selling · ")+count+" sessions":"No active streak";};
    const set=(id,v)=>{const el=$("#"+id);if(el)el.textContent=v;};
    set("flow-pulse-date",dates.length?"LATEST · "+dateLabel(dates[dates.length-1]):"No flow data");
    set("flow-fii-5d",(sum("FII")>0?"+":"")+fmt(sum("FII"),0));
    set("flow-dii-5d",(sum("DII")>0?"+":"")+fmt(sum("DII"),0));
    set("flow-fii-streak",streak("FII"));set("flow-dii-streak",streak("DII"));
    const divergence=latest.filter(d=>{const a=map.get(d)?.FII,b=map.get(d)?.DII;return a!=null&&b!=null&&a*b<0;}).length;
    set("flow-divergence-days",divergence+" of "+latest.length+" sessions showed opposing flows");
    const body=$("#flow-pulse-body");if(!body)return;body.replaceChildren();
    if(!latest.length){emptyRow(body,5,"No historical exchange sessions are available.");return;}
    latest.slice().reverse().forEach(d=>{const a=map.get(d)?.FII,b=map.get(d)?.DII,combined=a==null||b==null?null:a+b;const stance=a==null||b==null?"Partial data":a>0&&b>0?"Both net buying":a<0&&b<0?"Both net selling":a*b<0?"Opposing flows":"Mixed / flat";const tr=appendRow(body,[dateLabel(d),a==null?"—":(a>0?"+":"")+fmt(a,1),b==null?"—":(b>0?"+":"")+fmt(b,1),combined==null?"—":(combined>0?"+":"")+fmt(combined,1),stance]);if(a!=null&&b!=null&&a*b<0)tr.classList.add("negative");});
  }

  function renderStockDirectory() {
    const dl=$("#stock-options");dl.replaceChildren();
    state.securities.forEach(s=>{const opt=document.createElement("option");opt.value=(s.nse_symbol?s.nse_symbol+" — ":"")+(s.security_name||s.issuer_name||s.isin);dl.append(opt);});
    $("#stock-universe-note").textContent=state.securities.length+" mapped NSE equity securities · click any stock in the tables";
  }
  function resolveStock(text) {
    const q=(text||"").trim().toLowerCase();if(!q)return null;
    const symbolPart=q.split(" — ")[0].trim();
    return state.securities.find(s=>(s.nse_symbol||"").toLowerCase()===symbolPart||s.isin.toLowerCase()===symbolPart)||
      state.securities.find(s=>(s.nse_symbol||"").toLowerCase()===q||s.isin.toLowerCase()===q)||
      state.securities.find(s=>(s.security_name||"").toLowerCase()===q||(s.issuer_name||"").toLowerCase()===q)||
      state.securities.find(s=>(s.security_name||"").toLowerCase().includes(q)||(s.nse_symbol||"").toLowerCase().includes(q)||(s.issuer_name||"").toLowerCase().includes(q));
  }
  function renderDataHealth(rows) {
    const body=$("#data-health-body");if(!body)return;
    const data=(rows||[]).slice().sort((a,b)=>Number(a.sort_order)-Number(b.sort_order));
    if(!data.length){
      emptyRow(body,8,"Live data-health summary is not available. Check the data-health database function and public access.");
      $("#data-health-refresh").textContent="Coverage unavailable";
      return;
    }
    const byName=new Map(data.map(x=>[x.dataset,x]));
    const snapshots=byName.get("Mutual-fund portfolio snapshots");
    const changes=byName.get("Monthly fund holding changes");
    const ownership=byName.get("Stock-level FII / DII ownership");
    const ratio=(value)=>String(value||"").match(/(\d+\s*\/\s*\d+)/)?.[1]?.replace(/\s/g,"")||"—";
    $("#health-feed-count").textContent=String(data.length);
    $("#health-holdings-coverage").textContent=ratio(snapshots?.coverage_text);
    $("#health-changes-coverage").textContent=ratio(changes?.coverage_text);
    $("#health-issuer-coverage").textContent=ratio(ownership?.coverage_text);
    $("#data-health-period-count").textContent=data.length+" datasets";
    const stamps=data.map(x=>x.last_updated).filter(Boolean).map(x=>new Date(x).getTime()).filter(Number.isFinite);
    const newest=stamps.length?new Date(Math.max(...stamps)):null;
    $("#data-health-refresh").textContent=newest
      ?"Latest import · "+newest.toLocaleString("en-IN",{day:"2-digit",month:"short",hour:"2-digit",minute:"2-digit"})
      :"Import time unavailable";
    body.replaceChildren();
    const statusFor=x=>{
      const value=x.coverage_text||"";
      if(value.startsWith("100/100"))return ["Complete","health-good"];
      if(value.startsWith("99/100"))return ["1 fund gap","health-warning"];
      if(/\d+\s*\/\s*\d+\s*mapped/.test(value))return ["Partial universe","health-warning"];
      return ["Loaded","health-loaded"];
    };
    data.forEach(x=>{
      const tr=document.createElement("tr");
      const add=(value,cls)=>{
        const td=document.createElement("td");if(cls)td.className=cls;
        td.textContent=value==null?"—":String(value);tr.append(td);return td;
      };
      add(x.dataset,"health-dataset");
      add(x.frequency);
      add(x.latest_period?dateLabel(x.latest_period):"—");
      add(fmt(x.record_count,0)+" rows · "+fmt(x.entity_count,0)+" entities");
      add(x.coverage_text||"—","health-coverage");
      const [label,cls]=statusFor(x);
      const status=add("");
      status.className="health-status-cell";
      const badge=document.createElement("span");badge.className="health-status "+cls;badge.textContent=label;
      status.append(badge);
      const updated=x.last_updated?new Date(x.last_updated):null;
      add(updated&&!Number.isNaN(updated.getTime())
        ?updated.toLocaleString("en-IN",{day:"2-digit",month:"short",year:"numeric",hour:"2-digit",minute:"2-digit"})
        :"—","health-updated");
      const source=add("");
      if(x.source_url){
        const link=document.createElement("a");link.href=x.source_url;link.target="_blank";link.rel="noopener noreferrer";
        link.textContent="Open source ↗";source.append(link);
      }
      tr.title=(x.detail||"")+" · Click for coverage explanation";
      const historyGap = x.dataset==="Mutual-fund portfolio snapshots" || x.dataset==="Monthly fund holding changes";
      if(historyGap){
        tr.classList.add("health-clickable");
        tr.setAttribute("role","button");
        tr.setAttribute("tabindex","0");
        tr.setAttribute("aria-expanded","false");
        const toggleCoverageExplanation=()=>{
          const existing=body.querySelector('[data-health-explanation="'+CSS.escape(x.dataset)+'"]');
          if(existing){existing.remove();tr.setAttribute("aria-expanded","false");return;}
          body.querySelectorAll(".health-explanation-row").forEach(row=>row.remove());
          body.querySelectorAll(".health-clickable").forEach(row=>row.setAttribute("aria-expanded","false"));
          const detail=document.createElement("tr");
          detail.className="health-explanation-row";
          detail.dataset.healthExplanation=x.dataset;
          const cell=document.createElement("td");cell.colSpan=8;
          const heading=document.createElement("strong");
          heading.textContent="Why can older monthly records be missing?";
          const message=document.createElement("p");
          message.textContent="Some historical AMC portfolio disclosures could not be added reliably. Invesco’s older monthly holdings documents were not successfully retrieved by the importer. Bandhan documents were retrieved and parsed, but some scheme names did not match the tracker’s scheme records. This is a source-retrieval and scheme-matching limitation—not evidence that the funds held zero shares. Recent reported months remain available; older gaps are left blank rather than estimated or filled with zero. Historical coverage may therefore vary by fund and month.";
          cell.append(heading,message);detail.append(cell);
          tr.after(detail);tr.setAttribute("aria-expanded","true");
        };
        tr.addEventListener("click",(event)=>{
          if(event.target.closest("a"))return;
          toggleCoverageExplanation();
        });
        tr.addEventListener("keydown",(event)=>{
          if(event.key==="Enter"||event.key===" "){event.preventDefault();toggleCoverageExplanation();}
        });
      }
      body.append(tr);
    });
  }

  async function start() {
    if(!config.supabaseUrl||!config.supabasePublishableKey){setStatus("error","Configuration missing");return;}
    const page=document.body?.dataset?.page||"home";
    const isHome=page==="home",isStocks=page==="stocks",isFunds=page==="funds";
    const isScreeners=page==="screeners",isPortfolios=page==="portfolios";
    const isAum=page==="aum",isFlows=page==="flows",isMethodology=page==="methodology";
    const needFunds=isHome||isFunds||isPortfolios;
    const needNavs=isFunds;
    const needSecurities=isStocks||isFunds||isPortfolios;
    const needOwnership=isHome||isStocks||isScreeners;
    const needChanges=isScreeners;
    const needFlows=isHome||isFlows;
    const needPortfolio=isHome||isPortfolios;
    const needAum=isAum;
    const needAumHistory=isAum||isFunds;
    const needDataHealth=isMethodology;
    try{
      setStatus("", "Connecting");
      const [
        navs,funds,securities,ownership,changes,flows,
        latestPortfolio,latestChange,holdingPeriods,changePeriods,aumTrend,aumAmc,aumCoverage,monthlyAum,dataHealth
      ]=await Promise.all([
        needNavs?getAll("scheme_nav_latest?select=scheme_code,scheme_name,nav_date,nav,plan,option&order=scheme_name.asc"):Promise.resolve([]),
        needFunds?getAll("funds?select=id,scheme_code,scheme_name,amc_name,category,plan,latest_aum_inr,return_1y_pct,return_3y_cagr_pct,ranking_score,ranking_date&is_in_top_100=eq.true&order=ranking_score.desc"):Promise.resolve([]),
        needSecurities?getAll("securities?select=isin,security_name,issuer_name,nse_symbol,instrument_type&instrument_type=eq.EQUITY&order=security_name.asc"):Promise.resolve([]),
        needOwnership?getAll("rpc/get_latest_stock_ownership"):Promise.resolve([]),
        needChanges?getAll("rpc/get_stock_ownership_changes"):Promise.resolve([]),
        needFlows?getAll("institutional_flows?select=flow_date,investor_type,market_segment,buy_value_inr_cr,sell_value_inr_cr,net_value_inr_cr,source_url&order=flow_date.asc"):Promise.resolve([]),
        (needPortfolio||isFunds)?getJson("portfolio_snapshots?select=report_month&order=report_month.desc&limit=1"):Promise.resolve([]),
        needPortfolio?getJson("fund_holding_changes?select=report_month&order=report_month.desc&limit=1"):Promise.resolve([]),
        needPortfolio?getAll("rpc/get_top100_holdings_periods"):Promise.resolve([]),
        needPortfolio?getAll("rpc/get_top100_changes_periods"):Promise.resolve([]),
        needAumHistory?getJson("rpc/get_current_top100_aum_trend"):Promise.resolve([]),
        needAum?getJson("rpc/get_current_top100_aum_by_amc"):Promise.resolve([]),
        (isHome||isAum)?getJson("rpc/get_latest_aum_coverage").catch(()=>[]):Promise.resolve([]),
        needAum?getAll("amfi_monthly_category_aum?select=report_month,row_type,section_name,group_name,scheme_count,folio_count,funds_mobilized_inr_cr,redemptions_inr_cr,net_flows_inr_cr,net_aum_inr_cr,monthly_aaum_inr_cr&order=report_month.asc,section_name.asc,group_name.asc").catch(()=>[]):Promise.resolve([]),
        needDataHealth?getJson("rpc/get_data_health_summary").catch(err=>{console.error("Data-health RPC failed:",err);return [];}):Promise.resolve([])
      ]);

      if(isFunds)state.portfolioHoldingsPeriods=latestPortfolio||[];
      if(needSecurities){
        state.securities=securities.filter(s=>s.isin);
        state.securityByIsin.clear();
        state.securities.forEach(s=>state.securityByIsin.set(s.isin,s));
        renderStockDirectory();
      }
      if(needOwnership)state.latestOwnership=ownership;
      if(needChanges)state.ownershipChanges=changes;

      if(needFunds){
        state.topFunds=funds;state.allTopFunds=funds;
        if(isFunds){renderFunds(funds);renderFundDirectory();renderFundOverlapOptions();await compareFundOverlap();}
      }
      if(isFunds){
        await loadRankingMovement();
        const requestedScheme=new URLSearchParams(window.location.search).get("scheme");
        if(requestedScheme){
          let requestedFund=funds.find(f=>f.scheme_code===requestedScheme);
          if(!requestedFund){
            const matches=await getJson("funds?select=id,scheme_code,scheme_name,amc_name,category,plan,latest_aum_inr,return_1y_pct,return_3y_cagr_pct,ranking_score,ranking_date&scheme_code=eq."+encodeURIComponent(requestedScheme)+"&limit=1");
            requestedFund=matches[0]||null;
          }
          if(requestedFund){$("#fund-search").value=requestedFund.scheme_name;await loadFundDetail(requestedFund);}
        }
      }
      if(needNavs){
        state.navRows=navs.map(n=>({...n,scheme_name:n.scheme_name||n.scheme_code})).sort((a,b)=>a.scheme_name.localeCompare(b.scheme_name));
        state.navFiltered=state.navRows.slice();state.navPage=0;renderNav();
      }
      if(needFlows)renderFlows(flows);
      if(needAum){renderAumIntelligence(aumTrend,aumAmc);renderMonthlyCategoryAum(monthlyAum);}
      if(isFunds)renderAumHistory(aumTrend,[]);

      if(needPortfolio){
        state.portfolioHoldingsPeriods=holdingPeriods||[];
        state.portfolioChangePeriods=changePeriods||[];
        if(holdingPeriods.length){
          const initialHoldMonth=latestPortfolio[0]?.report_month||holdingPeriods[0].report_month;
          populatePortfolioMonthSelect("#portfolio-holdings-month",holdingPeriods,initialHoldMonth);
          await loadPortfolioHoldingsMonth(initialHoldMonth,isHome,funds.length||100);
        }else{
          renderPortfolioRows([],"holdings");
          if(isHome){$("#kpi-coverage").textContent="—";$("#kpi-coverage-note").textContent="No portfolio month available";}
        }
        if(changePeriods.length){
          const initialChangeMonth=latestChange[0]?.report_month||changePeriods[0].report_month;
          populatePortfolioMonthSelect("#portfolio-changes-month-select",changePeriods,initialChangeMonth);
          await loadPortfolioChangeMonth(initialChangeMonth);
        }else{
          renderPortfolioRows([],"changes");
          $("#portfolio-coverage-note").textContent="No historical monthly fund position changes are available yet.";
        }
      }

      if(needChanges){
        state.screenRows=changes.map(c=>{
          const latest=ownership.find(x=>x.issuer_isin===c.issuer_isin);
          const sec=state.securityByIsin.get(c.issuer_isin);
          return {
            isin:c.issuer_isin,
            name:(sec&&(sec.security_name||sec.issuer_name))||c.issuer_name||latest?.issuer_name||c.issuer_isin,
            fii:c.fii_change_pp==null?null:Number(c.fii_change_pp),
            dii:c.dii_change_pp==null?null:Number(c.dii_change_pp),
            net:c.fii_change_pp==null||c.dii_change_pp==null?null:Number(c.fii_change_pp)+Number(c.dii_change_pp),
            fiiValue:c.fii_change_value_inr==null?null:Number(c.fii_change_value_inr)/1e7,
            diiValue:c.dii_change_value_inr==null?null:Number(c.dii_change_value_inr)/1e7,
            mf:c.mutual_fund_change_pp==null?null:Number(c.mutual_fund_change_pp),
            mfValue:c.mutual_fund_change_value_inr==null?null:Number(c.mutual_fund_change_value_inr)/1e7,
            netValue:c.net_change_value_inr==null?null:Number(c.net_change_value_inr)/1e7,
            latestFii:latest?.fii_pct??null,
            latestDii:latest?.dii_pct??null,
            quarter:c.latest_quarter
          };
        }).filter(x=>x.isin&&(Number.isFinite(x.fii)||Number.isFinite(x.dii)));
        renderScreener();
      }

      if(isHome){
        const newestOwn=ownership.map(x=>x.quarter_end).sort().slice(-1)[0]||"—";
        $("#dashboard-asof").textContent=new Date().toLocaleDateString("en-IN",{day:"2-digit",month:"short",year:"numeric"});
        $("#dashboard-state").textContent="Live research data connected";
        $("#quarter-range").textContent=dateLabel(newestOwn);
        $("#kpi-stocks").textContent=ownership.length.toLocaleString("en-IN");
        $("#kpi-stocks-note").textContent="Companies with latest FII / DII disclosure";
        let disclosureRows=[];
        if(newestOwn!=="—")disclosureRows=await getAll("shareholding_disclosures?select=issuer_isin,investor_type&quarter_end=eq."+newestOwn);
        $("#kpi-records").textContent=disclosureRows.length.toLocaleString("en-IN");
        $("#kpi-records-note").textContent=dateLabel(newestOwn)+" · available filing categories";
        $("#coverage-summary").textContent="Current coverage: "+ownership.length+" issuers in the latest stock-level ownership disclosure, "+funds.length+" ranked funds, and monthly fund portfolio disclosures. See each data section for its own reporting date and source.";
      }
      if(isMethodology){
        $("#coverage-summary").textContent="NAV is daily; mutual-fund portfolios and fund holding changes are monthly; AMFI industry/category AUM and net flows are monthly; scheme-level Average AUM and stock-level FII/DII/MF shareholding patterns are quarterly. Daily exchange FII/DII flows are market-wide, not stock-specific. Monthly category AUM is not individual-fund AUM.";
        renderDataHealth(dataHealth);
      }
      if(isStocks){
        const params=new URLSearchParams(window.location.search);
        const requested=params.get("symbol")||params.get("isin");
        const requestedStock=requested?resolveStock(requested):null;
        const preferred=requestedStock||state.securities.find(s=>(s.nse_symbol||"").toUpperCase()==="RELIANCE")||state.securities.find(s=>ownership.some(o=>o.issuer_isin===s.isin))||state.securities[0];
        if(preferred){
          $("#stock-search").value=(preferred.nse_symbol?preferred.nse_symbol+" — ":"")+(preferred.security_name||preferred.issuer_name||preferred.isin);
          await loadStock(preferred.isin);
        }else{
          setStockEmpty("No mapped NSE equity securities are available yet.");
        }
      }
      setStatus("ok","Live data connected");
      if(isHome)$("#dashboard-state").textContent="Institutional research data ready";
      if(isStocks)$("#stock-universe-note").textContent=state.securities.length+" NSE EQ securities · "+ownership.length+" with latest FII/DII filing · other stocks have no matched disclosure yet";
      if(isFunds)$("#fund-universe-note").textContent=state.allTopFunds.length+" ranked schemes · select a fund to open its research view";
      if(isScreeners)$("#screener-period").textContent=state.screenRows.length+" stocks with comparable disclosure changes · rupee-equivalent values require matched quarter-end NSE closes";
      if(isMethodology)$("#dashboard-state").textContent="Source and calculation definitions";
      const flowDates=flows.map(x=>x.flow_date);
      if(isHome||isMethodology)$("#coverage-summary").textContent+=" Daily market flows: "+flowDates.length+" records. AUM and ownership update dates are displayed on their own pages.";
    }catch(err){
      console.error(err);setStatus("error","Connection issue");
      if(isHome)$("#dashboard-state").textContent="Data connection needs attention";
      $("#stock-universe-note").textContent=err.message;
      $("#fund-universe-note").textContent=err.message;
      $("#screener-period").textContent=err.message;
    }
  }
  function setupGlobalSearch() {
    const input=$("#global-search-input"),panel=$("#global-search-results");
    if(!input||!panel)return;
    let debounce=null,controller=null,activeIndex=-1;
    const close=()=>{if(controller){controller.abort();controller=null;}panel.hidden=true;panel.replaceChildren();input.setAttribute("aria-expanded","false");activeIndex=-1;};
    const open=()=>{panel.hidden=false;input.setAttribute("aria-expanded","true");};
    const safeQuery=value=>String(value||"").normalize("NFKC").replace(/[^\p{L}\p{N} ]/gu," ").trim().replace(/\s+/g," ").slice(0,70);
    const addGroup=(label,items,type)=>{
      if(!items.length)return;
      const heading=document.createElement("div");heading.className="global-search-group";heading.textContent=label;panel.append(heading);
      items.forEach(item=>{
        const link=document.createElement("a");link.className="global-search-result";link.setAttribute("role","option");
        if(type==="stock"){
          const symbol=item.nse_symbol||item.isin;
          link.href="/stocks/?symbol="+encodeURIComponent(symbol);
          const name=item.security_name||item.issuer_name||symbol;
          const tag=document.createElement("span");tag.className="global-search-type";tag.textContent="STOCK";
          const title=document.createElement("strong");title.textContent=name;
          const meta=document.createElement("small");meta.textContent=(item.nse_symbol||"NSE symbol unavailable")+" · "+(item.issuer_name||"Listed equity");
          link.append(tag,title,meta);
        }else{
          link.href="/funds/?scheme="+encodeURIComponent(item.scheme_code);
          const tag=document.createElement("span");tag.className="global-search-type fund";tag.textContent="FUND";
          const title=document.createElement("strong");title.textContent=item.scheme_name||item.scheme_code;
          const meta=document.createElement("small");meta.textContent=(item.amc_name||"Mutual fund")+" · "+item.scheme_code;
          link.append(tag,title,meta);
        }
        panel.append(link);
      });
    };
    const search=async raw=>{
      const q=safeQuery(raw);
      if(q.length<2){close();return;}
      if(controller)controller.abort();
      controller=new AbortController();
      panel.replaceChildren();
      const loading=document.createElement("div");loading.className="global-search-message";loading.textContent="Searching stocks and funds…";panel.append(loading);open();
      const securityParams=new URLSearchParams({
        select:"isin,security_name,issuer_name,nse_symbol",
        instrument_type:"eq.EQUITY",
        or:"(security_name.ilike.*"+q+"*,issuer_name.ilike.*"+q+"*,nse_symbol.ilike.*"+q+"*)",
        order:"security_name.asc",limit:"7"
      });
      const fundParams=new URLSearchParams({
        select:"scheme_code,scheme_name,amc_name",
        is_in_top_100:"eq.true",
        or:"(scheme_name.ilike.*"+q+"*,scheme_code.eq."+q+")",
        order:"ranking_score.desc",limit:"6"
      });
      try{
        const [stockResponse,fundResponse]=await Promise.all([
          fetch(root+"securities?"+securityParams.toString(),{headers,signal:controller.signal}),
          fetch(root+"funds?"+fundParams.toString(),{headers,signal:controller.signal})
        ]);
        if(!stockResponse.ok||!fundResponse.ok)throw new Error("Search request failed");
        const [stocks,funds]=await Promise.all([stockResponse.json(),fundResponse.json()]);
        if(input.value!==raw)return;
        panel.replaceChildren();activeIndex=-1;
        addGroup("COMPANIES",Array.isArray(stocks)?stocks:[],"stock");
        addGroup("TOP 100 MUTUAL FUNDS",Array.isArray(funds)?funds:[],"fund");
        if(!panel.children.length){const empty=document.createElement("div");empty.className="global-search-message";empty.textContent="No matching stock or Top 100 fund found.";panel.append(empty);}
        open();
      }catch(error){
        if(error.name==="AbortError")return;
        panel.replaceChildren();const message=document.createElement("div");message.className="global-search-message";message.textContent="Search is temporarily unavailable. Try again.";panel.append(message);open();
      }
    };
    input.addEventListener("input",()=>{
      clearTimeout(debounce);
      const raw=input.value;
      if(safeQuery(raw).length<2){close();return;}
      debounce=setTimeout(()=>search(raw),260);
    });
    input.addEventListener("keydown",event=>{
      const options=[...panel.querySelectorAll("a.global-search-result")];
      if(event.key==="Escape"){close();input.blur();return;}
      if(event.key==="ArrowDown"&&options.length){event.preventDefault();activeIndex=Math.min(options.length-1,activeIndex+1);options.forEach((x,i)=>x.classList.toggle("active",i===activeIndex));options[activeIndex].scrollIntoView({block:"nearest"});}
      if(event.key==="ArrowUp"&&options.length){event.preventDefault();activeIndex=Math.max(0,activeIndex-1);options.forEach((x,i)=>x.classList.toggle("active",i===activeIndex));options[activeIndex].scrollIntoView({block:"nearest"});}
      if(event.key==="Enter"&&options.length){event.preventDefault();options[Math.max(0,activeIndex)].click();}
    });
    document.addEventListener("keydown",event=>{if((event.ctrlKey||event.metaKey)&&event.key.toLowerCase()==="k"){event.preventDefault();input.focus();input.select();}});
    input.addEventListener("focus",()=>{if(panel.children.length)open();});
    document.addEventListener("click",event=>{if(!event.target.closest(".global-search"))close();});
  }
  setupGlobalSearch();
  const menuToggle=$("#mobile-menu-toggle"),topbar=document.querySelector(".topbar");
  menuToggle?.addEventListener("click",()=>{
    const open=topbar.classList.toggle("menu-open");
    menuToggle.setAttribute("aria-expanded",open?"true":"false");
  });
  $("#primary-nav")?.querySelectorAll("a").forEach(link=>link.addEventListener("click",()=>{
    topbar?.classList.remove("menu-open");
    menuToggle?.setAttribute("aria-expanded","false");
  }));
  $("#amfi-monthly-category-filter")?.addEventListener("change",()=>{
    state.monthlyAumSelection=$("#amfi-monthly-category-filter").value||"__ALL__";
    renderMonthlyCategoryAum(state.monthlyCategoryAum);
  });
  $("#amfi-monthly-category-body")?.addEventListener("click",e=>{
    const tr=e.target.closest("tr[data-category-key]");
    if(tr){state.monthlyAumSelection=tr.dataset.categoryKey;renderMonthlyCategoryAum(state.monthlyCategoryAum);}
  });
  $("#amfi-monthly-export")?.addEventListener("click",()=>{
    if(!state.monthlyCategoryAum.length)return;
    const rows=[["Report month","Row type","Section","Category","Scheme count","Folio count","Funds mobilized INR Cr","Redemptions INR Cr","Net flows INR Cr","Month-end net AUM INR Cr","Monthly average AUM INR Cr","Source URL"]];
    state.monthlyCategoryAum.forEach(x=>rows.push([x.report_month,x.row_type,x.section_name,x.group_name,x.scheme_count,x.folio_count,x.funds_mobilized_inr_cr,x.redemptions_inr_cr,x.net_flows_inr_cr,x.net_aum_inr_cr,x.monthly_aaum_inr_cr,x.source_url]));
    downloadCsv("AMFI_monthly_category_AUM_and_flows.csv",rows);
  });
  $("#portfolio-holdings-month")?.addEventListener("change",async()=>{
    const month=$("#portfolio-holdings-month").value;
    try{await loadPortfolioHoldingsMonth(month,false,state.allTopFunds.length||100);}
    catch(err){console.error(err);renderPortfolioRows([],"holdings");if($("#portfolio-date"))$("#portfolio-date").textContent="Could not load selected month";}
  });
  $("#portfolio-changes-month-select")?.addEventListener("change",async()=>{
    const month=$("#portfolio-changes-month-select").value;
    try{await loadPortfolioChangeMonth(month);}
    catch(err){console.error(err);renderPortfolioRows([],"changes");$("#portfolio-coverage-note").textContent="Could not load selected month: "+err.message;}
  });
  $("#mf-radar-search")?.addEventListener("input",renderPortfolioChanges);
  $("#mf-radar-sort")?.addEventListener("change",renderPortfolioChanges);
  $("#portfolio-change-sort")?.addEventListener("change",renderPortfolioChanges);
  $("#portfolio-change-filter")?.addEventListener("change",renderPortfolioChanges);
  $("#portfolio-changes-export")?.addEventListener("click",()=>{
    if(!state.portfolioChangeRows.length)return;
    const rows=[["Report month","Company","ISIN","Funds increased / entered","Funds reduced / exited","Net quantity change","Net reported value change INR","Funds flagged for review","Active funds"]];
    state.portfolioChangeRows.forEach(x=>{
      const security=state.securityByIsin.get(x.isin);
      rows.push([x.report_month,security?.security_name||x.security_name,x.isin,x.increased_funds,x.reduced_funds,x.net_quantity,x.net_value_inr,x.review_funds,x.active_funds]);
    });
    downloadCsv("Top100_monthly_stock_consensus.csv",rows);
  });
  $("#stock-export")?.addEventListener("click",()=>{
    if(!state.selectedStock||!state.stockHistoryRows.length)return;
    const grouped=groupDisclosureRows(state.stockHistoryRows,state.stockPriceRows);
    const rows=[["Reporting month (quarter-end)","Price date","NSE close INR","FII stake %","FII shares","FII share change","FII position value INR","FII change value equivalent INR","DII stake %","DII shares","DII share change","DII position value INR","DII change value equivalent INR","Mutual fund stake % (within DII)","Mutual fund shares","Mutual fund position value INR","Net FII plus DII change equivalent INR","Filing source","NSE price source"]];
    grouped.forEach(q=>rows.push([q.date,q.priceDate,q.price,q.fiiPct,q.fiiShares,q.fiiDelta,q.fiiValue,q.fiiDeltaValueCr==null?null:q.fiiDeltaValueCr*1e7,q.diiPct,q.diiShares,q.diiDelta,q.diiValue,q.diiDeltaValueCr==null?null:q.diiDeltaValueCr*1e7,q.mfPct,q.mfShares,q.mfValue,q.netDeltaValueCr==null?null:q.netDeltaValueCr*1e7,q.source,q.priceSource]));
    downloadCsv((state.selectedStock.nse_symbol||state.selectedStock.isin)+"_institutional_history.csv",rows);
  });
  $("#fund-positions-export")?.addEventListener("click",()=>{
    if(!state.currentFundPositions.length)return;
    const rows=[["Security","ISIN","Portfolio weight %","Quantity","Market value INR"]];
    state.currentFundPositions.forEach(x=>rows.push([x.security_name_raw,x.isin,x.portfolio_weight_pct,x.quantity,x.market_value_inr]));
    downloadCsv((state.selectedFund?.scheme_code||"fund")+"_latest_portfolio.csv",rows);
  });
  $("#fund-changes-export")?.addEventListener("click",()=>{
    if(!state.currentFundChanges.length)return;
    const rows=[["Security","ISIN","Change type","Previous quantity","Current quantity","Quantity change","Quantity change %","Previous value INR","Current value INR","Value change INR","Corporate action review"]];
    state.currentFundChanges.forEach(x=>rows.push([x.security_name,x.isin,x.change_type,x.previous_quantity,x.current_quantity,x.quantity_change,x.quantity_change_pct,x.previous_value_inr,x.current_value_inr,x.value_change_inr,x.corporate_action_review]));
    downloadCsv((state.selectedFund?.scheme_code||"fund")+"_portfolio_changes.csv",rows);
  });

  $("#stock-fund-change-filter")?.addEventListener("change",renderStockFundChangeTable);
  $("#mf-favourites-body")?.addEventListener("click",e=>{
    const tr=e.target.closest("tr[data-isin]");
    if(tr)openStockResearch(state.securities.find(x=>x.isin===tr.dataset.isin)||{isin:tr.dataset.isin});
  });
  $("#stock-fund-change-body")?.addEventListener("click",e=>{
    const tr=e.target.closest("tr[data-scheme-code]");
    if(tr?.dataset.schemeCode)window.location.href="/funds/?scheme="+encodeURIComponent(tr.dataset.schemeCode);
  });
  $("#stock-fund-changes-export")?.addEventListener("click",()=>{
    if(!state.stockFundChanges.length)return;
    const rows=[["Report month","Scheme code","Mutual fund","AMC","Change type","Previous quantity","Current quantity","Quantity change","Quantity change %","Previous value INR","Current value INR","Change in reported value INR","Possible split/bonus review heuristic"]];
    state.stockFundChanges.forEach(x=>rows.push([x.report_month,x.scheme_code,x.scheme_name,x.amc_name,x.change_type,x.previous_quantity,x.current_quantity,x.quantity_change,x.quantity_change_pct,x.previous_value_inr,x.current_value_inr,x.value_change_inr,x.corporate_action_review]));
    downloadCsv((state.selectedStock?.nse_symbol||state.selectedStock?.isin||"stock")+"_monthly_fund_changes.csv",rows);
  });
  $("#compare-stocks-button")?.addEventListener("click",()=>runStockComparison().catch(err=>{
    console.error(err);$("#compare-period").textContent="Comparison could not load";emptyRow($("#stock-compare-body"),8,"Comparison failed: "+err.message);
  }));
  $("#stock-open")?.addEventListener("click",()=>{const s=resolveStock($("#stock-search").value);if(s)loadStock(s.isin);else $("#selected-stock-meta").textContent="No matched listed equity found. Choose a suggestion from the search list.";});
  $("#stock-search")?.addEventListener("keydown",e=>{if(e.key==="Enter")$("#stock-open").click();});
  $("#stock-search")?.addEventListener("change",()=>{const s=resolveStock($("#stock-search").value);if(s)loadStock(s.isin);});
  document.querySelectorAll("[data-owner-view]").forEach(button=>button.addEventListener("click",()=>{
    state.stockInvestorView=button.dataset.ownerView;
    document.querySelectorAll("[data-owner-view]").forEach(item=>item.classList.toggle("active",item===button));
    if(state.selectedStock)renderStockHistory(state.stockHistoryRows,state.selectedStock,state.stockPriceRows);
  }));
  document.querySelectorAll("[data-stock-range]").forEach(b=>b.addEventListener("click",async()=>{state.stockRange=b.dataset.stockRange;document.querySelectorAll("[data-stock-range]").forEach(x=>x.classList.toggle("active",x===b));if(state.selectedStock)await loadStock(state.selectedStock.isin);}));
  document.querySelectorAll("[data-flow-range]").forEach(b=>b.addEventListener("click",async()=>{state.flowRange=b.dataset.flowRange;document.querySelectorAll("[data-flow-range]").forEach(x=>x.classList.toggle("active",x===b));try{const rows=await getAll("institutional_flows?select=flow_date,investor_type,market_segment,buy_value_inr_cr,sell_value_inr_cr,net_value_inr_cr&order=flow_date.asc");renderFlows(rows);}catch(e){console.error(e);}}));
  document.querySelectorAll("[data-screen-side]").forEach(b=>b.addEventListener("click",()=>{state.screenSide=b.dataset.screenSide;document.querySelectorAll("[data-screen-side]").forEach(x=>x.classList.toggle("active",x===b));renderScreener();}));
  $("#screener-sort")?.addEventListener("change",renderScreener);
  $("#screener-investor")?.addEventListener("change",renderScreener);
  $("#opportunity-search")?.addEventListener("input",()=>renderOpportunityRadar(state.screenRows));
  $("#opportunity-sort")?.addEventListener("change",()=>renderOpportunityRadar(state.screenRows));
  $("#disagreement-search")?.addEventListener("input",()=>renderInstitutionalDisagreement(state.screenRows));
  $("#opportunity-export")?.addEventListener("click",()=>{
    const rows=state.opportunityRows||[];
    downloadCsv("institutional-opportunity-radar.csv",[
      ["Company","ISIN","Evidence score","FII change pp","DII change pp","MF change pp","Net value equivalent INR Cr","Disclosure date"],
      ...rows.map(x=>[x.name,x.isin,x.signalScore,x.fii,x.dii,x.mf,x.netValue,x.quarter])
    ]);
  });

  function openStockResearch(security) {
    if(!security)return;
    const currentPage=document.body?.dataset?.page||"home";
    const query=encodeURIComponent(security.nse_symbol||security.isin);
    if(currentPage==="stocks") {
      $("#stock-search").value=(security.nse_symbol?security.nse_symbol+" — ":"")+(security.security_name||security.issuer_name||security.isin);
      loadStock(security.isin);
      document.querySelector("#stock-lab")?.scrollIntoView({behavior:"smooth"});
      return;
    }
    window.location.href="/stocks/?symbol="+query;
  }
  $("#screener-body")?.addEventListener("click",e=>{
    const tr=e.target.closest("tr[data-isin]");
    if(tr)openStockResearch(state.securities.find(x=>x.isin===tr.dataset.isin)||{isin:tr.dataset.isin});
  });
  ["#holdings-body","#changes-body","#fund-positions-body","#fund-changes-body"].forEach(id=>$(id)?.addEventListener("click",e=>{
    const tr=e.target.closest("tr[data-isin]");
    if(tr)openStockResearch(state.securities.find(x=>x.isin===tr.dataset.isin));
  }));
  $("#ranking-search")?.addEventListener("input",e=>{const q=e.target.value.toLowerCase();const filtered=state.allTopFunds.filter(f=>(f.scheme_name||"").toLowerCase().includes(q));renderFunds(filtered);});
  $("#scheme-search")?.addEventListener("input",e=>{const q=e.target.value.toLowerCase();state.navFiltered=!q?state.navRows:state.navRows.filter(x=>[x.scheme_name,x.scheme_code,x.plan,x.option].some(v=>String(v||"").toLowerCase().includes(q)));state.navPage=0;renderNav();});
  $("#scheme-prev")?.addEventListener("click",()=>{state.navPage=Math.max(0,state.navPage-1);renderNav();});
  $("#scheme-next")?.addEventListener("click",()=>{state.navPage++;renderNav();});

  $("#compare-fund-overlap")?.addEventListener("click",compareFundOverlap);
  $("#fund-open")?.addEventListener("click",()=>{const f=resolveFund($("#fund-search").value);if(f)loadFundDetail(f);else $("#selected-fund-meta").textContent="No matching current Top 100 scheme found.";});
  $("#fund-search")?.addEventListener("keydown",e=>{if(e.key==="Enter")$("#fund-open").click();});
  $("#fund-search")?.addEventListener("change",()=>{const f=resolveFund($("#fund-search").value);if(f)loadFundDetail(f);});
  $("#top-funds-body")?.addEventListener("click",e=>{const tr=e.target.closest("tr[data-fund-id]");if(tr){const f=state.allTopFunds.find(x=>x.id===tr.dataset.fundId);if(f){$("#fund-search").value=f.scheme_name;loadFundDetail(f);document.querySelector("#fund-lab").scrollIntoView({behavior:"smooth"});}}});
  document.querySelectorAll("[data-fund-range]").forEach(b=>b.addEventListener("click",async()=>{state.fundRange=b.dataset.fundRange;document.querySelectorAll("[data-fund-range]").forEach(x=>x.classList.toggle("active",x===b));if(state.selectedFund)await loadFundDetail(state.selectedFund);}));
  ["#fund-positions-body","#fund-changes-body"].forEach(id=>$(id)?.addEventListener("click",e=>{const tr=e.target.closest("tr[data-isin]");if(tr){const s=state.securities.find(x=>x.isin===tr.dataset.isin);if(s){$("#stock-search").value=(s.nse_symbol?s.nse_symbol+" — ":"")+(s.security_name||s.issuer_name||s.isin);loadStock(s.isin);document.querySelector("#stock-lab").scrollIntoView({behavior:"smooth"});}}}));
  function updatePositionPlan(){const read=id=>Number($(id)?.value);const capital=read("#plan-capital"),riskPct=read("#plan-risk"),entry=read("#plan-entry"),stop=read("#plan-stop"),target=read("#plan-target"),cost=Math.max(0,read("#plan-cost")||0),winProb=read("#plan-win-prob");const out=(id,value)=>{const el=$(id);if(el)el.textContent=value;};const money=v=>"₹"+Math.round(v).toLocaleString("en-IN");if(![capital,riskPct,entry,stop,target,cost].every(Number.isFinite)||capital<=0||riskPct<=0||riskPct>100||!Number.isFinite(winProb)||winProb<0||winProb>100||entry<=0||stop<=0||target<=0||stop>=entry||target<=entry){["#plan-quantity","#plan-deployed","#plan-loss","#plan-profit","#plan-rr","#plan-breakeven","#plan-utilisation","#plan-expectancy","#plan-expected-return"].forEach(id=>out(id,"—"));out("#plan-risk-used","Check inputs: stop below entry and target above entry.");out("#plan-warning","Use positive prices and a stop below entry / target above entry for a long-position calculation.");const range=$("#plan-risk-segment");if(range)range.style.width="0%";const marker=range?.parentElement?.querySelector("i");if(marker)marker.style.left="0%";return;}const riskPerShare=entry-stop+cost,rewardPerShare=target-entry-cost;if(rewardPerShare<=0){["#plan-quantity","#plan-deployed","#plan-loss","#plan-profit","#plan-rr","#plan-breakeven","#plan-utilisation","#plan-expectancy","#plan-expected-return"].forEach(id=>out(id,"—"));out("#plan-risk-used","Target gain is not positive after estimated costs.");out("#plan-warning","Estimated costs equal or exceed the target gain. Review costs or target.");return;}const rangeTotal=(entry-stop)+(target-entry);const riskSegment=$("#plan-risk-segment");if(riskSegment){const riskWidth=(100*(entry-stop)/rangeTotal).toFixed(1)+"%";riskSegment.style.width=riskWidth;const marker=riskSegment.parentElement?.querySelector("i");if(marker)marker.style.left=riskWidth;}out("#plan-stop-label","STOP "+money(stop));out("#plan-entry-label","ENTRY "+money(entry));out("#plan-target-label","TARGET "+money(target));const riskBudget=capital*riskPct/100;const qty=Math.max(0,Math.floor(Math.min(riskBudget/riskPerShare,capital/(entry+cost))));const deployed=qty*(entry+cost),loss=qty*riskPerShare,profit=qty*rewardPerShare,rr=rewardPerShare/riskPerShare;out("#plan-quantity",qty.toLocaleString("en-IN")+" shares");out("#plan-risk-used",money(loss)+" planned stop loss · budget "+money(riskBudget));out("#plan-deployed",money(deployed));out("#plan-loss",money(loss));out("#plan-profit",money(profit));out("#plan-rr",rr.toFixed(2)+" : 1");out("#plan-breakeven",(100/(1+rr)).toFixed(1)+"%");out("#plan-utilisation",(100*deployed/capital).toFixed(1)+"%");const p=winProb/100,expectedValue=p*profit-(1-p)*loss;out("#plan-expectancy",(expectedValue>=0?"+":"−")+money(Math.abs(expectedValue)));out("#plan-expected-return",(deployed>0?(100*expectedValue/deployed):0).toFixed(2)+"%");out("#plan-warning",qty===0?"No whole share fits both capital and risk constraints.":"Position size is capped by risk budget and available capital. Gaps, taxes, liquidity and partial fills can increase realised loss.");}
  ["#plan-capital","#plan-risk","#plan-entry","#plan-stop","#plan-target","#plan-cost","#plan-win-prob"].forEach(id=>$(id)?.addEventListener("input",updatePositionPlan));updatePositionPlan();
  start();
})();