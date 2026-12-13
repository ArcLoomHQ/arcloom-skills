# arcloom-skills

`local_skills(directory)` 将本地技能目录注册为加载工具。选中后把正文和 SHA-256 写入工具观察。测试环境可运行 `python examples/demo.py` 查看加载和未加载两种路径。

## 安装和验证

Python 3.9+。在当前仓库根目录运行。下列命令假设依赖仓库已按原名检出到同级目录。

```shell
python -m pip install ../arcloom ../arcloom-documents ../arcloom-jsonl ../arcloom-single-tool ".[test]"
python -m unittest discover -s tests -v
```

[ArcLoom 核心](https://github.com/ArcLoomHQ/arcloom)
