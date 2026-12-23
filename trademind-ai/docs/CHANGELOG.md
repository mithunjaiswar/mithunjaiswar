# Changelog

## 1.1.0 (24 Dec 2026)
Added: INDmoney, Angel One and Groww (read-only); INDmoney live prices and intraday candles; F&O tracking; PDF contract notes; SENSEX and BSE indices; quarterly results from NSE filings; IPO documents; mutual fund overlap; push notifications; automatic database upgrade.

Fixed: Dhan F&O trades were read as equity trades. Broker login codes now travel in the URL fragment, which is never sent to a server.

## 1.0.0 (24 Dec 2026)
First complete version: 30 sections, API, automation, tests, Docker.

Found and fixed during testing: encrypted backup failed to create; candle details broke after a timeframe change; repeated NSE dividends counted twice; overview wider than the phone screen; trade list skipped its first page; times shown in UTC.
