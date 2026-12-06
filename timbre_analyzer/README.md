# 三维音色分析器

选择音频，查看波形、频谱图、起音与音体的频谱对比，以及明亮度、柔和度、单薄度的主要研究参数。三个属性分别展示，不计算音色总分。

## 启动

当前默认入口为 **pywebview＋WebView2轻量桌面便携版**，无需安装Python，复用系统的WebView2运行时。

- 本项目中：双击本目录的 **启动分析器.bat**，它直接调用便携EXE。
- 直接启动：双击 `portable/TimbreAnalyzerWebView2/TimbreAnalyzer.exe`。
- 复制到其他电脑：将 `音色分析器-Windows-x64.zip` 完整解压，然后双击其中的 `TimbreAnalyzer.exe`。

程序直接打开“三维音色分析”窗口，没有浏览器地址栏或命令行窗口。关闭窗口即退出，窗口内的本机分析服务同时结束。请保留与EXE相邻的 `_internal` 文件夹，不能只复制EXE。当前主机的实际验证范围见 `portable-validation.json` 与 `desktop-validation.json`。

目标兼容系统为Windows 10 22H2 x64和Windows 11 x64。需要系统已有 **Microsoft Edge WebView2 Runtime（100以上）与.NET Framework 4.8以上**。程序会在打开窗口前检测组件；缺少或过旧时提示安装，并由用户选择是否打开微软官方下载页面。不会自动安装组件，也不会回退到旧IE引擎。已有组件时可以离线分析。

WebView2共享运行时不随应用打包，因此发布体积显著减小；目标机首次补装组件的空间不计入本应用大小。运行组件下载地址：

- https://developer.microsoft.com/microsoft-edge/webview2/#download-section
- https://dotnet.microsoft.com/download/dotnet-framework/net48

桌面窗口内使用随机的本机回环端口，不需要手动输入地址。仅在开发时直接运行 `server.py` 才使用默认8765端口。

## 使用

1. 点击“选择音频”或将文件拖入输入区，也可以点击“随机示例”。随附32个不同单音，覆盖研究中的全部23个乐器代码，并包含部分乐器的不同音区；界面按钮和悬停提示不显示示例数量。每次随机选择，连续点击不会重复上一个示例，文件区显示乐器名称与样本编号。这里的32指单音数量，不是32类乐器。
2. 短音频载入后自动分析；长录音先在波形上拖动，或输入起止时间，选择一次发声。建议保留起音前约35毫秒，完整保留尾音。
3. 点击“分析所选片段”。可播放所选片段，切换整体／阶段频谱，展开各属性的参数说明。
4. 用“导出分析”保存JSON完整结果或CSV主要参数。更换片段后，旧结果会清空，避免混淆。

支持不超过48 MB、0.35–120秒的输入文件，每次选择0.35–12秒分析。研究参考评分只适用于研究音域内、约0.5–6秒、起音完整的单次拨弦。WAV原文件直接分析；MP3、FLAC、M4A等格式依赖浏览器解码能力，浏览器会先将其转换成44.1 kHz单声道浮点WAV。

输入为乐曲、多次发声、噪声、明显削波、采样率不足或超出研究时长／音域时，程序会提示调整，或只展示参数而不显示参考评分。自动检测不能替代人工确认单次拨弦。

## 参数和参考评分

| 属性 | 主要展示参数 |
| --- | --- |
| 明亮度 | 起音到音体高频比例变化、1–2 kHz频带相对能量、过零率 |
| 柔和度 | 音体低频支撑缺失量、起音到音体JS散度、波形能量四阶矩比 |
| 单薄度 | 谐波下降斜率、低频支撑持续量、1–2 kHz相对能量；均为探索线索 |

参数下方细条是当前数值在P001研究声音中的相对位置，不是评分，也不表示优劣。波形的纵向显示按峰值适配，便于观察形状；频谱图以片段最大功率为0 dB；阶段频谱先分别按总功率归一化，再使用共同参考值展示。

