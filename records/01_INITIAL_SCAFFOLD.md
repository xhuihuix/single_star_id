# 01 · 工程骨架搭建与核心模块实现记录

## 1. 已完成内容

1. **Spec 文档（`specs/00_OVERVIEW.md` ~ `specs/04_GUI_DESIGN.md`）**：
   - 明确单帧几何识别定位（仅保留 Triangle / Pyramid，不引入多帧联合或贝叶斯后端）；
   - 严格单向依赖：`core/` ← `io/` ← `detection/` ← `algos/` ← `gui/`；
   - 定义热文件夹监听防抖契约、`CameraProfile` 物理内参配置、矩形 ROI 局部裁剪提取、星点三态管理与观察性全视场重投影规范。
2. **核心层（`src/single_star_id/core/`）**：
   - `types.py`、`camera.py`、`geometry.py`、`catalog.py`；
   - 新增 `CameraProfile`、`RectROI`、`FramePacket`、`StarState`、`ReprojectionSummary` 与 `rotation_to_ra_dec_roll_deg`。
3. **输入层（`src/single_star_id/io/`）**：
   - `image_loader.py`：支持 `.tif/.tiff/.png/.jpg/.jpeg`，支持 `green/luminance/red/blue` 灰度转换及 EXIF 焦距读取；
   - `watch_folder.py`：`WatchFolderScanner` 实现文件大小与修改时间稳定防抖（默认 `0.30 s`）；
   - `camera_profile_io.py`：内置 Canon EOS R10（50mm / 35mm / 18mm）预设与 JSON 原子写入。
4. **提取与交互筛选层（`src/single_star_id/detection/`）**：
   - `extractor.py`：`extract_stars_in_roi` 对矩形 ROI 做 `6 px` 外扩裁剪后运行 13×13 方环背景估计，再映射回全图 0-based 坐标；
   - `star_selection.py`：`StarSelectionManager` 管理 `ACTIVE` / `EXCLUDED` / `PINNED` 三态切换与统计。
5. **算法层（`src/single_star_id/algos/`）**：
   - `geometric.py`：支持 `active_mask` 过滤假星、`pinned_indices` 强制锁定指定星点（覆盖 `k == m`、`k < m`、`k > m` 三种情形），并提供 `compute_reprojection_summary` 计算全视场重投影内点（仅作展示，不作拒识门限）。
6. **GUI 与启动（`src/single_star_id/gui/` & `launch_gui.bat`）**：
   - 继承 `star_id` 三栏 `QSplitter` 布局、`view_helpers.py` 与 `param_store.py`；
   - 集成 `pg.RectROI`、图像散点点击切换状态（左键剔除 / `Ctrl+左键` 锁定）、`WatchFolderController`、`CameraProfileDialog` 及 3 个右侧标签页；
   - `launch_gui.bat` 自动查找 `day-star-flow` conda 环境。

## 2. 验证结果

- **构建环境**：Linux Python 3.11.2（沙盒无 `PySide6`、`pyqtgraph`、`tifffile`、`pytest`）。
- **语法编译**：`PYTHONPATH=src python3 -m compileall -q src tests scripts` 全部通过。
- **单元测试**：`PYTHONPATH=src python3 -m unittest discover -s tests -v` **13 passed**（涵盖相机投影/反投影、Wahba 与 RA/Dec/Roll、RGB/TIFF 读取、热文件夹防抖、矩形 ROI 裁剪与前景剔除、三态筛选、Triangle/Pyramid 剔除与锁定识别、观察性重投影、参数快照往返）。

## 3. 交接给本地 `day-star-flow` 环境（下一阶段建议）

请在本地激活 `conda activate day-star-flow` 后按顺序完成以下验收与扩展：

1. **安装与测试**：
   ```powershell
   conda activate day-star-flow
   pip install -e ".[gui,dev]"
   python -m pytest -q
   python scripts/launch_gui.py
   ```
2. **GUI 交互与热文件夹实测**：
   - 补充 `tests/test_gui_main_window.py`（参考 `star_id` 的离屏 Qt 测试）验证窗口启动、`RectROI` 联动与点击散点切换状态；
   - 使用佳能 EOS Utility 联机拍摄 JPG/TIFF 至本地目录，验证热文件夹监听在真实文件写入下的防抖与自动提取流畅度。
3. **后续可选增强（按需）**：
   - 若实拍星表较深（如 Hipparcos ≤ 6.5 等）且视场较大，可考虑在 `algos/geometric.py` 中增加粗匹配后的全视场 Wahba 二次精化（利用重投影内点重新拟合 `R_est` 以进一步提高姿态精度）；
   - 如需支持佳能 `.CR3` 原图直读，可在 `io/image_loader.py` 中按需接入可选依赖 `rawpy`。
