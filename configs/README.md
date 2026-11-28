# 标定文件说明

`PointCloudProcessorStep` 需要深度相机内参才能把原始深度反投影成 XYZ 点云。
Astra Pro 的出厂标定参数烧录在固件中，可通过 OpenNI2 属性读取：

```powershell
python -c "from lerobot.cameras.orbbec_astra.camera_orbbec_astra import get_calibration_params; import json; json.dump(get_calibration_params(), open('astra_calib.json','w'), indent=2)"
```

生成的文件包含：

| 字段 | 含义 |
|---|---|
| `l_intr_p` | 深度相机内参 `[fx, fy, cx, cy]`（处理器实际使用的字段） |
| `r_intr_p` | 彩色相机内参 |
| `r2l_r` / `r2l_t` | 彩色→深度的旋转/平移（D2C 外参） |
| `l_k` / `r_k` | 深度/彩色畸变系数 |

`astra_calib.example.json` 只是带出厂默认内参的示例；真实值请用上面的命令导出。

## 读取失败（NaN）时

若导出的 JSON 中所有数值都是 `NaN`，说明 `oniDeviceGetProperty(OBEXTENSION_ID_CAM_PARAMS=14)`
在该设备/固件上读取失败。此时：

- 处理器会自动回退到 Astra Pro 默认内参：`fx=fy=570.3422, cx=319.5, cy=239.5`；
- 也可以直接删除 `astra_calib.json` 或把 `calib_path` 设为 `null`，效果相同；
- 若需要精确标定，可改用棋盘格手眼标定（OpenCV `calibrateCamera`）替换该文件。

## 路径约定

`src/lerobot/policies/act/processor_act.py` 中默认 `calib_path="astra_calib.json"`，
即相对训练命令的当前工作目录。建议把标定文件放在运行训练的工作目录，或在训练命令里
通过 `--observation_processors.pointcloud.calib_path=...` 覆盖为绝对路径。
