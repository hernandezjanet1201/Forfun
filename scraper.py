import argparse
import json
import re
import sys
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Dict, Iterable, List, Optional
from urllib.parse import urlencode

import requests
from bs4 import BeautifulSoup

USER_AGENT = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/121.0.0.0 Safari/537.36"
)


@dataclass
class Timeframe:
    start: Optional[datetime]
    end: Optional[datetime]

    def contains(self, value: Optional[datetime]) -> bool:
        if value is None:
            return True
        if self.start and value < self.start:
            return False
        if self.end and value > self.end:
            return False
        return True


@dataclass
class CruiseResult:
    cruise_line: str
    sailing_date: Optional[str]
    room_category: Optional[str]
    price: Optional[float]
    raw_price: Optional[str]
    url: str


class ScraperError(RuntimeError):
    pass


def parse_date(raw: Optional[str], date_format: Optional[str]) -> Optional[datetime]:
    if not raw:
        return None
    cleaned = raw.strip()
    if not cleaned:
        return None
    if date_format:
        return datetime.strptime(cleaned, date_format)
    for fmt in ("%b %d, %Y", "%B %d, %Y", "%Y-%m-%d"):
        try:
            return datetime.strptime(cleaned, fmt)
        except ValueError:
            continue
    return None


def parse_price(raw: Optional[str]) -> Optional[float]:
    if not raw:
        return None
    match = re.search(r"([\d,.]+)", raw)
    if not match:
        return None
    number = match.group(1).replace(",", "")
    try:
        return float(number)
    except ValueError:
        return None


def load_config(path: str) -> Dict[str, Any]:
    with open(path, "r", encoding="utf-8") as handle:
        return json.load(handle)


def build_timeframe(payload: Dict[str, Any]) -> Timeframe:
    start_raw = payload.get("start")
    end_raw = payload.get("end")
    start = parse_date(start_raw, "%Y-%m-%d") if start_raw else None
    end = parse_date(end_raw, "%Y-%m-%d") if end_raw else None
    return Timeframe(start=start, end=end)


def fetch(session: requests.Session, url: str, timeout_s: int) -> str:
    response = session.get(url, timeout=timeout_s)
    response.raise_for_status()
    return response.text


def select_text(element, selector: str, attr: str) -> Optional[str]:
    target = element.select_one(selector)
    if not target:
        return None
    if attr == "text":
        return target.get_text(strip=True)
    return target.get(attr)


def extract_results(
    cruise_line: str,
    url: str,
    html: str,
    selectors: Dict[str, Any],
    timeframe: Timeframe,
) -> List[CruiseResult]:
    soup = BeautifulSoup(html, "html.parser")
    listing_selector = selectors.get("listings_selector")
    if not listing_selector:
        raise ScraperError(f"Missing listings_selector for {cruise_line}")
    listings = soup.select(listing_selector)
    fields = selectors.get("fields", {})
    results: List[CruiseResult] = []
    for listing in listings:
        date_raw = None
        date_field = fields.get("sailing_date")
        date_format = None
        if date_field:
            date_format = date_field.get("date_format")
            date_raw = select_text(
                listing,
                date_field.get("selector", ""),
                date_field.get("attr", "text"),
            )
        sailing_date = parse_date(date_raw, date_format)
        if not timeframe.contains(sailing_date):
            continue
        room_field = fields.get("room_category")
        room_category = None
        if room_field:
            room_category = select_text(
                listing,
                room_field.get("selector", ""),
                room_field.get("attr", "text"),
            )
        price_field = fields.get("price")
        price_raw = None
        price = None
        if price_field:
            price_raw = select_text(
                listing,
                price_field.get("selector", ""),
                price_field.get("attr", "text"),
            )
            price = parse_price(price_raw)
        results.append(
            CruiseResult(
                cruise_line=cruise_line,
                sailing_date=date_raw,
                room_category=room_category,
                price=price,
                raw_price=price_raw,
                url=url,
            )
        )
    return results


def iterate_pages(base_url: str, pagination: Dict[str, Any]) -> Iterable[str]:
    if not pagination:
        yield base_url
        return
    page_param = pagination.get("page_param", "page")
    start = int(pagination.get("start", 1))
    end = int(pagination.get("end", start))
    for page in range(start, end + 1):
        query = pagination.get("query", {}).copy()
        query[page_param] = page
        yield f"{base_url}&{urlencode(query)}" if "?" in base_url else f"{base_url}?{urlencode(query)}"


def build_url(template: str, timeframe: Timeframe) -> str:
    start = timeframe.start.strftime("%Y-%m-%d") if timeframe.start else ""
    end = timeframe.end.strftime("%Y-%m-%d") if timeframe.end else ""
    return template.format(start=start, end=end)


def scrape(config: Dict[str, Any]) -> List[CruiseResult]:
    timeframe = build_timeframe(config.get("timeframe", {}))
    cruise_lines = config.get("cruise_lines", [])
    if not cruise_lines:
        raise ScraperError("No cruise_lines configured")
    timeout_s = int(config.get("timeout_s", 20))
    headers = {"User-Agent": USER_AGENT}
    results: List[CruiseResult] = []
    with requests.Session() as session:
        session.headers.update(headers)
        for cruise_line in cruise_lines:
            name = cruise_line.get("name", "Unknown")
            template = cruise_line.get("url_template")
            if not template:
                raise ScraperError(f"Missing url_template for {name}")
            selectors = cruise_line.get("selectors", {})
            pagination = cruise_line.get("pagination", {})
            base_url = build_url(template, timeframe)
            for url in iterate_pages(base_url, pagination):
                html = fetch(session, url, timeout_s)
                results.extend(extract_results(name, url, html, selectors, timeframe))
    return results


def write_output(results: List[CruiseResult], path: str) -> None:
    payload = [
        {
            "cruise_line": result.cruise_line,
            "sailing_date": result.sailing_date,
            "room_category": result.room_category,
            "price": result.price,
            "raw_price": result.raw_price,
            "url": result.url,
        }
        for result in results
    ]
    with open(path, "w", encoding="utf-8") as handle:
        json.dump(payload, handle, indent=2)


def parse_args(argv: List[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Scrape cruise prices by room category using BeautifulSoup."
    )
    parser.add_argument("--config", required=True, help="Path to config JSON")
    parser.add_argument(
        "--output",
        default="cruise_prices.json",
        help="Path to write JSON results",
    )
    return parser.parse_args(argv)


def main(argv: List[str]) -> int:
    args = parse_args(argv)
    config = load_config(args.config)
    try:
        results = scrape(config)
    except (requests.RequestException, ScraperError, ValueError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    write_output(results, args.output)
    print(f"Wrote {len(results)} results to {args.output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
