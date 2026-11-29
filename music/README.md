# vivo 音乐全部 16 个音效 Python 复现

统一入口: `vivo_effects.py`, 引擎 `libvivomusicvafx.so`
(SHA-256 `f368b7a6…`, 日志版本 `v240829`)。
依据: `../REPORT.md`、`../work/native-side.md`、`../work/dex-side.md`,
以及 `../replica/concert_hall.py` (音乐厅, 已做完, 直接复用)。
只做这 16 个音效的 DSP 算法, 不碰 APK 其他功能。

## 用法

```bash
python3 vivo_effects.py --list
python3 vivo_effects.py --effect 音乐厅 input.wav output.wav
python3 vivo_effects.py --effect 7 input.wav output.wav
python3 vivo_effects.py --effect ktv --acdb1 3 input.wav output.wav
python3 vivo_effects.py --effect eq:POP input.wav output.wav
python3 vivo_effects.py --effect 黑胶唱片 input.wav output.wav   # lofi 近似, 见下
python3 vivo_effects.py --effect gramophone input.wav output.wav  # 留声机链, 未证实
```

只支持 44.1 kHz / 48 kHz / 96 kHz / 192 kHz 立体声 WAV。
96k 用 `.so` 里的真 96k 系数表（图示 EQ 0x131c00、SWS/VBS 分频表、
参量 EQ 预设块全零→bypass）；192k 图示 EQ 用 v0.4.0 推导表
（`gen_graphic_eq_192k.py`，设计公式重算三张原表 4650/4650 系数
逐字相同；**注意手机 native 在 192k 时实际用 48k 表**，见下），
SWS/VBS 读全零表输出静音（见 `verify_96k.py` 与 `verification_96k.json`）。
`--acdb1 1..22` 可在 mode 1/2/4 的音效前叠加一份参量 EQ 预设
(各音效实际的 `acdb[1]` 由系统侧 `com.vivo.audiofx` 填写, APK 内未知,
默认 0 = 不叠加；96k/192k 下预设块全零，叠加即 bypass)。
`--svc` 在模块与压缩器之间再过一遍 smart_volume_control
（默认关：SVC 在全部 16 个预设里恒为 0，见 `svc.py`）。
`--no-dynamics` 关掉压缩器 + 平滑音量、改乘总增益标量 (v0.1.0 做法,
供对照); `--no-smooth` 只关平滑音量。

v0.2.0 起链路末尾是压缩器 + 平滑音量 (`dynamics.py`)，不再是总增益
标量：峰值跟随器限幅、3 块增益取最小、40ms 前视延迟、降噪门、启动淡入。
因此输出开头约 40ms 会比 v0.1.0 轻，是 native 行为，不是 bug。

## 总表: 16 个音效

