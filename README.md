# proteus8-auto-layout

**Proteus 8（`.pdsprj`）网络标号对齐、引线避障、位号自动排版与 7 维几何碰撞审计引擎**（基于 `proteus-automatic-api==0.2.0` 与 `.DSN` 二进制符号几何解析）。

> **清晰定位与边界**：本项目**不是**全自动器件摆放（Auto-Place）或全局布线器（Auto-Router）——器件的大致分区坐标由调用方或 AI 给出；本引擎专注解决用 Python/AI 生成 Proteus 8 原理图时最痛的**「排版与自检」问题**：精准提取芯片真实外框、网络标号防压线、密集引脚正交扇出、防引线穿芯、位号/参数无碰撞排布，以及 7 维几何碰撞审计 + SVG 矢量体检。
>
> **推荐结合 AI 编程助手（Antigravity、Cursor、Claude Code、Codex 等）使用**：让 AI 负责电路拓扑与分区坐标，本引擎兜底所有标号、引线、位号零重叠与体检，**一键生成整洁、可直接打开运行的 `.pdsprj` 仿真文件**。

---

## 项目简介：市面上有没有类似项目？我们能做到什么？

### 1. 市面上现有的方案与局限
Proteus 官方长期未开放面向脚本的原理图绘制 API，目前市面上/开源社区主要有两类方案：
- **传统 UI 自动化 / Computer Use（如 PyAutoGUI、键鼠宏）**：通过模拟鼠标点击和拖拽画图，极易受屏幕分辨率、缩放比例、中文/英文界面差异影响，速度慢且极不稳定。
- **底层二进制读写库（如开源的 `proteus-automatic-api` / `proteus-skills`）**：近期社区已经打通了用 Python 直接读写 `.pdsprj` 文件并驱动 AI 建图的能力，解决了**“能不能用代码生成 `.pdsprj`”**的问题。但在实际生成中等复杂度单片机电路（如 10~20+ 器件、多引脚 MCU）时，直接调用底层库仍面临**“能生成但图纸凌乱不可用”**的痛点：部分版本器件库导入报错、网络标号压线、位号撞入芯片本体、引线穿透芯片、盲生图无法提前发现排版错误。

### 2. 我们的项目可以做到什么？
`proteus8-auto-layout` 并非重复造轮子，而是构建在 `proteus-automatic-api` 之上的**工程级零重叠布局与防碰撞排版引擎**，补齐从“能出图”到**“AI 一键直出交付级清晰原理图”**的最后一公里：

| 对比维度 | 传统键鼠自动化 | 直接使用底层 API | **本项目 (`proteus8-auto-layout`)** |
| :--- | :--- | :--- | :--- |
| 生成方式 | 模拟鼠标拖拽（易出错） | Python 二进制读写 `.pdsprj` | Python 二进制读写 `.pdsprj`（**无 GUI 依赖**） |
| 结合 AI 一键出图 | 极难稳定 | 可生成，但排版常混乱 | **专为 AI 封装，一键直出整洁仿真文件** |
| 芯片真实外框识别 | 无 | 粗略估算，位号常撞进芯片 | **解析 `.DSN` 符号二进制图形块，精确避障** |
| 网络标号与引线质量 | 依赖人工调整 | 左向标号压线、引线易穿芯片 | **动态对齐 + 防穿芯硬约束 + 紧凑错列** |
| 电源/地符号朝向 | 手动旋转 | 水平引脚处易横放重叠 | **自动扶正，零重叠** |
| 出图前自动验错 | 无（只能打开肉眼看） | 无 | **内置 7 维几何碰撞审计（含标号压线、器件互撞、图框越界）+ 含 stub 引线的 SVG 预览** |
| Proteus 安装路径与版本校验 | 固定窗口 | 需手动配置路径 | **动态扫描全盘官方版 / 便携版 + 显式白名单 `FILEVER 800-859` 校验 + 依赖锁版本** |

---

### 我们通过什么来生图？
本项目**不依赖模拟鼠标点击或 UI 自动化**，而是基于 Python 库 `proteus-automatic-api`，**直接读取本地 Proteus 8 器件库（`DATA/LIBRARY`）并以底层二进制方式读写 `.pdsprj` 工程内的 `.DSN` 原理图结构**——通过纯 Python 脚本一键完成器件导入、隐藏电源网绑定、网络标号/直连布线与属性配置，直接产出可在 Proteus 8.13 中打开并运行的原生原理图文件。

