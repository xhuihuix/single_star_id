# SingleStarID · 单帧几何星图识别软件

面向实拍星图（如佳能 EOS R10 等相机）与单帧测试场景的轻量级星图识别桌面工程，采用 Spec 驱动设计与 PySide6 + pyqtgraph 三栏交互界面。

## 核心特性

- **单帧几何识别**：内置 **Triangle**（三角形）与 **Pyramid**（金字塔）单帧识别算法，不包含多帧联合或贝叶斯后端。
- **双模式图像输入**：
  - **单帧文件**：支持 `.tif/.tiff`（8/16-bit）、`.png`、`.jpg/.jpeg`，支持 RGB 转灰度策略与 EXIF 焦距读取。
  - **热文件夹监听（Watch Folder）**：配合外部相机控制软件（如佳能 EOS Utility）联机拍摄，新照片写盘稳定后自动加载显示（可选自动提取与识别）。
- **矩形 ROI 提取**：支持在图像上绘制矩形框避开建筑物/地面灯光，并对高分辨率图像做局部裁剪加速提取。
- **交互式星点筛选**：提取后可直接在图像上左键点击剔除假星，或 `Ctrl+左键`/锁定模式指定某几颗星用于识别。
- **观察性全视场重投影**：识别成功后自动将星表全视场恒星重投影为绿色圆圈并统计内点数，供人工目视核验。

## 快速开始（推荐使用 `star-recognition` Conda 环境）

```powershell
conda activate star-recognition
pip install -e ".[gui,dev]"
python -m pytest -q
python scripts/launch_gui.py
```

Windows 下也可直接双击 `launch_gui.bat` 启动（脚本会自动查找 `star-recognition` 环境）。

## 目录结构

- `specs/`：工程设计规范（`00_OVERVIEW.md` ~ `04_GUI_DESIGN.md`）
- `records/`：开发与验证工作日志（`WORKLOG.md`），便于后续交接与持续迭代
- `src/single_star_id/`：
  - `core/`：相机模型、相机配置、SO(3) 几何、星表与星对索引
  - `io/`：图像加载、EXIF 读取、热文件夹监听与相机预设读写
  - `detection/`：矩形 ROI 局部裁剪提取、三态星点筛选管理与 CSV 导出
  - `algos/`：Triangle / Pyramid 几何识别（支持筛选/锁定星点）与重投影统计
  - `gui/`：PySide6 + pyqtgraph 三栏交互界面与参数持久化
- `tests/`：核心几何、IO/热文件夹、ROI 提取/筛选、算法识别与参数持久化测试
