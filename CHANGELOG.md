# Changelog

## v0.5.0 (2026-11-29)

### 新增
- **192k 图示 EQ 原生音色选项 `--eq-192k {derived,native}`**
  （`music/vivo_effects.py`、`music/eq.py` 的 `GraphicEQ(eq_192k=...)`）：
  默认 `derived` 用 v0.4.0 推导表（正确的 192k 实现，保持现有行为）；
  `native` 则在 192k 时用 48k 表，复现手机 native 在 192k 时的行为
  （分发器把 SampleRateType 3 落到 48k 分支）。只在 192k + 图示 EQ
  （mode 5，含民谣/古风）时有效。`describe()` 新增 `eq_192k` 与
  `table_sr_used` 字段，`table_source` 按选项如实标注。新增验证用例
  `verify_96k.py` 的 `eq192k:native`：同一段和弦，native 模式输出与
  48k 表输出逐采样相同（max|diff|=0），derived 模式不同（全过）。
- **GitHub Actions CI**（`.github/workflows/verify.yml`，push 与
  pull_request 时跑）：py_compile、test_svc、verify_all、
  verify_fft_fx、verify_96k。`fft_tables.npz` 是二进制表、不在仓库
  里，CI 里没有 `.so`、生成不了，所以验证脚本新增
  `--allow-missing-fft-tables` 开关（`verify_all.py` /
  `verify_96k.py`；`verify_fft_fx.py` 原本就缺表跳过）：依赖该表的
  用例（fivepone / rotate / hifi）记为 skipped 而不是 error，其余
  用例必须全过。本地有表时去掉该开关跑完整验证。
- **采样率 fallback 全部证实：SWS/VBS 与参量 EQ 叠加在 96k/192k 下
  都没有 fallback，静音即原生行为**（`music/eq.py` 的 `peq_overlay`、
  `music/sws.py`、`music/vbs.py`；新增验证专项
  `verify_all.py:test_peq_overlay_fallback`，全过）：
  - **SWS**：`vivo_hp_effect_set_sample_rate`（0x1271b4）把 192000
    映成 SampleRateType 3 不钳制；`stereo_widening_system_set_sample_rate`
    （0x124a80）原样转发；`difference_circuit`（0x1102e8）、
    `crossfeed_network`（0xfa84，延迟表 [23,23,47,95] 亦直乘索引）、
    `early_reflector`（0x11186c）的 set_sample_rate 都是
    `param_2*0x14` 直乘索引，无任何分支；`IIR_reinit`（0x11aab0）原样
    拷 5 个 int。sr3 的 15 张表（11+3+1）共 75 个 int 已逐字节核对
    全零，故 192k 下 SWS 输出静音是原生行为，不是表缺失。
  - **VBS**：`virtual_bass_system_set_sample_rate`（0x126930）同样
    `param_2*0x14` 直乘索引，无分支；分频表 sr3 的 4 张表共 20 个
    int 逐字节核对全零（预设条目 1/2/3 与 48k 相同，但分频为零故仍
    静音）。192k 下 VBS 输出静音是原生行为。
  - **参量 EQ 叠加（acdb[1]）**：`vivo_hp_effect_update_parameter`
    （0x1273f0）在 mode ∉ {3,5} 且 acdb[1] ∈ 1..22 时先 reset 再
    `setstatus(PEQ, 1)`，然后把 gain 与系数从
    `0x134aec + sr_type*0x2a48 + (acdb1-1)*0x1ec` 原样拷入，
    sr_type 直接乘、无钳制/fallback；96k/192k 块全零（96k 块 22 个
    预设全零；192k 块 1..21 号全零，22 号仅末尾 4 字节填充为后续
    字符串 "vivo..." 前 4 字节），故 gain 0、0 活跃段；
    `core_process`（0x1280bc）见 PEQ status=1 就跑 PEQ（不跑图示
    EQ），`parameter_equalizer_process_stereo`（0x11dac4）先算
    `(gain*in)>>13` = 0 再跳过全部 biquad——**输出恒为 0，即静音，
    不是 bypass**。`peq_overlay` 由此改对：全零块返回 gain 0 /
    0 段的 ParamEQPreset（process_frame 乘 0 即静音），不再返回
    None。注意与图示 EQ 的对比：图示 EQ 分发器
    `equalizer_set_param_index`（0x113694）是显式分支，192k 确实
    落到 48k——native 只在图示 EQ 这一处做了 fallback。
  - 新增验证：音乐厅 + acdb1=3 在 96k/192k 下峰值均为 0.0，48k
    对照输出非零且与 acdb1=0 不同；`verify_96k.py` 的 acdb1_96k
    / acdb1_192k 用例新增 `silent_as_native` 字段。

