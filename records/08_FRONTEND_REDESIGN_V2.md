# 08 · 前端 v2 重构脚手架搭建与旧版归档

日期：2026-12-04

## 1. 本轮目标

针对华为 MateBook E 平板触控与相机联机导图场景，归档旧版三栏前端，采用成熟开源库（Vue 3 + Vite + Tailwind/daisyUI + Konva.js + Chart.js + noUiSlider）从零搭建新版前端脚手架与核心页面。

## 2. 本轮改动

### 2.1 旧版前端归档
- 将原有 `web/` 目录完整备份归档至 `web_legacy/`，保留旧版样式与交互实现作为参考。
- 新版生产构建已输出至 `web/`，旧版参考实现位于 `web_legacy/`。

### 2.2 后端轻量增强 (`src/single_star_id/server/app.py`)
- 新增 `POST /api/system/pick_folder` 接口：在 Windows 本机通过 `tkinter.filedialog.askdirectory` 调起系统原生文件夹选择框并返回所选路径，解决平板模式下触控键盘手动输入长路径不便的问题。

### 2.3 新版前端脚手架与核心页面 (`frontend/`)
- 建立 `frontend/` 工程，配置 `vite.config.js`（开发期代理 `/api` 与 `/ws` 至 `127.0.0.1:8765`，构建期以 `base: "/static/"` 输出至 `../web`）。
- 实现核心模块：
  - `src/api/client.js` & `src/stores/session.js`：完整对接后端状态与 WebSocket 实时推送，新增“锁定当前帧（暂停自动切图）”“最近热文件夹记忆”“天文红光护眼模式”。
  - `src/components/StarStage.vue`：基于 `vue-konva` 实现全屏画布、双指捏合缩放、单指模式分发、ROI `Transformer` 四角手柄微调、星点点击气泡菜单与空状态相机/导图引导。
  - `src/components/TopBar.vue`、`BottomDock.vue`、`HistogramPopover.vue`、`ResultHud.vue`、`ResultDrawer.vue`、`SetupDrawer.vue`。

## 3. 构建与自动化测试

- Windows 上使用 Node.js 24.11.1 执行 `npm install` 与 `npm run build`。依赖已记录在 `frontend/package-lock.json`。最终构建使用 Vite 6.4.6、Tailwind CSS 4.3.5 和 daisyUI 5.8.3，用时 3.62 秒，共处理 1,690 个模块。输出 `web/index.html`、491.80 kB 的 JS 和 82.38 kB 的 CSS，资源通过 `/static/assets/` 加载。
- 在 Conda `star-recognition` 环境运行 `python -m pytest -q`，27 项通过，另有 1 条 Starlette TestClient 关于 httpx 的弃用警告。新增原生选目录接口的选中与取消测试，以及锁帧时保留原帧 DN 查询、手动切帧和停止监听的回归测试。相机焦距回归通过 `/api/config` 验证小数保存。
- 相机抽屉增加 `cx_px`、`cy_px`、`ep1`、`ep2`、`eq2` 的高级折叠区，均接受任意小数步长。主点留空时使用图像中心，畸变项留空时采用零值。角距明细与识别共用当前帧的相机模型。
- 锁帧期间，后端保留当前图像与识别会话，监听器记录最新到达的待切换文件。点击“切到最新帧”会载入该帧并保留锁定状态，解除锁定会恢复跟随。停止监听时清空等待队列。

## 4. 浏览器实测与交接

通过 `python scripts/launch_web.py` 启动服务，使用本机 Chrome 和 1280×800 触控模拟。以下为用户要求停止页面交互检查前取得的结果。触控记录来自浏览器模拟。

| 项目 | 实测结果 |
| :--- | :--- |
| 主页、静态资源和 WebSocket | 主页和生产 JS、CSS 均返回 HTTP 200，`/ws/events` 握手成功，连接指示变绿。初次观察到 favicon 404，已加入图标声明。 |
| 导入、拖放、DN 与缩放 | 文件输入与拖放均触发上传。左下角显示 DN，滚轮缩放由 155% 变为 180%，双指模拟捏合由 155% 变为 202%。 |
| 灰度策略 | 在 RGB=(10, 200, 30) 的测试帧上依次切换 Luma、Red、Blue、Green，帧修订号依次增加，显示 DN 分别为 124、10、30、200。 |
| ROI 与星点 | 单指绘制 ROI 后，四个角分别拖动并核对后端矩形值。鼠标清除 ROI 后完成星点提取，触控点开星点气泡并触发剔除。清 ROI 的模拟点按曾未发出请求，最终样式增加按钮触控设置后未复测。 |
| 相机内参 | 通过页面保存焦距 `18.59044 mm` 和五项高级小数，核对接口返回。清空高级输入后，主点返回空值，三个高级畸变项归零。 |
| 原生文件夹选择 | 浏览器按钮发出了 `POST /api/system/pick_folder`。自动化未能操作原生对话框，请求等待超时。选中与取消分支已由 pytest mock 覆盖。 |
| 待自行核验 | Dock 剔除和锁定模式的完整往返、Triangle/Pyramid 的页面识别和过期重算、明细排序居中、直方图双滑块、红光、浏览器热文件夹启停和锁帧，以及 MateBook E 实机表现。 |

早期浏览器验收误将测试配置写入默认的 `%APPDATA%/SingleStarID/settings.json`，涉及相机内参、所选算法和灰度参数。后续使用临时 `APPDATA` 重新启动。未找到与本机原预设匹配的备份，原值尚未恢复。
