# 操作手册

## 本机环境与文件保护

在可写项目目录执行 PowerShell。下例使用当前 Python 环境，若设置了 CODEX_HOME，优先在对应 skills 目录定位本技能。也可根据实际 SKILL.md 目录设置 $sv。脚本不要求联网。

```powershell
$sv = Join-Path $HOME '.codex\skills\soundvision-venue-modeling'
$py = (Get-Command python -CommandType Application | Select-Object -First 1).Source
$env:PYTHONUTF8 = '1'
$env:PYTHONDONTWRITEBYTECODE = '1'
& $py -c "import numpy, PIL"
```

使用带 NumPy 与 Pillow 的 64 位 Python 3.10+。SKP 读写依赖本地 Windows SketchUp C API。非默认路径通过 SKETCHUP_DIR 指向受信任的 SketchUp 安装目录。未找到 SDK 时使用已提取的几何，按需指定 --no-skp。预览可用 --no-preview 关闭。缺少输出时明示原因。生成前确认目标是新目录，避免覆盖。

## 输入与校准

按输入选择步骤，跳过无关命令。

```powershell
& $py "$sv\scripts\dwg_copy.py" .\source.dwg .\drawing.dxf
& $py "$sv\scripts\cad_scan.py" .\drawing.dxf .\inventory.json
& $py "$sv\scripts\venue.py" extract .\source.skp .\source-faces.json
& $py "$sv\scripts\venue.py" extract .\source.txt .\text-faces.json
```

- DWG 导出与扫描分开执行。dwg_copy.py 用 AutoCAD Core Console 只读打开临时副本，检查 ASCII DXF 的起止标记，仅写入新文件。返回 0 且输出 DXF_OK 后再运行 cad_scan.py。定位失败时用 --acad 指定已安装的 accoreconsole.exe。
- cad_scan.py 扫描 ASCII DXF 模型空间，支持 --encoding gbk 以及 --handles 后列多个图元句柄，输出原始组码、单位、图层、文字线索与缺项。未展开外参和块，不能由线索判断剖面齐备。核对块的插入点、缩放、旋转及原点。用尺寸界线间距除以实际米数得到每米图形单位。不要直接把全部 DXF 线段转成声学面。为项目编写小型提取代码，按证据把平面弧线、剖面深度与标高配对，再交给建模器。
- SKP 按可见面、组和组件变换提取。孔洞先沿边界拆成无孔凸面。检查隐藏对象、标签文件夹及场景是否影响范围。脚本保留几何和分组用途，重新着色，不转移原贴图、动画、标注或全部建筑细节。大型原始网格先按剖面重建。
- TXT 读入米制 SU4SV 风格的分组多边形数据。文件行应有长度单位、Label、XYZ 及分隔行。默认 su4sv 采用 SU4SV 7.0 的正面导出点序。已知直接按面法线逆时针写出的文件用 --winding ccw 或配置 source_winding。不要凭颜色随意翻面。

### DWG 用户配置与重试

Windows 运行账户若缺少对应版本的 AutoCAD 用户配置，可能会报 “Problem with setting up current profile”。不能仅凭 USERNAME 或 USERPROFILE 判断实际运行账户。

1. 若已确认受限账户缺少配置，通过宿主授权仅在已配置的账户下运行导出。使用安装目录下的脚本、实际 DWG 和工作区新 DXF 的完整路径。正常用户会话可直接执行。其他环境首次导出会自动检查配置。只做诊断时运行下面的命令，不启动 CAD。

   ~~~powershell
   & $py "$sv\scripts\dwg_copy.py" --check-profile
   exit $LASTEXITCODE
   ~~~

2. present 仅表示找到了当前用户的配置入口，unknown 需用副本试导。遇到 CAD_PROFILE_REQUIRED、退出码 12 或旧版配置报错时，若之前在受限环境，只将同一导出命令通过宿主授权在正常用户环境重试一次。脚本不自行切换身份。扫描、建模和校验继续在受限环境执行。
3. 若授权未通过，说明限制并核对已有同版本 DXF 或其他可用数据。若正常用户仍报配置错，核对实际账户、安装版本和该账户是否已初始化对应版本。不要修改或复制注册表、重置配置、结束现有 CAD 或用 /isolate 代替缺失的用户配置。遇到 DWG_EXPORT_ERROR 时按具体错误检查路径、输出重名、版本或图纸，避免当作配置问题反复重试。

## 项目配置

编制 UTF-8 JSON，见 [剧院模拟例](theatre.json)。在项目目录新建配置，不修改技能中的示例。

