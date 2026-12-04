# 04 · Python 后端 + HTML/JS 前端架构迁移记录

**日期**：2026-12-04  
**状态**：Spec、后端 `server/`、静态前端 `web/` 与端到端接口测试已搭建完成；旧 `gui/` 暂留作过渡期参考。

## 1. 背景与决策

根据 `03_WINDOWS_PACKAGE_SIZE.md` 的打包体积测量结果，PySide6/Qt（88.97 MB）与 `gui/main_window.py`（53 KB 单体耦合文件）是工程体积与维护复杂度的主要来源。经讨论确认迁移至 **Python 轻量后端 + 纯静态 HTML/JS 前端** 架构：
- **计算留后端**：单帧加载、热文件夹轮询、13×13 星点提取、Triangle/Pyramid 识别与重投影全部保留在 Python 端就地完成。
- **显示传前端**：后端完成 2%~99.8% 自动拉伸后以 8-bit PNG 二进制流（`/api/frame/{id}/preview.png`）下发，避免 Base64 序列化开销。
- **离线零外部依赖**：`web/` 采用原生 ES Modules + HTML5 `<canvas>`，无 Node 构建步骤、无外网 CDN 依赖。

## 2. 本次新增与调整的文件

- **Specs**：
  - 更新 `specs/00_OVERVIEW.md`：明确 `server/` + `web/` 与过渡期 `gui/` 的单向依赖边界。
  - 新增 `specs/05_WEB_BACKEND_AND_UI.md`：定义 REST API、WebSocket `/ws/events`、前端三栏交互与旧 GUI 退出标准。
- **后端 (`src/single_star_id/server/`)**：
  - `session.py` (`WebSession`)：线程安全会话管理、PNG 预览缓存、128-bin 直方图统计、像素 DN 查询、相机/星表切换、提取/三态筛选/识别与 CSV 导出。
  - `watch_service.py` (`WatchFolderService`)：基于 `WatchFolderScanner` 的 `asyncio` 热文件夹轮询与 WebSocket 广播。
  - `app.py` (`create_app`, `launch_web`)：FastAPI 路由、静态资源托管与默认浏览器启动器。
- **前端 (`web/`)**：
  - `index.html`、`css/style.css`：深色天文主题三栏交互界面。
  - `js/api.js`、`js/histogram.js`、`js/canvas_view.js`、`js/app.js`：缩放平移（`(-0.5, -0.5)` 半像素对齐）、交互式 ROI 框选、星点三态点击、匹配连线与绿色重投影叠加、3 个明细标签页、相机弹窗与预设导入/导出。
- **配置与启动**：
  - 更新 `pyproject.toml`：新增 `[project.optional-dependencies] web` 与 `single-star-id-web` 入口。
  - 新增 `scripts/launch_web.py` 与 `launch_web.bat`。
- **测试 (`tests/test_web_server.py`)**：
  - 使用 FastAPI `TestClient` 覆盖 `/` 页面、`/api/state`、合成星图加载、PNG 预览流、直方图、像素查询、星点提取、三态切换、CSV 导出、Triangle 识别+重投影及预设导入导出。

## 3. 验证结果

在 Python 3.11 沙箱环境下执行全部 15 项非 GUI 单元测试（原 13 项 + 新增 `test_web_server.py` 2 项）：

```text
Ran 15 tests in 0.531s — OK
```

## 4. 下一步交接指引（本地联调与清理旧 GUI）

1. 在本地环境安装 Web 依赖并启动：
   ```powershell
   pip install -e ".[web,dev]"
   python -m pytest -q
   python scripts/launch_web.py
   ```
2. 使用真实 16-bit TIFF 星图与佳能 EOS Utility 热文件夹完成浏览器端全流程联调验收。
3. 验收通过后，可安全删除 `src/single_star_id/gui/`（删除前将 `param_store.py` 移至 `core/` 或 `server/`）、`scripts/launch_gui.py`、`tests/test_gui_main_window.py`，并从 `pyproject.toml` 移除 `PySide6`/`pyqtgraph` 后重新测量打包体积。
