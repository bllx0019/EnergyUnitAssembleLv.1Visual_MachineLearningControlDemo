# Energy Unit Assemble Lv.1

> 基于 LeRobot 的 RM26 一级矿自动兑换 Demo
>
> Visual & Machine Learning Control Only

```text
Energy Unit Assemble Level.1
Visual Assembly - RL Automation - ACT model - LeRobot
Inference device = CPU Intel Ultra5-125H
Machine Learning Control Only
Stem From RoboMaster 2026
```

> 当前策略是 ACT 行为克隆；`RL Automation` 指下一步的 RL fine-tuning 方向。

## 项目简介

这个仓库做的是 RoboMaster 2026 一级矿兑换中的一个动作：机器人把 Energy Unit 从取料位取出，移动到兑换口，对准并插入。Demo 只围绕这一件事展开，不试图覆盖完整的比赛流程。策略的输入是相机图像和 SO-101 的关节状态，输出是 Follower 的关节目标；没有手写轨迹，也没有传统视觉伺服。

当前版本使用 ACT 做行为克隆，遥操作只在采集数据时使用。部署阶段没有人工在环，也没有规则控制器兜底，策略看到什么就输出什么，这是 “Machine Learning Control Only” 的含义。它带来一个很直接的风险：一旦进入示教分布之外，模型没有另一套控制器可以依赖，所以这个项目的重点不是证明它已经能上赛场，而是把“视觉 + 学习控制”在 RM26 一级矿任务上的可行性、失败模式和复现路径讲清楚。

选择 SO-101 主要是受加工条件限制。它便宜、零件通用、结构件可以 3D 打印，适合快速搭出一套能采数据、能训练的硬件；代价是舵机背隙、重复定位精度和结构刚性都有限，插入这种接触密集的任务会把这些问题放大。项目同时接入了 Orbbec Astra Pro 的彩色和深度流，并把深度做成可训练的点云输入，原因也类似：插入对 Z 向距离敏感，只有彩色图像时，策略很难判断离兑换口还有多远。

需要提前说明的是，这不是一个已经能在赛场上稳定兑换的方案。当前插入成功率大约是 8/10，10 次里会掉 2 次，失败主要集中在对准和插入阶段。下面的内容会把这些限制、失败原因和下一步方向一起写出来，方便别人复现，也方便自己继续改。

## 项目点

