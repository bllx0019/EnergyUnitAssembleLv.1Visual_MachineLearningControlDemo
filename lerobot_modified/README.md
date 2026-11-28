# LeRobot 修改版 · Orbbec Astra Pro 深度相机接入 — 部署指南

本文件夹是从本机 Lerobot 开发环境中**复制出来**的 10 个修改/新增库文件，配套一个部署脚本和补丁。
用于把「Orbbec Astra Pro 深度相机 + 点云训练」这套改动部署到任意一份 LeRobot 源码树，或上传到 GitHub。

> 来源：`C:\Users\bllx\lerobot`（conda `lerobot` 环境的 editable 安装目录）
> 基线：`huggingface/lerobot` 提交 **`0f392484458cb5ebca0310c0c4c47390a31c80ed`**（`pyproject` 0.4.4，2026-02-03）
> 共 10 个文件：新增 5 个，修改 5 个（`+1605 / -11` 行）
>
> 注意：这里是**复制**不是剪切。`C:\Users\bllx\lerobot` 原文件仍然保留——conda 环境的
> `__editable__.lerobot-0.4.4.pth` 指向该目录，删除或移动会导致 `lerobot` 环境损坏。

---

## 1. 文件夹结构

```
lerobot_modified/
├── README.md                    # 本部署指南
├── deploy.ps1                   # 一键部署脚本（复制模式 / 补丁模式）
├── SHA256SUMS.txt               # 10 个文件的 SHA256（脚本用于完整性校验）
├── src/lerobot/                 # 修改/新增的库文件（保持库内相对路径）
│   ├── cameras/orbbec_astra/    #   新增：相机适配器（4 个文件）
│   ├── cameras/utils.py         #   修改：相机工厂增加 orbbec 分支
│   ├── processor/pointcloud_processor.py  # 新增：点云观测处理器
│   ├── processor/__init__.py    #   修改：注册点云处理器
│   ├── policies/act/processor_act.py      # 修改：ACT 输入管线接入点云
│   ├── scripts/lerobot_record.py          # 修改：相机 import + 空 episode 保护
│   └── utils/control_utils.py   #   修改：Space 分段 + 推理延迟日志
└── patches/
    └── 0001-orbbec-astra-integration.patch  # 相对基线提交的完整 git 补丁
```

## 2. 前置条件

| 项 | 要求 |
|---|---|
| 操作系统 | Windows 10 / 11 x64 |
| Python | 3.10 ~ 3.12（开发环境为 3.12） |
| LeRobot | 任意 0.4.x 源码树；打补丁模式需基线提交 `0f392484` |
| OpenNI2 | Orbbec OpenNI SDK v2.3.0.86（Windows x64），提供 `OpenNI2.dll` + `OpenNI2\Drivers\orbbec.dll` |
| USB 驱动 | Orbbec Astra Pro 驱动（`astra-win32-driver-4.3.0.22`） |
| 其他 | `numpy`、`opencv-python`（LeRobot 依赖里已包含）；不需要 pyorbbecsdk |

## 3. 部署到 LeRobot 源码树

以目标目录 `C:\Users\<you>\lerobot` 为例（换成你自己的路径）。

### 方式 A：一键脚本（推荐）

```powershell
# 复制模式：复制 10 个文件，自动备份被覆盖的原文件并做 SHA256 校验
cd E:\ClaudeWorkspace\lerobot_modified
powershell -ExecutionPolicy Bypass -File .\deploy.ps1 -LerobotPath "C:\Users\<you>\lerobot"
```

```powershell
# 补丁模式：要求目标已 checkout 到基线提交 0f392484（git apply 校验后再应用）
cd E:\ClaudeWorkspace\lerobot_modified
powershell -ExecutionPolicy Bypass -File .\deploy.ps1 -LerobotPath "C:\Users\<you>\lerobot" -UsePatch
```

脚本行为：

1. 校验目标目录包含 `src\lerobot`；
2. 复制模式：逐个文件校验来源 SHA256 → 备份同名旧文件到 `backup_<时间戳>/` → 写入 → 再校验目标文件；
3. 补丁模式：先 `git apply --check`，通过后才真正应用；
4. 默认执行一次 Python 导入验证（`-SkipVerify` 可跳过）。

### 方式 B：手动复制

```powershell
# 在 LeRobot 仓库根目录执行
Copy-Item -Recurse -Force E:\ClaudeWorkspace\lerobot_modified\src\lerobot\* .\src\lerobot\
```

