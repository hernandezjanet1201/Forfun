# Forfun

This repository contains a configurable cruise price scraper built with `requests` and BeautifulSoup.

## Setup

```bash
pip install -r requirements.txt
```

## Configure

Edit `sample_config.json` with the cruise lines you want to scrape:

- `url_template` can include `{start}` and `{end}` which are replaced with the timeframe dates.
- `selectors.listings_selector` should match each sailing card.
- `selectors.fields.*` define how to capture the sailing date, room category, and price.

## Run

```bash
python scraper.py --config sample_config.json --output cruise_prices.json
```

The output file will contain a JSON array of results. Each entry includes the cruise line, sailing date,
room category, parsed numeric price (if found), raw price text, and the source URL.

## Notes

Be sure to respect the cruise line's terms of service and robots.txt. Many cruise sites use client-side
rendering; if the HTML does not include pricing data, you may need to target an API endpoint or use a
headless browser instead.
