# 05 · Python 后端与 HTML/JS 前端架构规范

## 1. 架构目标与设计原则

为解决 PySide6 + pyqtgraph 打包体积过大（目录版约 246 MB）及桌面端 UI 耦合过重（`main_window.py` 约 53 KB）的问题，前端界面迁移至纯静态 **HTML5 + ES Module JS + Canvas2D**，由轻量 Python 后端（FastAPI + Uvicorn）在本地回环地址 `127.0.0.1` 托管。

核心数据流原则——**计算留后端、显示传前端、二进制与 JSON 分离**：
1. **原始图像不跨进程往返**：单帧加载与热文件夹新图直接由 Python 后端读入内存缓存，星点提取、ROI 裁剪与几何识别全在后端就地完成。
2. **预览图走 HTTP 二进制流**：后端完成 `2% ~ 99.8%` 自动对比度拉伸（或用户指定分位区间）后，以 8-bit 灰度 PNG 二进制流（`/api/frame/{id}/preview.png`）下发给浏览器 `<canvas>`，严禁将大图 Base64 编码塞入 JSON 或 WebSocket。
3. **交互与状态走轻量 JSON / WebSocket**：画布缩放/平移、ROI 拖拽、图层显隐在前端本地完成；提取、筛选、识别、热文件夹推送与直方图统计通过轻量 JSON API 与 `/ws/events` 同步。
4. **离线零外部依赖**：`web/` 不强依赖任何外网 CDN，确保野外实拍无网环境下开箱即用。

## 2. 后端模块结构 (`src/single_star_id/server/`)

- `session.py` (`WebSession`)：
  - 维护单机工作会话：当前 `FramePacket`、单调递增 `frame_id`、当前 `ParameterSnapshot`（复用 `param_store.py` 数据结构）、`StarCatalog` / `StarPairIndex`（默认内置合成星表兜底）、`SingleFrameDetectionResult`、`StarSelectionManager`、`RecognitionResult`。
  - 负责 8-bit 预览图生成、默认 128-bin 亮度直方图统计、精确像素 `(x, y)` DN 值查询与 CSV 导出。JPEG 焦距读取优先使用 EXIF 子 IFD，并兼容顶层焦距标签。
- `watch_service.py` (`WatchFolderService`)：
  - 封装 `io/watch_folder.py` 的 `WatchFolderScanner`，在异步后台任务中每 `250ms` 轮询目标目录。
  - 新图稳定写盘后自动加载帧；若开启 `auto_extract_on_watch` / `auto_identify_on_watch`，依次自动执行提取与识别，并通过 WebSocket 广播 `watch_frame` 事件。
- `app.py` (`create_app`, `launch_web`)：
  - 构建 FastAPI 应用，挂载 `web/` 静态资源并暴露 REST API 与 `/ws/events`。`web` extra 安装 `wsproto`，供 Uvicorn 处理 WebSocket 握手和消息。
  - `launch_web()` 自动绑定可用端口并打开系统默认浏览器。

## 3. REST API 与 WebSocket 契约

- `GET /api/state`：返回会话完整状态快照（配置、当前帧元信息、星表覆盖信息、提取统计、星点列表、识别结果、重投影列表、热文件夹状态）。
- `POST /api/frame/open`：按本地路径读取图像（`{"path": "..."}`）。
- `POST /api/frame/upload`：通过 `multipart/form-data` 上传单帧图像（支持浏览器文件选择或拖拽）。
- `GET /api/frame/{frame_id}/preview.png?lo_pct=2.0&hi_pct=99.8`：返回 8-bit 灰度 PNG 二进制流。
- `GET /api/frame/{frame_id}/histogram?bins=128`：返回亮度分布 `counts`、桶边界 `edges`、采样范围 `min` / `max` 以及默认拉伸分位对应的 DN `p2` / `p998`。桶数可在 16–512 之间指定。
- `GET /api/frame/{frame_id}/pixel?x=&y=`：返回精确整数像素 `[iy, ix]` 的原始 DN 值。
- `POST /api/config`：增量更新相机参数、算法类型、提取/几何参数、ROI 与图层开关。
- `POST /api/catalog/load`：切换内置合成星表或加载 `.mat` 星表/索引并重建星对索引。
- `POST /api/detect`：执行全图或矩形 ROI 星点提取，更新 `StarSelectionManager`。
- `POST /api/stars/state`：支持单点切换（`cycle` / `set`）、批量设置或 `reset`。
- `GET /api/stars/export_csv`：导出当前星点提取与三态筛选 CSV。
- `POST /api/identify`：执行 Triangle / Pyramid 识别与全视场重投影统计。
- `POST /api/watch/start` & `POST /api/watch/stop`：启停热文件夹监听。
- `GET /api/presets/export` & `POST /api/presets/import`：导出/导入 `ParameterSnapshot` JSON。
- `WS /ws/events`：推送 `watch_frame`、`watch_error` 等实时通知。

## 4. HTML/JS 前端规范 (`web/`)

- **三栏深色天文主题布局**：
  - 左侧控制栏：输入与热文件夹、相机与星表、阶段 1（ROI 与提取）、阶段 2（筛选与识别）、图层与直方图拉伸。
  - 中央 `<canvas>` 视口：严格遵循 `(-0.5, -0.5)` 半像素对齐，支持滚轮缩放、拖拽平移、双击复位、矩形 ROI 绘制/微调、星点三态（黄圈/红叉/青菱形/粉框高亮）、橙色匹配几何连线与绿色全视场重投影标注。
  - 右侧明细标签页：识别总览、星点列表（点击高亮、双击居中放大、状态切换）、匹配明细。

## 5. 过渡期与旧 GUI 清理准则

- 过渡期内完整保留 `src/single_star_id/gui/`、`scripts/launch_gui.py` 与 `tests/test_gui_main_window.py`，确保旧桌面版与新 Web 版互不干扰。
- 当新后端与前端完成以下验收后，再移除旧 GUI 及 `PySide6`/`pyqtgraph` 依赖：
  1. `tests/test_web_server.py` 全部通过；
  2. 浏览器端完成单帧（含 16-bit TIFF）、ROI 绘制、星点三态、Triangle/Pyramid 识别与热文件夹联机实测。