若目标版本的对应文件与基线不同，请先 `git diff` 对比再合并，避免覆盖上游更新。

### 方式 C：手动打补丁（精确对齐基线）

```powershell
cd C:\Users\<you>\lerobot
git checkout 0f392484458cb5ebca0310c0c4c47390a31c80ed
git -c core.autocrlf=false apply E:\ClaudeWorkspace\lerobot_modified\patches\0001-orbbec-astra-integration.patch
```

> 为什么要加 `-c core.autocrlf=false`：Windows 的 git 默认 `core.autocrlf=true`，
> 直接 `git apply` 会把补丁写入为 CRLF 换行（功能不受影响，但与本目录 SHA256SUMS 不一致）。
> 若仍报 `patch does not apply`，改用 `git -c core.autocrlf=false apply --ignore-space-at-eol <patch>`。

### 安装依赖并生效

```powershell
conda activate lerobot
cd C:\Users\<you>\lerobot
pip install -e .
```

### 验证部署

```powershell
# 1) 相机类型是否注册成功（应输出 4 个 orbbec 类型）
python -c "from lerobot.cameras.orbbec_astra import OrbbecAstraCamera; from lerobot.cameras.configs import CameraConfig; print([k for k in CameraConfig._choice_registry if 'orbbec' in k])"

# 2) 硬件检测（需已安装 OpenNI2 SDK 并插上相机）
python E:\ClaudeWorkspace\lerobot_workspace\check_astra.py
```

预期输出：

```
['orbbec_astra', 'orbbec_astra_depth', 'orbbec_astra_depth_color', 'orbbec_astra_depth_raw']
```

## 4. OpenNI2 安装（若目标机器还没装）

```powershell
# 管理员权限运行
cd E:\ClaudeWorkspace\lerobot_workspace
powershell -ExecutionPolicy Bypass -File .\install_openni2.ps1
```

或手动安装 Orbbec OpenNI SDK v2.3.0.86（Windows），确认：

- `C:\Program Files\OpenNI2\Redist\OpenNI2.dll` 存在
- 环境变量 `OPENNI2_REDIST64` 指向上述目录
- 设备管理器中能看到 Orbbec 设备

## 5. 部署后使用

### 录制（示例）

```powershell
lerobot-record `
    --robot.type=so101_follower `
    --robot.port=COM7 `
    --robot.id=follower_arm `
    --robot.cameras='{
        color: {type: orbbec_astra, color_index: 2, use_depth: true, width: 640, height: 480, fps: 30},
        depth_viz: {type: orbbec_astra_depth, width: 640, height: 480, fps: 30},
        depth_raw: {type: orbbec_astra_depth_raw, width: 640, height: 480, fps: 30}
    }' `
    --teleop.type=so101_leader `
    --teleop.port=COM8 `
    --teleop.id=leader_arm `
    --dataset.repo_id=<your-hf-user>/task_v1 `
    --dataset.root=E:\lerobot_images `
    --dataset.single_task="Your task description" `
    --dataset.num_episodes=10 `
    --dataset.push_to_hub=false `
    --display_data=true
```

完整配置方案、断点续录、排错见 [`..\lerobot_workspace\recording_config_guide.md`](../lerobot_workspace/recording_config_guide.md)。

### 标定 + 点云训练（示例）

```powershell
# 1) 导出相机出厂标定（只需一次；若导出的 JSON 全是 NaN，说明读取失败，处理器会自动用默认内参）
python -c "from lerobot.cameras.orbbec_astra.camera_orbbec_astra import get_calibration_params; import json; json.dump(get_calibration_params(), open('astra_calib.json','w'), indent=2)"

# 2) ACT + XYZ 点云训练
lerobot-train `
    --policy.type=act `
    --dataset.repo_id=<your-hf-user>/task_v1 `
    --output_dir=outputs/train/act_xyz `
    --policy.device=cuda `
    --observation_processors.pointcloud.type=pointcloud_processor `
    --observation_processors.pointcloud.depth_key=depth_raw `
    --observation_processors.pointcloud.color_key=color `
    --observation_processors.pointcloud.calib_path=astra_calib.json