### 解决了什么核心难题？
在直接用 `proteus-automatic-api` 生成复杂单片机原理图时，存在 **5 个会导致工程报错或图纸不可用的硬伤**，本项目从底层编码与几何算法层面逐一解决：
1. **Proteus 8.13 器件库导入报错**：补丁在显式白名单范围（`FILEVER 800–859`）内兼容 Proteus 8.x 模板与引脚映射语法差异（未知高版本主动报错，不再静默放行），使 `STM32F103C8`、`ATMEGA328P`、`PIC16F877A`、`LM016L`、`LM041L`、`L293D`、`DS18B20` 等常用器件可直接导入。
2. **网络标号压圆圈、压导线**：修复上游 `net_objects.terminal_record()` 左对齐锚点位于圆圈左侧 `-1.5G` 导致文字向右穿透圆圈和绿线的缺陷，改为按出线方向与字符宽度动态对齐。
3. **器件位号/参数与芯片本体重叠**：Proteus 中多数 IC 符号原点在左上角而非中心；本引擎直接解析 `.DSN` 符号图形块提取真实包围盒，自动在无引脚侧无碰撞放置 `Reference / Value / Properties`，并避开底部标题栏。
4. **电源/地横放、引线穿芯片 & 密集引脚扇出压线**：强制电源/地竖直朝向，加入 `wire_pierces_body` 硬约束；针对 `LM016L` 等 1G 间距密集底引脚行，自动向器件外侧正交 L 型扇出，彻底消除标号压相邻竖线。
5. **盲生图无法提前验错**：内置 **7 维严格几何碰撞审计**（Label-障碍 / Label-Label / Terminal-Terminal / Terminal-Body 0 侵入 / Terminal-其他导线与 stub / Body-Body / 可选图框越界）与含完整 stub 引线的 XML 转义 SVG 预览。

![Before vs After](docs/images/before_after_terminal_fix.svg)

---

## 生成效果预览（严格 7 维审计 `Collisions = 0`）

### 示例 1：ATmega328P 智能温控风扇与告警系统（Proteus 8.13 实测截图）
- 14 器件 / 52 终端 / 28 标签 / **`Collisions = 0`**（完整收于蓝色 A4 图框内，纯 Python 一键生成）

![ATmega328P Smart Fan in Proteus 8.13](docs/images/demo1_atmega328p_proteus8.png)

<details>
<summary>展开查看矢量碰撞审计图（SVG）</summary>

![ATmega328P Smart Fan Audit](docs/images/demo1_atmega328p_audit.svg)

</details>

### 示例 2：PIC16F877A 智能交通灯与行人过街系统（Proteus 8.13 实测截图）
- 19 器件 / 48 终端 / 38 标签 / **`Collisions = 0`**（纯 Python 一键生成，未经任何手工拖拽调整）

![PIC16F877A Traffic Light in Proteus 8.13](docs/images/demo2_pic16f877a_proteus8.png)

<details>
<summary>展开查看矢量碰撞审计图（SVG）</summary>

![PIC16F877A Traffic Light Audit](docs/images/demo2_pic16f877a_audit.svg)

</details>

---

## 目录结构

```text
proteus8-auto-layout/
├── proteus_clean_layout/
│   ├── __init__.py
│   └── engine.py                         # 核心补丁、.DSN 几何提取、防重叠求解器、审计与 SVG 渲染
├── examples/
│   ├── demo_atmega328p_smart_fan.py      # 示例 1：ATmega328P 智能温控风扇系统（0 碰撞）
│   └── demo_pic16f877a_traffic_light.py  # 示例 2：PIC16F877A 智能交通灯与行人过街系统（0 碰撞）
├── docs/
│   ├── STM32_Proteus8_Pitfalls.md        # Proteus 8.13 + STM32F103C8 实战 7 大避坑法则
│   └── images/                           # 原理对比图与 0 碰撞矢量审计预览图
├── tests/
│   └── test_engine.py                    # 离线可跑的几何、7 维审计与 SVG 转义单元测试（pytest）
├── .github/workflows/ci.yml              # GitHub Actions 自动 ruff + pytest 检查
├── pyproject.toml
├── requirements.txt
└── LICENSE
```

---

## 版本说明与通用性
- **实测验证版本**：**Proteus 8.13 Professional**（Windows）+ Python 3.9–3.14 + `proteus-automatic-api==0.2.0`（因涉及底层私有 hook，已显式锁定上游版本并在运行时做能力校验）。
- **其他版本通用性**：Proteus 8 全系列（如 8.9 / 8.10 / 8.12 / 8.15 / 8.17 等）底层均采用相同的 `.pdsprj`（ZIP 封装 `.DSN`）原理图结构与符号编码规范，**实现原理完全一致，一般可直接通用**。如果其他小版本遇到 `FILEVER` 版本号校验报错，只需在 `proteus_clean_layout/engine.py` 的 `patch_proteus_api()` 中放宽对应版本检查即可。

