# 02 · 矩形 ROI 与星点提取、手动筛选规范

## 1. 矩形 ROI（`RectROI`）

- 定义：`RectROI(x0: float, y0: float, width: float, height: float)`，0-based 像素坐标系。
- **仅支持全图与矩形 ROI**（不引入自由多边形，保持裁剪、掩码生成与 UI 交互简洁稳定）。
- **大图像局部裁剪优化**：
  - 当指定 `RectROI` 时，先将矩形裁剪到 `[0, W] × [0, H]`，再向外扩展 `6 px` 安全边距（匹配 `13×13` 局部背景方环半径 `6`）截取子图；
  - 构造子图有效掩码 `valid_mask`（仅原始 ROI 内部为 `True`，外扩边距仅用于背景统计、不输出星点）；
  - 在子图上执行 `detect_stars`，并将质心坐标加回 `(crop_x0, crop_y0)` 映射为全图 0-based 坐标。

## 2. 星点提取器（`detect_stars`）

- 沿用 `star_id` 的 13×13 方环局部背景均值/方差估计与 8-连通域质心提取；
- 输入参数 `DetectionConfig(threshold_snr=4.0, min_area_px=2)`；
- 输出 `StarDetections(xy_px, peak_snr, area_px)`，按 `peak_snr` 降序排列。

## 3. 星点三态管理（`StarSelectionManager`）

提取出的每个星点（索引 `0 .. N-1`）维护一个状态枚举 `StarState`：
- `ACTIVE`（默认）：可用星点，参与自动组合搜索；
- `EXCLUDED`：用户手动剔除的假星（如地面灯光、热噪点、飞机航迹），**不参与任何识别**；
- `PINNED`：用户手动锁定的指定星点，强制优先用于几何识别。

状态切换规则：
- 图像左键点击星点 / 表格取消勾选：`ACTIVE <-> EXCLUDED`（若当前为 `PINNED` 则切回 `EXCLUDED`）；
- 图像 `Ctrl + 左键`（或「锁定模式」下左键）：在 `PINNED <-> ACTIVE` 间切换；
- 重新执行星点提取或切换新图像时，重置状态管理器。
