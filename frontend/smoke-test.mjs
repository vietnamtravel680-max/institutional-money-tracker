import { chromium } from "playwright";

const baseUrl = process.env.DASHBOARD_URL || "https://institutional-money-tracker.pages.dev/";
const browser = await chromium.launch({ headless: true });
const page = await browser.newPage({ viewport: { width: 1440, height: 1000 } });
const pageErrors = [];
const apiErrors = [];
const dataHealthConsoleErrors = [];
const failedResponses = [];

page.on("pageerror", error => pageErrors.push(error.message));
page.on("console", message => {
  if (message.type()==="error" && message.text().includes("Data-health RPC failed")) dataHealthConsoleErrors.push(message.text());
});
page.on("response", response => {
  if (response.status() >= 400 && response.url().includes("/rest/v1/")) {
    apiErrors.push(response.status()+" "+response.url());
  }
  if (response.status() >= 400 && response.url().includes("institutional-money-tracker.pages.dev")) {
    failedResponses.push(response.status()+" "+response.url());
  }
});

async function openRoute(path, pageType, visibleSelector) {
  const response = await page.goto(new URL(path, baseUrl).toString(), {
    waitUntil: "domcontentloaded", timeout: 60000
  });
  await page.waitForFunction(() => {
    const status = document.querySelector("#connection-status")?.textContent || "";
    return /Live data connected/i.test(status) || /Connection issue/i.test(status);
  }, undefined, { timeout: 90000 });
  const result = await page.evaluate(({pageType,visibleSelector}) => {
    const target = document.querySelector(visibleSelector);
    return {
      pageType: document.body?.dataset?.page || null,
      status: document.querySelector("#connection-status")?.textContent?.trim() || null,
      title: document.title,
      targetVisible: !!target && getComputedStyle(target).display !== "none",
      navLinks: document.querySelectorAll(".topbar nav a").length,
      screenerDebug: document.querySelector("#screener-period")?.textContent?.trim()||null,
      stockDebug: document.querySelector("#stock-universe-note")?.textContent?.trim()||null,
      homeDebug: document.querySelector("#dashboard-state")?.textContent?.trim()||null
    };
  }, {pageType,visibleSelector});
  if (!response || response.status() >= 400 || result.pageType !== pageType || !result.targetVisible ||
      !/Live data connected/i.test(result.status || "")) {
    throw new Error("Page failed to load: "+path+" "+JSON.stringify(result));
  }
  return result;
}

