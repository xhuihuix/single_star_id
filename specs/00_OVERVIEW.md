# 00 · 工程总览与架构边界

## 1. 工程定位

`single_star_id` 是一款面向**实拍星图与单帧测试场景**的轻量级几何星图识别软件，主要支持 **Triangle（三角形）** 与 **Pyramid（金字塔）** 单帧几何识别算法。

工程目标：
1. 适配单帧图像与**热文件夹监听流**（配合佳能 EOS Utility 等外部相机控制软件联机拍摄）。
2. 支持 **矩形 ROI** 局部星点提取（避开地面建筑物、树木与地平线杂散光）。
3. 支持提取后**手动点选/剔除假星或锁定指定星点**，提高复杂实拍条件下的识别鲁棒性。
4. 严格遵循 Spec 驱动开发与单向模块依赖，采用 **Python 轻量后端 + HTML/JS 前端**。

## 2. 模块依赖方向

严格单向依赖，禁止底层模块反向导入上层模块：

```text
core/  <--  io/  <--  detection/  <--  algos/  <--  server/ + web/ & scripts/
```

- `core/`：相机模型、相机配置文件、SO(3) 几何、星表与星对角距索引、全局数据契约。
- `io/`：单帧图像加载、EXIF 焦距读取、热文件夹监听扫描与防抖、相机配置 JSON 读写。
- `detection/`：矩形 ROI 裁剪与星点提取（13×13 局部方环背景估计）、星点三态（`ACTIVE` / `EXCLUDED` / `PINNED`）管理与 CSV 导出。
- `algos/`：统一识别接口 `StarRecognizer`、Triangle / Pyramid 几何识别（支持过滤与锁定星点）及观察性全视场重投影统计。
- `server/` & `web/`：FastAPI + WebSocket 本地后端会话、参数快照与 JSON 预设，以及静态 HTML/JS 三栏交互界面。图像走 HTTP 二进制预览流，指令与热文件夹事件走 JSON/WebSocket。

运行 `python scripts/launch_web.py` 或双击 Windows 下的 `launch_web.bat` 启动应用。

## 3. 统一坐标与物理约定

1. **0-based 像素中心坐标**：图像形状 `(H, W)`，数组索引 `image[y, x]`，像素中心为整数 `(x, y)`，显示矩形原点为 `(-0.5, -0.5)`。
2. **右手系相机坐标**：$+x$ 向右、$+y$ 向下、$+z$ 沿光轴向前；$\mathbf{v}_{\text{cam}} = \mathbf{R}_{\text{icrf}\to\text{cam}}\mathbf{v}_{\text{icrf}}$。
3. **角度与姿态**：星间角距与残差在算法内部使用弧度（`rad`），界面展示统一使用度（`deg`）或角秒（`arcsec`）；光轴指向以 ICRF 赤经/赤纬/滚转角 `(RA, Dec, Roll)` 展示。
