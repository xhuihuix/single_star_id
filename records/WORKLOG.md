# SingleStarID 开发工作日志（WORKLOG）

本目录记录 `single_star_id` 工程每一步的设计决策、实现结果与验证状态，便于后续交接给本地 AI Agent 在 `day-star-flow` 环境中继续迭代与实测验收。

| 日期 | 里程碑 | 状态 | 详细记录 |
| :--- | :--- | :--- | :--- |
| 2026-12-03 | 工程骨架搭建、Spec 编写、核心/IO/提取/算法/GUI 实现与非 GUI 单元测试 | 已完成（13 项非 GUI 测试通过，GUI 源码语法编译通过） | `records/01_INITIAL_SCAFFOLD.md` |
| 2026-12-04 | 在 `day-star-flow` 完成可编辑安装、离屏 GUI 回归与 Windows 原生启动验收 | 已完成（20 项测试通过，其中 7 项为新增 GUI 测试。原生窗口启动与退出通过） | [02_LOCAL_GUI_TEST.md](02_LOCAL_GUI_TEST.md) |
| 2026-12-04 | 架构调整为 Python 后端 (`server/`) + HTML/JS 前端 (`web/`)，编写 Spec 05 与回归测试（暂留 `gui/`） | 已完成（15 项非 GUI + Web 后端测试通过；待本地浏览器与热文件夹实测后清理旧 GUI） | [04_WEB_BACKEND_AND_UI_MIGRATION.md](04_WEB_BACKEND_AND_UI_MIGRATION.md) |
| 2026-12-04 | 本地 Web 基线回归、浏览器联调和实拍识别核验 | 25 项测试通过；浏览器主流程通过，实拍 Triangle 存在容差敏感误识别；待目标 MAT 文件及 EOS Utility 联机复验 | [05_LOCAL_WEB_ACCEPTANCE.md](05_LOCAL_WEB_ACCEPTANCE.md) |
| 2026-12-04 | 移除旧桌面端、迁移预设模块并重新构建 Windows Web 包 | 18 项测试通过；源码与两种 Web 包均通过主页、WebSocket 和热文件夹验证；目录版缩小 34.13% | [06_REMOVE_LEGACY_GUI.md](06_REMOVE_LEGACY_GUI.md) |
| 2026-12-04 | 修复 Windows Web 批处理启动 | 未激活 Conda 时可找到项目环境，批处理启动通过主页和 WebSocket 验证，18 项测试通过 | [06_REMOVE_LEGACY_GUI.md#windows-批处理启动修复](06_REMOVE_LEGACY_GUI.md#windows-批处理启动修复) |
| 2026-12-04 | Web 交互修复：灰度即时生效、相机焦距保存、参数持久化与结果时效提示 | 24 项测试通过；浏览器烟测覆盖灰度切换、焦距 `18.59044` 保存、弹窗内联校验、结果过期提示与重启恢复 | [07_WEB_INTERACTION_FIXES.md](07_WEB_INTERACTION_FIXES.md) |
| 2026-12-04 | 归档旧前端，搭建 Vue 3 + daisyUI + Konva.js 平板前端并新增原生文件夹选择接口 | 旧版归档至 `web_legacy/`，新版源码位于 `frontend/` | [08_FRONTEND_REDESIGN_V2.md](08_FRONTEND_REDESIGN_V2.md) |
| 2026-12-04 | 构建 Frontend v2，补齐相机高级参数、选目录回归与后台锁帧 | 生产构建输出至 `web/`，27 项 pytest 通过。Chrome 已实测静态资源、WebSocket、导入拖放、灰度、缩放、ROI 四角与相机小数。其余页面交互由用户自行测试。默认设置误写与原生窗口验收情况见详细记录。 | [08_FRONTEND_REDESIGN_V2.md](08_FRONTEND_REDESIGN_V2.md#4-浏览器实测与交接) |
| 2026-12-05 | 优化星点提取、几何搜索、预览与热文件夹轮询 | 38 项 pytest 通过。24MP 提取接口从 10.48 秒降至 4.14 秒，核心额外分配峰值下降 64.2%。 | [09_BACKEND_PERFORMANCE.md](09_BACKEND_PERFORMANCE.md) |