1–7分参考值使用原项目已保存的P001传统Ridge模型：19项声学与控制输入，另含缺失指示。它不是把卡片上三项相加，也没有重新训练。每个属性有独立模型。留整类乐器的平均绝对误差约为明亮度0.81分、柔和度1.13分、单薄度0.84分；平均误差不是当前声音的置信区间。

研究只包含一位听者对184条正式声音的评分。单薄度的独立声学证据有限，其参考分仍可能主要反映音域等条件。新录音的起音、基频、声道和响度处理也会带来额外偏差；适合研究观察，不是通用听觉标准。

## 便携版与源码

便携版包含Python运行时、NumPy、SciPy、pyloudnorm、pywebview桌面外壳、冻结模型和32个示例，不再携带Qt和完整网页引擎。整个 `portable/TimbreAnalyzerWebView2` 文件夹可以单独复制到具备上述运行组件的电脑，不依赖本项目目录、父目录 `.venv`、系统Python或原始研究数据。`build-manifest.json`记录所用运行库与文件校验值。

“选择音频”打开系统文件选择窗口；导出JSON／CSV时打开保存窗口。窗口关闭后不保留界面会话，音频不落盘。诊断日志位于 `%LOCALAPPDATA%/TimbreAnalyzer/logs/desktop.log`，不记录音频内容。

源码继续保留，供研究维护与重新打包。开发者才需要Python环境：

```powershell
python -m pip install -r requirements-desktop.txt
python desktop.py
```

界面无需Node.js、联网CDN或前端构建。音频只提交至127.0.0.1上的本机服务，在内存中处理，不保存上传文件，也不发往外部服务。服务用于本机运行，不作公网部署。

在64位Windows上重新打包，使用Python 3.12创建独立环境，然后在本目录执行：

```powershell
python -m venv .build-env
.build-env/Scripts/python.exe -m pip install -r requirements-build.txt
.build-env/Scripts/python.exe tools/build_portable.py
.build-env/Scripts/python.exe tools/verify_portable.py
```

打包脚本只更新本目录下的便携产物和构建缓存；`portable-build.json`记录ZIP校验值和体积。校验脚本从ZIP解压到中文含空格路径，移除子进程中的Python／Conda环境变量和PATH入口，再实际启动EXE并逐一提交32个单音。

## 文件

- `server.py`：本机HTTP服务和启动入口。
- `desktop.py`、`local_service.py`：独立桌面窗口、文件导出与随窗口退出的本机服务。
- `windows_runtime.py`：只读检测WebView2和.NET Framework；`--check-runtime --report-path 路径.json`可导出诊断结果。
- `engine/`：分析适配层，以及研究实现的冻结副本。
- `static/`：中文界面、绘图、片段选择和导出。
- `research/`：评分系数、参考分布、样本指纹、示例和来源校验信息。
- `tests/`：研究样本数值一致性、异常音频、片段和HTTP接口测试。
- `tools/build_research_assets.py`：仅在原研究仓库中使用，重新导入研究快照；普通运行不需要执行。
- `tools/build_portable.py`、`tools/verify_portable.py`：便携版打包与实际EXE验证。
- `portable/`、`音色分析器-Windows-x64.zip`：免安装文件夹和可分发压缩包。

在原项目根目录运行测试：

```powershell
.venv/Scripts/python.exe -m unittest discover -s timbre_analyzer/tests -v
```

HTTP测试需要操作系统允许本机回环通信。`research/provenance.json`记录源代码和模型指纹。32个示例均来自本项目CTIS派生单音，清单与校验值见 `research/examples.json`；上游来源及许可快照见 `research/CTIS_SOURCE_README.md`，其许可和署名条件继续适用。

前端逻辑另有9项检查，可运行 `node timbre_analyzer/tests/test_frontend.mjs`。软件19项Python测试通过，涵盖32个示例分析、随机选择、避免连续重复、服务退出后释放端口，以及运行组件缺失／过旧／按用户安装等情况；原项目23项测试及前端9项逻辑检查在此前基线验证中通过。示例S0015参数与原研究数据一致。当前轻量版交互检查见 `webview2-validation.json`，便携EXE接口验证见 `portable-validation.json`；`desktop-validation.json`是此前Qt版本的历史记录。未另测干净Windows 10机器或虚拟机。
