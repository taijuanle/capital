# 对拍

这里是单独的 uv 环境，只装 backtrader（GPL-3.0）和 RQAlpha，主程序不引用它们。对拍脚本只读取 `data/clean/` 和我们引擎导出的成交记录，再用这两个项目跑同样的数据，逐笔比较。

```powershell
cd tests/oracle
uv sync
uv run pytest -q
```

结果和差异说明写在 `REPORT.md`。