| # | 音效 | type | mode | 状态 | 参数 (本地已知的写实数) |
|---|---|---|---|---|---|
| 1 | 全景环绕 | 1 | 1 | ✅ 已实现 | SWS, 写死值 dc 0x1000 / cfn 0x1000 / er dry 0x1a00 / wet 0x600 / roomsize 0x1c00 / damp 0x1000; 总增益 0.631; 串 `1;1;0;` |
| 2 | 清澈人声 (本地版) | 3 | 3 | ✅ 已实现 | mode-3 专用参量 EQ 表 (活跃段 [0,2,3,4,5,6]); 总增益 0.7773; 串 `3;3;0;`。服务端版 type 104 params `"3"` → mode 3, 与本地版相同 |
| 3 | HiFi现场 | 101 | 7 | ✅ 已实现 | 服务端 list.do 2026-11-29: params `"7"` → mode 7 ultra_freq |
| 4 | 黑胶唱片 | 102 | 8 | ✅ 已实现 | 服务端 list.do 2026-11-29: params `"8"` → mode 8 lofi (带限 800 Hz–10 kHz + 低通噪声 + 爆音)。**v0.4.0 交叉引用核查证实黑胶只走 lofi**：`gramophone_process` (@Ghidra 0x117cc0) 在 `.text` 全量扫描 (1630 BL + 865 B)、ADRP/ADR、`.data`/`.rodata`/`.got` 指针表、重定位、其余 40 个 `.so`、dex 字符串表六路全零引用，是导出死代码；正向确认 mode 8 → `lofi_init(sr,2,0xf0)` (BL @0x2769c) 与 core_process → `lofi_process` (BL @0x281c8)。gramophone 入口保留作最佳努力实现，不并入黑胶 |
| 5 | 民谣 | 400 | 5 | ✅ 已实现 | 服务端 list.do 2026-11-29: params `"-6,-3,-3,-2,2,0,3,2,2,0,"` → mode 5 图示 EQ (10 段增益即 params 本身) |
| 6 | 古风 | 401 | 5 | ✅ 已实现 | 服务端 list.do 2026-11-29: params `"-5,-5,0,3,3,0,-2,4,0,-3,"` → mode 5 图示 EQ |
| 7 | 5.1全景 | 100 | 6 | ✅ 已实现 | 服务端 list.do 2026-11-29: params `"6"` → mode 6 fivepone (N=1024, 3 张表); 但 T2/T3 对应哪几个 5.1 虚拟声道未证实 |
| 8 | 超重低音 (本地版) | 2 | 2 | ✅ 已实现 | VBS 预设 [8192, 4096, 6144, 8192, …]; 总增益 0.563; 串 `2;2;0;`。服务端版 type 103 params `"2"` → mode 2, 与本地版相同 |
| 9 | 3D旋转 | 105 | 9 | ✅ 已实现 | 服务端 list.do 2026-11-29: params `"9"` → mode 9 rotate (N=512, 50 步, 一圈约 21.07 s @48k), 旋转角设计意图未证实 |
| 10 | 录音棚 | 300 | 4 | ✅ 已实现 | 服务端 list.do 2026-11-29: type=1 → mode 4 混响 `593,552,400,4813,7764,1669`; roomsize 最小, feedback 最低 |
| 11 | KTV | 4 | 4 | ✅ 已实现 | 混响 `5447,4523,1242,4551,6702,1536`; feedback 0.895; RT60 2.00 s |
| 12 | 演唱会 | 5 | 4 | ✅ 已实现 | 混响 `6564,8192,1352,5120,8192,468`; feedback 0.934; damp 最高 0.403; RT60 2.39 s |
| 13 | 浴室 | 6 | 4 | ✅ 已实现 | 混响 `971,8192,2027,3758,2829,1858`; feedback 0.739; wet 最大; RT60 0.74 s |
| 14 | **音乐厅** | 7 | 4 | ✅ 已实现 | 混响 `6785,5254,1435,4702,6771,1024`; feedback 最高 0.941; **RT60 3.59 s @48k / 3.91 s @44.1k** |
| 15 | 健身房 | 8 | 4 | ✅ 已实现 | 混响 `2365,7685,1731,4349,6756,1731`; feedback 0.788; RT60 0.90 s |
| 16 | 图书馆 | 9 | 4 | ✅ 已实现 | 混响 `3294,7052,1140,5152,8192,704`; feedback 0.820; width 8192; RT60 0.91 s |

额外入口 (不在截图 16 个内): `--effect gramophone` (留声机链,
**v0.4.0 已证实为导出死代码**，黑胶唱片不走此链，见上；入口保留作
最佳努力实现与对照);
`--effect eq:POP|ROCK|DANCE|BLUE|CLASSIC|ELECTRONIC|JAZZ|SLOW|COUNTRY|CUSTOM`
或 `eq:21`…`eq:29` (mode 5 图示 EQ, 10 组预设全做, 见 `eq.py`；
192k 下 POP 等预设用推导表)。
注意: 任务书说的 "11 组" 是误数, type 20–29 共 10 组
(CUSTOM + POP/ROCK/DANCE/BLUE/CLASSIC/ELECTRONIC/JAZZ/SLOW/COUNTRY)。

## 文件

