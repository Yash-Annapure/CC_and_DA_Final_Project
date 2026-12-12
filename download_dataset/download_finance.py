"""Download the two BTS cost datasets into data/finance/ (gitignored):

  1. Form 41 Schedule P-5.2 (quarterly aircraft operating expenses per carrier: crew, fuel, maintenance,
     ownership...) for YEARS  ->  data/finance/p52_<year>.csv
  2. Frontier's monthly fuel cost and consumption (scheduled service) from transtats.bts.gov/fuel.asp
     ->  data/finance/frontier_fuel_monthly.csv   (gallons and cost in thousands, as BTS publishes them)

Setup (once):  pip install playwright  &&  python -m playwright install chromium
Run:           python download_dataset/download_finance.py
Uses Playwright's async API: its sync API breaks on some Python 3.13 builds (greenlet).
"""
import asyncio
import csv
import io
import re
import zipfile
from pathlib import Path

from playwright.async_api import async_playwright

OUT = Path(__file__).resolve().parent.parent / "data" / "finance"
YEARS = ["2024", "2025", "2026"]
P52_URL = "https://www.transtats.bts.gov/DL_SelectFields.aspx?gnoyr_VQ=FMK&QO_fu146_anzr=Nv4%20Pn44vr4%20Sv0n0pvny"
FUEL_URL = "https://www.transtats.bts.gov/fuel.asp"
MONTHS = ["January", "February", "March", "April", "May", "June", "July",
          "August", "September", "October", "November", "December"]


async def download_p52(page, year):
    dest = OUT / f"p52_{year}.csv"
    if dest.exists():
        return f"skip {dest.name}"
    await page.goto(P52_URL, timeout=120000)
    # tick every field (some checkboxes are hidden, so set them directly), but not the "prezipped file" option
    await page.evaluate("document.querySelectorAll('input[type=checkbox]')"
                        ".forEach(b => { if (!/zip/i.test(b.id)) b.checked = true; })")
    await page.select_option("#cboYear", label=year)
    await page.select_option("#cboPeriod", label="All Quarters")
    async with page.expect_download(timeout=300000) as dl:
        await page.click("#btnDownload")
    archive = zipfile.ZipFile(io.BytesIO(Path(await (await dl.value).path()).read_bytes()))
    # the zip also holds a small field-glossary CSV; the data is the largest one
    csv_name = max((i for i in archive.infolist() if i.filename.lower().endswith(".csv")),
                   key=lambda i: i.file_size).filename
    dest.write_bytes(archive.read(csv_name))
    return f"ok   {dest.name} ({dest.stat().st_size / 1e3:.0f} KB)"


async def download_frontier_fuel(page):
    dest = OUT / "frontier_fuel_monthly.csv"
    await page.goto(FUEL_URL, timeout=120000)
    f9 = next(o for o in await page.locator("#Carrier option").all_inner_texts() if "[F9]" in o)
    await page.select_option("#Carrier", label=f9)
    await page.select_option("#Service", label="Scheduled Service")
    await page.locator("button[type=submit]").last.click()
    await page.wait_for_load_state("networkidle")
    # Data rows look like: 2026 | May | 32,667 | 130,669 | 4.00 | 1,331 | 5,681 | 4.27 | 33,999 | 136,350 | 4.01
    rows = []
    for text in await page.locator("table tr").all_inner_texts():
        cells = [c.strip() for c in text.split("\t")]
        if len(cells) == 11 and re.fullmatch(r"20\d\d", cells[0]) and cells[1] in MONTHS:
            nums = [None if c in ("-", "") else float(c.replace(",", "")) for c in cells[2:]]
            rows.append([int(cells[0]), MONTHS.index(cells[1]) + 1, *nums])
    if not rows:
        raise RuntimeError("no monthly rows found on the fuel page: layout changed?")
    with dest.open("w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["year", "month",
                    "dom_gallons_k", "dom_cost_k_usd", "dom_usd_per_gallon",
                    "intl_gallons_k", "intl_cost_k_usd", "intl_usd_per_gallon",
                    "total_gallons_k", "total_cost_k_usd", "total_usd_per_gallon"])
        w.writerows(rows)
    return f"ok   {dest.name} ({len(rows)} months, {rows[0][0]}-{rows[-1][0]})"


async def main():
    OUT.mkdir(parents=True, exist_ok=True)
    async with async_playwright() as p:
        page = await (await p.chromium.launch()).new_page()
        print(await download_frontier_fuel(page), flush=True)
        for year in YEARS:
            print(await download_p52(page, year), flush=True)


if __name__ == "__main__":
    asyncio.run(main())
