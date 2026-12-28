# 配置文件第二版改动

沿用 [第一版 config-files.md](../../001-backtest-v1/contracts/config-files.md)。

## universe.yaml

美股条目增加可选的 `cik` 和 `valuation_note`：

```yaml
  - {symbol: AAPL, name: 苹果, market: US, board: US, cik: "0000320193"}
  - {symbol: TSM, name: 台积电, market: US, board: US,
     valuation_note: "只按年报以新台币申报，并以存托凭证交易，算不出可比的每日市盈率"}
```

- 有 `cik` 的才下载财报；`cik` 为 10 位数字字符串。
- `cik` 和 `valuation_note` 不能同时出现。

`sources` 增加财报来源：

```yaml
sources:
  US: {primary: yfinance, verify: akshare_sina_us, fundamentals: sec}
sec_user_agent: "capital-backtest local research (本机使用者的联系邮箱)"
```

`sec_user_agent` 是 SEC 要求的访问标识（research.md R1），只在下载财报时发送。

指数仍由 `board: INDEX` 标明；BaoStock 和新浪适配器都按它判断（research.md R10）。

## fees.yaml

格式不变。每个市场里哪些字段可以在回测页修改，由程序按 research.md R9 固定，不放在配置里。
