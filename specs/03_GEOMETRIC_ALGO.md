# 03 · 几何星图识别与观察性重投影规范

## 1. 算法范围

- 仅保留单帧几何识别算法：**Triangle（3 星，3 条角距约束）** 与 **Pyramid（4 星，6 条角距约束）**。
- 不包含多帧关联、分层贝叶斯或 1-DOF 匹配滤波。

## 2. 支持手动筛选与锁定的识别接口

`TriangleRecognizer` / `PyramidRecognizer`（模式点数 `m = 3` 或 `4`）提供统一入口：

```python
identify(
    xy_px: np.ndarray,
    camera: CameraModel,
    *,
    active_mask: np.ndarray | None = None,
    pinned_indices: Sequence[int] | None = None,
    detection_s: float = 0.0,
) -> RecognitionResult
```

### 选星组合规则
1. 先排除 `active_mask == False` 的星点（但 `pinned_indices` 中的星点始终保留）。
2. 若无 `pinned_indices`：按输入顺序（默认 SNR 降序）取前 `max_stars` 颗 `ACTIVE` 星，按最弱星索引递增遍历 `C(n, m)` 组合。
3. 若指定了 `pinned_indices`（设长度为 `k`）：
   - `k == m`：**仅验证这一组指定星点**，不搜索其他组合；
   - `k < m`：所有候选组合**必须包含全部 `k` 颗锁定星**，其余 `m - k` 颗从 `ACTIVE` 池中按 SNR 降序补充；
   - `k > m`：仅在 `pinned_indices` 内部遍历 `C(k, m)` 组合。
4. 仅当某个组合在 `angle_tolerance_deg` 内存在**唯一**满足 Wahba 旋转（`det(R)=+1`）且拟合角残差不超限的星表对应关系时接受，立即返回 `R_est` 与 `matched_detection_indices`（原始全局检测索引）。

## 3. 观察性全视场重投影（仅展示，不作程序门限）

识别成功获得 `R_est` 后，可调用 `compute_reprojection_summary(R_est, catalog, camera, xy_px, ...)`:
- 将星表内所有落入视场（且星等 `<= max_mag`）的恒星通过 `project_unit_rays(dirs_icrf @ R_est.T, camera)` 投影到像素平面；
- 统计与当前 `ACTIVE/PINNED` 检测点在 `match_radius_px` 内的最近邻匹配内点数与 RMS 像素残差；
- 返回 `ReprojectionSummary` 供 GUI 叠加绿色圆圈并在总览面板显示，**严禁将该指标用于程序自动拒绝 `R_est`**。
