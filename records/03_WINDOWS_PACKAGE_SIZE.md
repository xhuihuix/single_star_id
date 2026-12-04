# SingleStarID Windows 打包体积分析

测量日期为 2026-12-04。保留现有 Python、PySide6 和 NumPy/SciPy 技术栈。日常部署优先考虑目录版，单次试用和临时分发可使用单文件版。有明确的体积上限时，先测量并裁剪打包依赖，再评估替换依赖或迁移技术栈。

## 构建与实测

从项目入口 `scripts/launch_gui.py` 构建 Windows x64 GUI 产物。构建使用独立的 Conda 环境 `single_star_id_pack`、Python 3.12.16、PyInstaller 6.22.3 和 PySide6 Essentials 6.12.1。两种构建均使用 `--windowed` 和 `--noupx`。

| 测量对象 | 字节数 | MB | MiB |
| --- | ---: | ---: | ---: |
| 单文件版 `dist/onefile/SingleStarID.exe` | 97,494,089 | 97.49 | 92.98 |
| 完整目录版 `dist/onedir/SingleStarID/` | 246,563,990 | 246.56 | 235.14 |
| 目录版启动器，已计入完整目录 | 11,706,423 | 11.71 | 11.16 |
| 单文件版运行时的临时解包文件 | 234,857,567 | 234.86 | 223.98 |
| 单文件版 EXE 与临时解包文件合计 | 332,351,656 | 332.35 | 316.96 |

表中使用文件长度，目录按所含文件长度累加。MB 按 1,000,000 字节计算，MiB 按 1,048,576 字节计算。单文件版把依赖压缩进 EXE，启动时将原生库等文件释放到临时目录。本次正常退出后确认临时文件已清理。目录版直接从同级的 `_internal` 加载依赖，分发时需保留整个目录。 [PyInstaller 打包机制](https://pyinstaller.org/en/stable/operating-mode.html)

两种 EXE 都在未激活 Conda 且 `PATH` 仅含 Windows 系统目录的条件下打开了主窗口，正常关闭后的退出码均为 0。同一依赖环境下的源码测试通过 20 项。EXE 验证覆盖启动和退出，未对真实星表、实拍识别和热文件夹执行打包后回归。

## 目录版的主要空间来源

| 组成 | 文件大小 | 用途 |
| --- | ---: | --- |
| Qt / PySide6 | 88.97 MB | 桌面窗口、图像绘制、交互式 ROI、星点标注 |
| NumPy / SciPy 及其 DLL | 100.95 MB | 数值运算、星点提取、重投影匹配、MATLAB 星表读取 |
| 其余文件 | 56.64 MB | Python 解释器、图像库、启动器及其他运行库 |

Qt / PySide6 和 NumPy / SciPy 合计约占完整目录的 **77%**。构建已使用干净的环境，后续减小体积应重点检查 PyInstaller 收集的依赖。

- Qt 目录中的 `opengl32sw.dll` 占 **20.64 MB**。它是软件渲染后备。评估是否排除时，应先在目标 Windows 环境验证图像绘制、缩放和 ROI。
- 源码直接使用 SciPy 的 `ndimage` 估计局部背景并提取连通域，使用 `cdist` 计算重投影匹配距离，使用 `loadmat` 读取星表和预计算星对索引。产物还包含 `optimize`、`stats` 等子包。裁剪前应确认它们的传递依赖关系。仅替换 `cdist`，其余两处仍然依赖 SciPy。 [星点提取](../src/single_star_id/detection/extractor.py) · [重投影匹配](../src/single_star_id/algos/geometric.py) · [星表读取](../src/single_star_id/core/catalog.py)

## 分发方式与优化顺序

| 使用场景 | 方案 | 空间代价 |
| --- | --- | --- |
| 临时试用或单文件传输 | 单文件 EXE | 存放约 97.49 MB，运行时额外使用约 234.86 MB 临时空间 |
| 固定电脑长期部署 | 目录版，可用 ZIP 或安装包传输 | 解压后的目录约 246.56 MB，无单文件启动解包步骤。目录版 ZIP 或安装包大小尚未实测 |
| 有明确的下载或安装体积上限 | 按目标指标裁剪 PyInstaller 收集项并重新构建 | 逐项测量收益，并用 EXE 验证图像读取、ROI、热文件夹、星表导入和两种识别算法 |

只有裁剪后仍超过目标，再评估替换 SciPy 或 Qt。更换编程语言但继续使用 Qt，仍需计入所用的 Qt 运行库。当前没有裁剪版构建结果，库文件大小仅用于确定排查优先级。
