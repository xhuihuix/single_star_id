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
  - 维护单机工作会话：当前 `FramePacket`、单调递增 `frame_id`、帧内容版本 `frame_revision`、当前 `ParameterSnapshot`（定义于 `server/param_store.py`）、`StarCatalog` / `StarPairIndex`（默认内置合成星表兜底）、`SingleFrameDetectionResult`、`StarSelectionManager`、`RecognitionResult`。
  - 灰度策略变化时按当前帧 `source_path` 重新解码，并清空旧的检测/识别结果；前端通过 `frame.revision` 刷新预览与直方图。
  - 通过检测/识别参数指纹判断结果是否过期，状态中返回 `stale.detection` / `stale.recognition`；识别前若检测结果过期会自动重新提取。
  - 可选 `settings_path` 参数会在启动时恢复上次参数，并在配置/星表变化后原子写回本地；ROI 不跨重启保存。
  - 负责 8-bit 预览图生成、默认 128-bin 亮度直方图统计、精确像素 `(x, y)` DN 值查询与 CSV 导出。JPEG 焦距读取优先使用 EXIF 子 IFD，并兼容顶层焦距标签。
- `watch_service.py` (`WatchFolderService`)：
  - 封装 `io/watch_folder.py` 的 `WatchFolderScanner`，在异步后台任务中每 `250ms` 轮询目标目录。
  - 新图稳定写盘后自动加载帧；若开启 `auto_extract_on_watch` / `auto_identify_on_watch`，依次自动执行提取与识别，并通过 WebSocket 广播 `watch_frame` 事件。
- `app.py` (`create_app`, `launch_web`)：
  - 构建 FastAPI 应用，挂载 `web/` 静态资源并暴露 REST API 与 `/ws/events`。`web` extra 通过 `uvicorn[standard]` 安装 WebSocket 协议依赖。
  - `launch_web()` 自动绑定可用端口并打开系统默认浏览器。应用的 lifespan 负责在退出时停止热文件夹监听。

## 3. REST API 与 WebSocket 契约

- `GET /api/state` 返回会话状态快照，并在 `catalog_library` 中附带本地星表资源列表。
- `GET /api/catalog/library` 扫描 `data/catalogs/` 与 `data/`，返回 `catalogs` 和 `indexes` 两个列表。条目包含 `name` 与绝对 `path`，索引条目还包含文件头中的 `build_params`。
- `POST /api/frame/open`：按本地路径读取图像（`{"path": "..."}`）。
- `POST /api/frame/upload`：通过 `multipart/form-data` 上传单帧图像（支持浏览器文件选择或拖拽）。
- `GET /api/frame/{frame_id}/preview.png?lo_pct=2.0&hi_pct=99.8`：返回 8-bit 灰度 PNG 二进制流。
- `GET /api/frame/{frame_id}/histogram?bins=128`：返回亮度分布 `counts`、桶边界 `edges`、采样范围 `min` / `max` 以及默认拉伸分位对应的 DN `p2` / `p998`。桶数可在 16–512 之间指定。
- `GET /api/frame/{frame_id}/pixel?x=&y=`：返回精确整数像素 `[iy, ix]` 的原始 DN 值。
- `POST /api/config`：增量更新相机参数、算法类型、提取/几何参数、ROI 与图层开关。`input_opts.gray_mode` 变化会立即重新解码当前帧；相机非法参数返回明确的 400 错误。
- `POST /api/catalog/load` 根据 `kind` 选择二进制星表（`binary`）、内置合成星表（`synthetic`）或 MATLAB 星表（`mat`）。外部星表通过 `catalog_path` 指定，`index_path` 为空时实时构建角距索引。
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
  - 灰度策略切换后立即重新解码当前图像；若已提取星点则自动重新提取，识别结果标记为过期。
  - 相机弹窗使用浮点输入 `step="any"`，支持 `18.59044 mm` 这类标定焦距；保存前做字段级校验并在弹窗内显示错误；实时显示 FOV 与像元比例；支持使用当前图像分辨率、读取 EXIF 焦距以及主点/切向/高阶畸变参数。
  - 星表索引参数修改后显示“需重建索引”提示；轻量检测/几何参数失焦后自动保存。
  - 中央 `<canvas>` 视口：严格遵循 `(-0.5, -0.5)` 半像素对齐，支持滚轮缩放、拖拽平移、双击复位、矩形 ROI 绘制/微调、星点三态（黄圈/红叉/青菱形/粉框高亮）、橙色匹配几何连线与绿色全视场重投影标注；顶部结果过期条提供“重新提取 / 重新识别”入口。
  - 右侧明细标签页：识别总览、星点列表（点击高亮、双击居中放大、状态切换）、匹配明细。
  - 长操作使用全屏忙碌遮罩与进度文案，避免重复点击；参数自动保存后顶部显示保存状态。

## 5. 回归验收

- 运行 `python -m pytest -q`，覆盖核心模块、预设与 Web API。
- 新增回归覆盖：灰度切换重新解码当前帧、标定焦距 `18.59044` 可保存、非法相机参数返回 400、星表最大角距持久化、参数跨会话恢复、相机变化后识别结果标记过期。
- 通过 `python scripts/launch_web.py` 检查主页和 WebSocket，浏览器验收覆盖单帧（含 16-bit TIFF）、ROI 绘制、星点三态、Triangle/Pyramid 识别、灰度即时切换、相机弹窗校验与热文件夹。
