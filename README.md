# 弹拨乐器音色特征分析

本项目研究中国弹拨乐器的**明亮度、柔和度和单薄度**与客观声学特征之间的关系，包含原始音频整理、事件级听音标注、两轮特征分析，以及可独立运行的音频分析软件。三种属性分别分析，不计算音色总分。

当前研究基线为一位听者对184条正式单音的1–7级评分，覆盖23个乐器代码。第一轮比较21项特征，第二轮扩展至108项。研究结果属于当前单听者与材料范围内的探索，尚未形成通用音色测量标准。

## 快速选择使用方式

| 目标 | 入口 | 所需环境 |
| --- | --- | --- |
| 选择音频、查看图像、参数与参考评分 | Windows便携软件 | Windows x64、WebView2、.NET Framework |
| 修改界面、调试分析接口 | `timbre_analyzer/`源码 | Python；桌面窗口另需Windows运行组件 |
| 核对或重算研究结果 | `scripts/`与`analysis/` | Python科学计算环境、对应音频和评分 |
| 查看或生成研究报告 | 本地报告文件与专用生成脚本 | 本地报告材料；生成时另需Pandoc、XeLaTeX |

下文命令均在项目根目录的PowerShell中执行，路径按Windows写法给出。

## 1. 直接运行Windows软件

### 启动与分发

在本机项目目录中双击[启动分析器.bat](timbre_analyzer/启动分析器.bat)，或直接运行：

```text
timbre_analyzer/portable/TimbreAnalyzerWebView2/TimbreAnalyzer.exe
```

复制到其他电脑时，将[Windows x64便携压缩包](timbre_analyzer/音色分析器-Windows-x64.zip)完整解压，运行其中的`TimbreAnalyzer.exe`。EXE与相邻的`_internal`目录需要一起保留。便携版自带Python运行时和分析依赖，使用者无需安装Python或运行pip。

目标系统为Windows 10 22H2 x64与Windows 11 x64，需要系统已有WebView2 Runtime 100以上及.NET Framework 4.8以上。程序启动时检测组件，缺少时提示并提供下载入口；组件齐全后可离线分析。桌面外壳采用pywebview并复用系统WebView2，不随应用携带完整浏览器引擎。

当前原生窗口与便携包验证在Windows 11上完成，尚未在干净的Windows 10机器或虚拟机上验证。组件要求、使用细节与验证记录见[软件说明](timbre_analyzer/README.md)。

### 使用流程

1. 选择或拖入音频，也可点击“随机示例”。软件附带32个单音，连续选择会避开上一个示例。
2. 对较长录音，在波形上选择一次完整发声；建议保留起音前约35 ms及自然尾音。
3. 分析片段，查看波形、时频图、整体与阶段频谱，以及三种属性的主要参数。
4. 导出JSON完整结果或CSV主要参数。关闭桌面窗口时，本机服务随之退出。

输入文件上限48 MB，时长0.35–120秒；单次分析片段为0.35–12秒。参考评分主要适用于研究音域内、约0.5–6秒、起音完整的单次拨弦。优先使用WAV；其他格式取决于WebView2或浏览器的解码能力。复杂乐曲、多次发声、噪声、削波或超出研究范围的片段，可能只显示参数并提示调整。

音频仅在本机回环服务的内存中处理，不上传至外部服务，也不保存上传音频。桌面诊断日志位于`%LOCALAPPDATA%/TimbreAnalyzer/logs/desktop.log`。

## 2. 研究内容与当前结论

正式研究采用184条首次有效评分，20对正式隐藏重复用于一致性检查；另有24条先导声音及2次先导重复。不同用途的呈现不作为额外独立样本。评分已回收，但材料审核字段仍为`pending`，自动检查和完成评分不能替代逐条材料听审。

第一轮提取16项传统参数及5项单音候选，统一校正126项检验。第二轮新增87项，合计108项，将909项有效检验统一校正，并在嵌套分组交叉验证的训练折内完成筛选、插补、标准化和调参。

| 属性 | 当前主要声学线索 | 证据状态 |
| --- | --- | --- |
| 明亮度 | 起音到音体高频比例变化、1–2 kHz频带相对突出量、过零率 | 有可继续验证的调整后关联 |
| 柔和度 | 低频支撑、起音到音体频谱差异、低阶谐波比例、波形能量集中程度 | 多类描述呈现较一致的线索 |
| 单薄度 | 谐波下降斜率、频带突出量、低频支撑持续性 | 调整后单项关联仍未通过主要保守阈值 |

新增参数丰富了声学解释，但尚未证明具有稳定的独立增量，也未使三种属性的预测一致改善。乐器代码与文件名分组不等于独立实物、演奏者或录音场次；现有结果不能直接推广到新听者和所有录音。