### 仍未解
- `acdb[1]`（各音效实际叠加哪一份参量 EQ 预设）仍未知，默认 0；
  需系统侧数据。（96k/192k 下全零预设块的行为本版已证实：无
  fallback，PEQ gain 0 → 静音，见上。）
- 压缩器转写置信度：主压缩器约 90%；平滑音量状态机约 85%
  （`update_smooth_status` 里 state<2 分支的 `当前值:=0x2000` 意图
  未确认，按代码原样实现）；SVC（smart_volume_control）恒为 0
  不运行，备用模块未与真实 vivo 机器比对过。
- fivepone 的 T2/T3 对应哪几个 5.1 虚拟声道、3D旋转的绝对角度与
  前后，仍未证实。

## v0.4.0 (2026-11-29)

### 新增
- **黑胶链路已证实：黑胶唱片只走 lofi，不走 gramophone**（`music/gramophone.py`
  模块头、`music/README.md`）：`gramophone_process`（Ghidra 0x117cc0）是导出
  但零调用的死代码——`.text` 全量扫描（1630 条 BL + 865 条 B，手工解码 +
  capstone 交叉验证）BL/B 调用点 0 个；6 条 BLR/BR 全在 init stub /
  butter_* 跳转表内；176 条 ADRP + 51 条 ADR 无一取过 gramophone 等函数
  地址；`.data`/`.rodata`/`.got`/`.init_array`/`.fini_array` 内逐段搜 15 个
  目标地址值，唯一命中是各函数自身的 `.dynsym st_value`；全库 25 条重定位
  无一指向相关函数；APK 内其余 40 个 `.so` 与 dex 字符串表命中均为 0。
  正向确认：update_parameter 的 mode 8 分支调 `lofi_init(sr, 2, 0xf0)`
 （BL @文件偏移 0x2769c），core_process 在 `+0x70` 非 NULL 时调
  `lofi_process`（BL @0x281c8）；服务端 type 102 的 params 是 `"8"` →
  mode 8，与之闭环。`vivo_effects.py` 里黑胶链路本来就是 lofi，无需改；
  `gramophone.py` 与 `--effect gramophone` 保留作最佳努力实现与对照。
  旧报告 config-side.md:213 的“黑胶唱片=gramophone”只是按符号名做的推测，
  无调用点证据，以本次结论为准。唯一未做的是真机运行时录音对照。
  新增验证专项 `verify_all.py:test_vinyl_gramophone`（和弦峰值 lofi 0.307
  vs gramophone 0.934，两链 max|diff|=0.797，全过）。
- **192k 图示 EQ 推导表**（`music/gen_graphic_eq_192k.py`、
  `music/graphic_eq_tables.json` 的 `blocks["192000"]`，标注 derived）：
  44.1k/48k/96k 三张原表遵循同一设计公式——峰值段 RBJ 结构、
  α=sin(w0)/4·10^(|G|/40)（等效 Q=2·10^(−|G|/40)，**不是常数 Q**，常数 Q
  拟合最差段误差达 6×10⁷ Q28 ints）、搁架段固定原型分母（原型 Q=1/√2）、
  G<0 为 G>0 的精确倒数，量化为 `int(coef×(2²⁸−1))` 向零截断——同一公式
  重算三张原表 **4650/4650 个 int32 系数逐字相同**，故用它算出 192k 全表。
  自检全过（±15 dB 行在定义频率处，0 dB 行 0 dB，容差 0.05 dB；段 0 在
  DC 处 +14.9825/−15.0135 dB，在容差内，是 f0 极低 + 192k 量化敏感性）。
  `GraphicEQ` 接受 192000，POP 正弦稳态增益 192k/48k 比值
  1.0001/1.0211/1.0002（1000/8000/125 Hz）。**注意**：`.so` 里没有 192k
  表与 `equalizer_set_param_index_192000`（分发器把 SampleRateType 3
  落到 48k 分支；96k 表后 0x33448–0x33D70 是调试字符串/FFT 位反转表/
  twiddle 表，无表可容），手机 native 在 192k 时实际用 48k 表——推导表
  是“正确的 192k 实现”，不复现手机原生 192k 音色（同首歌 POP 和弦，
  推导表 vs 48k 表在 192k 下 max|diff|=0.4133）；如需复现原生行为，
  应继续用 48k 表。`verify_96k.py` 的 192k 图示 EQ 用例相应改为测推导表。
  新增验证专项 `verify_all.py:test_graphic_eq_192k`（全过）。
