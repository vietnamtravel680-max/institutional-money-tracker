import { chromium } from "playwright";

const url = process.env.DASHBOARD_URL || "https://institutional-money-tracker.pages.dev/";
const browser = await chromium.launch({ headless: true });
const page = await browser.newPage({ viewport: { width: 1440, height: 1000 } });
const pageErrors = [];
const consoleErrors = [];
page.on("pageerror", error => pageErrors.push(error.message));
page.on("console", message => {
  if (message.type() === "error") consoleErrors.push(message.text());
});
page.on("response", response => {
  if (response.status() >= 500 && response.url().includes("/rest/v1/")) {
    consoleErrors.push("Supabase HTTP " + response.status() + " " + response.url());
  }
});

try {
  await page.goto(url + (url.includes("?") ? "&" : "?") + "cacheBust=" + Date.now(), { waitUntil: "domcontentloaded", timeout: 60000 });
  await page.waitForFunction(() => {
    const status = document.querySelector("#connection-status")?.textContent || "";
    const stocks = document.querySelector("#kpi-stocks")?.textContent?.trim();
    return /Live data connected/i.test(status) && stocks && stocks !== "—";
  }, undefined, { timeout: 120000 });
  await page.waitForTimeout(4000);

  const metrics = await page.evaluate(() => {
    const read = selector => document.querySelector(selector)?.textContent?.trim() || null;
    return {
      status: read("#connection-status"),
      stocksWithOwnership: read("#kpi-stocks"),
      quarterlyDisclosureRows: read("#kpi-records"),
      top100Coverage: read("#kpi-coverage"),
      latestMarketNet: read("#kpi-flow"),
      selectedStock: read("#selected-stock-name"),
      selectedSymbol: read("#selected-stock-symbol"),
      latestStockQuarter: read("#selected-stock-date"),
      stockHistoryRows: document.querySelectorAll("#stock-history-body tr").length,
      ownershipChartPaths: document.querySelectorAll("#stock-ownership-chart path.series-line").length,
      sharesChartPaths: document.querySelectorAll("#stock-shares-chart path.series-line").length,
      stockFundChartPaths: document.querySelectorAll("#stock-fund-chart path.series-line").length,
      screenerRows: document.querySelectorAll("#screener-body tr").length,
      rankingRows: document.querySelectorAll("#top-funds-body tr").length,
      holdingsRows: document.querySelectorAll("#holdings-body tr").length,
      flowChartPaths: document.querySelectorAll("#flows-chart path.series-line").length,
      navRows: document.querySelectorAll("#live-funds-body tr").length,
      coverageSummary: read("#coverage-summary")
    };
  });
  console.log("LIVE_DASHBOARD_SMOKE_TEST_VERSION", "2026-12-26-4");
  console.log("DASHBOARD_METRICS", JSON.stringify(metrics));
  console.log("PAGE_ERRORS", JSON.stringify(pageErrors));
  console.log("CONSOLE_ERRORS", JSON.stringify(consoleErrors));

  if (pageErrors.length) throw new Error("Dashboard JavaScript runtime errors detected.");
  if (consoleErrors.some(x => /Supabase HTTP 5|57014|statement timeout|Failed to fetch/i.test(x))) {
    throw new Error("Dashboard data API errors or statement timeouts detected.");
  }
  if (Number(String(metrics.stocksWithOwnership || "0").replace(/,/g, "")) < 100) throw new Error("Stock-level ownership directory did not load.");
  if (!metrics.selectedStock || metrics.selectedStock === "Select a stock") throw new Error("Automatic stock selection did not work.");
  if (Number(String(metrics.top100Coverage || "0").split("/")[0]) < 1) throw new Error("Top 100 portfolio coverage did not load.");
  if (!metrics.status || !/Live data connected/i.test(metrics.status)) throw new Error("Dashboard did not report a live data connection.");
} finally {
  await browser.close();
}