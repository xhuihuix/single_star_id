# SingleStarID · 单帧几何星图识别软件

面向实拍星图（如佳能 EOS R10 等相机）与单帧测试场景的轻量级星图识别软件。Python 后端在本机处理图像和识别，静态 HTML/JS 前端在浏览器提供三栏交互界面。

## 核心特性

- **单帧几何识别**：内置 **Triangle**（三角形）与 **Pyramid**（金字塔）单帧识别算法，不包含多帧联合或贝叶斯后端。
- **双模式图像输入**：
  - **单帧文件**：支持 `.tif/.tiff`（8/16-bit）、`.png`、`.jpg/.jpeg`，支持 RGB 转灰度策略与 EXIF 焦距读取。
  - **热文件夹监听（Watch Folder）**：配合外部相机控制软件（如佳能 EOS Utility）联机拍摄，新照片写盘稳定后自动加载显示（可选自动提取与识别）。
- **矩形 ROI 提取**：支持在图像上绘制矩形框避开建筑物/地面灯光，并对高分辨率图像做局部裁剪加速提取。
- **交互式星点筛选**：提取后可切换画布点击模式，点击剔除假星或锁定指定星点用于识别。
- **观察性全视场重投影**：识别成功后自动将星表全视场恒星重投影为绿色圆圈并统计内点数，供人工目视核验。

## 快速开始（推荐使用 `star-recognition` Conda 环境）

```powershell
conda activate star-recognition
pip install -e ".[web,dev]"
python -m pytest -q
python scripts/launch_web.py
```

服务在本地回环地址启动，并自动打开默认浏览器。Windows 下也可双击 `launch_web.bat` 启动，脚本优先查找 `star-recognition` 环境。运行 `launch_web.bat --check` 可查看选中的 Python 路径。

## 本地星表

将 `.scat` 星表和可选的 `.sidx` 角距特征库放在 `data/catalogs/` 或 `data/`。首次启动时，程序按此目录顺序查找星表，并优先加载同名或以星表文件名加 `_pairs_` 开头的索引。没有配套索引时，程序从星表构建索引。已保存的星表选择会在启动时恢复。

在设置抽屉中选择「二进制星表 (.scat/.sidx)」，可刷新资源列表并分别选择星表和角距库。选择「从当前星表实时构建」时，程序使用抽屉中的极限星等和最大角距。手动路径输入和 MATLAB (.mat) 模式仍可使用。

## 目录结构

- `specs/`：工程设计规范，入口为 [工程总览](specs/00_OVERVIEW.md) 和 [Web 后端与界面](specs/05_WEB_BACKEND_AND_UI.md)
- `records/`：开发与验证工作日志（`WORKLOG.md`），便于后续交接与持续迭代
- `src/single_star_id/`：
  - `core/`：相机模型、相机配置、SO(3) 几何、星表与星对索引
  - `io/`：图像加载、EXIF 读取、热文件夹监听与相机预设读写
  - `detection/`：矩形 ROI 局部裁剪提取、三态星点筛选管理与 CSV 导出
  - `algos/`：Triangle / Pyramid 几何识别（支持筛选/锁定星点）与重投影统计
  - `server/`：FastAPI API、WebSocket、参数快照与 JSON 预设
- `web/`：静态 HTML、CSS 和 JavaScript 浏览器界面
- `tests/`：核心几何、IO/热文件夹、ROI 提取/筛选、算法识别、参数持久化与 Web 接口测试