- name 为项目名，unit 为 m，environment 为 indoor 或 outdoor，level 默认为 standard。frame 记录源坐标中的 center、stage_center、stage_front、custom 三维米制点，按实际填写。forward 为源坐标系中指向观众的二维方向向量。若 Y 单位向量为 (a,b)，则本地 X 轴为 (b,-a)，先减原点再旋转，标高也要减原点 Z。舞台面高度和台口下方场地零点应区分。auto 在已知台口和方向时选舞台前沿，否则用 center。
- evidence 为记录列表，每项含 item、kind、basis。默认检查“平面比例”“标高基准”“观众面”，可在 required 列出项目所需项目全名。kind 四选一，分别为图纸实测、几何计算、推算、待确认。依据写明图号、句柄、数值或缺失项。室内确实检查过遮挡后才置 obstructions_reviewed 为 true。
- 可选 source 指向配置文件相对路径下的 SKP、TXT 或 JSON。JSON 格式为 {"faces":{"LowE":[[[0,0,0],[1,0,0],[1,1,0]]]}}。groups 为每个保留的源分组给出元数据，omit 明确列出不导出的源组。源分组含中文或过长时，先 extract，再在中间 JSON 中映射名称并保留映射表。输入坐标须在同一米制参考系内。
- 每组用以英文字母起始的 1–24 位英文、数字或下划线标识，name 可中文，color 为可选 RGB 整数三元组。role 为 audience、ground、stage、structure、ceiling 或 obstacle。只有观众计算面可设置 ear_m。若地面全是已划定观众区，可以写 ground_is_audience 为 true。levels 数组可明确覆盖各版保留范围。固定上限要求通过拆分和校核项目解决。
- orientation 为 up、down、target 或 keep。观众面必须朝上。地面与舞台默认向上，天花和楼座底向下。墙面用 target 并给出声场内的三维 target 点，复杂凹部按区设置不同目标。keep 保留输入点序，需另核朝向。
- 可新建组并给 faces，或设置 shape。straight 需 left、right 两个 XY 端点和正交的 depth 方向。arc 需 center 二维圆心和 angles 起止角，单位为度，零度沿 +X，正角向 +Y。跨零度时可用 [350,370]。profile 为严格递增的 [进深或半径,标高] 序列，keep 为必须保留的零起始剖面索引。竖墙或同进深不同标高处单建面。不同圆心的看台按切点分组，变宽及不等高侧翼按控制线直接给出 faces。相接的上下表面及墙体共享边界采样点，避免缝隙。
- 预设仅用于参数化剖面与圆弧。fast、standard、high 的最大弦高差分别为 0.60、0.25、0.055 m，最大分段角分别为 15、10、5 度，给定剖面点允许高差分别为 0.30、0.12、0.035 m。按任务精度保留折点。这些是预设值，实际误差看报告。已给定多边形不会自动恢复曲率，快速版主要通过筛选组减面。对现成面数过多的输入，优先从轮廓和剖面重建。

## 生成与回读

```powershell
& $py "$sv\scripts\venue.py" build .\project.json .\output-v1 --level standard --origin auto
& $py "$sv\scripts\venue.py" check .\output-v1\Venue.txt --skp .\output-v1\Venue.skp
```

--origin 可用 auto、center、stage_front、stage_center、custom。省略命令行选项时使用配置。脚本输出的是新几何，坐标变换一次。回读时先核验两种格式相同的点序约定。用 audit.json 中的法线、分组、最高最低点、面数、取样误差与预览交叉验证。对入口、挑台、楼座下方和地面边界做剖切或接缝专项检查。整边计数会把 T 形接缝算作边界，不等于真实缝隙。预览为投影检查图，顶面隐藏，重叠楼座的遮挡顺序需在三维软件复核。不要仅凭预览宣称声学正确。

### TXT 格式检查

默认 `build` 和 `check` 按 Windows SU4SV 7.0 的米制、按图层导出样本核验文件头、CRLF 换行、标签编号、XYZ 数值和面分隔符，再比对几何。面编号从 1 开始，按组内面数加一的十进制位数补零。保留组内输入面序。技能生成的文件使用兼容文件头，实际生成器和点序记录在 audit.json。使用 `--winding ccw` 时回读也要指定同一参数。

对旧版或其他来源的 TXT，可用 `extract` 提取几何，或用 `check 文件.txt --geometry-only` 单独核对几何。跳过格式检查不能作为交付文件的验收结果。格式不匹配表示与上述样本不同，不能据此断定其他导出器的文件一定无法导入。软件实测按 [Soundvision 验收](acceptance.md) 执行。