| 文件 | 内容 |
|---|---|
| `vivo_effects.py` | 统一入口 + 总表 + 链路 (EQ → SWS/混响二选一 → fivepone → ultra → lofi → rotate → 压缩器 → 平滑音量) + WAV 读写 |
| `eq.py` | mode 3 参量 EQ + mode 5 图示 EQ (10 段, 中心 31–16k Hz, 每档 1 dB) + `calc_gain_from_idxs` |
| `sws.py` | mode 1 声场展宽 (差分电路 + crossfeed + early reflector) |
| `vbs.py` | mode 2 虚拟低音 (177 Hz 分频 + NLD + compressor_bass) |
| `reverb_presets.py` | mode 4 全部 6 个混响预设 + 默认值 (复用 `concert_hall.py` 的 Reverb); 单独入口默认也过压缩器 + 平滑音量 |
| `dynamics.py` | v0.2.0 新增: 压缩器 (`compressor_process` / `dynamic_range_control`，每声道一路 DRC) + 平滑音量状态机，按 Ghidra 反编译 + 机器码实测转写 |
| `lofi.py` | mode 8 lofi (带通 + 噪声 + 爆音) |
| `gramophone.py` | 留声机链 (overdrive → bit_shift → elliptic, 未证实) |
| `fft_fx.py` | mode 6 fivepone + mode 7 ultra_freq + mode 9 rotate (块 FFT 引擎) |
| `verify_all.py` | 统一验证 (脉冲/扫频/和弦/白噪声, 48k + 44.1k) |
| `verify_96k.py` / `verification_96k.json` | 96k/192k 验证 (混响 7 预设 RT60、96k 全链、192k 抽查、48k 回归) |
| `verification_results.json` | 本次统一验证的全部数字 (40 条) |
| `svc.py` / `test_svc.py` | v0.3.0 新增: smart_volume_control 备用转写 (默认关闭, 46 项自洽测试全过) + 测试 |
| `graphic_eq_tables.json` / `peq_presets.json` / `sws_tables.json` / `vbs_tables.json` / `lofi_tables.json` / `fft_tables.npz` + `.json` | 从 `.so` 提取的系数表 (含 Ghidra 地址) |
| `server_sound_effects.json` | 服务端 `list.do` 公开接口响应 (2026-11-29, 无账号/无 cookie): 9 个服务端音效的 number/name/type/params (icon 链接已略去) |
| `extract_graphic_eq.py` / `extract_fft_tables.py` | 表提取脚本 (参量 EQ 表复用 `../replica/extract_peq.py`) |
| `gen_graphic_eq_192k.py` | v0.4.0 新增: 192k 图示 EQ 推导表生成脚本 (设计公式 + `int(coef×(2^28−1))` 向零截断; 跑 44100/48000/96000 与 `.so` 原表逐字相同, 跑 192000 得推导表) |
| `README_fft.md` / `verify_fft_fx.py` | FFT 三模块的专项说明与验证 (fivepone/rotate/ultra 的逐项 partial 清单) |

## 验证结果 (统一验证 `verify_all.py`, 48 kHz, 和弦 440+554+659+880 Hz)

完整数字见 `verification_results.json` (40 条: 16 个音效 + gramophone +
3 个图示 EQ 预设, 各 × 2 个采样率)。摘要:

| 音效 | 脉冲 RT60 | 和弦峰值/RMS | L/R 相关性 | 说明 |
|---|---|---|---|---|
| 全景环绕 | 3.40 s (early reflector 尾) | 0.384 / 0.135 | 0.901 | 单声道输入产生侧向信号, 相关性 1.000→0.992 |
| 清澈人声 | — (EQ, 无尾) | 0.735 / 0.266 | 1.000 | 1 kHz +4.40 dB, 2 kHz +4.62 dB (mode-3 表实测) |
| 超重低音 | — | 0.345 / 0.123 | 1.000 | 50 Hz 增益 1.668, 1 kHz 1.000; 3 次谐波 0.117 (虚拟低音特征) |
| KTV | 2.00 s | 0.715 / 0.249 | 0.997 | |
| 演唱会 | 2.39 s | 0.639 / 0.227 | 0.999 | |
| 浴室 | 0.74 s | 0.726 / 0.266 | 0.998 | |
| **音乐厅** | **3.59 s** (44.1k: 3.92 s) | 0.698 / 0.242 | 0.997 | 与 `../replica/` 已有实测一致, 本次复核 |
| 健身房 | 0.90 s | 0.752 / 0.267 | 0.994 | |
| 图书馆 | 0.91 s | 0.644 / 0.231 | 0.999 | |
| 录音棚 | 0.92 s | 0.582 / 0.208 | 0.999 | 服务端参数, roomsize 最小 |
| HiFi现场 | — (ultra, 无尾) | 0.605 / 0.208 | 1.000 | 服务端参数, mode 7 ultra_freq |
| 黑胶唱片 | 不适用 (噪声底) | 0.307 / 0.111 | 1.000 | 服务端参数, mode 8 lofi |
| 民谣 | — (EQ, 无尾) | 0.656 / 0.234 | 1.000 | 服务端参数, mode 5 图示 EQ |
| 古风 | — (EQ, 无尾) | 0.602 / 0.220 | 1.000 | 服务端参数, mode 5 图示 EQ |
| 5.1全景 | 25.4 ms (OLA 拖尾, 非混响) | 0.341 / 0.122 | 1.000 | 服务端参数, mode 6 fivepone; 脉冲在 1024 采样处返回, 峰值 1.0000 (引擎自检) |
| 3D旋转 | 14.5 ms (OLA 拖尾) | 0.499 / 0.141 | −0.632 | 服务端参数, mode 9 rotate; 和弦相关性随步进变化: step 1 −0.536 → step 10 +0.740 |
| 留声机链 | 不适用 | 0.934 / 0.421 | 1.000 | 950 Hz 附近 0 dB, 500 Hz −23.0 dB, 3000 Hz −23.7 dB (约 1 kHz 陡峭带通); 44.1k 和弦削波 238 点 (过载 ×4, 原生行为) |
| 图示 EQ POP | — | 0.652 / 0.233 | 1.000 | 各段中心增益与理论级联差 ≤0.02 dB (含 −3.379 dB 补偿增益) |
| 图示 EQ ROCK / CLASSIC | — | 0.352 / 0.109, 0.445 / 0.153 | 1.000 | 同上 |

统一验证 40 条全部跑通, 0 个 error。v0.4.0 起另有两项专项（见
`verification_results.json` 的 `vinyl_gramophone` 与 `graphic_eq_192k`
段，均全过）：黑胶链路（builder=lofi、串 `102;8;0;8`、和弦峰值
lofi 0.307 vs gramophone 0.934、两链 max|diff|=0.797）与 192k 图示 EQ
（重算三张原表 4650/4650 逐字相同、192k 自检全过、POP 正弦增益
192k/48k 比值 1.0001/1.0211/1.0002、推导表 vs 原生 48k 表在 192k 下
max|diff|=0.4133）。96k 验证见 `verification_96k.json`
(`verify_96k.py --root . --out verification_96k.json`): 96k 混响 RT60
为 48k 的一半——KTV 1.00、演唱会 1.20、浴室 0.37、音乐厅 1.80、健身房
0.45、图书馆 0.46、录音棚 0.46 s；96k 和弦全链峰值/RMS 均无削波；
acdb1 叠加在 96k 下为 bypass（与 acdb1=0 逐采样相同，max|diff|=0.0，
48k 对照 max|diff|=0.155）；192k 音乐厅 RT60 0.90 s，图示 EQ 拒绝，
SWS/VBS 输出静音。RT60 用 Schroeder EDC
(−5…−35 dB 拟合) 量; lofi/gramophone 的 RT60 一栏无意义
(前者输出含持续噪声, 后者为失真底 + elliptic 振铃), 已在表中标出,
不作为混响尾解读。v0.2.0 起另有 9 项 dynamics 专项（见
`verification_results.json` 的 `dynamics` 段：延迟 1920 采样、
mode 5 满幅限幅峰值 0.908、mode 4 满幅 0.789、小信号比值 1.001、
降噪门比值 0.238、增益恢复 0.2390 vs 预期 0.2391、淡入 0→0.27@100
→0.50@2000、切换状态机 6→…→2、音乐厅峰值 dynamics 开 0.698 ≤ 关
0.698）。

## 未完全复现的部分 (如实列出, 不谎称完成)

- **压缩器动态** (v0.2.0 已实现, 置信度约 90%): `compressor_process`
  / `dynamic_range_control` 按 Ghidra 反编译 + 机器码实测转写
  (`music/dynamics.py`)——峰值跟随器（阈值 0x7800）、3 块增益取最小、
  1920 采样前视延迟、逐采样增益平滑、降噪门（平滑块均值 < 2 时拉低，
  最低 0.1875)。6 个 setter 的写偏移经 capstone 直接反汇编
  `libvivomusicvafx.so` 实测。主压缩器对音乐音效基本是静态音量 +
  降噪门 + 前视延迟：限幅分支对 mode 1/2/3/4/9 永远走不到，只有
  volume=0x2000 的 mode 5/6/7/8 且峰值 > 0.9375 满幅时才触发。
  `compressor_bass` 中段 (峰值 <0x8001 且 ≥0x6001) 的整数开方软拐点
  精确形式未完全逆向, 按分段增益近似。
