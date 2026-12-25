# Soundvision 声场建模

**一个用于 Codex 的中文技能**，帮助扩声设计师把场馆图纸和三维模型整理成 Soundvision 可导入的简化场地。用分段坡面代替逐级台阶，保留首末排、坡度变化、走道、地面和主要遮挡。观众区和建筑结构分别分组，方便在 Soundvision 中单独设置听音高度。

[安装](#安装) · [运行示例](#运行示例) · [建模手册](references/workflow.md) · [导入验收](references/acceptance.md) · [版本记录](CHANGELOG.md)

![模拟剧院的轴测预览，蓝色为池座与楼座，金色为舞台，灰色为墙体](docs/theatre.png)

*仓库自带的模拟剧院。标准版共 30 个面，其中 17 个观众面。预览隐藏了吊顶和楼座底面，所以图中显示 23 个面。*

## 适用场景

| 输入 | 可完成的工作 | 需要核实的内容 |
| --- | --- | --- |
| DWG / ASCII DXF | 用 AutoCAD 在临时副本上导出 DXF，清点图层、图元、标注和剖面线索 | 平面与剖面比例、单位、块参照、外参和缺失标高 |
| SketchUp SKP | 提取可见的分组面与变换，按用途整理并回读核对 | 孔洞、隐藏对象、复杂曲面和需要保留的遮挡 |
| SU4SV 风格 TXT | 提取分组，检查顶点、面数、点序和法线 | 文件点序约定、软件中的受声侧和耳高 |
| 已知尺寸 / JSON | 按直线或圆弧及剖面生成分段坡面，记录简化误差 | 关键折点、座席边界和舞台位置 |

## 安装

1. 从 [GitHub Releases](https://github.com/dxbb1989-byte/soundvision-venue-modeling/releases/tag/v1.1.0) 下载 `soundvision-venue-modeling-v1.1.0.zip`，解压后将 `soundvision-venue-modeling` 文件夹放到 `~/.codex/skills/`。若设置了 `CODEX_HOME`，放到该目录的 `skills/` 下。已有同名技能时先备份。
2. 确认目录结构为 `skills/soundvision-venue-modeling/SKILL.md`。在技能目录打开 PowerShell，用实际运行脚本的 Python 环境安装依赖。

   ```powershell
   python -m pip install -r requirements.txt
   ```

3. 重启 Codex 或打开新会话，输入 `$soundvision-venue-modeling` 调用。也可以直接使用下方命令行示例。

推荐 **64 位 Python 3.10 或更高版本**。基础示例仅需 Python、NumPy 和 Pillow。Windows 是本版主要测试环境。

| 可选功能 | 本地依赖 |
| --- | --- |
| 读取 DWG | Windows 及已完成用户配置的 AutoCAD Core Console。未自动识别时用 `--acad` 指向 `accoreconsole.exe`。已有 ASCII DXF 可直接扫描。 |
| 读写 SKP | Windows 及含 `SketchUpAPI.dll` 的兼容 SketchUp 安装。自定义目录用环境变量 `SKETCHUP_DIR` 指定。 |
| 软件内验收 | 已安装的 Soundvision。此版本在 2026.4 做过样本导入检查。 |

## 在 Codex 中使用

附上项目文件后，可以直接提出建模要求。

> $soundvision-venue-modeling 根据这份体育场 DWG 制作标准版。保留内场地面、挡墙和外墙，删除足球标线，台阶合并为坡面。以场地中心为原点，列出缺失标高，导出 Soundvision TXT 和 SKP。

> $soundvision-venue-modeling 检查这份剧院 TXT。把池座、楼座、楼座底面和吊顶分开统计，列出点序异常及待确认的听音高度。只检查，不修改源文件。

### 精度与坐标

| 等级 | 典型用途 | 圆弧最大弦高差 | 剖面采样点允许高差 |
| --- | --- | ---: | ---: |
| `fast` | 初步布局 | 0.60 m | 0.30 m |
| `standard` | 常规设计 | 0.25 m | 0.12 m |
| `high` | 保留更多曲率和坡度变化 | 0.055 m | 0.035 m |

这些容差用于参数化圆弧和剖面。现有密集网格要从轮廓和剖面重建才能有效减面。实际精度取决于图纸和控制点，项目报告会记录采样误差。

有明确台口和朝向时，默认取舞台前沿中心，+Y 朝观众，+Z 向上。也支持场地中心、舞台中心和自定义原点。所有输出坐标使用米。

## 运行示例

在仓库根目录运行以下命令。示例使用[模拟剧院参数](references/theatre.json)，无需 AutoCAD、SketchUp 或 Soundvision。输出目录必须是新目录，重复测试时请换目录名。

```powershell
python scripts/venue.py build references/theatre.json demo-v1 --level standard --origin auto --no-skp
python scripts/venue.py check demo-v1/Venue.txt
```

检查结果应显示 `total` 为 30。打开 `demo-v1/Overview.png` 和 `demo-v1/Plan.png` 核对形体，再查看 `报告.md`、`geometry.json` 和 `audit.json` 中的分组、标高、数据来源和误差。

需要同时生成 SKP 时，配置好 SketchUp 后再运行以下命令。

```powershell
python scripts/venue.py build references/theatre.json demo-skp
python scripts/venue.py check demo-skp/Venue.txt --skp demo-skp/Venue.skp
```

## 从 v1.0.0 升级

从 v1.1.0 开始，`build` 和 `check` 默认对照 Windows SU4SV 7.0 米制按图层样本检查 TXT 结构，包括文件头、CRLF 换行、面编号、坐标和分隔符。生成器为 `venue.py`，详见输出目录的 `audit.json`。

旧文件若在第 1 行报错，可以先单独核对几何。需要重新导出时，用原项目配置在新目录运行 `build`，再用默认 `check` 验收。

```powershell
python scripts/venue.py check old/Venue.txt --geometry-only
python scripts/venue.py build project.json output-v11 --no-skp
python scripts/venue.py check output-v11/Venue.txt
```

`--geometry-only` 跳过文件结构检查，不能证明软件导入成功。使用 `--winding ccw` 导出的文件，回读时也要带上这个参数。可运行 `python scripts/test_venue_txt.py -v` 执行 5 项回归测试。

## 导入 Soundvision

1. 在空白项目的 **3D ROOM DATA** 面板选择 **Import 3D room data**，打开生成的 `Venue.txt`。核对文件名、米制单位、分组和标高。
2. 从预期受声侧检查顶点顺序。默认 `su4sv` 会倒序回读，`check` 里的 `raw_txt_xy_from_above` 另列原始点序。核实方向后，可用 `--winding ccw` 另建并检查一个同约定版本。避免在文件和软件里重复翻面。
3. 给实际观众区设置 **Audience listening level**。坐席可从 1.20 m、站席从 1.60 m 开始核对。耳高相对地面计算，不要再加到顶点上。墙体和未安排观众的内场地面保持独立。

**验证范围**　此前的体育场样本已在 Soundvision 2026.4 中检查导入、分组、耳高及单面 Reverse。v1.1.0 新导出的 TXT 已通过文件校验，尚未重新在软件内实测。抬高的听音面在两种点序下都可能显示，不能据此判定有效计算侧。正式使用前请完成[软件内验收](references/acceptance.md)。本技能不执行声压级预测或音箱覆盖计算。

本项目为独立工具，未随包分发商业软件、厂商 SDK、第三方项目图纸或真实场馆数据。产品名称及商标归各自权利人所有。
