# 对拍

这里是单独的 uv 环境，只装 backtrader（GPL-3.0）和 RQAlpha，主程序不引用它们。对拍脚本只读取 `data/clean/` 和我们引擎导出的成交记录，再用这两个项目跑同样的数据，逐笔比较。

```powershell
uv run python tests/oracle/export_cases.py   # 在主环境运行，导出用例到 cases/
cd tests/oracle
uv sync
uv run rqalpha download-bundle -d .rqalpha    # 只需一次，约 3.4 GB；没有时只对拍费用
uv run pytest -q
```

`cases/` 和 `.rqalpha/` 含行情数据，只在本机保存，不提交。

结果和差异说明写在 `REPORT.md`。
