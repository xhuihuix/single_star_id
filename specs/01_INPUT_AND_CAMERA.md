# 01 · 图像输入流与相机内参规范

## 1. 支持的图像格式与灰度策略

- 支持标准图像格式：`.tif`、`.tiff`（优先通过 `tifffile` 无损读取 8/16-bit，无 `tifffile` 时回退 `Pillow`）、`.png`、`.jpg`、`.jpeg`。
- 不在核心工程中强依赖相机原厂 SDK（如 EDSDK）或重型 RAW 解码库；联机拍摄推荐由外部相机软件将成片输出至本地目录，通过热文件夹模式接入。
- **RGB 转灰度策略**：读取彩色图像 `(H, W, 3)` 时，支持：
  - `green`（默认）：取 G 通道（拜耳阵列中绿色像素密度最高、色差拖尾最小）；
  - `luminance`：`0.299 R + 0.587 G + 0.114 B`；
  - `red` / `blue`：单通道提取。
- 输出统一封装为 `FramePacket`：
  - `image: np.ndarray`：`(H, W)` `float64`
  - `source_path: Path | None`
  - `timestamp_s: float`
  - `dtype_name: str`（原始数组类型，如 `uint16` / `uint8`）
  - `exif_focal_mm: float | None`（若 EXIF 含 `FocalLength` 则自动提取）

## 2. 热文件夹监听模式（Watch Folder）

- **纯 Python 扫描器（`WatchFolderScanner`）**：
  - 记录已处理文件路径集合与候选文件上次观察到的 `(size, mtime_ns)`；
  - 仅当文件大小连续两次检查（默认间隔 `300 ms`）保持稳定且大于 0 时，才判定写盘完成并触发读取，避免读取 EOS Utility 等软件正在写入的半截文件。
- **Qt 控制器（`WatchFolderController`）**：
  - 结合 `QFileSystemWatcher.directoryChanged` 与周期性防抖 `QTimer`（同时兜底轮询，防止网络盘或某些驱动漏发事件）；
  - 新帧就绪后发射 `frame_ready(FramePacket)` 信号，由主窗口决定仅刷新显示还是自动触发提取/识别。

## 3. 相机配置（`CameraProfile`）

- 实拍相机（如佳能 EOS R10：APS-C 6000×4000，像元约 `3.72 µm`）通过 `CameraProfile` 描述，支持两种等效构造与 JSON 持久化：
  1. 物理参数：`width`, `height`, `pixel_size_um`, `focal_length_mm`（主点默认 `(W-1)/2, (H-1)/2`，可选畸变 `ep1, ep2, eq1, eq2`）。
  2. 标定内参：直接指定 `fx_px, fy_px, cx_px, cy_px` 与畸变系数。
- `camera_model_from_profile(profile)` 将其无损转换为算法使用的 `CameraModel`。
