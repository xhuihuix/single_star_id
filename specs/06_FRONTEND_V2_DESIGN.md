# 06 · 新版平板端前端架构规范（Frontend v2 · MateBook E 触控工作台）

## 1. 背景与设计目标

旧版三栏桌面式前端已归档至 `web_legacy/`。新版前端源码位于 `frontend/`，专为 **华为 MateBook E（Windows 触控平板 + OLED 屏幕 + 相机联机导图）** 设计，核心原则：

1. **全屏画布优先（Canvas-First）**：星图画布占满 100% 视口，控制区全部采用毛玻璃悬浮 HUD、底部拇指 Dock 与按需滑出抽屉。
2. **成熟开源库替代手写底层**：
   - UI 框架：`Vue 3` + `Vite` + `Tailwind CSS v4` + `daisyUI v5`
   - 画布与手势/ROI：`Konva.js`（`vue-konva`），利用 Scene Graph 管理星点标注点击与 `Transformer` 四角 ROI 拖拽缩放。
   - 直方图与拉伸：`Chart.js` + `noUiSlider` 双滑块触控范围条。
   - 图标：`lucide-vue-next`。
3. **野外零外网依赖**：通过 `vite build` 将静态资源直接打包输出至 `web/`（`base: "/static/"`），由 `server/app.py` 托管，无需运行时 Node 环境或外网 CDN。

## 2. 目录与模块职责 (`frontend/src/`)

- `api/client.js`：REST API（含新增 `POST /api/system/pick_folder`）与 `/ws/events` 自动重连封装。
- `stores/session.js`：全局响应式状态，包括后端 `state` 快照、手势模式 `browse/roi/exclude/pin`、红光夜视模式及最近热文件夹。锁帧和待切换状态由后端通过 `state.watch.locked` 和 `state.watch.pending` 提供。
- `components/StarStage.vue`：Konva 全屏星图舞台（双指捏合缩放、单指模式分发、ROI `Transformer` 四角手柄、星点气泡菜单、像素 DN 探测、空状态导图/联机卡片）。
- `components/TopBar.vue`：悬浮顶栏、相机热文件夹联机浮窗（支持系统原生文件夹选择框）、锁定视图切换、EXIF 焦距一键应用、红光模式切换。
- `components/BottomDock.vue`：底部拇指操作区（4 选 1 手势胶囊、提取/识别/一键识别、图层显隐弹出面板）。
- `components/HistogramPopover.vue`：`Chart.js` 128-bin 对数直方图 + `noUiSlider` 黑白场双滑块。
- `components/ResultHud.vue` & `components/ResultDrawer.vue`：右上角紧凑姿态 HUD 浮卡（含结果过期一键重算）与右侧滑出星点/角距明细抽屉。
- `components/SetupDrawer.vue`：低频设备与参数抽屉（灰度策略、步进器+预设芯片、相机内参与高级参数、星表加载、预设 JSON 导入导出）。

## 3. 本地开发与构建命令

```powershell
# 1. 首次安装前端依赖（在 frontend/ 目录）
cd frontend
npm install

# 2. 开发模式（热更新，自动代理 /api 与 /ws 到 127.0.0.1:8765）
# 先在另一终端启动 Python 后端：python scripts/launch_web.py
npm run dev

# 3. 生产构建（产物输出至 ../web/，供 launch_web.py / launch_web.bat 离线托管）
npm run build
```

## 4. 后续可继续完善的扩展点

- **会话缩略图条**：可在 `StarStage.vue` 左侧增加本次会话导入图像的缩略图快切栏。