- **fivepone / rotate 未证实点解开**（`music/fft_fx.py`、`music/README_fft.md`、
  `music/verify_fft_fx.py` 新增 7 个 v0.4.0 测试，全过）：fivepone 混合公式
  与现有实现逐项相符，无代码 bug；T2 确为**同侧**系数（|T2| 直流 1.31 →
  3 kHz 以上 2.39–2.40 平台，约 +5.3 dB 高频搁架，相位斜率 +0.0712
  rad/bin，等效 −11.6 采样）、T3 确为**交叉**系数（|T3| 直流 0.78，峰值
  0.872 @1.59 kHz，10 kHz 处 −7.1 dB，谷值 0.050 @16.6 kHz；串扰比
  |T3|/|T2| 单调下降 0.60@DC → 0.042@16–24 kHz；相对 T2 滞后约 +32.4
  采样 ≈ 0.68 ms）；mid/side 增益 8 kHz 以上 ≈1.19–1.20 近乎直通；
  +0x90 辅助缓冲经 .c 与机器码双重确认恒为 0（用途仍未证实）；直流增益
  实测 1.0352（旧措辞“恰为 1.0”已修正）。rotate 步进由机器码确认：每步
  **79 块**、只用 step 1..50，**一圈 21.07 s @48k**（50×79×256 采样，
  旧报告的 80 块/步、51 步、约 43 s 是错的，`native-side.md` §5.3/§7
  已同步订正）；**匀速整圈旋转成立，正弦摆动被排除**（ILD/IPD 均以 50 步
  为周期，周期 50 正弦拟合 R² 0.989 @469 Hz；ILD 峰值步锁定 step≈1、
  谷在 step≈26；等效 ITD 0.44–0.67 ms，接近人头上限；小角度与大角度摆
  动模型均不符）；绝对角度未证实（估计 step 1 θ0≈90°±7°，不要写死）。
- **两处订正**：图示 EQ 中心频率是 16000/2ᵏ，即 **31.25/62.5 Hz**，不是
  报告写的 31/62 Hz（`eq.py` 的 `CENTRES` 与 JSON 的 `centres_hz` 已订正）；
  系数生成器的 Q28 标度是 **2²⁸−1（268435455），向零截断**，不是 2²⁸
  （用 2²⁸+四舍五入仅 2.6% 精确）；运行时系数仍按 ÷2²⁸ 解释（相对差
  3.7e-9，可忽略）。

### 仍未解
- `acdb[1]`（是否叠加参量 EQ 预设）仍未知，默认 0；需系统侧数据。
  96k/192k 下预设块全零是否 fallback 到 sr1 表未确认。
- SWS/VBS 的 sr3 表全零是否 fallback 未确认。
- 压缩器转写置信度：主压缩器约 90%；平滑音量状态机约 85%
  （`update_smooth_status` 里 state<2 分支的 `当前值:=0x2000` 意图
  未确认，按代码原样实现）；SVC（smart_volume_control）恒为 0
  不运行，备用模块未与真实 vivo 机器比对过。
- fivepone：T2/T3 对应哪几个 5.1 虚拟声道仍未证实（.so 内无标注）；生成两
  张表的原始解析式、|T3| 在 16.6 kHz 浅谷的成因、+0x90 缓冲的用途、bin 0
  ×0.5 的设计意图未证实。rotate：绝对角度（step 1 到底多少度）、前/后哪
  侧是前、首尾高频缝的成因、表的来源、行 51 的来历、bin 0 直流负增益与总
  增益 0x1430 的选取理由未证实。（转角意图本版已证实为匀速整圈旋转，不再
  列入未解；黑胶链已于本版证实，不再列入未解。）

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
