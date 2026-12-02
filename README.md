# 韭点半气象站

**涨跌有冷暖，资金有风向。** “韭点半”谐音 A 股九点半开盘。NH 制作的独立、免费、非商业公众市场观察工具。

[打开每日 ETF 观察台](https://ninghan-notbot.github.io/jiudianban-weather/) · [季度披露观察](https://ninghan-notbot.github.io/jiudianban-weather/disclosures.html) · [English](README.en.md)

每日观察覆盖 **37 只 ETF、34 只核心、12 个指数篮子**。可按日期查份额增减、按同日收盘价估算的净申赎、单只基金历史和指数走势。首发接入 2026 年 10 月 20 日至 12 月 1 日共 31 个真实交易日，后续以页面实际数据日期为准。日期和行情时刻采用 Asia/Shanghai。

![每日 ETF 桌面实屏](desktop.jpg)

交易所日份额按原表范围与精度展示。净申赎估算为连续交易日份额差乘当日未复权收盘价，可包含实物申赎及估值误差。它与二级市场成交额、财务报告实际对价、特定机构交易有各自口径。沪深同日覆盖齐备后才提供全池合计，缺失字段保留空缺。

可切换基金、指数篮子和历史日期，查看日份额、差分、估算、收盘与 MA60。七个有效指数采用官网日线。37 只基金的 111 份季度记录、37 份半年报告对价继续作为辅助内容。固定池份额指数与零仓成本模拟覆盖本次真实日频窗口，模型限制在页面直接列出。[手机实屏](mobile.jpg) · [分享图卡](share-card.png)

## 数据如何更新

GitHub 免费云任务低频取得两所公开原表，通过本项目专用凭据送入本人 Cloudflare Worker 和 D1，私有计算后只将供网页绘图的有限事实及统计保存至静态站。公众访问沿用原 GitHub Pages，无需登录。自动任务安排在北京时间工作日 08:45、12:55、22:05，按官方实际披露日期验收；任一市场未齐时保留最近完整日。深市原生云采集继续运行。源码配置与研究数据库由业主私下管理。

[数据来源与使用范围](DATA_SOURCES.md) · [实际发布状态](RELEASE_STATUS.md) · [版本记录](CHANGELOG.md) · [自动更新运行记录](https://github.com/ninghan-notbot/jiudianban-weather/actions/workflows/daily-source.yml)

原创界面、浏览器必需资源、公开数据摘要和作品说明可在本仓库查看。第三方组件保留原许可，原创作品保留权利。完整采集校验、研究引擎、部署配置和凭据由业主私下管理。观察信息不构成投资建议。

Designed & Built by NH · A Strategy Lab Project
