# Changelog

## v0.2.0 (2026-11-29)

### 新增
- **压缩器动态完整实现**（`music/dynamics.py`，新模块）：`compressor_process`
  / `dynamic_range_control` 按 Ghidra 反编译 + 机器码实测转写——每声道
  一路 DRC，每 240 采样一块：峰值跟随器（阈值 0x7800）、3 块增益取最小、
  1920 采样（40 ms @48k）前视延迟、逐采样增益平滑、降噪门（平滑块均值
  < 2 时拉低，最低 0x600/0x2000 = 0.1875）。6 个 setter 的写偏移全部
  经 capstone 直接反汇编 `libvivomusicvafx.so` 实测（set_threshold
  +0x00、set_volume +0x0c 且 +0x10 = volume<<3、set_denoise_threshold
  +0x20、set_attact_order +0x04、set_release_order +0x08）。
  链路里 `ReverbEffect` 改为 total_gain=False 构建，总增益改由压缩器
  的 volume 承担（与 native 的 `compressor_set_volume` 一致）。
- **平滑音量状态机**（`music/dynamics.py`）：`smooth_volume_init
  (0, 2, 8192, 7)`、逐采样指数趋近 shift=7、加速收敛与吸附分支、
  启动时从 0 淡入、参数切换时的 6→5→4→3→2 状态机。接进
  `vivo_effects.py` 处理链末尾（压缩器之后、输出之前）与
  `reverb_presets.py` 单独入口。新增 `--smooth` / `--no-smooth`
  开关（默认开）、`--no-dynamics` 开关（回到 v0.1.0 的总增益标量做法，
  供对照）；`--no-total-gain` 现在跳过整个动态段。
- **测试**：`music/verify_all.py` 新增 dynamics 专项（9 项检查：延迟、
  限幅、不限幅、小信号直通、降噪门、增益恢复、淡入、切换状态机、
  音乐厅峰值对照），结果写入 `music/verification_results.json`
  的 `dynamics` 段。
- **打包**：根目录新增 `pyproject.toml`（numpy 依赖、包名
  vivo-algorithms）、`requirements.txt`、`CHANGELOG.md`。

### 仍未解
- `acdb[1]`（是否叠加参量 EQ 预设）仍未知，默认 0；需系统侧数据。
- 4 个服务端音效（HiFi现场、民谣、古风、录音棚）仍无参数，CLI 拒绝。
- 96k / 192k 不支持（native 只接受 44050–48050 Hz）。
- 压缩器转写置信度：主压缩器约 90%（函数已完整反编译 + setter 偏移
  机器码实测；`smooth_volume_process` 的 `(target-cur)>>shift` 读法
  由机器码确认，Ghidra 打印缺括号是错的）；平滑音量状态机约 85%
  （`update_smooth_status` 里 state<2 分支的 `当前值:=0x2000` 意图
  未确认，按代码原样实现）；SVC（smart_volume_control）恒为 0
  不运行，未实现。

## v0.1.0 (2026-11-29)

- 首版：vivo 音乐 16 个音效（9 已实现、3 部分、4 无法复现）、
  vivo 相册 27 项调节总表。压缩器只取总增益标量，平滑音量未实现。