软件的1–7分参考值来自冻结的传统Ridge模型，每种属性独立计算，并非将界面展示的几个参数相加。留出整个乐器代码时，明亮、柔和、单薄的平均绝对误差约为0.81、1.13、0.84分。该平均误差不是某条新声音的置信区间，也不表示音色优劣。

## 3. 项目目录

| 路径 | 内容与作用 |
| --- | --- |
| `data/ctis_plucked/` | CTIS原始录音、清单、分类、来源与SHA256校验 |
| `data/annotation_brightness_softness_thinness_v1/` | 固定单音、匿名评分页、研究者映射及原始评分备份 |
| `data/evaluation/` | CCMusic预研的原始Excel、固定版本音频及来源材料 |
| `analysis/p001/` | 单听者第一轮特征、关联、预测、数据审计和核验结果 |
| `analysis/p001_extended/` | 扩展特征、字典、条件增量、分组预测和敏感性结果 |
| `analysis/ccmusic/` | 独立的早期预研结果；`provenance/`保存数据对齐证据 |
| `analysis/reports/` | 本地整合报告、LaTeX源文件、图表和编译入口 |
| `scripts/` | 音频整理、标注准备、特征计算、统计分析与核验代码 |
| `tests/` | 原项目的特征、标注和统计流程测试 |
| `timbre_analyzer/` | 可独立维护的软件源码、冻结研究资源、测试与便携版 |
| `literature/` | 本地文献、查证记录及历史研究方案 |
| `tmp/` | 临时下载、绘图与检查文件，不作为运行依赖或结果基线 |
| `requirements-analysis.txt` | 研究分析依赖 |

目录和脚本中的既有技术标识用于定位数据；研究叙述统一使用“单听者”。软件运行使用`timbre_analyzer/research/`中的冻结资源，不需要读取原始研究目录。

## 4. 配置研究与源码运行环境

