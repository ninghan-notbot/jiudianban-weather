# Jiudianban Market Weather

**Reading market conditions and the direction of fund activity.** “Jiudianban” echoes the 9:30 a.m. opening of China's A-share market. An independent, free, noncommercial observation tool.

[Live observatory](https://ninghan-notbot.github.io/jiudianban-weather/) · [Quarterly disclosures](https://ninghan-notbot.github.io/jiudianban-weather/disclosures.html) · [中文](README.md)

Explore **37 ETFs, a deduplicated core of 34 funds, and 12 index baskets**. The homepage provides the latest 31 observed trading dates. Historical views cover **260 trading dates**, month/year archives and 1/5/20/120/250-day or year-to-date share changes. No account or installation is required.

![Actual desktop interface](desktop.jpg)

The monetary measure is **the change in shares between consecutive verified trading dates multiplied by the same date's statutory unit NAV**. It is a NAV-valued share change, not a closing-price estimate, cash flow, turnover or confirmed institutional transaction. Aggregates require complete same-date coverage. Overlapping baskets are not added together.

Check the live site for the latest archived ETF trading date and actual NAV coverage. Trading dates use Asia/Shanghai. In the archive documented here, all 37 funds had verified same-date NAVs on the most recent verified date. Shanghai NAV coverage was limited to that date, while 16 Shenzhen funds had 31 observed NAV dates. Missing historical NAVs remain unavailable, and share analysis remains available. The longer share archive starts on November 6, 2025.

Margin-financing and securities-lending views include 260 observed daily reports, adjacent-day and 20-trading-day changes, separate exchange statistics, 2012–2025 year-end samples and 179 monthly closing records. These are distinct reporting series. Published discrepancies are preserved; no intramonth highs or lows are invented. Quarterly shares and half-year statutory consideration remain separate supporting views.

[Mobile interface](mobile.jpg) · [Share card screenshot](share-card.png)

Share a link to the selected fund and date. In the release candidate, the card is generated locally in the browser and contains only the product identity and a QR code linking to the official site. WeChat users can share through its upper-right menu. Failed feedback submissions preserve the draft. Daily entry visits and pageviews are aggregated by channel. Pageviews are also grouped by page, country or region, and device type, without persistent visitor identifiers. Marked QA traffic is counted separately.

## Data and implementation

Existing free cloud jobs obtain bounded public originals. Private validation and calculation produce only approved factual summaries for the static website. Public visitors do not need the private research API. Actual publication dates, missing values and coverage are displayed; scheduled configuration is distinguished from successful execution. Acceptance of automatic runs across three consecutive valid A-share trading days remains under observation. [Update workflow](https://github.com/ninghan-notbot/jiudianban-weather/actions/workflows/daily-source.yml)

Public views use fund shares, statutory-NAV estimates and permitted statistics. Full intraday replay, per-fund same-time turnover series, price-based cost models and futures participant rankings remain private research features. Public intraday context is limited to one core pool’s after-close overview and discrete advance/decline counts. Anomaly classification requires four complete historical same-time baselines; insufficient coverage produces no conclusion. Intraday full-day turnover forecasting is also unavailable publicly. Public acceptance of the full F01–F24 feature set remains incomplete. No simulations fill these gaps. The market panel separately quotes one latest end-of-day point and daily change for each of seven indexes, plus bounded Shanghai/Shenzhen A-share turnover for the latest and necessary comparison date. Dates are explicit and separate from ETF-share dates. This is a limited factual-quotation assessment, not an express redistribution licence. Official index links and original-provider components remain separate.

[Sources and scope](DATA_SOURCES.md) · [Release status](RELEASE_STATUS.md) · [Changelog](CHANGELOG.md)

Bounded quotation of disclosed facts is not a blanket database-redistribution or future commercial-use licence. This project has no official affiliation and makes no insider-information or return promises. It is not investment advice. Original works retain their rights; third-party components retain their licences. This repository presents suitable frontend assets, factual summaries and portfolio materials. Credentials, private configuration, originals and core engines remain with the owner.

Designed & Built by NH