try {
  // Home dashboard: load only overview-specific data.
  const home = await openRoute("/", "home", "#home-shortcuts");
  const globalSearchInput=page.locator("#global-search-input");
  await page.keyboard.press("Control+k");
  if(!(await globalSearchInput.evaluate(el=>document.activeElement===el)))
    throw new Error("Ctrl+K did not focus the universal search input.");
  await globalSearchInput.fill("HDFC");
  await page.waitForFunction(()=>document.querySelectorAll("#global-search-results a.global-search-result").length>=4,
    undefined,{timeout:30000});
  const globalSearchMetrics=await page.evaluate(()=>({
    stockResults:document.querySelectorAll('#global-search-results a[href^="/stocks/"]').length,
    fundResults:document.querySelectorAll('#global-search-results a[href^="/funds/"]').length,
    expanded:document.querySelector("#global-search-input")?.getAttribute("aria-expanded")
  }));
  if(globalSearchMetrics.stockResults<2 || globalSearchMetrics.fundResults<1 || globalSearchMetrics.expanded!=="true")
    throw new Error("Universal search did not return both stock and fund results: "+JSON.stringify(globalSearchMetrics));
  await page.locator('#global-search-results a[href^="/stocks/"]').first().click();
  await page.waitForFunction(()=>location.pathname==="/stocks/" && !!new URLSearchParams(location.search).get("symbol"),
    undefined,{timeout:30000});
  await page.waitForFunction(()=>/Live data connected/i.test(document.querySelector("#connection-status")?.textContent||""),
    undefined,{timeout:90000});
  await page.goto(new URL("/",baseUrl).toString(),{waitUntil:"domcontentloaded",timeout:60000});
  await openRoute("/", "home", "#home-shortcuts");
  const homeMetrics = await page.evaluate(() => {
    const read = s => document.querySelector(s)?.textContent?.trim() || null;
    return {
      stocks: read("#kpi-stocks"),
      disclosureRows: read("#kpi-records"),
      top100Coverage: read("#kpi-coverage"),
      latestMarketNet: read("#kpi-flow"),
      holdingsRows: document.querySelectorAll("#holdings-body tr").length,
      monthlyChangeRows: document.querySelectorAll("#changes-body tr").length,
      shortcutCards: document.querySelectorAll(".shortcut-card").length,
      status: read("#connection-status")
    };
  });
  if (Number(String(homeMetrics.stocks||"0").replace(/,/g,"")) < 100) throw new Error("Home stock coverage KPI failed.");
  if (!homeMetrics.top100Coverage || homeMetrics.top100Coverage === "—") throw new Error("Home Top100 coverage KPI failed.");
  if (homeMetrics.shortcutCards < 6) throw new Error("Home research shortcuts did not load.");

  // Stock research: actual quarterly shareholding history + monthly fund bars.
  const stockRoute = await openRoute("/stocks/", "stocks", "#stock-lab");
  await page.waitForFunction(() => {
    const name=document.querySelector("#selected-stock-name")?.textContent?.trim();
    return name && name !== "Select a stock" && document.querySelectorAll("#stock-ownership-chart path.series-line").length > 0;
  }, undefined, {timeout:90000});
  const stockMetrics=await page.evaluate(()=>{
    const read=s=>document.querySelector(s)?.textContent?.trim()||null;
    return {
      name:read("#selected-stock-name"),
      symbol:read("#selected-stock-symbol"),
      historyRows:document.querySelectorAll("#stock-history-body tr").length,
      ownershipLines:document.querySelectorAll("#stock-ownership-chart path.series-line").length,
      shareValueBars:document.querySelectorAll("#stock-value-chart rect.bar-mark").length,
      changeBars:document.querySelectorAll("#stock-change-chart rect.bar-mark").length,
      fundMonthlyBars:document.querySelectorAll("#stock-fund-chart rect.bar-mark").length,
      investorTabs:document.querySelectorAll("[data-owner-view]").length,
      ownershipAxisTicks:Array.from(document.querySelectorAll("#stock-ownership-chart text.axis-text")).map(x=>x.textContent).filter(x=>/^[A-Z][a-z]{2} '[0-9]{2}$/.test(x)),
      valueAxisTicks:Array.from(document.querySelectorAll("#stock-value-chart text.axis-text")).map(x=>x.textContent).filter(x=>/^[A-Z][a-z]{2} '[0-9]{2}$/.test(x)),
      holdingAmountLines:document.querySelectorAll("#stock-fund-chart path.series-line, #stock-value-chart path.series-line").length,
      fiiValue:read("#stock-fii-value"),
      diiValue:read("#stock-dii-value"),
      mfValue:read("#stock-mf-value"),
      compareButton:!!document.querySelector("#compare-stocks-button")
    };
  });
  if(stockMetrics.historyRows < 2 || stockMetrics.investorTabs !== 4) throw new Error("Stock history or investor controls did not load.");

  // Position sizing lab: verify risk-budget arithmetic and invalid-cost handling.
  await page.waitForFunction(()=>document.querySelector("#plan-quantity")?.textContent?.includes("shares"),undefined,{timeout:15000});
  const initialPlan=await page.evaluate(()=>({
    quantity:document.querySelector("#plan-quantity")?.textContent?.trim(),
    loss:document.querySelector("#plan-loss")?.textContent?.trim(),
    rr:document.querySelector("#plan-rr")?.textContent?.trim(),
    expectancy:document.querySelector("#plan-expectancy")?.textContent?.trim(),
    expectedReturn:document.querySelector("#plan-expected-return")?.textContent?.trim()
  }));
  if(initialPlan.quantity!=="96 shares" || initialPlan.loss!=="₹4,992" || initialPlan.rr!=="2.85 : 1" || initialPlan.expectancy!=="+₹3,648" || initialPlan.expectedReturn!=="3.79%")
    throw new Error("Position sizing default calculation is incorrect: "+JSON.stringify(initialPlan));
  await page.locator("#plan-cost").fill("200");
  const invalidPlan=await page.evaluate(()=>({
    quantity:document.querySelector("#plan-quantity")?.textContent?.trim(),
    loss:document.querySelector("#plan-loss")?.textContent?.trim(),
    warning:document.querySelector("#plan-warning")?.textContent?.trim(),
    expectancy:document.querySelector("#plan-expectancy")?.textContent?.trim(),
    expectedReturn:document.querySelector("#plan-expected-return")?.textContent?.trim()
  }));
  if(invalidPlan.quantity!=="—" || invalidPlan.loss!=="—" || invalidPlan.expectancy!=="—" || invalidPlan.expectedReturn!=="—" || !/costs equal or exceed/i.test(invalidPlan.warning||""))
    throw new Error("Position sizing did not clear stale values for an invalid net target: "+JSON.stringify(invalidPlan));
  await page.locator("#plan-cost").fill("2");

  if(stockMetrics.shareValueBars < 2 || stockMetrics.changeBars < 2) throw new Error("Stock value/change bars are missing.");
  if(stockMetrics.holdingAmountLines!==0) throw new Error("Holding amount must be shown as bars, not a line.");
  const validMonthTicks=ticks=>ticks.length>=4 && ticks.every(x=>/^[A-Z][a-z]{2} '[0-9]{2}$/.test(x));
  if(!validMonthTicks(stockMetrics.ownershipAxisTicks) || !validMonthTicks(stockMetrics.valueAxisTicks))
    throw new Error("Stock chart x-axis month/year labels are missing or inconsistent.");
  if(stockMetrics.fundMonthlyBars < 12) throw new Error("Monthly mutual-fund exposure bars are missing.");
  if(!stockMetrics.fiiValue || stockMetrics.fiiValue==="—" || !stockMetrics.diiValue || stockMetrics.diiValue==="—") throw new Error("Stock-level INR position values missing.");

  const fundMovementMetrics=await page.evaluate(()=>{
    const read=id=>document.querySelector("#"+id)?.textContent?.trim()||null;
    return {
      activityBars:document.querySelectorAll("#stock-fund-activity-chart rect.bar-mark").length,
      quantityBars:document.querySelectorAll("#stock-fund-quantity-chart rect.bar-mark").length,
      fundRows:document.querySelectorAll("#stock-fund-change-body tr[data-scheme-code]").length,
      schemeCodes:Array.from(document.querySelectorAll("#stock-fund-change-body tr[data-scheme-code]")).map(tr=>tr.dataset.schemeCode),
      changeTypes:Array.from(document.querySelectorAll("#stock-fund-change-body tr[data-scheme-code]")).map(tr=>tr.dataset.changeType),
      added:read("stock-funds-added"),
      increased:read("stock-funds-increased"),
      reduced:read("stock-funds-reduced"),
      exited:read("stock-funds-exited"),
      netQuantity:read("stock-fund-net-quantity")
    };
  });
  if(fundMovementMetrics.activityBars<12 || fundMovementMetrics.quantityBars<12) throw new Error("Monthly fund activity/quantity charts did not render.");
  if(fundMovementMetrics.fundRows<2) throw new Error("Fund-by-fund stock movement list did not load.");
  if(new Set(fundMovementMetrics.schemeCodes).size!==fundMovementMetrics.fundRows) throw new Error("Duplicate scheme rows remain in the stock fund movement table.");
  for(const [type,label] of [["NEW_ENTRY","added"],["INCREASED","increased"],["REDUCED","reduced"],["EXIT","exited"]]){
    const actual=fundMovementMetrics.changeTypes.filter(x=>x===type).length;
    if(actual!==Number(fundMovementMetrics[label])) throw new Error("Fund movement chart/KPI does not match fund rows for "+type);
  }
  await page.locator("#stock-fund-change-filter").selectOption("INCREASED");
  const increasedRows=await page.locator("#stock-fund-change-body tr[data-scheme-code]").count();
  await page.locator("#stock-fund-change-filter").selectOption("REDUCED");
  const reducedRows=await page.locator("#stock-fund-change-body tr[data-scheme-code]").count();
  await page.locator("#stock-fund-change-filter").selectOption("ALL");
  if(increasedRows<1 || reducedRows<1) throw new Error("Fund position change filters did not return rows.");
  const fundChangesCsvPromise=page.waitForEvent("download");
  await page.locator("#stock-fund-changes-export").click();
  const fundChangesCsv=await fundChangesCsvPromise;
  if(!fundChangesCsv.suggestedFilename().endsWith(".csv")) throw new Error("Monthly fund changes CSV export failed.");
  const notComparableOption=await page.locator("#stock-fund-change-filter option[value='NOT_COMPARABLE']").count();
  if(notComparableOption!==1)throw new Error("Not-comparable stock-fund filter option is missing.");
  await page.locator("#stock-fund-change-filter").selectOption("NOT_COMPARABLE");
  const notComparableRows=await page.locator("#stock-fund-change-body tr[data-scheme-code]").count();
  await page.locator("#stock-fund-change-filter").selectOption("ALL");


  // Investor-category selection must re-render without losing the stock selection.
  await page.locator('[data-owner-view="FII"]').click();
  await page.waitForFunction(() => document.querySelectorAll("#stock-ownership-chart path.series-line").length === 1);
  await page.locator('[data-owner-view="combined"]').click();
  await page.waitForFunction(() => document.querySelectorAll("#stock-ownership-chart path.series-line").length === 2);

  // Compare the selected default stock to TCS.
  await page.locator("#compare-stock-b").fill("TCS");
  await page.locator("#compare-stocks-button").click();
  await page.waitForFunction(() => document.querySelectorAll("#stock-compare-body tr").length >= 2);
  const compareRows=await page.locator("#stock-compare-body tr").count();

  // CSV export is a live browser action.
  const downloadPromise=page.waitForEvent("download");
  await page.locator("#stock-export").click();
  const stockCsv=await downloadPromise;
  if(!stockCsv.suggestedFilename().endsWith(".csv")) throw new Error("Stock CSV export did not produce a CSV.");

  // A fund-level row should open that fund's own research URL.
  const fundChangeRow=page.locator("#stock-fund-change-body tr[data-scheme-code]").first();
  const fundSchemeCode=await fundChangeRow.getAttribute("data-scheme-code");
  if(!fundSchemeCode) throw new Error("Fund movement row has no scheme-code link.");
  await fundChangeRow.click();
  await page.waitForFunction(code=>location.pathname==="/funds/" &&
    new URLSearchParams(location.search).get("scheme")===code,fundSchemeCode,{timeout:90000});
  await page.waitForFunction(()=>{
    const name=document.querySelector("#selected-fund-name")?.textContent?.trim()||"";
    return name && name!=="Select a fund from the Top 100 ranking";
  },undefined,{timeout:90000});
  const fundDeepLinkUrl=page.url();
  await page.goto(new URL("/stocks/?symbol=RELIANCE",baseUrl).toString(),{waitUntil:"domcontentloaded",timeout:60000});
  await page.waitForFunction(()=>/Live data connected/i.test(document.querySelector("#connection-status")?.textContent||""),undefined,{timeout:90000});

  // Fund research, including its NAV and AUM histories.
  const fundsRoute=await openRoute("/funds/","funds","#fund-lab");
  const rankingHistoryMetrics=await page.evaluate(()=>({
    rows:document.querySelectorAll("#ranking-history-body tr").length,
    exitRows:document.querySelectorAll("#ranking-history-body tr.ranking-exited-row").length,
    meta:document.querySelector("#ranking-history-meta")?.textContent?.trim()||"",
    summary:Array.from(document.querySelectorAll("#ranking-history-summary strong")).map(x=>x.textContent)
  }));
  if(rankingHistoryMetrics.rows<90 || rankingHistoryMetrics.exitRows!==Number(rankingHistoryMetrics.summary[1]) || !/\d{4}-\d{2}-\d{2} vs \d{4}-\d{2}-\d{2}/.test(rankingHistoryMetrics.meta))
    throw new Error("Daily Top 100 ranking history did not load the latest two snapshots: "+JSON.stringify(rankingHistoryMetrics));
  await page.waitForFunction(()=>/100 selected from \d+ eligible schemes/.test(document.querySelector("#ranking-date")?.textContent||""),undefined,{timeout:60000});
  const fullRankingMeta=await page.locator("#ranking-date").textContent();
  await page.locator("#ranking-search").fill("Invesco");
  await page.waitForFunction(()=>document.querySelectorAll("#top-funds-body tr.fund-row").length>0 &&
    document.querySelectorAll("#top-funds-body tr.fund-row").length<100,undefined,{timeout:30000});
  const filteredRankingMeta=await page.locator("#ranking-date").textContent();
  if(filteredRankingMeta!==fullRankingMeta)throw new Error("Filtering fund names changed the overall Top 100 / eligible-pool count.");
  await page.locator("#ranking-search").fill("");
  await page.locator("#compare-fund-overlap").click();
  await page.waitForFunction(()=>document.querySelectorAll("#fund-overlap-body tr[data-isin]").length>=5,
    undefined,{timeout:60000});
  const fundOverlapMetrics=await page.evaluate(()=>({
    rows:document.querySelectorAll("#fund-overlap-body tr[data-isin]").length,
    month:document.querySelector("#fund-overlap-month")?.textContent?.trim()||"",
    summary:Array.from(document.querySelectorAll("#fund-overlap-summary strong")).map(x=>x.textContent)
  }));
  if(fundOverlapMetrics.rows<5 || !/2026-11-30/.test(fundOverlapMetrics.month) || Number(fundOverlapMetrics.summary[0])<5)
    throw new Error("Mutual-fund overlap comparison did not render valid shared holdings: "+JSON.stringify(fundOverlapMetrics));
  const firstFund=page.locator("#top-funds-body tr[data-fund-id]").first();
  await firstFund.waitFor({state:"visible",timeout:30000});
  await firstFund.click();
  await page.waitForFunction(() => {
    const name=document.querySelector("#selected-fund-name")?.textContent?.trim();
    return name && name!=="Select a fund from the Top 100 ranking" &&
      document.querySelectorAll("#fund-nav-chart path.series-line").length > 0 &&
      document.querySelectorAll("#fund-aum-chart rect.bar-mark").length > 0 &&
      document.querySelectorAll("#fund-positions-body tr[data-isin]").length >= 10 &&
      document.querySelectorAll("#fund-changes-body tr[data-isin]").length >= 5;
  },undefined,{timeout:90000});
  const fundMetrics=await page.evaluate(()=>({
    selectedFund:document.querySelector("#selected-fund-name")?.textContent?.trim()||null,
    navLines:document.querySelectorAll("#fund-nav-chart path.series-line").length,
    aumBars:document.querySelectorAll("#fund-aum-chart rect.bar-mark").length,
    navAxisLabels:Array.from(document.querySelectorAll("#fund-nav-chart text.axis-text")).map(x=>x.textContent),
    positionRows:document.querySelectorAll("#fund-positions-body tr[data-isin]").length,
    changeRows:document.querySelectorAll("#fund-changes-body tr[data-isin]").length
  }));
  if(fundMetrics.navLines<1 || fundMetrics.aumBars<1) throw new Error("Fund NAV/AUM charts failed.");
  if(fundMetrics.positionRows<10 || fundMetrics.changeRows<5)
    throw new Error("Fund holdings/change detail tables did not finish loading: "+JSON.stringify(fundMetrics));
  const navDateTicks=fundMetrics.navAxisLabels.filter(x=>/^\d{2}\s+[A-Za-z]/.test(x));
  if(navDateTicks.length<3 || navDateTicks.some(x=>!/^[0-9]{2}\s+[A-Za-z]{3}\s+'[0-9]{2}$/.test(x))) throw new Error("Daily NAV chart x-axis has inconsistent day-month-year ticks: "+JSON.stringify(navDateTicks));
  if(fundMetrics.navAxisLabels.some(x=>x.startsWith("₹"))) throw new Error("Rebased NAV index axis is incorrectly formatted as currency: "+JSON.stringify(fundMetrics.navAxisLabels));

  // Test investor-specific screener filters, then follow a company to its own page.
  await openRoute("/screeners/","screeners","#stock-screener");
  await page.waitForFunction(()=>document.querySelector("#opportunity-radar-body") &&
    document.querySelector("#opportunity-positive-count")?.textContent?.trim()!=="—",
    undefined,{timeout:90000});
  const opportunityMetrics=await page.evaluate(()=>({
    rows:document.querySelectorAll("#opportunity-radar-body tr").length,
    positive:document.querySelector("#opportunity-positive-count")?.textContent?.trim(),
    consensus:document.querySelector("#opportunity-consensus-count")?.textContent?.trim(),
    note:document.querySelector("#opportunity-radar-note")?.textContent?.trim()||""
  }));
  if(!opportunityMetrics.rows || !/Evidence score is a transparent rule-based ranking/.test(opportunityMetrics.note))
    throw new Error("Institutional opportunity radar failed to render its evidence methodology: "+JSON.stringify(opportunityMetrics));
  if(!await page.locator("#opportunity-search").count() || !await page.locator("#opportunity-sort").count() ||
      !await page.locator("#opportunity-export").count())
    throw new Error("Opportunity radar search, sort or export controls are missing.");
  await page.locator("#opportunity-sort").evaluate(el=>{el.value="net_value";el.dispatchEvent(new Event("change",{bubbles:true}));});
  await page.locator("#opportunity-search").evaluate(el=>{el.value="no-company-should-match-987";el.dispatchEvent(new Event("input",{bubbles:true}));});
  const noMatchText=await page.locator("#opportunity-radar-body").innerText();
  if(!noMatchText.includes("No positive, comparable institutional signals match this search"))
    throw new Error("Opportunity radar company search did not filter the table.");
  await page.locator("#opportunity-search").evaluate(el=>{el.value="";el.dispatchEvent(new Event("input",{bubbles:true}));});
  const csvDownload=page.waitForEvent("download");
  await page.locator("#opportunity-export").click();
  const downloadedCsv=await csvDownload;
  if(!downloadedCsv.suggestedFilename().endsWith(".csv"))
    throw new Error("Opportunity radar export did not create a CSV download.");


  await page.locator("#screener-investor").selectOption("fii");
  await page.locator('[data-screen-side="buy"]').click();
  const fiiBuyRows=await page.locator("#screener-body tr[data-isin]").count();
  await page.locator("#screener-investor").selectOption("mf");
  await page.locator('[data-screen-side="all"]').click();
  const mfRows=await page.locator("#screener-body tr[data-isin]").count();
  const screenerCompany=page.locator("#screener-body tr[data-isin]").first();
  if(await screenerCompany.count()){
    await screenerCompany.click();
    await page.waitForFunction(()=>location.pathname==="/stocks/" &&
      document.querySelector("#selected-stock-name")?.textContent?.trim()!=="Select a stock",
      undefined,{timeout:90000});
  }

  // Confirm a stock inside a fund's holdings table also opens the stock research page.
  await openRoute("/funds/","funds","#fund-lab");
  const crossLinkFund=page.locator("#top-funds-body tr[data-fund-id]").first();
  await crossLinkFund.click();
  await page.waitForFunction(()=>document.querySelectorAll("#fund-positions-body tr[data-isin]").length>0,
    undefined,{timeout:90000});
  await page.locator("#fund-positions-body tr[data-isin]").first().click();
  await page.waitForFunction(()=>location.pathname==="/stocks/" &&
    document.querySelector("#selected-stock-name")?.textContent?.trim()!=="Select a stock",
    undefined,{timeout:90000});

  // Confirm each separate URL loads the correct module, with only its own data requests.
  const screenRoute=await openRoute("/screeners/","screeners","#stock-screener");
  const screenRows=await page.locator("#screener-body tr").count();
  const portfolioRoute=await openRoute("/portfolios/","portfolios","#portfolio");
  await page.waitForFunction(()=>document.querySelectorAll("#portfolio-consensus-chart rect.bar-mark").length>=5 &&
    document.querySelectorAll("#changes-body tr[data-isin]").length>=5,undefined,{timeout:90000});
  const holdingsMonthOptions=await page.locator("#portfolio-holdings-month option").count();
  const changesMonthOptions=await page.locator("#portfolio-changes-month-select option").count();
  if(holdingsMonthOptions<6 || changesMonthOptions<6)throw new Error("Historical portfolio month selectors did not populate.");
  const initialChangeMonth=await page.locator("#portfolio-changes-month-select").inputValue();
  const previousChangeMonth=await page.locator("#portfolio-changes-month-select option").nth(1).getAttribute("value");
  await page.locator("#portfolio-changes-month-select").selectOption(previousChangeMonth);
  await page.waitForFunction(month=>document.querySelector("#portfolio-changes-month")?.textContent?.includes(
    new Date(month+"T00:00:00").toLocaleDateString("en-IN",{day:"2-digit",month:"short",year:"numeric"})),
    previousChangeMonth,{timeout:90000});
  await page.locator("#portfolio-changes-month-select").selectOption(initialChangeMonth);
  const initialHoldingsMonth=await page.locator("#portfolio-holdings-month").inputValue();
  const previousHoldingsMonth=await page.locator("#portfolio-holdings-month option").nth(1).getAttribute("value");
  await page.locator("#portfolio-holdings-month").selectOption(previousHoldingsMonth);
  await page.waitForFunction(month=>document.querySelector("#portfolio-date")?.textContent?.includes(
    new Date(month+"T00:00:00").toLocaleDateString("en-IN",{day:"2-digit",month:"short",year:"numeric"})),
    previousHoldingsMonth,{timeout:90000});
  await page.locator("#portfolio-holdings-month").selectOption(initialHoldingsMonth);
  const portfolioRows=await page.locator("#holdings-body tr").count();
  const portfolioChangeRows=await page.locator("#changes-body tr[data-isin]").count();
  const derivativeConsensusRows=await page.locator("#changes-body tr[data-isin]").evaluateAll(rows=>rows.filter(row=>/-((JAN|FEB|MAR|APR|MAY|JUN|JUL|AUG|SEP|SEPT|OCT|NOV|DEC)[ ]*20[0-9]{2})$/i.test(row.innerText)).length);
  const portfolioReviewCells=await page.locator("#changes-body tr[data-isin] td:nth-child(5)").count();
  if(portfolioChangeRows<5 || portfolioReviewCells<5)throw new Error("Monthly fund consensus table did not load review flags.");
  if(derivativeConsensusRows>0)throw new Error("Derivative contracts leaked into equity consensus: "+derivativeConsensusRows);
  await page.locator("#portfolio-change-filter").selectOption("BUY_BREADTH");
  const buyBreadthRows=await page.locator("#changes-body tr[data-isin]").count();
  await page.locator("#portfolio-change-filter").selectOption("SELL_BREADTH");
  const sellBreadthRows=await page.locator("#changes-body tr[data-isin]").count();
  await page.locator("#portfolio-change-filter").selectOption("ALL");
  await page.locator("#portfolio-change-sort").selectOption("quantity");
  await page.locator("#portfolio-change-sort").selectOption("value");
  const consensusCsvPromise=page.waitForEvent("download");
  await page.locator("#portfolio-changes-export").click();
  const consensusCsv=await consensusCsvPromise;
  if(!consensusCsv.suggestedFilename().endsWith(".csv"))throw new Error("Top 100 consensus CSV export failed.");
  const aumRoute=await openRoute("/aum/","aum","#aum-intelligence");
  await page.waitForFunction(()=>document.querySelectorAll("#top100-aum-chart rect.bar-mark").length>0 &&
    document.querySelectorAll("#amfi-monthly-aum-chart rect.bar-mark").length>=50 &&
    document.querySelectorAll("#amfi-monthly-flows-chart rect.bar-mark").length>=12,
    undefined,{timeout:90000});
  const aumMetrics=await page.evaluate(()=>({
    latest:document.querySelector("#aum-total-latest")?.textContent?.trim(),
    growth:document.querySelector("#aum-growth-three-year")?.textContent?.trim(),
    amcRows:document.querySelectorAll("#aum-amc-body tr").length,
    quarterlyBars:document.querySelectorAll("#top100-aum-chart rect.bar-mark").length,
    monthlyAumBars:document.querySelectorAll("#amfi-monthly-aum-chart rect.bar-mark").length,
    monthlyFlowBars:document.querySelectorAll("#amfi-monthly-flows-chart rect.bar-mark").length,
    monthlyCategoryRows:document.querySelectorAll("#amfi-monthly-category-body tr").length,
    monthlyNote:document.querySelector("#amfi-monthly-aum-note")?.textContent?.trim()||null,
    monthlyNetAum:document.querySelector("#amfi-monthly-net-aum")?.textContent?.trim()||null
  }));
  if(aumMetrics.monthlyAumBars<50 || aumMetrics.monthlyFlowBars<12 || aumMetrics.monthlyCategoryRows<4 ||
     !/36 monthly (reports|data points)/.test(aumMetrics.monthlyNote||"") || !aumMetrics.monthlyNetAum || aumMetrics.monthlyNetAum==="—") {
    throw new Error("Monthly AMFI category AUM / flows history did not load correctly: "+JSON.stringify(aumMetrics));
  }
  const categorySelect=page.locator("#amfi-monthly-category-filter");
  const categoryOptions=await categorySelect.locator("option").count();
  if(categoryOptions<6)throw new Error("Monthly AUM category selector did not populate.");
  const eqCategory=page.locator("#amfi-monthly-category-filter option").filter({hasText:"Equity Schemes · Open ended Schemes"}).first();
  const eqCategoryValue=await eqCategory.getAttribute("value");
  if(!eqCategoryValue)throw new Error("Open-ended equity category option is missing.");
  await categorySelect.selectOption(eqCategoryValue);
  await page.waitForFunction(()=>/Equity Schemes · Open ended Schemes/.test(document.querySelector("#amfi-monthly-aum-note")?.textContent||""));
  const categoryAum=await page.locator("#amfi-monthly-net-aum").textContent();
  const categoryRows=await page.locator("#amfi-monthly-category-body tr[data-category-key]").count();
  if(!categoryAum || categoryRows<4)throw new Error("Monthly category drilldown did not update.");
  await page.locator("#amfi-monthly-category-body tr[data-category-key]").first().click();
  await page.waitForFunction(()=>document.querySelector("#amfi-monthly-category-filter")?.value!=="__ALL__");
  const monthlyCsvPromise=page.waitForEvent("download");
  await page.locator("#amfi-monthly-export").click();
  const monthlyCsv=await monthlyCsvPromise;
  if(!monthlyCsv.suggestedFilename().endsWith(".csv"))throw new Error("Monthly category AUM CSV export failed.");
  await categorySelect.selectOption("__ALL__");

  const flowsRoute=await openRoute("/flows/","flows","#flows");
  const flowLines=await page.locator("#flows-chart path.series-line").count();
  const flowAxisLabels=await page.locator("#flows-chart text.axis-text").allTextContents();
  const flowDateTicks=flowAxisLabels.filter(x=>/^\d{2}\s+[A-Za-z]/.test(x));
  if(flowDateTicks.length<3 || flowDateTicks.some(x=>!/^[0-9]{2}\s+[A-Za-z]{3}\s+'[0-9]{2}$/.test(x))) throw new Error("Daily FII/DII chart x-axis has inconsistent day-month-year ticks. Labels: "+JSON.stringify(flowDateTicks));
  const methodologyRoute=await openRoute("/methodology/","methodology","#methodology");
  try {
    await page.waitForFunction(()=>document.querySelectorAll("#data-health-body tr").length===9,undefined,{timeout:90000});
  } catch(error) {
    const diagnostic=await page.evaluate(()=>({
      status:document.querySelector("#connection-status")?.textContent?.trim(),
      rows:document.querySelectorAll("#data-health-body tr").length,
      body:document.querySelector("#data-health-body")?.innerText?.trim()
    }));
    throw new Error("Data-health panel failed to render: "+JSON.stringify({diagnostic,apiErrors,dataHealthConsoleErrors})+"; "+error.message);
  }
  const healthMetrics=await page.evaluate(()=>({
    feeds:document.querySelectorAll("#data-health-body tr").length,
    holdings:document.querySelector("#health-holdings-coverage")?.textContent?.trim(),
    changes:document.querySelector("#health-changes-coverage")?.textContent?.trim(),
    stockCoverage:document.querySelector("#health-issuer-coverage")?.textContent?.trim(),
    sourceLinks:document.querySelectorAll("#data-health-body a").length
  }));
  const changeCoverageMatch=String(healthMetrics.changes||"").match(/^(\d+)\/100$/);
  const changeCoverageCount=changeCoverageMatch?Number(changeCoverageMatch[1]):0;
  if(healthMetrics.feeds!==9 || healthMetrics.holdings!=="100/100" || !changeCoverageMatch || changeCoverageCount<90 || changeCoverageCount>100 || healthMetrics.sourceLinks<8) throw new Error("Live data-health panel did not reflect valid current coverage: "+JSON.stringify(healthMetrics));

  // Historical AMC gaps must be disclosed interactively, never presented as zero holdings.
  const holdingsCoverageRow=page.locator("#data-health-body tr").filter({hasText:"Mutual-fund portfolio snapshots"}).first();
  await holdingsCoverageRow.click();
  const gapExplanation=page.locator("#data-health-body .health-explanation-row");
  await gapExplanation.waitFor({state:"visible",timeout:5000});
  const explanationText=await gapExplanation.innerText();
  if(!/Invesco/i.test(explanationText)||!/Bandhan/i.test(explanationText)||!/not evidence.*zero shares/i.test(explanationText))
    throw new Error("Historical AMC coverage explanation is missing or misleading: "+explanationText);
  await holdingsCoverageRow.click();
  if(await gapExplanation.count()!==0)throw new Error("Historical AMC coverage explanation did not collapse on second click.");
  if(await holdingsCoverageRow.getAttribute("role")!=="button" || await holdingsCoverageRow.getAttribute("tabindex")!=="0")
    throw new Error("Historical coverage row is not keyboard accessible.");
  await holdingsCoverageRow.focus();
  await page.keyboard.press("Enter");
  if(await gapExplanation.count()!==1)throw new Error("Enter key did not open historical coverage explanation.");
  await page.keyboard.press("Space");
  if(await gapExplanation.count()!==0)throw new Error("Space key did not close historical coverage explanation.");
  const changesCoverageRow=page.locator("#data-health-body tr").filter({hasText:"Monthly fund holding changes"}).first();
  await changesCoverageRow.click();
  if(await page.locator("#data-health-body .health-explanation-row").count()!==1)
    throw new Error("Monthly holding changes row did not open its historical coverage explanation.");


  // Tablet and mobile navigation/search layouts.
  await page.setViewportSize({width:900,height:900});
  await page.goto(new URL("/stocks/",baseUrl).toString(),{waitUntil:"domcontentloaded",timeout:60000});
  const tabletLayout=await page.evaluate(()=>({
    menuVisible:getComputedStyle(document.querySelector("#mobile-menu-toggle")).display!=="none",
    searchVisible:!!document.querySelector("#global-search-input")&&getComputedStyle(document.querySelector("#global-search-input")).display!=="none",
    overflow:document.documentElement.scrollWidth>window.innerWidth+2
  }));
  if(!tabletLayout.menuVisible||!tabletLayout.searchVisible||tabletLayout.overflow)
    throw new Error("Tablet header/search layout failed: "+JSON.stringify(tabletLayout));
  await page.setViewportSize({width:390,height:844});
  const mobileToggle=page.locator("#mobile-menu-toggle");
  await mobileToggle.waitFor({state:"visible",timeout:30000});
  await mobileToggle.click();
  const mobileExpanded=await mobileToggle.getAttribute("aria-expanded");
  if(mobileExpanded!=="true") throw new Error("Mobile navigation menu did not open.");
  const mobileNavVisible=await page.locator('#primary-nav a[href="/funds/"]').isVisible();
  const mobileNavPlacement=await page.evaluate(()=>{
    const nav=document.querySelector("#primary-nav")?.getBoundingClientRect();
    const search=document.querySelector(".global-search")?.getBoundingClientRect();
    return {navTop:nav?.top??null,searchBottom:search?.bottom??null,belowHeader:!!nav&&!!search&&nav.top>=search.bottom-1};
  });
  if(!mobileNavVisible||!mobileNavPlacement.belowHeader)
    throw new Error("Mobile navigation links are hidden or overlap the search/header: "+JSON.stringify({mobileNavVisible,mobileNavPlacement}));
  await mobileToggle.click();
  const mobileSearch=page.locator("#global-search-input");
  if(!(await mobileSearch.isVisible())) throw new Error("Universal search is not visible on mobile.");
  await mobileSearch.fill("HDFC");
  await page.waitForFunction(()=>document.querySelectorAll("#global-search-results a.global-search-result").length>=4,
    undefined,{timeout:30000});
  const mobileSearchMetrics=await page.evaluate(()=>({
    stockResults:document.querySelectorAll('#global-search-results a[href^="/stocks/"]').length,
    fundResults:document.querySelectorAll('#global-search-results a[href^="/funds/"]').length,
    searchWidth:Math.round(document.querySelector(".global-search")?.getBoundingClientRect().width||0),
    viewportWidth:window.innerWidth
  }));
  if(mobileSearchMetrics.stockResults<2||mobileSearchMetrics.fundResults<1||mobileSearchMetrics.searchWidth<250)
    throw new Error("Mobile universal search failed: "+JSON.stringify(mobileSearchMetrics));
  await page.keyboard.press("Escape");
  if(await page.locator("#global-search-results").isVisible())
    throw new Error("Escape did not dismiss mobile search results.");
  const mobileOverflow=await page.evaluate(()=>document.documentElement.scrollWidth>window.innerWidth+2);
  if(mobileOverflow) throw new Error("Mobile page has horizontal viewport overflow.");

  console.log("HISTORICAL_GAP_KEYBOARD_ACCESSIBILITY","PASS");
  console.log("SMOKE_TEST_VERSION","2026-12-29-11");
  console.log("MOBILE_SEARCH_METRICS",JSON.stringify(mobileSearchMetrics));
  console.log("TABLET_LAYOUT_METRICS",JSON.stringify(tabletLayout));
  console.log("GLOBAL_SEARCH_METRICS",JSON.stringify(globalSearchMetrics));
  console.log("HOME_METRICS",JSON.stringify(homeMetrics));
  console.log("STOCK_METRICS",JSON.stringify(stockMetrics));
  console.log("STOCK_COMPARE_ROWS",compareRows);
  console.log("STOCK_FUND_MOVEMENT_METRICS",JSON.stringify(fundMovementMetrics));
  console.log("STOCK_FUND_CHANGE_FILTERS",JSON.stringify({increasedRows,reducedRows,notComparableOption,notComparableRows}));
  console.log("STOCK_FUND_CHANGES_CSV",fundChangesCsv.suggestedFilename());
  console.log("FUND_DEEP_LINK_URL",fundDeepLinkUrl);
  console.log("STOCK_CSV",stockCsv.suggestedFilename());
  console.log("FUND_METRICS",JSON.stringify(fundMetrics));
  console.log("TOP100_RANKING_HISTORY",JSON.stringify(rankingHistoryMetrics));
  console.log("FUND_OVERLAP_METRICS",JSON.stringify(fundOverlapMetrics));
  console.log("SCREEN_ROWS",screenRows);
  console.log("FII_INCREASED_SCREEN_ROWS",fiiBuyRows);
  console.log("MF_COMPONENT_SCREEN_ROWS",mfRows);
  console.log("PORTFOLIO_ROWS",portfolioRows);
  console.log("PORTFOLIO_MONTH_OPTIONS",JSON.stringify({holdingsMonthOptions,changesMonthOptions}));
  console.log("PORTFOLIO_CONSENSUS_ROWS",portfolioChangeRows);
  console.log("PORTFOLIO_DERIVATIVE_CONSENSUS_ROWS",derivativeConsensusRows);
  console.log("PORTFOLIO_BREADTH_FILTERS",JSON.stringify({buyBreadthRows,sellBreadthRows}));
  console.log("PORTFOLIO_CONSENSUS_CSV",consensusCsv.suggestedFilename());
  console.log("AUM_METRICS",JSON.stringify(aumMetrics));
  console.log("AMFI_CATEGORY_OPTIONS",categoryOptions);
  console.log("AMFI_EQUITY_CATEGORY_AUM",categoryAum);
  console.log("AMFI_MONTHLY_CSV",monthlyCsv.suggestedFilename());
  console.log("FLOW_AXIS_LABELS",JSON.stringify(flowAxisLabels));
  console.log("FLOWS_LINES",flowLines);
  console.log("DATA_HEALTH_METRICS",JSON.stringify(healthMetrics));
  console.log("ROUTES",JSON.stringify([home,stockRoute,fundsRoute,screenRoute,portfolioRoute,aumRoute,flowsRoute,methodologyRoute]));
  console.log("PAGE_ERRORS",JSON.stringify(pageErrors));
  console.log("API_ERRORS",JSON.stringify(apiErrors));
  console.log("FAILED_RESPONSES",JSON.stringify(failedResponses.slice(0,30)));

  if(pageErrors.length || apiErrors.length || failedResponses.length) throw new Error("Browser or API errors detected.");
  if(screenRows<2 || portfolioRows<2 || flowLines<2) throw new Error("A dedicated research page did not load its data.");
  if(aumMetrics.quarterlyBars<1 || aumMetrics.amcRows<1 || !aumMetrics.latest || aumMetrics.latest==="—") throw new Error("AUM page did not load.");
} finally {
  await browser.close();
}