便携版使用者可跳过本节。源码维护与研究分析使用64位Python 3.12。新机器在项目根目录建立环境并安装分析依赖：

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-analysis.txt
```

以下命令显式使用项目解释器，无需激活环境。若系统未安装`py`启动器，可将第一行的`py -3.12`换成已安装的Python 3.12解释器路径。

当前工作机已有`.venv`，通过`--system-site-packages`复用本机科学计算环境，可直接使用。该配置依赖当前机器；迁移时按上方命令重新建立环境，不直接复制`.venv`。

安装桌面源码所需依赖：

```powershell
.\.venv\Scripts\python.exe -m pip install -r timbre_analyzer/requirements-desktop.txt
.\.venv\Scripts\python.exe timbre_analyzer/desktop.py
```

仅调试网页与HTTP服务时，可安装`timbre_analyzer/requirements.txt`并启动：

```powershell
.\.venv\Scripts\python.exe timbre_analyzer/server.py --port 8765 --no-browser
```

随后打开[本机分析页面](http://127.0.0.1:8765/)，结束时按`Ctrl+C`。桌面版默认使用随机回环端口，与此开发入口不同。前端无需Node.js、npm安装或构建；Node.js仅用于可选的前端逻辑检查。

## 5. 检查和复现单听者分析

### 检查现有基线

已有完整音频、评分和分析结果时，运行：

```powershell
.\.venv\Scripts\python.exe scripts/verify_p001_results.py
.\.venv\Scripts\python.exe scripts/verify_p001_extended.py
```

核验包括原始输入与代码指纹、分组隔离、逐声音外层预测、汇总误差和导出模型一致性。扩展核验还检查本地扩展说明和两张报告图；这些报告文件被Git忽略，缺失时需先恢复本地材料或使用本地报告脚本生成。核验脚本不代替单元测试，也不代表重新开展听音实验。

### 复算统计和模型

在已有特征缓存、原始音频和评分齐全时，按顺序执行：

```powershell
.\.venv\Scripts\python.exe scripts/analyze_p001.py --reuse-features
.\.venv\Scripts\python.exe scripts/explore_p001_features.py --reuse-features
```

命令会更新对应`analysis/`目录中的统计表、模型和运行元数据；`--reuse-features`仅复用兼容的特征缓存，仍会计算后续统计与交叉验证。需要重新提取全部特征时，去掉该参数。扩展脚本的`--features-only`只计算特征，不完成整轮统计。

缓存或输入哈希不一致时，应检查数据与代码版本，并按需要完整重算，不手动改动指纹使核验通过。重新计算不会自动重训软件中的冻结模型；软件资源的更新另见第9节。

### 主要结果文件

| 文件 | 用途 |
| --- | --- |
| `analysis_samples.csv`、`features.csv` | 逐声音评分合并表与客观参数 |
| `associations.csv` | 全部相关、调整后关系及多重比较结果 |
| `model_comparison.csv`、`out_of_fold_predictions.csv` | 汇总性能与逐声音外层预测 |
| `feature_specification.json`、`feature_dictionary.csv` | 特征规则；字典位于扩展分析目录 |
| `incremental_value.csv`、`control_increment.csv` | 候选或扩展模型相对基线的预测增量；新增特征的条件关联见`associations.csv` |
| `sensitivity.csv`、`top_feature_stability.csv` | 参数变体与特征稳定性；后者位于扩展目录 |
| `data_audit.json`、`run_metadata.json`、`verification.json` | 数据核对、分析设置与最近一次核验记录 |

各文件按所在分析目录解释，不能将不同轮次的校正q值混用。

## 6. 数据准备与听音标注

### 恢复CTIS录音与索引

原始音频体积较大，不随Git提交。已有元数据时，按固定来源下载所选录音并重建索引：

```powershell
.\.venv\Scripts\python.exe scripts/collect_ctis.py download
.\.venv\Scripts\python.exe scripts/index_ctis.py
```

若从空数据目录开始，先运行`collect_ctis.py prepare`准备来源快照与选择清单。下载需要联网；音频齐全后的分析可离线执行。

严格拨弦子集通过`manifest.jsonl`或`catalog.sqlite3`中的`subset = 'core_plucked'`筛选。击弦、擦弦边界和拉弦参考分别标记；不能仅按目录前缀判定拨弦，也不能把整段录音直接视为单次发声。来源、分类、统计与许可见[CTIS子集说明](data/ctis_plucked/README_zh.md)。

### 使用已有标注材料

[匿名评分页](data/annotation_brightness_softness_thinness_v1/listener/index.html)用于听音评分，[研究者复核页](data/annotation_brightness_softness_thinness_v1/researcher/review.html)用于材料审核。网页可离线使用，评分需导出CSV与JSON备份。发给听者的材料只包含匿名评分界面和音频，不包含研究者映射与已回收评分。

重新生成匿名分发包：

```powershell
.\.venv\Scripts\python.exe scripts/prepare_timbre_annotation.py --pack
```

`--pack`会排除听者评分目录。原始来源、切片处理、量表与任务安排见[标注包说明](data/annotation_brightness_softness_thinness_v1/README.md)。该说明记录初筛时的状态；当前已有单听者评分，不能据旧文中的“评分为空”判断当前数据状态。

已有评分对应的材料版本保持固定，不对其执行`--build`覆盖音频或任务表。开发新材料时，先为脚本配置新的`VERSION`与`OUT`目录，再使用`--scan`和`--build`，并重新审核和收集评分。自动声学检查不能替代人工材料审核。

### CCMusic早期预研

该预研评价柔和、单薄、纯净，不含明亮度，与当前单音研究分开分析。原Excel的35条暂定对应和维护者版37条配对标签不可合并，也不构成独立复现。

```powershell
.\.venv\Scripts\python.exe scripts/prepare_ccmusic_evaluation.py --download
.\.venv\Scripts\python.exe scripts/analyze_ccmusic.py --sensitivity
.\.venv\Scripts\python.exe scripts/explore_soft_persistence.py
```

准备脚本需要本地原始Excel；`--download`用于补齐固定版本数据，不能恢复缺失的人工评分。结果位于`analysis/ccmusic/`，详细对齐证据位于其`provenance/`目录。

## 7. 测试与验证

安装相应依赖后，在项目根目录执行：

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
.\.venv\Scripts\python.exe -m unittest discover -s timbre_analyzer/tests -v
```

可选前端逻辑检查需要Node.js：

```powershell
node timbre_analyzer/tests/test_frontend.mjs
```

研究与软件的部分测试依赖本地音频或冻结示例；HTTP测试需要允许本机回环通信。纯Git副本若缺少被忽略的音频或本地报告，需先补齐对应材料。

软件历史验证分别记录在`timbre_analyzer/webview2-validation.json`、`portable-validation.json`与`naming-update-validation.json`；最新压缩包与校验值以`portable-build.json`为准。`desktop-validation.json`记录此前Qt版，不代表当前WebView2版的验证。重新打包后应重新运行便携包核验，不将旧记录视为新包的验证结果。

## 8. 本地研究报告

以下为本机阅读入口，报告材料不随Git提交：

- [整合研究报告](analysis/reports/latex/experiment_report.pdf)
- [第一轮研究说明](analysis/p001/研究说明.md)
- [扩展特征说明](analysis/p001_extended/扩展特征研究说明.md)
- [CCMusic预研说明](analysis/ccmusic/研究结果与指标定义.md)

专用报告脚本也按要求列入忽略范围。仅在本地脚本、文献资料、分析CSV和图表齐全时执行：

```powershell
.\.venv\Scripts\python.exe scripts/report_p001.py
.\.venv\Scripts\python.exe scripts/report_p001_extended.py
.\.venv\Scripts\python.exe scripts/report_ccmusic_results.py
.\.venv\Scripts\python.exe scripts/research_narrative.py
& .\analysis\reports\latex\compile.ps1
```

