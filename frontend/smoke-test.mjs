import { chromium } from "playwright";

const url = process.env.DASHBOARD_URL || "https://institutional-money-tracker.pages.dev/";
const browser = await chromium.launch({ headless: true });
const page = await browser.newPage({ viewport: { width: 1440, height: 1000 } });
const pageErrors = [];
const consoleErrors = [];
const failedResponses = [];
page.on("pageerror", error => pageErrors.push(error.message));
page.on("console", message => {
  if (message.type() === "error") consoleErrors.push(message.text());
});
page.on("response", response => {
  if (response.status() >= 400) failedResponses.push(response.status() + " " + response.url());
});

try {
  const response = await page.goto(url + (url.includes("?") ? "&" : "?") + "cacheBust=" + Date.now(), { waitUntil: "domcontentloaded", timeout: 60000 });
  await page.waitForTimeout(15000);
  const metrics = await page.evaluate(() => {
    const read = selector => document.querySelector(selector)?.textContent?.trim() || null;
    return {
      title: document.title,
      bodyText: document.body?.innerText?.slice(0, 1800) || null,
      status: read("#connection-status"),
      stocksWithOwnership: read("#kpi-stocks"),
      quarterlyDisclosureRows: read("#kpi-records"),
      top100Coverage: read("#kpi-coverage"),
      selectedStock: read("#selected-stock-name"),
      selectedSymbol: read("#selected-stock-symbol"),
      stockHistoryRows: document.querySelectorAll("#stock-history-body tr").length,
      ownershipChartPaths: document.querySelectorAll("#stock-ownership-chart path.series-line").length,
      positionValueChartBars: document.querySelectorAll("#stock-value-chart rect.bar-mark").length,
      shareChangeChartBars: document.querySelectorAll("#stock-change-chart rect.bar-mark").length,
      stockHistoryColumns: document.querySelectorAll("#stock-history-body tr:first-child td").length,
      fiiPositionValue: read("#stock-fii-value"),
      diiPositionValue: read("#stock-dii-value"),
      mutualFundPositionValue: read("#stock-mf-value"),
      investorViewTabs: document.querySelectorAll("[data-owner-view]").length,
      sharesChartPaths: document.querySelectorAll("#stock-shares-chart path.series-line").length,
      screenerRows: document.querySelectorAll("#screener-body tr").length,
      rankingRows: document.querySelectorAll("#top-funds-body tr").length,
      holdingsRows: document.querySelectorAll("#holdings-body tr").length,
      flowChartPaths: document.querySelectorAll("#flows-chart path.series-line").length,
      navRows: document.querySelectorAll("#live-funds-body tr").length,
      aumLatest: read("#aum-total-latest"),
      aumGrowth: read("#aum-growth-three-year"),
      aumAmcRows: document.querySelectorAll("#aum-amc-body tr").length,
      aumTrendPaths: document.querySelectorAll("#top100-aum-chart path.series-line").length,
      stockFundCount: read("#stock-fund-count"),
      stockFundChartBars: document.querySelectorAll("#stock-fund-chart rect.bar-mark").length,
      coverageSummary: read("#coverage-summary"),
      configPresent: !!window.APP_CONFIG,
      appScriptLoaded: [...document.scripts].some(s => s.src.includes("app.js"))
    };
  });
  console.log("LIVE_DASHBOARD_SMOKE_TEST_VERSION", "2026-12-26-6");
  console.log("HTTP_STATUS", response?.status());
  console.log("DASHBOARD_METRICS", JSON.stringify(metrics));
  const firstFundRow = page.locator("#top-funds-body tr[data-fund-id]").first();
  if (await firstFundRow.count()) {
    await firstFundRow.click();
    await page.waitForFunction(() => {
      const name = document.querySelector("#selected-fund-name")?.textContent?.trim();
      return name && name !== "Select a fund from the Top 100 ranking" &&
        document.querySelectorAll("#fund-nav-chart path.series-line").length > 0;
    }, undefined, { timeout: 90000 });
  }
  const fundMetrics = await page.evaluate(() => ({
    selectedFund: document.querySelector("#selected-fund-name")?.textContent?.trim() || null,
    fundNavPaths: document.querySelectorAll("#fund-nav-chart path.series-line").length,
    fundAumPaths: document.querySelectorAll("#fund-aum-chart path.series-line").length,
    fundPositionRows: document.querySelectorAll("#fund-positions-body tr").length,
    fundChangeRows: document.querySelectorAll("#fund-changes-body tr").length
  }));
  console.log("FUND_DETAIL_METRICS", JSON.stringify(fundMetrics));
  console.log("PAGE_ERRORS", JSON.stringify(pageErrors));
  console.log("CONSOLE_ERRORS", JSON.stringify(consoleErrors));
  console.log("FAILED_RESPONSES", JSON.stringify(failedResponses.slice(0, 40)));

  const routeChecks = [];
  for (const [path, pageType, target] of [
    ["/stocks/", "stocks", "#stock-lab"],
    ["/funds/", "funds", "#fund-lab"],
    ["/screeners/", "screeners", "#stock-screener"],
    ["/portfolios/", "portfolios", "#portfolio"],
    ["/aum/", "aum", "#aum-intelligence"],
    ["/flows/", "flows", "#flows"],
    ["/methodology/", "methodology", "#methodology"]
  ]) {
    const routeResponse = await page.goto(new URL(path, url).toString(), { waitUntil: "domcontentloaded", timeout: 60000 });
    const routeResult = await page.evaluate(({pageType,target}) => ({
      pageType: document.body?.dataset?.page || null,
      targetVisible: !!document.querySelector(target) && getComputedStyle(document.querySelector(target)).display !== "none",
      title: document.title,
      navLinks: document.querySelectorAll(".topbar nav a").length
    }), {pageType,target});
    routeChecks.push({path,http:routeResponse?.status(),...routeResult});
    if (!routeResponse || routeResponse.status() >= 400 || routeResult.pageType !== pageType || !routeResult.targetVisible) {
      throw new Error("Dedicated page route did not load correctly: "+path+" "+JSON.stringify(routeResult));
    }
  }
  console.log("MULTI_PAGE_ROUTE_CHECKS", JSON.stringify(routeChecks));


  if (response && response.status() >= 400) throw new Error("Cloudflare Pages returned HTTP " + response.status());
  if (pageErrors.length) throw new Error("Dashboard JavaScript runtime errors detected.");
  if (consoleErrors.length || failedResponses.some(x => /\/rest\/v1\//.test(x))) {
    throw new Error("Dashboard reported browser-console or API errors.");
  }
  if (!metrics.configPresent || !metrics.appScriptLoaded) throw new Error("Dashboard configuration or app script did not load.");
  if (!metrics.status || !/Live data connected/i.test(metrics.status)) {
    throw new Error("Dashboard did not become ready. See DASHBOARD_METRICS and FAILED_RESPONSES above.");
  }
  if (Number(String(metrics.stocksWithOwnership || "0").replace(/,/g, "")) < 100) throw new Error("Stock-level ownership directory did not load.");
  if (!metrics.selectedStock || metrics.selectedStock === "Select a stock") throw new Error("Automatic stock selection did not work.");
  if (metrics.shareChangeChartBars < 2) throw new Error("Disclosed share-change bar chart did not render.");
  if (metrics.positionValueChartBars < 2) throw new Error("FII/DII position value bar chart did not render.");
  if (!metrics.mutualFundPositionValue || metrics.mutualFundPositionValue === "—") throw new Error("Mutual-fund position value did not load.");
  if (!metrics.top100Coverage || metrics.top100Coverage === "—") throw new Error("Top 100 portfolio coverage did not load.");
  if (!metrics.aumLatest || metrics.aumLatest === "—" || metrics.aumTrendPaths < 1) throw new Error("Top 100 AUM trend did not load.");
  if (metrics.aumAmcRows < 1) throw new Error("AMC AUM concentration did not load.");
  if (metrics.stockFundChartBars < 12) throw new Error("Monthly stock fund-exposure bars did not load.");
  if (metrics.investorViewTabs !== 4) throw new Error("Independent FII, DII and mutual-fund view selector did not load.");
  if (!fundMetrics.selectedFund || fundMetrics.fundNavPaths < 1 || fundMetrics.fundAumPaths < 1) throw new Error("Fund detail research view did not load.");
} finally {
  await browser.close();
}