- **平滑音量/状态机** (v0.2.0 已实现, 置信度约 85%):
  `smooth_volume_init (0, 2, 8192, 7)`、逐采样指数趋近 shift=7、
  加速收敛与吸附、启动淡入、参数切换 6→5→4→3→2 状态机。
  `(target-cur)>>shift` 的读法由机器码确认（Ghidra 打印缺括号是错的）。
  `update_smooth_status` 里 state<2 分支的 `当前值:=0x2000` 意图未确认，
  按代码原样实现。
- **SVC** (v0.3.0 已实现为备用模块 `svc.py`, 默认关闭):
  `SmartVolumeControl` / `apply_svc()` 按 Ghidra 反编译 + capstone
  机器码实测转写（频带加权能量估响度 + 峰值封顶的自动增益，3 段低通
  IIR 约 161/644/4.3 kHz，增益钳制 0.25×–4×，逐采样 slew 下降 >>5 /
  上升 >>7）；46 项自洽测试全过（`test_svc.py`）。结论：SVC 在
  `update_parameter` 里对 mode 1–9 只清 0、从不置 1，`core_process`
  只在 status != 0 时才调它，所以全部 16 个预设里恒不运行；模块只是
  把算法留下来备用，`vivo_effects.py` 用 `--svc` 可显式打开（插在
  rotate 之后、compressor 之前）。注意冷启动行为：当前增益初值是 0，
  能量不超阈值的块会把增益冻结在 0；且逐采样 Python int 循环很慢，
  长音频慎用。
- **96k/192k** (v0.3.0 已实现, v0.4.0 补 192k 图示 EQ, v0.5.0 证实
  fallback)：图示 EQ 用 `.so` 0x131c00 的真 96k 表（已逐字节验过）；
  SWS crossfeed 延迟 96k 查表 47 样本；VBS 用真 96k 分频表；清澈人声
  mode 3 按 native 二分选择用表 B；参量 EQ 预设块 2（96k）/块 3
  （192k）全零，叠加是 PEQ gain 0 → 静音（不是 bypass；v0.5.0 已证实
  native 无 fallback，`update_parameter` 0x1273f0 直乘索引拷入 gain 0，
  见 `eq.py` 的 `peq_overlay` 注释）。SWS/VBS 的 sr3 表全零同样无
  fallback，192k 静音即原生行为。**192k 图示 EQ（v0.4.0）**：`.so` 里没有系数表与 setter
  函数（`equalizer_set_param_index` 只有 44100/48000/96000 三变体，
  分发器 `param_3==0→44100；==2→96000；其他→48000`，SampleRateType 3
  落到 48k 分支；96k 表后 0x33448–0x33D70 是调试字符串/FFT 位反转表/
  twiddle 表，无表可容），但 44.1k/48k/96k 三张原表遵循同一设计公式——
  峰值段 RBJ 结构、α=sin(w0)/4·10^(|G|/40)（等效 Q=2·10^(−|G|/40)，
  **不是常数 Q**，常数 Q 拟合最差段误差达 6×10⁷ Q28 ints）、搁架段固定
  原型分母（原型 Q=1/√2）、G<0 为 G>0 的精确倒数，量化为
  `int(coef×(2²⁸−1))` 向零截断——同一公式重算三张原表 **4650/4650 个
  int32 系数逐字相同**，故用它算出 192k 全表并入
  `graphic_eq_tables.json` 的 `blocks["192000"]`，标注 derived
  （生成脚本 `gen_graphic_eq_192k.py`，自检全过，段 0 在 DC 处
  +14.9825/−15.0135 dB，在 0.05 dB 容差内）。**注意**：手机 native 在
  192k 时实际用 48k 表（中心频率等效 ×4），推导表是“正确的 192k 实现”，
  不复现手机原生 192k 音色（同首歌 POP 和弦，推导表 vs 48k 表在 192k
  下 max|diff|=0.4133）。**v0.5.0 起 `--eq-192k {derived,native}`**
  （`vivo_effects.py`；`eq.py` 的 `GraphicEQ(eq_192k=...)` 同义）：
  默认 `derived` 用推导表；`native` 则在 192k 时用 48k 表，复现手机
  原生行为（链路级已验证：同一段和弦，native 模式输出与 48k 表输出
  逐采样相同，max|diff|=0；derived 模式不同，见 `verify_96k.py` 的
  `eq192k:native` 用例）。只在 192k + 图示 EQ（mode 5，含民谣/古风）
  时有效，其它采样率/音效忽略该选项。
  SWS/VBS 的 sr3 表全零，按全零原样实现，输出为静音。
