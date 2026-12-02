# Jiudianban Market Weather

**Reading market conditions and the direction of fund flows.** Jiudianban echoes the 9:30 a.m. opening of China's A-share market. An independent, free, noncommercial observation tool designed and built by NH.

[Open the daily ETF observatory](https://ninghan-notbot.github.io/jiudianban-weather/) · [Quarterly disclosures](https://ninghan-notbot.github.io/jiudianban-weather/disclosures.html) · [中文](README.md)

Follow 37 ETFs, a deduplicated core of 34 funds, and 12 index baskets. Browse exchange-reported daily shares, changes between consecutive trading dates, estimated net subscriptions, individual fund history, and seven market indexes. The initial daily window contains 31 observed trading dates, October 20 through December 1, 2026. Use the actual date shown in the live product for subsequent updates. All trading dates use Asia/Shanghai.

![Actual desktop screen](desktop.jpg)

Estimated net subscriptions equal the share change multiplied by the same day's unadjusted closing price. This may reflect in-kind creations and redemptions and valuation differences. The interface distinguishes these estimates from turnover, statutory financial consideration, and confirmed institutional transactions. Aggregates require the same trading date and complete coverage. Missing values remain unavailable.

A fixed-pool share index and a zero-position cost scenario cover the observed daily window, with model limits stated in the product. Official end-of-day Shanghai and Shenzhen A-share turnover is shown separately from ETF flows, with market scope and matched dates. Quarterly disclosures remain available as supporting context, with 111 reports across the 37 funds and 37 half-year reports. [Mobile screen](mobile.jpg) · [Share card](share-card.png)

A free GitHub cloud workflow obtains bounded official observations and sends them to the owner's existing Cloudflare Worker and D1 for private validation and calculation. Only the public display data returns to this GitHub Pages site. Scheduled checks run on weekdays at 08:45, 12:55 and 22:05 Asia/Shanghai. A missing market preserves the latest complete observation. Actual executions and coverage are recorded separately from scheduled configuration.

[Sources and scope](DATA_SOURCES.md) · [Release status](RELEASE_STATUS.md) · [Changelog](CHANGELOG.md) · [Actual cloud runs](https://github.com/ninghan-notbot/jiudianban-weather/actions/workflows/daily-source.yml)

The repository contains the presentation assets and public factual summaries. Private research engines, credentials, deployment configuration, and raw archives remain with the owner. Original works are reserved, and third-party components retain their licenses. Information is for market observation and does not constitute investment advice.

Designed & Built by NH · A Strategy Lab Project