---

## 结合 AI 一键生成仿真文件（推荐工作流）

本项目最适合作为 **AI 的底层画图引擎** 使用——把原本容易画乱的坐标排版、网络标号防压线、芯片防遮挡全部封装成 Python 接口，让 AI 专注于电路连接关系：

1. **安装本项目**（推荐直接下载 [Releases](https://github.com/1115yt/proteus8-auto-layout/releases) 中的 `.whl` 包或克隆本仓库）：
   ```bash
   pip install proteus8_auto_layout-1.1.0-py3-none-any.whl
   ```
2. **向 AI 下达需求**（可附上你的单片机引脚定义或固件代码），示例提示词：
   > 请使用 `proteus_clean_layout`（参考 `examples/` 中的写法），帮我一键生成一个 Proteus 8 仿真原理图 `.pdsprj`：主控用 STM32F103C8 / ATmega328P，外接 DS18B20 温度传感器、LM016L 液晶屏、L293D 电机驱动和 3 个按键，要求运行 `audit_overlaps()` 确保 `Collisions == 0`，并导出 `_audit.svg` 给我预览。
3. **自动出图与验错**：AI 生成并运行脚本后，会自动校验 4 维几何碰撞数是否为 `0`，确认无误即可直接用 Proteus 8 打开生成的 `.pdsprj` 进行仿真。

---

## 快速开始

### 1. 安装
方式 A（推荐）：从 [Releases](https://github.com/1115yt/proteus8-auto-layout/releases) 下载 `.whl` 安装包后执行：
```bash
pip install proteus8_auto_layout-1.1.0-py3-none-any.whl
```

方式 B：克隆仓库并安装依赖：
```bash
pip install -r requirements.txt
```

### 2. 配置 Proteus 8 路径（可选）
脚本默认自动探测 Windows 常见安装目录（含官方安装目录 `C:\ProgramData\Labcenter Electronics\Proteus 8 Professional`、`C:\Program Files (x86)\Labcenter Electronics\Proteus 8 Professional` 及常见便携版目录）。如安装在自定义路径，设置环境变量即可：
```powershell
$env:PROTEUS_DIR = "C:\Program Files (x86)\Labcenter Electronics\Proteus 8 Professional"
```

### 3. 运行示例生成零重叠 `.pdsprj`
```bash
python examples/demo_atmega328p_smart_fan.py
python examples/demo_pic16f877a_traffic_light.py
```
运行后会在 `examples/output/` 下生成对应的 `.pdsprj` 原理图（可直接用 Proteus 8.13 打开）和 `_audit.svg` 碰撞审计预览图。

---

## 最小调用方式

```python
from proteus_automatic_api import Circuit
from proteus_clean_layout import (
    G, find_proteus_paths, patch_proteus_api,
    component_world_bbox, add_clean_terminal,
    auto_place_all_labels, audit_overlaps, render_audit_svg,
)

lib_dir, template_prj = find_proteus_paths()
patch_proteus_api(lib_dir)

c = Circuit(template_prj)
# 1. 放置器件与直连导线 ...
# 2. 使用 add_clean_terminal() 放置电源/地/网络标号（自动防穿芯片与错位）
# 3. 使用 auto_place_all_labels(c) 自动无重叠放置所有位号与参数
body_boxes, term_boxes, placed_labels, obstacles = auto_place_all_labels(c)
collisions = audit_overlaps(placed_labels, obstacles, term_boxes, body_boxes)
assert len(collisions) == 0, collisions

c.save("output.pdsprj", overwrite=True)
```

---

## 附：Proteus 8.13 + STM32 仿真避坑指南
如果你同时在做 STM32F103C8 + Proteus 8.13 联合仿真，强烈推荐阅读 [docs/STM32_Proteus8_Pitfalls.md](docs/STM32_Proteus8_Pitfalls.md)（涵盖 `microlib HardFault`、`CLZ(0)` 指令 Bug、`TIM1` 满占空比掉速、编码器 EXTI 替代、DS18B20 CRC-8 抗干扰等实战解法）。

## 致谢（Acknowledgements）
- 特别感谢开源项目 [**`proteus-automatic-api`**](https://github.com/kudoumakoto6523-design/Proteus_automatic_package) 与 [**`proteus-skills`**](https://github.com/kudoumakoto6523-design/proteus-skills) 的作者及贡献者：他们率先打通了 Python 直接读写 Proteus 8 二进制 `.pdsprj` 工程并结合 AI 自动建图的底层链路。本项目站在其基础之上，专注于补齐复杂原理图的自动防重叠布局、精准 `.DSN` 几何避障与可视化碰撞审计能力。

## License
MIT
