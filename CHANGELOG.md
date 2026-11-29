# Changelog

## v0.3.0 (2026-11-29)

### 新增
- **服务端 9 个音效的参数全部补齐**（`music/server_sound_effects.json`）：
  一次公开接口请求 `GET https://music.vivo.com.cn/member/soundeffect/list.do`
  （无账号、无 cookie、无 token，普通 UA，HTTP 200，code 0，9 条记录），
  按 dex `tool/d.r()` 的 mode 推导落下来：100→mode 6 fivepone、
  101→mode 7 ultra_freq、102→mode 8 lofi、103→mode 2（与本地超重低音
  相同）、104→mode 3（与本地清澈人声相同）、105→mode 9 rotate、
  300（type=1）→mode 4 混响 `593,552,400,4813,7764,1669`（录音棚，
  roomsize 最小）、400→mode 5 图示 EQ `[-6,-3,-3,-2,2,0,3,2,2,0]`（民谣）、
  401→mode 5 图示 EQ `[-5,-5,0,3,3,0,-2,4,0,-3]`（古风）。
  16 个音效至此全部已实现，不再有“无法复现”的音效；CLI 不再拒绝其中任何一个。
  新增 `reverb_presets.py` 的 `studio` 预设与 `eq.py` 的
  `graphic_eq_for_idxs()`（按 10 段增益直接建图示 EQ）。
  统一验证从 32 条扩到 40 条，全通过；录音棚 RT60 0.92 s @48k。
- **96k / 192k 支持**（`verify_96k.py` + `verification_96k.json`）：
  图示 EQ 用 `.so` 0x131c00 的真 96k 表（新提取 10 段×31 行并入
  `graphic_eq_tables.json`，已逐字节验过）；SWS 用真 96k IIR 表，
  crossfeed 延迟查表 47 样本；VBS 用真 96k 分频表；清澈人声 mode 3
  按 native 二分选择用表 B（+0x14==2）；混响延迟写死采样数，RT60
  在 96k 下正好减半（音乐厅 1.800 s，KTV 0.999、演唱会 1.203、浴室
  0.368、健身房 0.452、图书馆 0.458、录音棚 0.462 s）；192k 音乐厅
  0.900 s。acdb[1] 叠加：96k/192k 预设块全零，按 bypass 实现
  （96k 下 acdb1=3 与 acdb1=0 输出逐采样相同 max|diff|=0.0；
  native 是否 fallback 到 sr1 表未确认，见 `eq.py` 的 `peq_overlay`
  注释）。192k 限制如实写明：图示 EQ 在 `.so` 里没有系数表与 setter
  函数，明确拒绝；SWS/VBS 的 sr3 表全零，按全零原样实现，输出为静音。
  另修 `reverb_presets.py main()`：先读 WAV 再按实际采样率建效果器
  （原先按默认 48k 建，acdb1 会错用 48k 预设块）。48k 回归：8 个音效
  峰值/RMS 到 6 位小数与改动前完全相同；音乐厅逐采样 max|diff|=0.0。
- **SVC（smart_volume_control）备用模块**（`music/svc.py` + `test_svc.py`）：
  按 Ghidra 反编译 + capstone 机器码实测转写——频带加权能量估响度
  （3 段低通 IIR 约 161/644/4.3 kHz，加权 1/8、1/2、1、1/4）+ 峰值
  封顶的自动增益（增益钳制 0.25×–4×，逐采样 slew 下降 >>5 / 上升 >>7，
  输出 `in*cur>>17`）；4 个 setter 偏移机器码实测，`set_level` 联动
  公式与 init 的 DAT 写值互证，`sqrt_fixed` 与 `math.isqrt` 逐值
  0 误差。结论：SVC 在 `update_parameter` 里对 mode 1–9 只清 0、
  从不置 1，全部 16 个预设里恒不运行；模块默认关闭，
  `vivo_effects.py` 用 `--svc` 可显式打开（插在 rotate 之后、
  compressor 之前）。46 项自洽测试全过。注意冷启动行为（增益初值 0，
  能量不超阈值的块冻结在 0）与性能（逐采样 Python int 循环很慢）。

### 仍未解
- `acdb[1]`（是否叠加参量 EQ 预设）仍未知，默认 0；需系统侧数据。
  96k/192k 下预设块全零是否 fallback 到 sr1 表未确认。
- 192k 图示 EQ 无表；SWS/VBS 的 sr3 表全零是否 fallback 未确认。
- 压缩器转写置信度：主压缩器约 90%；平滑音量状态机约 85%
  （`update_smooth_status` 里 state<2 分支的 `当前值:=0x2000` 意图
  未确认，按代码原样实现）；SVC（smart_volume_control）恒为 0
  不运行，备用模块未与真实 vivo 机器比对过。
- fivepone 的 T2/T3 声道映射、3D旋转的转角设计意图、黑胶唱片是否走
  gramophone 链，仍未证实。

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