```

## 6. 文件清单与校验

| 文件（相对 `src/lerobot/`） | 变更 | 行数 |
|---|---|---|
| `cameras/orbbec_astra/__init__.py` | 新增 | 11 |
| `cameras/orbbec_astra/_openni2_ctypes.py` | 新增 | 378 |
| `cameras/orbbec_astra/configuration_orbbec_astra.py` | 新增 | 144 |
| `cameras/orbbec_astra/camera_orbbec_astra.py` | 新增 | 762 |
| `processor/pointcloud_processor.py` | 新增 | 260 |
| `cameras/utils.py` | 修改 | +15 |
| `processor/__init__.py` | 修改 | +1 |
| `policies/act/processor_act.py` | 修改 | +6 |
| `scripts/lerobot_record.py` | 修改 | +10 / -1 |
| `utils/control_utils.py` | 修改 | +29 / -10 |

完整 SHA256 见 [`SHA256SUMS.txt`](SHA256SUMS.txt)。手动校验（PowerShell 原生，无需 Git Bash）：

```powershell
cd E:\ClaudeWorkspace\lerobot_modified\src\lerobot
Get-Content ..\..\SHA256SUMS.txt | ForEach-Object {
    if ($_ -match '^([0-9a-f]{64})\s+\*?(.+)$') {
        $expect = $Matches[1]; $rel = $Matches[2]
        $actual = (Get-FileHash -Algorithm SHA256 -LiteralPath $rel).Hash.ToLower()
        if ($actual -ne $expect) { Write-Host "MISMATCH: $rel" -ForegroundColor Red }
    }
}
Write-Host "校验完成（无 MISMATCH 输出即全部一致）" -ForegroundColor Green
```

## 7. 回滚

- **复制模式**：脚本自动把被覆盖的原文件备份到 `lerobot_modified\backup_<时间戳>\src\lerobot\...`
  （目录结构与目标库一致），把其中内容按相同相对路径拷回目标 `lerobot\src\lerobot\` 即可还原；
  若目标 LeRobot 是 git 仓库，也可以直接 `git checkout -- src/lerobot`。
- **补丁模式**：在目标仓库执行 `git checkout -- src/lerobot`（或 `git reset --hard` 前先确认无其他改动）。
- 部署完成并确认可用后，可以用 `Remove-Item -Recurse` 删掉 `backup_<时间戳>` 目录。

## 8. 常见问题

| 现象 | 处理 |
|---|---|
| `git apply` 报 patch does not apply | 目标不在基线提交；用复制模式，或 `git apply --ignore-space-at-eol`、`git config core.autocrlf false` |
| `ImportError: DLL load failed` / 找不到 `OpenNI2.dll` | 未安装 OpenNI2 SDK，或 `OPENNI2_REDIST64` 未设置；运行 `install_openni2.ps1` |
| `OSError: [WinError 126]` 加载 orbbec.dll 失败 | 缺少 Orbbec 深度驱动，安装 `astra-win32-driver-4.3.0.22` |
| 相机能开但 `color_index` 不对 | USB 拔插/重启后索引会变，先跑 `check_astra.py` 重新确认 |
| 录制时相机超时导致空 episode | 已由 `lerobot_record.py` 的空 episode 保护兜底，打印警告并跳过；用 `--resume=true` 补录 |
| 标定 JSON 全是 NaN | 该设备/固件读取失败，处理器会回退默认内参（fx=fy≈570.34, cx=319.5, cy=239.5），不影响训练 |
| `depth_raw` 在 Rerun 里显示为噪声 | 正常，原始深度是 3ch uint8 编码，需 `PointCloudProcessor` 解码 |
| 脚本被执行策略拦截 | `powershell -ExecutionPolicy Bypass -File .\deploy.ps1 ...` |

## 9. 相关文档

- [`..\lerobot_workspace\astra_pro_lerobot_report.md`](../lerobot_workspace/astra_pro_lerobot_report.md) — 项目总结（开发历程、架构、限制）
- [`..\lerobot_workspace\recording_config_guide.md`](../lerobot_workspace/recording_config_guide.md) — 录制配置指南
- [`..\lerobot_workspace\server_setup_guide.md`](../lerobot_workspace/server_setup_guide.md) — 训练服务器环境
- [`..\lerobot_workspace\astra_integration_guide.md`](../lerobot_workspace/astra_integration_guide.md) — 早期集成指南
- [`..\astra-lerobot\README.md`](../astra-lerobot/README.md) — 同一套改动的 GitHub 发布版仓库（含脱敏文档、LICENSE、NOTICE）

## 10. 许可

修改与新增文件均基于 [Hugging Face LeRobot](https://github.com/huggingface/lerobot)（Apache-2.0）开发，
保留上游版权头。发布到 GitHub 时请同时保留 Apache-2.0 LICENSE 并注明来源与基线提交。
