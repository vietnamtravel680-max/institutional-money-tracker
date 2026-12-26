(() => {
  const config = window.APP_CONFIG || {};
  const statusEl = document.querySelector(".status");
  const noticeEl = document.querySelector(".notice");
  const tbody = document.querySelector("#live-funds-body");
  const searchEl = document.querySelector("#scheme-search");
  const countEl = document.querySelector("#scheme-count");
  const asofEl = document.querySelector("#nav-asof");
  const pageEl = document.querySelector("#scheme-page");
  const topFundsBody = document.querySelector("#top-funds-body");
  const rankingAsof = document.querySelector("#ranking-asof");
  const holdingsBody = document.querySelector("#holdings-body");
  const holdingsAsof = document.querySelector("#holdings-asof");
  const changesBody = document.querySelector("#changes-body");
  const changesAsof = document.querySelector("#changes-asof");
  const flowMetric = document.querySelector("#flow-date-metric");
  const flowDateLabel = document.querySelector("#flow-date-label");
  const flowAsOf = document.querySelector("#flow-asof");
  const flowBody = document.querySelector("#flow-body");
  const flowChart = document.querySelector("#flows-chart");
  const ownershipBody = document.querySelector("#ownership-body");
  const ownershipAsOf = document.querySelector("#ownership-asof");
  const ownershipChangeBody = document.querySelector("#ownership-change-body");
  const aumHistoryBody = document.querySelector("#aum-history-body");
  const pageSize = 50;
  let rows = [];
  let filtered = [];
  let page = 0;

  function setStatus(ok, message) {
    if (statusEl) {
      statusEl.textContent = message;
      statusEl.style.color = ok ? "#6ee7c2" : "#f4c779";
      statusEl.style.borderColor = ok ? "#28594d" : "#5a482b";
    }
  }

  function apiHeaders() {
    return {
      apikey: config.supabasePublishableKey,
      Authorization: "Bearer " + config.supabasePublishableKey,
      Accept: "application/json"
    };
  }

  async function getJson(path) {
    const response = await fetch(config.supabaseUrl.replace(/\/$/, "") + "/rest/v1/" + path, {
      headers: apiHeaders()
    });
    if (!response.ok) {
      const detail = await response.text();
      throw new Error("Supabase returned " + response.status + ": " + detail.slice(0, 240));
    }
    const data = await response.json();
    return Array.isArray(data) ? data : [];
  }

  async function getAll(path) {
    const all = [];
    for (let start = 0; ; start += 1000) {
      const response = await fetch(config.supabaseUrl.replace(/\/$/, "") + "/rest/v1/" + path, {
        headers: { ...apiHeaders(), Range: start + "-" + (start + 999) }
      });
      if (!response.ok) {
        const detail = await response.text();
        throw new Error("Supabase returned " + response.status + ": " + detail.slice(0, 240));
      }
      const batch = await response.json();
      if (!Array.isArray(batch)) throw new Error("Supabase returned an unexpected non-array result for " + path);
      all.push(...batch);
      if (batch.length < 1000) break;
    }
    return all;
  }

  function cell(value) {
    const td = document.createElement("td");
    td.textContent = value == null || value === "" ? "—" : String(value);
    return td;
  }

  function renderTopFunds(items) {
    if (!topFundsBody) return;
    topFundsBody.replaceChildren();
    if (!items.length) {
      const tr = document.createElement("tr");
      const td = cell("No funds currently meet all ranking data requirements.");
      td.colSpan = 6; td.className = "empty"; tr.appendChild(td); topFundsBody.appendChild(tr); return;
    }
    items.forEach((fund, index) => {
      const tr = document.createElement("tr");
      const aumCr = fund.latest_aum_inr == null ? "—" : (Number(fund.latest_aum_inr) / 10000000).toLocaleString("en-IN", {maximumFractionDigits: 0});
      tr.append(cell(index + 1), cell(fund.scheme_name), cell(aumCr),
        cell(fund.return_1y_pct == null ? "—" : Number(fund.return_1y_pct).toFixed(2) + "%"),
        cell(fund.return_3y_cagr_pct == null ? "—" : Number(fund.return_3y_cagr_pct).toFixed(2) + "%"),
        cell(fund.ranking_score == null ? "—" : Number(fund.ranking_score).toFixed(2)));
      topFundsBody.appendChild(tr);
    });
    if (rankingAsof) rankingAsof.textContent = items[0]?.ranking_date ? "Ranking date: " + items[0].ranking_date : "Ranking updated";
  }

  function renderHoldings(items, reportDate) {
    if (!holdingsBody) return;
    holdingsBody.replaceChildren();
    const rows = items.slice(0,25);
    if (!rows.length) {
      const tr=document.createElement("tr"); const td=cell("No listed-equity holdings found for this report.");
      td.colSpan=4; td.className="empty"; tr.appendChild(td); holdingsBody.appendChild(tr);
    } else {
      for (const item of rows) {
        const tr=document.createElement("tr");
        const names=Array.isArray(item.fund_names)?item.fund_names:[];
        tr.append(cell(item.security_name),cell(item.fund_count),
          cell((Number(item.market_value_inr||0)/10000000).toLocaleString("en-IN",{maximumFractionDigits:1})),
          cell(names.join(", ")));
        holdingsBody.appendChild(tr);
      }
    }
    if (holdingsAsof) holdingsAsof.textContent = reportDate ? "Portfolio date: " + reportDate : "No portfolio snapshot yet";
  }

  function renderChanges(items, reportDate) {
    if (!changesBody) return;
    changesBody.replaceChildren();
    const rows=items.filter(x=>Number(x.net_quantity||0)!==0).slice(0,20);
    if (!rows.length) {
      const tr=document.createElement("tr"); const td=cell("No monthly change data available yet.");
      td.colSpan=5; td.className="empty"; tr.appendChild(td); changesBody.appendChild(tr);
    } else {
      for (const item of rows) {
        const tr=document.createElement("tr");
        tr.append(cell(item.security_name),cell(item.increased_funds),cell(item.reduced_funds),
          cell(Number(item.net_quantity).toLocaleString("en-IN",{maximumFractionDigits:0})),
          cell((Number(item.net_value_inr||0)/10000000).toLocaleString("en-IN",{maximumFractionDigits:1})));
        changesBody.appendChild(tr);
      }
    }
    if (changesAsof) changesAsof.textContent = reportDate ? "Change vs previous month · " + reportDate : "No monthly comparison yet";
  }

  function renderAumHistory(items) {
    if (!aumHistoryBody) return;
    aumHistoryBody.replaceChildren();
    if (!items.length) {
      const tr=document.createElement("tr"); const td=cell("Quarterly AUM history is being backfilled from AMFI.");
      td.colSpan=3; td.className="empty"; tr.appendChild(td); aumHistoryBody.appendChild(tr); return;
    }
    for (const item of items.slice(0,16)) {
      const tr=document.createElement("tr");
      tr.append(cell(item.report_period),
        cell(Number(item.total_aum_crore||0).toLocaleString("en-IN",{maximumFractionDigits:0})),
        cell(Number(item.schemes_with_aum||0).toLocaleString("en-IN")));
      aumHistoryBody.appendChild(tr);
    }
  }

  function renderOwnership(items) {
    if (!ownershipBody) return;
    ownershipBody.replaceChildren();
    if (!items.length) {
      const tr=document.createElement("tr"); const td=cell("No verified quarterly ownership records are available yet.");
      td.colSpan=5; td.className="empty"; tr.appendChild(td); ownershipBody.appendChild(tr);
      if (ownershipAsOf) ownershipAsOf.textContent="Quarterly ownership data not yet available";
      return;
    }
    const reportDate=items[0].quarter_end;
    for (const item of items.slice(0,50)) {
      const tr=document.createElement("tr");
      const pct=v=>v==null?"—":Number(v).toFixed(2)+"%";
      tr.append(cell(item.issuer_name+" · "+item.issuer_isin),
        cell(pct(item.fii_pct)),cell(pct(item.dii_pct)),cell(pct(item.mutual_fund_pct)),cell(item.quarter_end));
      ownershipBody.appendChild(tr);
    }
    if (ownershipAsOf) ownershipAsOf.textContent="Latest disclosure: "+reportDate+" · showing top "+Math.min(items.length,50)+" of "+items.length+" issuers by FII ownership";
  }

  function renderOwnershipChanges(items) {
    if (!ownershipChangeBody) return;
    ownershipChangeBody.replaceChildren();
    if (!items.length) {
      const tr=document.createElement("tr"); const td=cell("No comparable quarterly ownership records yet.");
      td.colSpan=5; td.className="empty"; tr.appendChild(td); ownershipChangeBody.appendChild(tr); return;
    }
    const pp=v=>v==null?"—":(Number(v)>0?"+":"")+Number(v).toFixed(2)+" pp";
    for (const item of items.slice(0,50)) {
      const tr=document.createElement("tr");
      tr.append(cell(item.issuer_name+" · "+item.issuer_isin),
        cell(pp(item.fii_change_pp)),cell(pp(item.dii_change_pp)),
        cell(pp(item.mutual_fund_change_pp)),cell(item.latest_quarter));
      ownershipChangeBody.appendChild(tr);
    }
  }

  function renderFlows(rows) {
    const combined = rows.filter(x => x.market_segment === "NSE+BSE+MSEI");
    const history = rows.filter(x => x.market_segment === "NSE-CATEGORY-HISTORICAL");
    const combinedDates = [...new Set(combined.map(x => x.flow_date))].sort();
    const historyDates = [...new Set(history.map(x => x.flow_date))].sort();
    const byDate = new Map();
    for (const row of history) {
      if (!byDate.has(row.flow_date)) byDate.set(row.flow_date, {});
      byDate.get(row.flow_date)[row.investor_type] = Number(row.net_value_inr_cr || 0);
    }
    if (flowMetric) flowMetric.textContent = combinedDates.length ? combinedDates[combinedDates.length - 1] : "—";
    if (flowDateLabel) flowDateLabel.textContent = "Latest combined exchange session";
    if (flowAsOf) flowAsOf.textContent = historyDates.length
      ? "NSE historical series: " + historyDates[0] + " to " + historyDates[historyDates.length - 1] + " · " + historyDates.length + " sessions"
      : "Historical NSE series is being loaded";
    if (flowBody) {
      flowBody.replaceChildren();
      const latestRows = combined.filter(x => x.flow_date === (combinedDates[combinedDates.length - 1] || "")).sort((a,b) => a.investor_type.localeCompare(b.investor_type));
      if (!latestRows.length) {
        const tr=document.createElement("tr"); const td=cell("No official combined exchange flow rows yet."); td.colSpan=5; td.className="empty"; tr.appendChild(td); flowBody.appendChild(tr);
      } else {
        for (const x of latestRows) {
          const tr=document.createElement("tr");
          tr.append(cell(x.flow_date),cell(x.investor_type === "FII" ? "FII / FPI" : "DII"),
            cell(x.buy_value_inr_cr == null ? "—" : Number(x.buy_value_inr_cr).toLocaleString("en-IN",{maximumFractionDigits:2})),
            cell(x.sell_value_inr_cr == null ? "—" : Number(x.sell_value_inr_cr).toLocaleString("en-IN",{maximumFractionDigits:2})),
            cell(Number(x.net_value_inr_cr).toLocaleString("en-IN",{maximumFractionDigits:2})));
          flowBody.appendChild(tr);
        }
      }
    }
    if (!flowChart) return;
    flowChart.replaceChildren();
    const NS="http://www.w3.org/2000/svg", W=900, H=240, left=48, right=18, top=18, bottom=34;
    const plotW=W-left-right, plotH=H-top-bottom, mid=top+plotH/2;
    const series=historyDates.map(d=>({date:d,fii:byDate.get(d)?.FII ?? null,dii:byDate.get(d)?.DII ?? null}));
    const maxAbs=Math.max(1,...series.flatMap(x=>[x.fii,x.dii].filter(v=>v!=null).map(Math.abs)));
    const xAt=i=>series.length<=1?left+plotW/2:left+i*plotW/(series.length-1);
    const yAt=v=>mid-(v/maxAbs)*(plotH/2-8);
    const add=(tag,attrs,textValue)=>{const e=document.createElementNS(NS,tag); for(const [k,v] of Object.entries(attrs||{}))e.setAttribute(k,String(v)); if(textValue!=null)e.textContent=textValue; flowChart.appendChild(e); return e;};
    add("line",{x1:left,x2:W-right,y1:mid,y2:mid,stroke:"#52627a","stroke-width":1});
    add("text",{x:8,y:top+5,fill:"#91a2b9","font-size":10},maxAbs.toLocaleString("en-IN",{maximumFractionDigits:0}));
    add("text",{x:8,y:H-bottom+3,fill:"#91a2b9","font-size":10},(-maxAbs).toLocaleString("en-IN",{maximumFractionDigits:0}));
    for (const [key,color] of [["fii","#80aaff"],["dii","#6ee7c2"]]) {
      let segment=[];
      const drawSegment=()=>{if(segment.length>1)add("polyline",{points:segment.join(" "),fill:"none",stroke:color,"stroke-width":2.5,"stroke-linejoin":"round","stroke-linecap":"round"});segment=[];};
      series.forEach((x,i)=>{
        if(x[key]==null){drawSegment();return;}
        const px=xAt(i),py=yAt(x[key]);
        segment.push(px+","+py);
        add("circle",{cx:px,cy:py,r:series.length>35?1.8:4,fill:color});
      });
      drawSegment();
    }
    if (historyDates.length) {
      add("text",{x:left,y:H-8,fill:"#91a2b9","font-size":10},historyDates[0]);
      add("text",{x:W-right,y:H-8,fill:"#91a2b9","font-size":10,"text-anchor":"end"},historyDates[historyDates.length-1]);
    }
    if (!series.length) add("text",{x:W/2,y:H/2,fill:"#91a2b9","font-size":13,"text-anchor":"middle"},"Waiting for NSE historical flow data");
  }

  function render() {
    if (!tbody) return;
    tbody.replaceChildren();
    const start = page * pageSize;
    const visible = filtered.slice(start, start + pageSize);
    if (!visible.length) {
      const tr = document.createElement("tr");
      const td = cell("No schemes match your search.");
      td.colSpan = 5;
      td.className = "empty";
      tr.appendChild(td);
      tbody.appendChild(tr);
    } else {
      for (const item of visible) {
        const tr = document.createElement("tr");
        tr.append(
          cell(item.scheme_name),
          cell(item.plan),
          cell(item.option),
          cell(Number(item.nav).toFixed(4)),
          cell(item.nav_date)
        );
        tbody.appendChild(tr);
      }
    }
    if (countEl) countEl.textContent = filtered.length.toLocaleString("en-IN") + " schemes";
    if (pageEl) pageEl.textContent = "Page " + (page + 1) + " of " + Math.max(1, Math.ceil(filtered.length / pageSize));
    const prev = document.querySelector("#scheme-prev");
    const next = document.querySelector("#scheme-next");
    if (prev) prev.disabled = page === 0;
    if (next) next.disabled = start + pageSize >= filtered.length;
  }

  function applySearch() {
    const q = (searchEl?.value || "").trim().toLowerCase();
    filtered = !q ? rows : rows.filter(x =>
      [x.scheme_name, x.scheme_code, x.plan, x.option].some(v => String(v || "").toLowerCase().includes(q))
    );
    page = 0;
    render();
  }

  async function start() {
    if (!config.supabaseUrl || !config.supabasePublishableKey) {
      setStatus(false, "Supabase setup needed");
      if (noticeEl) noticeEl.textContent = "The NAV importer is running successfully. To show live figures here, the public Supabase project URL and publishable key must be added to frontend/config.js.";
      return;
    }
    try {
      setStatus(false, "Connecting to live data…");
      const latest = await getJson("scheme_nav_history?select=nav_date&order=nav_date.desc&limit=1");
      if (!latest.length) throw new Error("No NAV records were returned by Supabase.");
      const latestDate = latest[0].nav_date;
      const [navs, topFunds, aumCoverage, rankedCoverage, latestAumReport, latestPortfolio, latestChange, flowRows, ownershipRows, ownershipChangeRows, aumHistoryRows] = await Promise.all([
        getAll("rpc/get_latest_nav_directory?order=scheme_name.asc").catch(e => { console.error("NAV directory failed",e); return []; }),
        getAll("funds?select=id,scheme_name,latest_aum_inr,return_1y_pct,return_3y_cagr_pct,ranking_score,ranking_date&is_in_top_100=eq.true&order=ranking_score.desc").catch(e => { console.error("Top100 list failed",e); return []; }),
        getAll("funds?select=scheme_code&latest_aum_inr=not.is.null").catch(e => { console.error("AUM coverage failed",e); return []; }),
        getAll("funds?select=scheme_code&ranking_date=not.is.null").catch(e => { console.error("Ranking coverage failed",e); return []; }),
        getJson("scheme_aum_history?select=report_period&order=report_period.desc&limit=1").catch(e => { console.error("Latest AUM date failed",e); return []; }),
        getJson("portfolio_snapshots?select=report_month&order=report_month.desc&limit=1").catch(e => { console.error("Latest portfolio date failed",e); return []; }),
        getJson("fund_holding_changes?select=report_month&order=report_month.desc&limit=1").catch(e => { console.error("Latest change date failed",e); return []; }),
        getAll("institutional_flows?select=flow_date,investor_type,market_segment,buy_value_inr_cr,sell_value_inr_cr,net_value_inr_cr&order=flow_date.desc").catch(e => { console.error("FII DII flows failed",e); return []; }),
        getJson("rpc/get_latest_stock_ownership?limit=100").catch(e => { console.error("Stock ownership failed",e); return []; }),
        getJson("rpc/get_stock_ownership_changes?limit=100").catch(e => { console.error("Stock ownership changes failed",e); return []; }),
        getJson("rpc/get_current_top100_aum_history").catch(e => { console.error("AUM history failed",e); return []; })
      ]);
      const aumMetric = document.querySelector("#aum-scheme-metric");
      const rankedMetric = document.querySelector("#ranked-fund-metric");
      if (aumMetric) aumMetric.textContent = aumCoverage.length.toLocaleString("en-IN");
      if (rankedMetric) rankedMetric.textContent = rankedCoverage.length.toLocaleString("en-IN");
      renderTopFunds(topFunds);
      let holdingsFundCount = 0;
      let holdingsReportDate = null;
      let changesFundCount = 0;
      let changesReportDate = null;
      const holdingsMetric = document.querySelector("#holdings-fund-metric");
      const holdingsMetricLabel = document.querySelector("#holdings-fund-label");
      const holdingsDesc = document.querySelector("#holdings-desc");
      const changesDesc = document.querySelector("#changes-desc");
      renderFlows(flowRows);
      renderOwnership(ownershipRows);
      renderOwnershipChanges(ownershipChangeRows);
      renderAumHistory(aumHistoryRows);
      if (Array.isArray(latestPortfolio) && latestPortfolio.length) {
        const reportDate = latestPortfolio[0].report_month;
        const [portfolioRows, coverageRows, missingFunds] = await Promise.all([
          getJson("rpc/get_top100_holdings_summary?p_report_month=" + reportDate).catch(e => { console.error("Holdings summary failed",e); return []; }),
          getJson("rpc/get_top100_holdings_coverage?p_report_month=" + reportDate).catch(e => { console.error("Holdings coverage failed",e); return []; }),
          getJson("rpc/get_top100_funds_missing_holdings?p_report_month=" + reportDate).catch(e => { console.error("Missing holdings list failed",e); return []; })
        ]);
        holdingsReportDate = reportDate;
        holdingsFundCount = Number(coverageRows[0]?.fund_count || 0);
        renderHoldings(portfolioRows, reportDate);
        if (holdingsDesc) {
          const missingNames = missingFunds.map(x => x.scheme_name);
          holdingsDesc.textContent = "The latest " + reportDate + " disclosure covers " + holdingsFundCount + " of " + topFunds.length + " current Top 100 funds." + (missingNames.length ? " Still missing: " + missingNames.join("; ") + "." : " All current Top 100 funds are covered.") + " Combined values are not trade-flow measures."; 
        }
      } else {
        renderHoldings([], null);
      }
      if (Array.isArray(latestChange) && latestChange.length) {
        const changeDate = latestChange[0].report_month;
        const [changeRows, coverageRows] = await Promise.all([
          getJson("rpc/get_top100_changes_summary?p_report_month=" + changeDate).catch(e => { console.error("Holdings changes summary failed",e); return []; }),
          getJson("rpc/get_top100_changes_coverage?p_report_month=" + changeDate).catch(e => { console.error("Holdings changes coverage failed",e); return []; })
        ]);
        changesReportDate = changeDate;
        changesFundCount = Number(coverageRows[0]?.fund_count || 0);
        renderChanges(changeRows, changeDate);
      } else {
        renderChanges([], null);
      }
      rows = navs.map(n => ({ ...n, scheme_name: n.scheme_name || n.scheme_code }))
        .sort((a, b) => a.scheme_name.localeCompare(b.scheme_name));
      filtered = rows;
      if (asofEl) asofEl.textContent = "Latest feed date: " + latestDate + " · per-scheme latest dates shown";
      const big = document.querySelector("#live-scheme-total");
      if (big) big.textContent = rows.length.toLocaleString("en-IN");
      const metric = document.querySelector("#live-scheme-metric");
      if (metric) metric.textContent = rows.length.toLocaleString("en-IN");
      const aumDate = latestAumReport?.[0]?.report_period || "latest available quarter";
      const flowHistory = flowRows.filter(x => x.market_segment === "NSE-CATEGORY-HISTORICAL");
      const flowHistoryDates = [...new Set(flowHistory.map(x => x.flow_date))].sort();
      const latestCombinedDate = flowRows.filter(x => x.market_segment === "NSE+BSE+MSEI").map(x => x.flow_date).sort().slice(-1)[0] || "not yet available";
      if (holdingsMetric) holdingsMetric.textContent = holdingsFundCount.toLocaleString("en-IN");
      if (holdingsMetricLabel) holdingsMetricLabel.textContent = holdingsReportDate ? "Latest portfolio: " + holdingsReportDate : "No monthly portfolio yet";
      if (holdingsDesc) holdingsDesc.textContent = "The latest " + (holdingsReportDate || "available") + " disclosure covers " + holdingsFundCount + " of " + topFunds.length + " currently ranked Top 100 funds. Coverage varies by AMC and scheme; source links and report dates are retained.";
      if (changesDesc) changesDesc.textContent = "For " + (changesReportDate || "the latest available month") + ", adjacent-month quantity comparisons are available for " + changesFundCount + " current/prior month-end Top 100 funds. Net holding change is not proof of trades; corporate actions can affect quantities and market prices affect value changes.";
      if (noticeEl) noticeEl.textContent = "Live data: " + rows.length.toLocaleString("en-IN") + " schemes with NAV in the last 30 days (latest feed date " + latestDate + "); AMFI quarterly AAUM for " + aumCoverage.length.toLocaleString("en-IN") + " schemes (" + aumDate + "); " + topFunds.length + " Top 100 funds selected from " + rankedCoverage.length + " eligible schemes using 50% AUM / 30% 3Y CAGR / 20% 1Y return. Holdings: " + holdingsFundCount + " current Top 100 funds at " + (holdingsReportDate || "no monthly date") + "; monthly comparisons for current/prior Top 100 funds: " + changesFundCount + " at " + (changesReportDate || "no comparison date") + ". Historical NSE FPI/DII series: " + flowHistoryDates.length + " sessions; latest combined NSE+BSE+MSEI provisional session: " + latestCombinedDate + ".";
      setStatus(true, "Live NAV connected");
      render();
    } catch (error) {
      console.error(error);
      setStatus(false, "Data connection issue");
      if (noticeEl) noticeEl.textContent = "The data importer has succeeded, but the website could not read the public NAV data. Check the Supabase URL, publishable key and public read policies. Details: " + error.message;
      if (tbody) {
        tbody.replaceChildren();
        const tr = document.createElement("tr");
        const td = cell("Live data could not be loaded. " + error.message);
        td.colSpan = 5;
        td.className = "empty";
        tr.appendChild(td);
        tbody.appendChild(tr);
      }
    }
  }

  searchEl?.addEventListener("input", applySearch);
  document.querySelector("#scheme-prev")?.addEventListener("click", () => { page = Math.max(0, page - 1); render(); });
  document.querySelector("#scheme-next")?.addEventListener("click", () => { page += 1; render(); });
  start();
})();
