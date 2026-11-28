# Integration files

此目录包含对 LeRobot 源码树的**完整替换文件**（不是 diff），相对路径已在 `src/lerobot/...` 下对齐。

## 用法 A：直接覆盖（适用于任意接近的 LeRobot 版本）

```powershell
# 在 LeRobot 仓库根目录执行
Copy-Item -Recurse -Force <path-to-astra-lerobot>\integration\src\lerobot\* .\src\lerobot\
```

若上游文件在目标版本中已变化，覆盖会丢失上游更新，请先 `git diff` 对比后手动合并。

## 用法 B：使用补丁（精确对齐基线提交 0f392484）

```powershell
git checkout 0f392484458cb5ebca0310c0c4c47390a31c80ed
git apply <path-to-astra-lerobot>\patches\0001-orbbec-astra-integration.patch
```

> Windows 上若因 `core.autocrlf=true` 导致 `patch does not apply`，
> 使用 `git apply --ignore-space-at-eol <patch>` 或先 `git config core.autocrlf false` 再打补丁。

## 文件清单

新增：

- `cameras/orbbec_astra/__init__.py`
- `cameras/orbbec_astra/_openni2_ctypes.py`
- `cameras/orbbec_astra/configuration_orbbec_astra.py`
- `cameras/orbbec_astra/camera_orbbec_astra.py`
- `processor/pointcloud_processor.py`

修改：

- `cameras/utils.py`
- `processor/__init__.py`
- `policies/act/processor_act.py`
- `scripts/lerobot_record.py`
- `utils/control_utils.py`

安装后请确认相机类型已注册：

```powershell
python -c "from lerobot.cameras.configs import CameraConfig; print([k for k in CameraConfig._choice_registry if 'orbbec' in k])"
```
