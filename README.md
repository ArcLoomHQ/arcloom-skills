# arcloom-skills

发现本地 Skill 目录，按需加载操作说明，并保留正文摘要用于追踪。

**Python 3.9+** · [版本 0.1.3](pyproject.toml) · [源码](src/) · [ArcLoom 内核](https://github.com/ArcLoomHQ/arcloom) · [Apache-2.0](LICENSE)

## 安装

在 [ArcLoomHQ](https://github.com/ArcLoomHQ) 下检出以下依赖仓库，与本仓库放在同一级目录。安装命令包含下方示例和测试所需的本地组件。

[arcloom](https://github.com/ArcLoomHQ/arcloom)、[arcloom-single-tool](https://github.com/ArcLoomHQ/arcloom-single-tool)、[arcloom-documents](https://github.com/ArcLoomHQ/arcloom-documents)、[arcloom-jsonl](https://github.com/ArcLoomHQ/arcloom-jsonl)

激活虚拟环境，在本仓库根目录执行。

```shell
python -m pip install ../arcloom ../arcloom-single-tool ../arcloom-documents ../arcloom-jsonl ".[test]"
```

## 快速开始

创建一个最小 Skill 并验证发现结果。将以下代码保存到临时目录下的 `demo.py`，用当前环境执行 `python demo.py`。

```python
from pathlib import Path
from tempfile import TemporaryDirectory
from arcloom_skills import discover

with TemporaryDirectory() as folder:
    skill = Path(folder) / "verify"
    skill.mkdir()
    text = "---\nname: verify\ndescription: Check evidence\n---\nRead the source."
    (skill / "SKILL.md").write_text(text, encoding="utf8")
    print(discover(Path(folder))[0].name)
```

预期输出

```text
verify
```

## 使用说明

### 控制可用版本

`local_skills(root, approved=["verify"], pins={"verify": digest})` 只挂载指定名称与摘要的技能。正文变化后重新读取会报告 skill_revision_changed。可用 requires-tools 列出必需工具，宿主在模型输入前隐藏缺少依赖的技能。此机制只控制发现，调用权限仍使用 ToolAccess。`adherence(history, name, expected_tools)` 分别报告 not_loaded、loaded_only 和 followed，检查执行顺序，语义正确性仍需独立判分。

`local_skills(directory)` 将本地技能目录注册为加载工具。选中后把正文和 SHA-256 写入工具观察。测试环境可运行 `python examples/demo.py` 查看加载和未加载两种路径。

### 技能选择

在 `SKILL.md` 头部用字符串列表声明 `scenarios`、`requires-tools`、`requires-permissions` 和 `conflicts`。例如 `local_skills(root, scenario="reports", grants=["read"], tools=["lookup"], priority=["review"])`。宿主提供场景、授权和工具清单，`select_skills(discover(root), ...)` 返回选中项和跳过原因。互斥声明单向也有效，先按显式顺序，再按名称。声明工具依赖的技能还会核对运行里可见的工具。此筛选不授予真实工具权限，执行前仍由宿主授权。正文继续按需加载，元数据变化会拒绝本次加载。

## 测试与验证

在仓库根目录运行[测试用例](tests/)。

```shell
python -m unittest discover -s tests -v
```

上面的快速示例和回归测试不需要远程模型凭据。提交问题时请附上 Python 版本、最小输入和预期结果，并删去本地凭据与用户数据。

## 许可证

本项目采用 [Apache License 2.0](LICENSE)，SPDX 标识为 `Apache-2.0`。