前三项生成分轮说明与配图；`research_narrative.py`统一生成说明、BibTeX、整合LaTeX及纵向图表，需安装Pandoc，绘图使用Windows微软雅黑。`compile.ps1`调用PATH中的XeLaTeX连续编译两次，使用TeX Live自带的Fandol与TeX Gyre Termes字体，生成整合PDF。文献查证记录来自本地`literature/`，完整排版要求见[编译说明](analysis/reports/latex/编译说明.txt)。

单纯运行软件或重算分析不需要Pandoc、TeX或研究报告生成脚本。报告产物及专用脚本被忽略后，不保证能从Git副本单独重建报告。

## 9. 维护与重新打包软件

在64位Windows上使用独立Python 3.12环境，避免将研究环境的无关依赖打入便携版：

```powershell
py -3.12 -m venv timbre_analyzer/.build-env
.\timbre_analyzer\.build-env\Scripts\python.exe -m pip install -r timbre_analyzer/requirements-build.txt
.\timbre_analyzer\.build-env\Scripts\python.exe timbre_analyzer/tools/build_portable.py
.\timbre_analyzer\.build-env\Scripts\python.exe timbre_analyzer/tools/verify_portable.py
```

构建更新`portable/TimbreAnalyzerWebView2/`、`音色分析器-Windows-x64.zip`和`portable-build.json`。核验脚本从ZIP解压到中文含空格路径，实际启动EXE并测试随附示例。软件工作目录内的`.build/`和`.runtime/`分别用于构建与核验。

软件使用`engine/`中的研究实现副本与`research/`中的模型、参考分布、示例及来源指纹。更新研究资产的入口是`tools/build_research_assets.py`，仅在原研究目录中使用；更新后需检查特征一致性、重新测试并打包。普通运行和仅重写研究报告无需执行它。细节见[软件维护说明](timbre_analyzer/README.md)。

## 10. Git管理与本地材料

`.gitignore`覆盖原始大体积音频、Python环境与缓存、临时文件、本地文献，以及全部研究报告材料：报告正文、LaTeX/PDF与Word文档、报告图表、编译产物和专用生成脚本。`analysis/reports/`整体忽略；预研原始测量报告也按文档类型忽略。文件保留在本机，不会因忽略规则被删除。

分析CSV、数据与代码指纹、原始评分、计算内核、测试及软件冻结资源按现有规则保留，供追溯和复现。不要将整个`analysis/`、全部Markdown或全部JSON一并忽略。查看某个路径匹配的规则可运行：

```powershell
git check-ignore -v analysis/reports/latex/experiment_report.pdf
```

`.gitignore`只控制未跟踪文件；已进入Git索引的文件不会自动取消跟踪。

## 11. 常见问题

| 问题 | 处理方法 |
| --- | --- |
| 便携启动提示找不到EXE | 完整解压便携ZIP，保留EXE与`_internal`；仅有源码时按第9节构建 |
| 窗口提示缺少运行组件 | 按程序提示补齐WebView2与.NET Framework；已有组件后可离线运行 |
| `ModuleNotFoundError`或系统Python缺库 | 使用`.venv/Scripts/python.exe`，安装与研究、桌面或构建任务对应的requirements |
| 研究脚本找不到WAV、Excel、评分或报告 | 检查所需本地材料；Git忽略的文件不会随检出自动恢复，人工评分需从原备份恢复 |
| 指纹或缓存断言失败 | 核对数据、模型和代码版本；需要时重新提取特征，不修改校验值绕过检查 |
| 没有显示参考评分 | 检查片段是否为完整单次拨弦、长度与音域是否合适；仍可查看客观参数 |
| 浏览器开发服务端口被占用 | 使用`server.py --port 8766 --no-browser`并打开对应端口；桌面默认使用随机端口 |
| 找不到`pandoc`或`xelatex` | 仅生成报告需要，安装后加入PATH；便携软件使用不受影响 |

## 12. 数据来源与许可

CTIS原始数据来源、固定版本、分类口径及许可快照见[数据说明](data/ctis_plucked/README_zh.md)与[sources/README.md](data/ctis_plucked/sources/README.md)。CCMusic预研来源见[data/evaluation/instrument_timbre/README.md](data/evaluation/instrument_timbre/README.md)。软件随附示例的来源见[CTIS_SOURCE_README.md](timbre_analyzer/research/CTIS_SOURCE_README.md)。

分发原始录音、派生单音或软件示例时，保留上游要求的许可与署名。便携版第三方依赖的许可文件位于发行目录的`THIRD_PARTY_LICENSES/`；项目中的派生处理不替代上游数据与依赖各自的许可条件。
