# 02 · 本地 GUI 测试验收

验收日期为 2026-12-04。先通读 `specs/00_OVERVIEW.md` 至 `specs/04_GUI_DESIGN.md`、`WORKLOG.md` 和 `01_INITIAL_SCAFFOLD.md`，再完成本地安装、交互回归与启动验证。

## 环境与执行结果

- Windows 11 专业版 64 位，版本 10.0.26100。PowerShell 激活 conda 环境 `day-star-flow`，解释器为 `D:\application\miniconda3\envs\day-star-flow\python.exe`，Python 3.12.15。
- PySide6 6.12.1、pyqtgraph 0.14.0、tifffile 2026.9.20、pytest 9.1.1 均可正常导入。工程以可编辑方式安装为 `single-star-id 0.1.0`。
- GUI 自动化使用 Qt 离屏平台、临时 INI 设置和合成 16-bit TIFF。识别用例运行实际提取器、几何识别器和 Qt 工作线程。

| 执行命令或检查 | 结果 |
| :--- | :--- |
| `conda activate day-star-flow`，随后 `python -m pip install -e ".[gui,dev]"` | 安装成功 |
| `python -m pytest -q`（补充 GUI 测试前） | 13 通过，0 失败 |
| `python -m pytest -q tests/test_gui_main_window.py`（首轮） | 2 通过，3 失败，分别暴露 ROI 预设、主窗口图像轴序和散点重复点击问题 |
| `python -m pytest -q tests/test_gui_main_window.py`（修复并补齐边界测试后） | 7 通过，0 失败 |
| `python -m pytest -q`（最终） | 20 通过，0 失败，0 跳过 |
| `cmd /c launch_gui.bat --check` | 修复批处理解析问题后通过，选中 `day-star-flow` 的解释器 |
| `python scripts/launch_gui.py` | 检测到带有正确标题的 Windows 原生窗口，关闭后退出码为 0，标准错误为空 |
| 静态扫描 `src/single_star_id` 的包内导入 | 未发现低层反向导入高层 |

## GUI 覆盖与修复

| 验收场景 | 覆盖与修复 |
| :--- | :--- |
| 主窗口与参数预设 | 验证三栏与三个结果标签页、JSON 预设导出和导入、重启恢复及启动时询问。保存矩形 ROI 的开关与位置尺寸，加载图像时沿用已恢复的 ROI。旧版预设缺少 ROI 字段时仍可读取。 |
| 图像与 ROI | 主窗口显式使用 row-major 图像项，验证非正方形 TIFF 的半像素对齐。启用并调整 `RectROI` 后执行提取，核对星点数量和全图坐标。移动或缩放后清除旧结果，宽高为零时提示调整，重置后可重新提取。 |
| 手动筛选 | 用 Qt 视口鼠标事件验证左键剔除和恢复、Ctrl+左键锁定和解锁、锁定模式及重新提取后状态重置。高亮与重投影图层放行鼠标点击，锁定读取本次事件的修饰键。星点列表状态列可取消勾选来剔除星点。 |
| Triangle 与 Pyramid | 使用同一帧和合成星表连续切换算法，核对剔除点未入选且锁定点进入种子组合。核对 3 或 6 条橙色连线的端点、绿色重投影坐标（含未提取的视场星）、识别总览、列表 HIP 编号、匹配角距和拟合角误差。重跑提取会清除上一轮匹配明细。 |
| 热文件夹 | 向临时监听目录分段写入 TIFF，验证稳定前不加载、稳定后自动提取且已有文件被跳过。后台任务期间收到新帧时保留最新待处理帧，任务完成后接续加载和提取。 |
| 关闭窗口与启动脚本 | 后台任务期间请求关闭窗口时，待工作线程退出后完成关闭，避免线程仍在运行时销毁窗口。Windows 批处理改用 CRLF 并转义帮助文字中的 `&`。 |

## 实拍图像和真实星表接入待办

1. 准备有拍摄时间、镜头焦距、分辨率及已知指向或独立解算结果的实拍 TIFF/JPG。按实际传感器和裁切配置复核像元尺寸、主点和畸变，确认显示方向、灰度策略和 EXIF 焦距，再手动框选天空区域核查提取质量。
2. 用 EOS Utility 或实际采集软件连续保存实拍图像，记录写盘、稳定判定、加载和提取的耗时。用实际图像尺寸复验文件写入期间的防抖、忙时保留最新帧及自动提取/识别流程。
3. 确认真实 MATLAB 星表含 `catalog.id`、`catalog.mag` 和 `catalog.dir_icrf`。若使用预建索引，核对 `pair_angle_index` 的星号与星表一致、角距为弧度、星对下标为 MATLAB 1-based，并验证索引的星等与最大角距覆盖相机视场。随后用同一星表重建索引进行对照。
4. 对同一组实拍帧分别运行 Triangle 与 Pyramid，记录种子 HIP、RA/Dec/Roll、边残差、耗时及与独立指向的偏差。记录全视场重投影内点和 RMS 供诊断，沿用规范中的观察性用途。
