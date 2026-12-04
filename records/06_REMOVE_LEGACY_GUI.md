# 06 · 移除旧桌面端并验收 Web 版

验收日期为 2026-12-04。基线为 `861b14f`。

## 清理范围

- 将 `src/single_star_id/gui/param_store.py` 迁移至 `src/single_star_id/server/param_store.py`，更新 `server/session.py` 和 `tests/test_param_store.py` 的导入。模块依赖图像加载、检测和识别配置，放在 `server/` 可以保持工程的依赖方向。JSON 预设结构和版本沿用原实现。
- 核对 `gui/paths.py` 的调用后随旧目录删除。其中的默认预设路径辅助函数仅服务于原 Qt 主窗口及其测试。同步删除 `scripts/launch_gui.py`、`launch_gui.bat` 和 `tests/test_gui_main_window.py`。
- 删除打包元数据中的 `gui` 依赖组及桌面命令入口。Web 组改用 `uvicorn[standard]>=0.17` 提供 WebSocket 依赖，沿用 FastAPI 与 python-multipart 的版本下界。
- 用 lifespan 上下文停止热文件夹监听。通过应用路由器注册，以保留 FastAPI 0.92 的依赖下界。现有 WebSocket 回归用例同时验证退出应用会停止仍活跃的监听。
- README 和现行规范统一使用 Web 启动入口。Spec 04 标记为历史设计。

## 回归

- `src/` 与 `tests/` 中搜索 `PySide6`、`pyqtgraph` 和 `single_star_id.gui`，均为零匹配。
- Conda `star-recognition` 中重新执行 `python -m pip install -e ".[web,dev]"` 成功。`python -m pytest -q` 为 18 通过，0 失败，0 跳过。已移除的 7 项 Qt 测试对应上一版 25 项总数。FastAPI 退出事件的弃用警告已消失，仍有 1 条 Starlette 测试客户端对 HTTPX 的弃用警告。
- 运行 `python scripts/launch_web.py`，Chrome 访问主页及静态资源成功。向独立临时监听目录写入 16-bit TIFF，页面从 `/ws/events` 收到 `watch_frame`，自动显示图像并提取 12 个星点。验证停止监听和正常关闭服务。
- 本轮验收范围是桌面端清理。实拍 Triangle 容差、目标部署 MAT 文件和 EOS Utility 相机落盘复验见 [05_LOCAL_WEB_ACCEPTANCE.md](05_LOCAL_WEB_ACCEPTANCE.md)。

## Windows 打包体积

在独立的 `single_star_id_pack` 环境中使用 Python 3.12.16 和 PyInstaller 6.22.3，以 `scripts/launch_web.py` 构建 `--onedir` 与 `--onefile` 两版。使用 `--console --noupx --exclude-module PySide6 --exclude-module pyqtgraph`，并通过 `--add-data "<web 目录的绝对路径>:single_star_id/server/web"` 打入静态资源。按文件字节数比较，1 MB = 1,000,000 字节。

| 形态 | 旧桌面包 | 新 Web 包 | 降幅 |
| :--- | ---: | ---: | ---: |
| 完整目录版 | 246,563,990 B | 162,413,952 B | 84.15 MB（34.13%） |
| 单文件 EXE | 97,494,089 B | 68,031,722 B | 29.46 MB（30.22%） |

旧包数据来自 [03_WINDOWS_PACKAGE_SIZE.md](03_WINDOWS_PACKAGE_SIZE.md)。这些数字反映完整应用形态的实际变化，包含 Web 依赖、静态资源与控制台入口。单文件行比较分发 EXE 大小。

新产物位于 `dist/web-onedir/SingleStarIDWeb/` 和 `dist/web-onefile/SingleStarIDWeb.exe`。目录文件清单与单文件内部归档均无 PySide6、Qt6、pyqtgraph 或 shiboken 匹配。两个 EXE 均在项目目录外、仅含 Windows 系统目录的 PATH 下启动，经浏览器验证主页、静态资源、WebSocket、16-bit TIFF 自动显示、12 个星点提取和退出。

## Windows 批处理启动修复

从未激活 Conda 的 `cmd.exe` 复现批处理报错。原文件使用 LF 换行，命令被截断；在默认 PATH 下，裸命令 `conda activate` 命中 `conda.exe` 并报告需要初始化。修复后固定批处理为 CRLF，显式通过 `conda.bat` 激活项目环境，并验证解释器的 Web 依赖。新增 `launch_web.bat --check` 用于查看选中的解释器。

使用 Windows 用户及系统 PATH、以及只保留系统目录的 PATH，均通过 `--check` 并选中 `star-recognition`。从项目目录外用真实批处理启动 Chrome 联调，主页返回 200，WebSocket 收到新 TIFF 的 `watch_frame`，页面提取 12 个星点。pytest 为 18 通过。