- **视觉驱动，学习控制。** 相机图像和关节状态直接进入 ACT，输出关节动作；没有手写轨迹，也没有传统视觉伺服。
- **CPU 推理。** 推理设备是一台 Intel Ultra5-125H 笔记本，没有独立 GPU，策略在 CPU 上完成前向推理。
- **低成本硬件。** 机械臂使用 SO-101 主从臂，结构件用 PLA-CF 打印，夹爪触点用 TPU95A 打印，整体可以低成本复现。
- **数据开源。** 185 条遥操作 episode 已经整理成数据集，放在 [Hugging Face](https://huggingface.co/datasets/bllx/unit_LV.1_update_185eps)。
- **Astra Pro 深度接入。** 新一套 ctypes 封装，把 OpenNI2 的 C API 接到 LeRobot 的相机抽象上；彩色、灰度深度、JET 深度和原始深度都能进数据集，点云训练也有完整链路。
- **结果诚实。** 当前成功率约 8/10，失败原因和已知限制都写在文档里，没有把回放结果包装成比赛指标。

## 效果展示

[![Energy Unit Assemble Lv.1 演示](assets/energy_unit_lv1_cover.jpg)](https://www.bilibili.com/video/BV1b8K566EkE/)

演示视频：[Bilibili · Energy Unit Assemble Lv.1 Visual & Machine Learning Control Only Demo](https://www.bilibili.com/video/BV1b8K566EkE/)

视频记录了一次完整的兑换过程。当前版本 10 次插入约 8 次成功，2 次会掉；失败主要发生在对准和插入阶段，而不是取料或移动阶段。这个数字来自实际测试，样本量不大，但足以说明当前系统的边界。

## 系统组成

整个 Demo 可以分成三层：遥操作负责采数据，ACT 负责把观测映射成动作，LeRobot 负责数据集、训练和部署。相机接入是第三层里的一个独立问题，因为 Astra Pro 不是 LeRobot 原生支持的设备，必须先把它的彩色和深度流接进 `CameraConfig` / `Camera` 抽象，后面的录制和训练才能正常进行。

### 任务与硬件

任务本身不复杂：从取料位夹起 Energy Unit，移动到兑换口，调整姿态，把能量单元插进去。难的是最后几厘米的对准和接触，机械臂的重复定位误差、夹爪的柔性、兑换口的容差都会影响结果。

| 项 | 配置 |
|---|---|
| 机械臂 | SO-101 Follower + Leader |
| 结构件 | PLA-CF 3D 打印 |
| 夹爪触点 | TPU95A 3D 打印 |
| 推理设备 | CPU Intel Ultra5-125H（无独立 GPU） |
| 视觉 | Orbbec Astra Pro（彩色 + 深度） |
| 被操作物 | RM26 一级矿 / Energy Unit |

打印建议方面，整体结构用 PLA-CF，强度和刚度够用，打印件也不容易在舵机臂上蠕变；夹爪和能量单元接触的部分用 TPU95A，靠一点柔性增加摩擦、吸收对准误差。TPU 只适合做触点，不适合做夹爪主体、受力件或整机结构，这一点在后面的实战经验里还会展开。

### 软件与数据

项目基于 Hugging Face 的 LeRobot，相机接入以 `0.4.4` / commit `0f392484` 为基线。策略使用 LeRobot 内置的 ACT，训练建议在 GPU 上完成，推理则放在 CPU 上，对应这台没有独立显卡的机器。

| 项 | 内容 |
|---|---|
| 策略 | ACT（Action Chunking with Transformers） |
| 框架 | LeRobot，相机接入基于 `0.4.4` / `0f392484` |
| 数据 | 185 条遥操作 episode，包含相机图像、关节状态和动作 |
| 训练 | 建议使用 GPU；服务器环境见 `docs/server_setup_guide.md` |
| 推理 | CPU，Intel Ultra5-125H |
| 相机 | Orbbec Astra Pro，OpenNI2 + ctypes |
| 数据与模型 | [bllx/unit_LV.1_update_185eps](https://huggingface.co/datasets/bllx/unit_LV.1_update_185eps) |

### 数据流

从采集到部署，数据流可以概括成下面这样：

```text
SO-101 Leader（遥操作）
  ├─ 关节动作
  └─ 操作者看到的现场

SO-101 Follower
  ├─ 关节状态
  └─ Astra Pro 彩色 / 深度
        ↓
  LeRobotDataset（185 episodes）
        ↓
  ACT 训练
        ↓
  policy checkpoint
        ↓
  Follower 关节目标
```

训练时，ACT 看到的观测包括彩色图像和关节状态；如果启用点云分支，还会加入由深度反投影得到的 XYZ 特征。动作是 Follower 的关节目标序列，而不是末端位姿或手写轨迹。推理时，策略根据当前观测预测一段动作，再由机器人执行；动作分块可以在一定程度上减少每一步误差的累积，但它仍然只是行为克隆，不会在失败后主动恢复。

### Astra Pro 相机接入

Astra Pro 是这个 Demo 的主视觉。它不是普通 UVC 摄像头，而是走 OpenNI2 的结构光深度相机，LeRobot 的相机体系里没有它的位置。要让 `lerobot-record` 直接写出 `color` 和 `depth_raw` 两个 observation，必须先把相机接进 LeRobot 的 `CameraConfig` / `Camera` 抽象。这一节讲这层适配，以及它为什么比想象中麻烦。

#### 为什么自己写 ctypes

LeRobot 的深度相机支持列表里只有 Intel RealSense D400/D500，Astra Pro 是更早的 OpenNI2 设备，现成的 Python 路径基本都堵死：

- `pyorbbecsdk` v1.x 支持 Astra+、Astra Pro Plus、Astra 2，不支持 Astra Pro；v2.x 不再支持 OpenNI2 协议。
- PyPI 上的 `openni` 只有一个 `py2-none-any.whl`，Python 3 装不上；从源码编译又需要系统 OpenNI2 头文件和 C 编译器。
- Orbbec 的 OpenNI2 SDK v2.3.0.86 自带 `OniCAPI.h`、`OniCTypes.h`、`OniCEnums.h`，C API 是完整的，缺的只是 Python 绑定。

最后走的是 ctypes 路线：按照头文件声明函数和结构体，直接加载 `OpenNI2.dll`。`_openni2_ctypes.py` 大约 350 行，包了 15 个 C API，处理 x64 MSVC 的结构体对齐、DLL 搜索顺序和驱动加载。它不是简单调包，而是手写 ABI 适配；好处是零额外 Python 依赖，只用到 numpy 和 OpenCV，也不受 `pyorbbecsdk` 版本影响。

#### 四个相机类型，一个共享连接

相机接入一共注册了四个 `CameraConfig` 子类，对应三个实现类：

| type | 实现类 | 输出 | 用途 |
|---|---|---|---|
| `orbbec_astra` | `OrbbecAstraCamera` | 彩色帧（UVC） | 主视觉输入 |
| `orbbec_astra_depth` | `OrbbecAstraDepthCamera` | 灰度深度图（640×480） | 轻量训练，文件小 |
| `orbbec_astra_depth_color` | 同上，配置 `mode="color"` | JET 彩色深度图 | 仅 Rerun 可视化 |
| `orbbec_astra_depth_raw` | `OrbbecAstraDepthRawCamera` | 原始 uint16 深度编码 | 点云反投影 |

`orbbec_astra_depth_color` 复用 `OrbbecAstraDepthCamera`，只把配置里的 `mode` 改成 `"color"`。灰度深度大约是 JET 彩色深度的 1/3 大小，训练效果没有本质区别，JET 只建议用来看。

所有 Astra 相机共享同一个模块级 OpenNI2 连接，也就是 `_shared_oni` / `_shared_oni_dev` / `_shared_oni_stream` 加上 `_shared_oni_refcount`。`orbbec_astra` 负责第一次 `oniInitialize`、`oniDeviceOpen` 和深度流创建，两个深度实现类只做 `refcount++` 复用，最后一个相机断开时释放。这样做不是为了省代码，而是绕不开：重复 `oniInitialize` 会资源冲突，多次打开设备会抢 USB 带宽，`oniDeviceEnableDepthColorSync` 也只能调用一次。

```text
lerobot-record
  └─ --robot.cameras (draccus)
       ├─ orbbec_astra          → 彩色 UVC + 初始化共享深度流
       ├─ orbbec_astra_depth    → 灰度深度，refcount++
       ├─ orbbec_astra_depth_color → JET，refcount++
       └─ orbbec_astra_depth_raw → 原始深度，refcount++
            └─ _openni2_ctypes → OpenNI2.dll + orbbec.dll → Astra Pro
```

顺序不能反。`orbbec_astra` 必须排在所有 `orbbec_astra_depth*` 前面，它先把共享深度流拉起来，后面的深度相机才有东西可以复用。彩色走 OpenCV 的 UVC；Astra Pro 在 Windows 上，OpenNI2 打开设备会占住 USB 总线，如果彩色线程已经在读，MSMF 就会报 `OnReadSample error: -1072873821`。所以代码里先初始化 OpenNI2，再启动彩色线程，同时保留 DShow 回退，连续 10 次读失败后自动重连彩色流。

#### 深度编码与点云训练

`orbbec_astra_depth_raw` 不直接输出 uint16，而是拆成 3 通道 uint8：

```text
Channel 0 = depth & 0xFF        // 低字节
Channel 1 = (depth >> 8) & 0xFF // 高字节
Channel 2 = 0
```

LeRobot 的图像 pipeline 默认吃 uint8 三通道，这样编码不用改数据集 schema；`depth_raw` 在 Rerun/OpenCV 里看起来像彩色噪声，这是正常的，不是坏帧。

训练时 `PointCloudProcessorStep` 把它还原：

```text
depth_raw → 解码 uint16 (mm)
          → 用深度内参反投影 (H, W, 3)
          → XYZ 归一化到 [-1, 1]
          → 双线性插值对齐彩色分辨率
          → 替换 depth 特征，送入 ACT
```

点云是 Plan B。彩色主视觉已经能跑 ACT，点云是让精确深度也参与训练，尤其是插入这种对 Z 向距离敏感的任务。它不是必选项，但深度既然已经录了，不用有点浪费。

Astra Pro 的标定烧在固件里，`oniDeviceGetProperty(OBEXTENSION_ID_CAM_PARAMS=14)` 一次读出深度/彩色内参、旋转、平移和畸变，不需要手动做 D2C 标定。导出的 `astra_calib.json` 里，`l_intr_p` 是深度内参，默认 `[570.34, 570.34, 319.5, 239.5]`；`r_intr_p` 是彩色内参；`r2l_r` / `r2l_t` 是彩色到深度的外参。

导出一次标定：

```bash
python -c "from lerobot.cameras.orbbec_astra.camera_orbbec_astra import get_calibration_params; import json; json.dump(get_calibration_params(), open('astra_calib.json','w'), indent=2)"
```

训练时挂上点云处理器：

```bash
lerobot-train \
    --policy.type=act \
    --dataset.repo_id=your_name/your_dataset \
    --output_dir=outputs/train/act_xyz \
    --observation_processors.pointcloud.type=pointcloud_processor \
    --observation_processors.pointcloud.depth_key=depth_raw \
    --observation_processors.pointcloud.color_key=color \
    --observation_processors.pointcloud.calib_path=astra_calib.json \
    --observation_processors.pointcloud.max_depth_mm=5000 \
    --observation_processors.pointcloud.xyz_norm_range='[-500,500]'
```

`max_depth_mm` 有两层含义。相机配置里的默认截断是 250–1300mm，处理器里的 `5000` 是点云阶段的上限，用来把无效深度挡掉；Astra Pro 硬件本身大约能到 4950mm。

#### 安装、录制与验证

完整环境是 Windows 11 加 Astra Pro USB 驱动，再加 Orbbec OpenNI2 SDK v2.3.0.86。`scripts/install_openni2.ps1` 需要管理员权限，会复制 DLL 到 `C:\Program Files\OpenNI2\Redist\`，并设置 `OPENNI2_REDIST64`。

装完先确认 DLL 和驱动在同一条路径上。`samples\bin\OpenNI2.dll` 旁边有配套的 `OpenNI2\Drivers\orbbec.dll`，`C:\Program Files\OpenNI2\Redist\` 和 `Win64-Release\sdk\libs\` 都可能缺这个驱动；缺了就会在 `oniDeviceCreateStream(DEPTH)` 报 `status=1`。遇到这个错，先把 `OPENNI2_REDIST64` 指到 SDK 的 `samples\bin\`。

接进 LeRobot 有两种方式：把 `integration/src/lerobot/*` 覆盖到 LeRobot 源码树，或者在基线提交 `0f392484` 上 `git apply patches/0001-orbbec-astra-integration.patch`。Windows 下 `core.autocrlf=true` 可能让 patch 不应用，先执行 `git config core.autocrlf false`；还不行就用 `git apply --ignore-space-at-eol patches/0001-orbbec-astra-integration.patch`。

验证分两步。先跑 `python scripts/check_astra.py`，看深度和 UVC 彩色能不能同时出帧；再确认类型注册：

```bash
python -c "from lerobot.cameras.configs import CameraConfig; print([k for k in CameraConfig._choice_registry if 'orbbec' in k])"
```

录制时把 Astra 写进 `--robot.cameras` 就行。一个最小配置：

```powershell
--robot.cameras='{
    color: {type: orbbec_astra, color_index: 2, use_depth: true, width: 640, height: 480, fps: 30},
    depth_raw: {type: orbbec_astra_depth_raw, width: 640, height: 480, fps: 30}
}'
```

`color_index` 是 UVC 彩色流的设备索引，不是 OpenNI2 的设备索引；插拔后可能变化，录制前先跑检测脚本。完整的多机位配置、断点续录和参数表见 [`docs/recording_config_guide.md`](docs/recording_config_guide.md)。

录制快捷键：Space 结束当前段并保存，→ 同上，← 丢弃当前段重录，Esc 停止。`lerobot_record.py` 里还加了一个空 episode 保护：相机超时导致缓冲区为空时，跳过这个 episode 并打印警告，不会把整场录制崩掉；补录用 `--resume=true`。

#### 踩过的坑

**DLL 路径。** 这是最容易卡住的一步。SDK 里有两份 `OpenNI2.dll`，`samples\bin\` 那份旁边有 `orbbec.dll`，`Win64-Release\sdk\libs\` 那份没有，`C:\Program Files\OpenNI2\Redist\` 也没有配套驱动。加载错的那份，深度流直接 `status=1`，错误信息还不会告诉你缺驱动。最后是把 DLL 搜索顺序固定成 `samples\bin\` → `OPENNI2_REDIST64` → `C:\Program Files\` → 本地回退。

**结构体对齐。** `OniFrame` 在 x64 MSVC 下有隐式 padding，ctypes 的字段顺序或大小差一点，读出来的 `width`、`height`、`dataSize` 就是垃圾值。这个坑不会报错，只会给你一张花屏，调起来很烦。

**函数名。** Orbbec 改过的 OpenNI2 用的是标准 C API，例如 `oniDeviceOpen`、`oniDeviceCreateStream`、`oniStreamReadFrame`，和网上一些旧文档不完全一致。仓库里的 `scripts/dump_exports.py` 直接解析 DLL 导出表，把 58 个函数名拉出来；`scripts/debug_astra.py` 则逐步调用每个 API，打印 `oniGetExtendedError()`，定位到底哪一步失败。

**MSMF 读不到彩色。** Astra Pro 的彩色是 UVC，OpenNI2 初始化会占住 USB 总线；如果彩色线程先跑起来，MSMF 会报 `OnReadSample error: -1072873821`。解法不复杂：先 OpenNI2，后彩色线程，DShow 回退，读失败重连。顺序反了就会一直黑屏。

**空 episode。** 录制循环里相机偶尔超时，缓冲区为空时 `save_episode()` 会抛异常，整场录制直接结束。现在 `lerobot_record.py` 会跳过空 episode 继续录；已经录了一半的，用 `--resume=true` 从最后一个完整 episode 后面续。

#### 实测边界

目前只在 Windows 11 上完整跑过。Ubuntu/Linux 分支只写了 `libOpenNI2.so` 查找，没有完整验证；录制和训练脚本也主要在 Windows 下测试。这不是“理论上支持”，而是“还没跑通”，用之前先自己验一遍。

深度范围方面，相机配置默认截断到 250–1300mm；硬件物理上限大约 4950mm，再远的结构光精度会明显下降。室外强光下 850nm 结构光也会退化，这个 Demo 只在室内使用。

带宽方面，USB 2.0 下高分辨率彩色加深度双流容易带宽不足，彩色建议不超过 1280×720；Astra Pro 彩色最高 1920×1080，但录制常用 640×480 或 1280×720。

同步方面，彩色走 UVC、深度走 OpenNI2，两条独立流没有硬件同步；录制端各自异步读，靠时间戳做软件层面的 best-effort 对齐，快速运动时会有时间差。

相机索引在拔插或重启后可能变化，每次录制前跑 `check_astra.py`，不要硬编码 `color_index`。另外，`LeRobotDataset.create()` 要求目标目录不存在；同一个 `repo_id` 不能重复录，换名字或用 `--resume=true` 追加。

## 设计思路与取舍

这个项目选择 ACT，而不是手写控制器或强化学习，主要是因为任务短、动作连续、示教容易。ACT 用动作分块减少每一步的误差累积，适合插入这种几秒钟的接触任务；行为克隆的训练流程也简单，数据采完就能训，不需要在真机上做大量在线探索。代价是它只会模仿示教分布，遇到没见过的状态不会自己恢复，这也是当前失败率的主要来源之一。

推理放在 CPU 上，是硬件条件决定的。训练可以在 GPU 服务器上做，但比赛现场只有一台 Intel Ultra5-125H，没有独立显卡；把推理路径压到 CPU，才能验证这套方案在目标机器上能不能跑。CPU 训练会非常慢，所以仓库里的训练命令只是说明路径，真正训练建议用 GPU。

点云是 Plan B，不是主视觉。彩色图像已经能让 ACT 跑起来，深度主要用于让模型在 Z 向距离上更准，尤其是插入阶段。它增加了相机接入、标定和数据处理的复杂度，所以没有把点云设成默认路径；先用彩色跑通，再决定要不要上点云，是更稳的顺序。

最后是“可复现”和“能上场”的取舍。这个 Demo 把硬件、数据、训练命令和失败模式都放出来，目标是一个能复现的 baseline；它不宣称已经能替代操作手，也不把 8/10 的成功率包装成比赛指标。对现在的阶段来说，把限制讲清楚比把数字做漂亮更有用。

## 快速开始

### 环境要求

- Windows 11，用于 Astra Pro 相机接入和录制；纯策略训练可以在 Linux 服务器上完成。
- Python 3.10–3.12。
- LeRobot，建议按官方文档创建独立环境。
- Orbbec OpenNI2 SDK v2.3.0.86 和 Astra Pro USB 驱动，仅在使用 Astra 相机时需要。
- 训练建议使用 NVIDIA GPU；CPU 推理是目标部署路径。

### 1. 安装 LeRobot

按 [LeRobot 官方文档](https://huggingface.co/docs/lerobot) 创建 Python 环境并安装 LeRobot。相机接入以 `0.4.4` / commit `0f392484` 为基线，其他版本需要先对比接口再合并。

### 2. 接入 Astra Pro（可选）

如果只跑彩色策略，可以跳过这一步。需要深度或点云时，先安装 OpenNI2 SDK，再把 `integration/src/lerobot/*` 覆盖到 LeRobot 源码树，或者在基线上打补丁：

```powershell
git checkout 0f392484458cb5ebca0310c0c4c47390a31c80ed
git apply patches/0001-orbbec-astra-integration.patch
```

安装完成后先跑硬件检测，确认彩色和深度能同时出帧：

```bash
python scripts/check_astra.py
```

### 3. 下载数据集

```bash
huggingface-cli download bllx/unit_LV.1_update_185eps \
    --repo-type dataset \
    --local-dir datasets/unit_LV.1
```

### 4. 训练 ACT

```bash
lerobot-train \
    --policy.type=act \
    --dataset.repo_id=bllx/unit_LV.1_update_185eps \
    --output_dir=outputs/train/act_unit_lv1 \
    --policy.device=cpu
```

> 训练建议用 GPU。上面的 `--policy.device=cpu` 是为了说明本 Demo 的 CPU 推理路径，CPU 训练会非常慢。

### 5. 真机评估

加载 `outputs/train/act_unit_lv1/checkpoints/last/pretrained_model`，把相机图像和关节状态送入策略，输出 Follower 的关节目标。相机、串口和录制参数见 [`docs/recording_config_guide.md`](docs/recording_config_guide.md)；训练服务器环境见 [`docs/server_setup_guide.md`](docs/server_setup_guide.md)。

## 实战经验

### 结构件和触点

不要用 TPU 做主体，用异形硬质材料。整体 PLA-CF、夹爪触点 TPU95A 是目前能跑通的组合。这不是说触点不能用 TPU，TPU95A 触点很好用；不要用 TPU 做夹爪主体、受力件或整机结构。TPU 太软，插入时会让位，模型学到的动作和实际执行会对不上。重新设计时，夹爪主体建议用 PLA-CF、POM 或硬质尼龙，TPU 只保留在接触点。

### 先让示教收敛

现在 10 次会掉 2 次，目前怀疑不是 ACT 没收敛，而是示教的操作没收敛：每次接近的位姿、插入速度、松开时机都不完全一致，模型只能学出一条“平均轨迹”。重录时固定接近位姿、插入深度和松开时机，把失败案例也录进去，比盲目加 episode 更有效。

### 尝试 RL fine-tuning

ACT 是行为克隆，遇到分布外状态不会自己恢复；可以在插入段做 residual RL、HIL-SERL 或 RLPD，用少量在线交互修正。奖励可以用插入深度、成功信号和碰撞惩罚，探索阶段一定要限位、限速。

### real2sim2real

把能量单元、兑换口和夹爪 CAD 化，搭一个简化的仿真，随机化光照、位姿和摩擦，先在 sim 里把插入策略或 RL 训到收敛，再迁回真机。对插入这种接触密集的任务，clearance 和 compliance 比视觉纹理更关键。

### 比赛取舍

如果操作手遥操作的成功率已经很高，赛场上自定义控制器加手动兑换可能真的比自主更稳。这个 Demo 的价值是验证“视觉 + 学习控制”的可行性，不是宣称它已经能替代操作手。

### 机械容差

夹爪或兑换口加倒角、导向，或者加一点被动顺应，往往比继续调策略更快把 8/10 提到 9/10。机械容差比调模型便宜，也更可控。

## 已知限制

- **插入成功率约 80%。** 10 次会掉 2 次，失败集中在对准和插入阶段。
- **SO-101 的精度有限。** 舵机背隙、重复定位误差和结构刚性都会影响插入。
- **示教一致性不足。** 数据里的操作风格不统一，策略容易学到平均动作。
- **纯视觉、无力/触觉。** 遮挡、反光和接触状态变化时没有额外反馈。
- **TPU 触点会变形。** 用久了摩擦和容差会变，需要定期更换。
- **Ubuntu / Linux 还没验证。** Astra 相机接入只在 Windows 11 上跑过；Linux 分支只写了 `libOpenNI2.so` 查找，没有完整跑通，录制和训练脚本也主要在 Windows 下测试。
- **只验证了 Lv.1。** 换目标、换兑换口或换场地后需要重新采集和验证。
- **相机同步是软件层面的。** 彩色和深度是两条独立流，没有硬件同步；快速运动时会有时间差。

## 未来工作

短期先把示教流程固定下来，补采失败恢复数据，把插入成功率从 8/10 推到 10/10。这个阶段不需要改模型结构，重点是把数据里的操作一致性提上去。

中期把 RL fine-tuning 和 real2sim2real 做成可复现的 pipeline：在仿真里做随机化和策略训练，再把策略迁回真机，用少量在线交互修正插入段。这个方向的风险在 sim2real gap 和安全性，探索阶段必须限位、限速。

长期换更高等级的目标和兑换口，验证策略的泛化能力。当前只验证了 Lv.1，换目标后相机视角、接触几何和容差都会变，需要重新采集数据并重新评估。

## 仓库结构

```text
astra-lerobot
├── assets/                  // README 封面图
├── configs/                 // 标定文件示例
├── docs/                    // 录制、训练服务器、项目报告
├── integration/             // LeRobot 相机接入与点云处理
├── patches/                 // 相对 LeRobot 基线的补丁
├── scripts/                 // 相机检测/调试工具
├── lerobot_modified/        // LeRobot 修改版文件包与部署脚本
└── README.md
```

本仓库同时包含录制环境使用的 LeRobot 相机接入与配置；Demo 本体关注策略与数据。相机、点云和补丁的细节见 [`integration/README.md`](integration/README.md) 与 [`docs/astra_pro_lerobot_report.md`](docs/astra_pro_lerobot_report.md)。录制配置见 [`docs/recording_config_guide.md`](docs/recording_config_guide.md)；训练服务器环境见 [`docs/server_setup_guide.md`](docs/server_setup_guide.md)。

## 参考文献

[1] bllx-01. Energy Unit Assemble Lv.1 Visual & Machine Learning Control Only Demo[EB/OL]. Bilibili. https://www.bilibili.com/video/BV1b8K566EkE/, 2026.

[2] bllx. unit_LV.1_update_185eps[EB/OL]. Hugging Face. https://huggingface.co/datasets/bllx/unit_LV.1_update_185eps, 2026.

[3] Hugging Face. LeRobot[EB/OL]. GitHub. https://github.com/huggingface/lerobot, 2026.

[4] Zhao T Z, Kumar V, Levine S, et al. Learning Fine-Grained Bimanual Manipulation with Low-Cost Hardware[EB/OL]. arXiv:2304.13705, 2023.

[5] RoboMaster. RoboMaster 2026 机甲大师赛[EB/OL]. https://www.robomaster.com/, 2026.

## 许可证与致谢

本仓库基于 [Hugging Face LeRobot](https://github.com/huggingface/lerobot)（Apache-2.0）修改与扩展，新增和修改文件保留上游版权头，详见 [`LICENSE`](LICENSE) 与 [`NOTICE`](NOTICE)。SO-101 来自 LeRobot 社区，3D 打印件按本仓库的硬件配置制作。感谢梁圣的支持。

## English Summary

**Energy Unit Assemble Level.1** is a LeRobot-based demo for the RoboMaster 2026 Level-1 Energy Unit assembly task. A 185-episode teleoperation dataset is used to train an ACT policy that maps camera images and joint states to SO-101 joint actions; inference runs on an Intel Ultra5-125H CPU without a discrete GPU. The repository also includes a ctypes-based Orbbec Astra Pro camera path for color, depth and point-cloud training; it is validated on Windows 11 only, and Ubuntu/Linux is still unverified. The robot is 3D printed in PLA-CF with TPU95A gripper tips. Current insertion success is about 8/10, with inconsistent demonstrations as the main failure mode. Next steps include RL fine-tuning and real2sim2real. Dataset and model: https://huggingface.co/datasets/bllx/unit_LV.1_update_185eps