- **`acdb[1]`**: 各音效实际是否叠加参量 EQ 预设、叠加哪一个,
  由系统侧填写, APK 内未知 (默认 0 = 纯 mode 链)。
- **SWS**: `difference_circuit` IIR[6] 在 init 建了但 process 不用
  (按 `.c` 原样实现); crossfeed 延迟用查表值 23 样本 @44.1k/48k
  (init 的 95 样本会被 `set_sample_rate` 的表覆盖)。
- **VBS**: `compressor_bass` 中段开方公式近似 (见上);
  `dc_remove_process_24` 未在 `ghidra-out/` 中, 用 `_16` 版递推。
- **lofi**: 音乐带通 800 Hz–10 kHz 用 `scipy.signal.butter` 替代
  (无独立 `butter_bandpass.c`; 低通已按 `butter_low.c` 转写,
  与 scipy 差 < 2e-16); **噪声低通实为 300 Hz, 不是报告写的 800 Hz**
  (`lofi_init.c` 调 `butter_setparameter(fs, 300, 800, …, 2, 0)`,
  只用第一个频率; 实测噪声谱 −3 dB 点 304.7 Hz)。
- **gramophone**: **v0.4.0 已证实为导出死代码**（见上：六路引用全阴性；
  elliptic 本身经 howling_canceling 活着，与 gramophone 无关）；
  elliptic 系数缩放 Q20 为推导假设。黑胶唱片只走 lofi，
  不走此链；`gramophone.py` 保留作最佳努力实现与对照。
- **fivepone**: 引擎与混合公式已由 `.c` 逐字确认, 但 T2/T3 对应哪几个
  5.1 虚拟声道在 `.so` 内无任何标注; Nyquist bin-512 系数越界读出
  (T2 溢入 T3, T3 溢入 rotate-mid), 已按原文转写。
- **rotate**: 引擎与逐 bin 乘法已确认; 旋转角设计意图未证实;
  step-51 行为死数据。一圈约 21.07 s @48k (50 步 × 79 块 × 256 采样),
  不是报告写的约 43 s (报告把窗长 512 与 hop 256 混淆了)。
- **ultra_freq**: 逐 bin 操作已由 `ultra_freq_process.c` 解出
  (最高 bin 追踪 + 镜像/前向谱平铺 + −50 dB 斜坡);
  Ghidra 奇数分支斜坡表达式疑似误反编译, 用统一循环公式,
  若原文不同则斜坡形状有差; B=0 或 B<S+1 时 native 会越界读写,
  本实现钳制 B≥1 并将越界源 bin 置零。
- **定点 vs 浮点**: 全部模块用 float64 转写, 只在 WAV 读写时做
  int16 转换; SWS/VBS 与纯 int32 二次转写对照差 ≤7.9e-05
  (定点舍入量级), 其余模块未做 int32 对照。

## 转写时发现的报告错误 (已按 `.c` / `.so` 原文修正, 均已在模块中注明)

1. `calc_gain_from_idxs` 不读 band 9: 反汇编只读偏移 0x00–0x20
   (段 0–8), 16 kHz 段不进补偿增益; `weighting_offset` 无整数截断
   (Ghidra 的 `(uint)(x·weight)` 是误反编译)。POP 补偿增益修正为
   q13 5551 (−3.379 dB)。
2. mode-3 总增益是 0.77734375 (0x18e0/8192), 不是报告约 0.781。
3. mode-3 段 6: `setparameter` 数 flag>0 得 6 段, 但 `process_stereo`
   跑前 6 个存储段 (0–5, 含恒等段 1), 永远不跑段 6; 本实现按任务书/
   报告定义跑 flag>0 的段 [0,2,3,4,5,6], 分歧已在 `eq.py` 头部注明。
4. lofi 噪声低通是 300 Hz, 不是 800 Hz (见上)。
5. `.data` 段表寻址: 文件偏移 = Ghidra 地址 − **0x110000**,
   不是 −0x100000 (后者只对第一个 LOAD 段成立); 用 −0x110000 后
   fivepone T1、rotate-mid 与 ultra 表均为精确的 sin(πk/N)
   (误差 <1e-7); 报告引用的 "fivepone T1 首值" 实际是 rotate-T1
   step-26 的系数。
6. `dc_remove` 系数: 0x3fbe76c / 2^26 = **0.996** (约 28 Hz @44.1k /
   约 31 Hz @48k), 不是报告写的 0.99293 / 约 50 Hz。
   (音乐厅复现已按 0.996 实现, 本库沿用。)
7. allpass 符号: `y = buf + g·x`, `buf = x − g·y` (按 `allpass_process.c`
   原文; 报告写反了符号, 幅度响应相同)。
8. VBS `compressor_bass` 中段增益: 0x8001–0x10000 → **0x11800**,
   0x10001–0x16000 → **0xb800** (报告写反了)。
9. VBS 预设 `nld_band_param`: 任务书给的
   [324108, 648216, 324108, …] 是 **44.1k** 条目;
   48k 条目是 [274666, 549332, 274666, 512037650, −244700858, 0]。
10. crossfeed 延迟: 有效值 23 样本 @44.1k/48k (查表 [23, 23, 47, 95]),
    不是 init 的 95 样本。
11. ultra 常数 [0x2d]/[0x2e] 是追踪器 slew 除数, 不是
    "1.69–12.28 kHz 带边界"; 6000 Hz bin 只是追踪器初值, 不是带边。
12. 图示 EQ 中心频率是 16000/2ᵏ，即 **31.25/62.5 Hz**，不是报告写的
    31/62 Hz（峰值段联合拟合 f0′=62.5024/62.5037/62.5105 Hz，三表一致；
    段 0 原型反解 31.2510/31.2507 Hz；v0.4.0，见 `gen_graphic_eq_192k.py`）。
    `eq.py` 的 `CENTRES` 与 `graphic_eq_tables.json` 的 `centres_hz`
    已订正；运行时解释（系数 ÷2²⁸）不受影响。
13. 图示 EQ 系数生成器的 Q28 标度是 **2²⁸−1（268435455），向零截断**，
    不是 2²⁸：用 `int(coef×(2²⁸−1))` 复现率 100.0%（4650/4650），
    用 2²⁸+四舍五入仅 2.6% 精确、最大差 3~5 ints。运行时系数仍按
    ÷2²⁸ 解释（相对差 3.7e-9，可忽略）；`graphic_eq_tables.json` 头注
    的 "Q28 (2**28 = 1.0)" 指运行时标度，生成标度见 `gen_graphic_eq_192k.py`。

## 还缺什么 (要补需系统侧日志, 与 REPORT §7 一致)

1. 各音效的 `acdb[1]`: 系统侧 `com.vivo.audiofx` 的行为或日志
   (`get params …` 的 logcat); 或开关对比录音反推预设号。
   (注: vivo 音乐的效果只在播放时走音效处理路, 录屏不走这条路,
   外界录音会带房间/话筒染色, 均不是好的验证办法。)
   9 个服务端类型的 `params` 已于 v0.3.0 补齐, 见上表与
   `server_sound_effects.json` (公开接口响应, 2026-11-29)——
   16 个音效至此全部有了参数, 不再有"无法复现"的音效。
2. 各音效的 `acdb[1]`: 系统侧 `com.vivo.audiofx` 的行为或日志
   (`get params …` 的 logcat); 或开关对比录音反推预设号。
   (注: vivo 音乐的效果只在播放时走音效处理路, 录屏不走这条路,
   外界录音会带房间/话筒染色, 均不是好的验证办法。)
3. fivepone/rotate/ultra 逐 bin 系数语义的最后精读, 或正弦扫频录音
   反推频域响应。
