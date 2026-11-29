# vivo 音乐 APK 音效分析报告

- **目标**：`com.android.bbkmusic` 10.7.6.0（APK 71 MB，SHA 未单独记录；解包后 171 MB）
- **引擎**：vivo 自研 `lib/arm64-v8a/libvivomusicvafx.so`（694 KB，arm64，SHA-256 `f368b7a6374dab8e4185cd42558f6e44692c2b7a144b72b7503657283a6ec16d`，日志版本串 `v240829`）
- **工具**：REA 6.8.0 + Ghidra 12.1.4 + JDK Temurin 21；约 173 个函数已反编译
- **日期**：2026-11-29
- **范围**：只分析音效 DSP 算法与音效参数来源。本报告是三份分报告的合成：`work/native-side.md`（native 反编译）+ `work/config-side.md`（资源/配置/接口调查）+ `work/dex-side.md`（Dex/Java 侧：参数组装、类型映射、本地参数表）。凡涉及“某个音效对应哪个 mode/哪组参数”的断言，若无三方证据，一律标注置信度，不编造。
- **关键定点约定**：增益/反馈/阻尼用 Q13（8192 = 1.0）；IIR biquad 系数用 Q28（268435456 = 1.0，a 系数以取反形式存储）；内部音频为 24-bit int32（int16 输入先 `<<8`，输出 `>>8` 饱和）；每块处理 240 帧。

---

## 0. 结论先行

1. **16 个音效全部走同一条 vivo 自研 VAFX 链**，没有走 Android 系统音效（dex 中无 `Equalizer` / `PresetReverb` / `Virtualizer` / `BassBoost` 引用），也没有 Dirac / Dolby / DTS 等第三方授权库（三个 `.so` 全文 grep 均为 0 命中）。播放器 `libvivomusicplayer.so` 依赖 `libvivomusicvafx.so`，以 `vafx_settings` 字符串把音效设置传给 ijk 播放器。
2. **引擎本身是标准 DSP 元件的组合，原理上完全能用 Python / 常规 DSP 复现**：Freeverb 式混响（8 comb + 4 allpass）、10 段图示 EQ + 参量 EQ（biquad 串联）、虚拟低音（分频 + NLD 非线性 + 压缩）、声场展宽（差分电路 + crossfeed + early reflector）、FFT 块处理（5.1 上混 / 3D 旋转 / ultra_freq）、lofi/黑胶染色。**结构、延迟表、映射公式、EQ 系数表大都已反编译出来**，见 §1–§5。
3. **音乐厅等 6 个空间类音效的参数其实在本地写死了**——Dex 侧在 `audioeffect/f` 的 `<clinit>` 里找到了 6 个混响预设字符串（机器验证过 packed-switch 目标偏移）。音乐厅的 6 个数是 **`6785,5254,1435,4702,6771,1024`**（roomsize/damp/wet/dry/width/gain），已换算成内部系数（§2.4）。**真正只在服务端的，是 100–105 / 300 / 400 / 401 这 9 个新类型**（5.1全景、HiFi现场、黑胶唱片、超重低音 103、清澈人声 104、3D旋转、录音棚、民谣、古风）的 `params` 字符串——它们的中文名也不在 APK 内。
4. **音乐厅的机制已锁定**：`mode 4`（混响），6 个混响数已拿到（§2.4）。**但“是否叠加参量 EQ 预设”仍未知**：native 侧的叠加发生在 `acdb[1]`（EQ 预设号）在 1..22 时，而 `acdb[1]` 由 dex 之外的系统侧（`com.vivo.audiofx` 应用）填写，本 APK 内无从得知。Dex 侧的参数串里也没有 EQ 预设字段——音乐厅下发的串就是 `7;4;0;6785,5254,1435,4702,6771,1024,`。
5. **Dex 里没有 JNI 桥**：没有任何类声明 native 方法、没有任何类 `loadLibrary("vivomusicvafx")`；库由播放器 `IjkMediaPlayer.loadLibrariesOnce()` 加载（顺序 ffmpeg → sdl → player → vafx）。Java 侧只负责把参数组装成字符串 `"<type>;<mode>;<headsetType>;<params>"`，存进 SharedPreferences（键 `audio_effect_params`），再广播给系统应用 `com.vivo.audiofx`；真正调 `vivo_hp_effect_setparameter` 的代码在 dex 之外。
6. 本地类型到 mode 的映射已解开（§4）：type 1 全景环绕 → mode 1、type 2 超重低音 → mode 2、type 3 清澈人声 → mode 3、type 4–9 → mode 4（本地混响串）、type 20–29 → mode 5（本地 EQ 数组）。服务端新类型的 mode 由其 `params` 内容推导（§5），无服务端响应则无法确定——5.1全景/3D旋转等仍需服务端 `params` 才能定 mode。

---

## 1. 总链路：一个 31-int 参数数组驱动全部音效

### 1.1 调用链（Dex 侧已证实：无 JNI 桥）

```
服务端 /member/soundeffect/list.do → soundEffectList（AudioEffectBean，Gson 解析，缓存在 SP "ae_list"）
  → AudioEffectManager.N(type) → tool/d.N(type) → tool/d.r(false) 组装参数串
  → "<type>;<mode>;<headsetType>;<params>"，存 SP "audio_effect_params"
  → 广播 com.vivo.action.AUDIOFX_APP_STATE_CHANGED 到 com.vivo.audiofx（系统应用，dex 之外）
  → 系统侧解析参数串，经 AudioEffect / HAL 交给 libvivomusicvafx.so 的 vivo_hp_effect_setparameter
  → lib 由 IjkMediaPlayer.loadLibrariesOnce() 加载（ffmpeg → sdl → player → vafx）
```

Dex 里没有任何类声明 native 方法、没有任何类 `loadLibrary("vivomusicvafx")`；`.so` 本身也没有 `Java_*` 导出。`vafxParam` 另是一套 70 段、用 `:` 连接的字符串（`VAFX_PART_COUNT = 70`，默认 70 个 `"0"`），其中第 30–53 段是耳机适配区，会被 24 段耳机参数替换；最终下发的参数串不是 70 段串本身，而是上面 `tool/d.r()` 组装的 4 段串。

`vafx_hp_effect_init(samplerate, format, chnnum)`：采样率必须在 44050–48050 Hz 之间、声道数必须为 2，否则 bypass；int16 输入先 `<<8` 转 24-bit 内部处理。

`vafx_hp_effect_set_parameters` 解析分号分隔字符串：字段 0 = enable，字段 1 = `acdb[0]`（mode），字段 2 = `acdb[1]`（EQ 预设号），字段 3（逗号分隔 29 个 int）= `acdb[2..30]`；写入 `audio_effect_control_acdb_t`（0x7c 字节 = 31 个 int），再调 `vivo_hp_effect_setstatus` + `vivo_hp_effect_setparameter`。

### 1.2 `audio_effect_control_acdb_t`：31-int 参数数组布局

| 索引 | 含义 | 取值 / 单位 |
|---|---|---|
| [0] | mode（效果模式） | 1–9（见 §1.4） |
| [1] | EQ 预设号 | 1–22（mode 3 或非 3/5 模式下叠加时用） |
| [2] | reverb roomsize | Q13，0–8192（0x2000 = 1.0） |
| [3] | reverb damp | Q13 |
| [4] | reverb wet | Q13 |
| [5] | reverb dry | Q13 |
| [6] | reverb width | Q13，0–8192 |
| [7] | reverb gain | 整数，默认 127（0x7f） |
| [8..17] | 图示 EQ 10 段增益 | 每段 −15…+15（dB，整型，1 dB/档），顺序 31 Hz→16 kHz |
| [18..30] | **保留** | 在已反编译的任何函数中均未被读取 |

### 1.3 `vivo_hp_effect_core_process`：处理顺序（原地 stereo int32 缓冲）

```
状态机：state == 4 且已启用 → vivo_hp_effect_update_parameter()（应用新参数）
        state == 2 → 恢复目标音量
若主使能：
  channel_balance → virtual_bass_system → EQ（param EQ 优先，否则 graphic EQ）
  → SWS 与混响二选一（SWS 关则 reverb，否则 SWS）
  → fivepone → ultra_freq → lofi → rotate
  → smart_volume_control → compressor（无条件）
最后恒调 smooth_volume_process
```

参数切换有无爆音状态机：state 6→5（淡出）→4（应用新参数）→3→2（恢复目标音量）→淡入；平滑音量指数趋近，移位 7（时间常数约 128 采样）。

### 1.4 mode 分发（`vivo_hp_effect_update_parameter`）

先把全部子模块 status 清 0、fivepone/ultra/lofi/rotate 置 NULL；按 `acdb[0]` switch。**之后若 mode 不是 3/5 且 `acdb[1]` 在 1..22，则再叠加一份参量 EQ 预设**（表基址 0x134aec，按采样率步长 0x2a48、按预设号步长 0x1ec）——这就是音乐厅“混响 + EQ 预设”的叠加机制。

| mode | 效果 | 总增益（compressor volume，Q13，0x2000 = 1.0） |
|---|---|---|
| 1 | SWS 声场展宽 | 0x1430（≈0.635） |
| 2 | VBS 虚拟低音 | 0x1200（≈0.563） |
| 3 | 参量 EQ 预设 | 0x18e0（≈0.781） |
| 4 | 混响 | 0x1980（≈0.797） |
| 5 | 图示 EQ（10 段） | 0x2000（1.0） |
| 6 | fivepone（5.1 上混） | 0x2000 |
| 7 | ultra_freq | 0x2000 |
| 8 | lofi | 0x2000 |
| 9 | rotate（3D 旋转） | 0x1430（≈0.635） |

---

## 2. 音乐厅（最高优先级）：mode 4 混响（6 个数已拿到）

### 2.1 机制（已证实）

音乐厅 = **type 7 → mode 4**：

- 下发的参数串（耳机类型 0 时）为 `7;4;0;6785,5254,1435,4702,6771,1024,`；
- `acdb[2..7]` 依次为 roomsize / damp / wet / dry / width / gain（§2.4 的 6 个数）；
- 总增益固定 0x1980（≈0.797）；
- **是否再叠加一份参量 EQ 预设，取决于系统侧填写的 `acdb[1]`**：native 侧的叠加发生在 `acdb[1]` 在 1..22 时，而 `acdb[1]` 由 dex 之外的 `com.vivo.audiofx` 填写，本 APK 内无从得知——Dex 侧的参数串里没有 EQ 预设字段。所以“音乐厅 = mode 4 + EQ 预设叠加”只能说是 native 侧存在这条叠加路径，**不能断定音乐厅实际走了叠加**；§2.3 的预设表是“若叠加则用的表”，不是“音乐厅用的表”。

本地资源证据：`audio_effect_concert_hall` / `0x7f1000f2`，英文值 `Concert hall`；语音同义词 `voice_sound_effect_music_hall`。本地只有名字与图标（`svg_concert_hall`）。

### 2.2 混响本体：Freeverb 结构（全部常数已反编译）

```
in ──×gain(0x7f/8192)──┬── 8 路 comb（并联，求和）── 4 路 allpass（串联）──┬──×wet_L──┐
                       │                                                │         ├─ + ── dc_remove ── out_L
                       └──（右声道同构，独立 comb/allpass）────────────┴──×wet_R──┘
in ───────────────────────────────────────────────×dry──────────────────────────────┘（干声直通相加）
```

**延迟表（采样数，写死，不随 roomsize 或采样率变）**：

| | L | R |
|---|---|---|
| comb ×8 | 1115、1399、1481、1777、1979、2069、2269、2557 | 1151、1423、1523、1801、1999、2099、2293、2581 |
| allpass ×4 | 619、523、337、241 | 643、547、367、269 |

44.1 kHz 下 comb 延迟约 25.3–58.0 ms；48 kHz 下约 23.2–53.3 ms。allpass 反馈均为 0.5（Q13 0x1000）。

**comb（低通反馈 comb）**：`z = damp·z + (1−damp)·tap`（一阶低通在反馈环内）；`out = feedback·z`；`buf[idx] = out + in·0x2000`。
**allpass**：标准 Schroeder allpass，`y = −g·x + buf[idx]`，`buf[idx] = x + g·y`，g = 0.5。
**dc_remove**：一阶高通，系数 0x3fbe76c / 2^26 ≈ 0.99293，约 50 Hz @44.1 kHz（推算值）。

**参数映射（Q13 输入 → 内部系数）**：

| 参数 | 映射公式 | 默认值（init） |
|---|---|---|
| roomsize → feedback | `feedback = roomsize·0x91d>>13 + 0x1693`（roomsize 0→5779≈0.705；4096→6945≈0.848；8192→8112≈0.99） | 0x1000 |
| damp → damp_scaled | `damp_scaled = damp·0xce5>>13`（damp 0x1000→1650≈0.201） | 0x1000 |
| wet | 内部 `wet_scaled = wet × 3`；立体声分配 `wet_L = wet·(width/2+0x1000)>>13`，`wet_R = wet·(0x2000−width/2)>>13`（交叉混入对侧湿声，即 width 立体声扩展） | 0xaaa |
| dry | 内部 `dry_scaled = dry × 2` | 0 |
| width | raw 存入，参与 wet_L/wet_R 分配 | 0x2000 |
| gain | 输入预增益 `in·gain>>13`，默认 0x7f = 127（≈0.0155，用于抵消 8 路 comb 并联的增益堆积） | 0x7f |

**逐采样处理**（`reverb_process_stereo_16`，24-bit 版同构仅定点缩放不同）：

```
in_L' = in_L · gain >> 13；in_R' = in_R · gain >> 13
wetSig_L = Σ 8 路 comb_L(in_L') → 4 路 allpass_L 串联
wetSig_R = Σ 8 路 comb_R(in_R') → 4 路 allpass_R 串联
out_L = (wetSig_L·wetGain_L + dry·in_L + wetSig_R·wetGain_R) >> 13
out_R = (wetSig_R·wetGain_R + dry·in_R + wetSig_L·wetGain_L) >> 13
out_L/R 再过 dc_remove，饱和到 int16
```

### 2.3 可能叠加的参量 EQ 预设（叠加机制已证实，音乐厅是否叠加未知）

- 预设表基址 0x134aec；每采样率块步长 0x2a48（22 预设 × 492 字节）；每预设 492 字节 = gainL(4) + gainR(4) + 左 60 int(240) + 右 60 int(240) + 4 字节填充。
- 全部预设 gainL = gainR = 8192；左右声道系数相同；块 0（44.1k）与块 1（48k）系数不同；**块 2（96k）全零**——96k 下预设路径会读到全零（增益 0、全 bypass），行为未确认。
- 每预设 10 段 × 6 int，段格式 `[flag, b0, b1, b2, a1s, a2s]`，系数 Q28，处理为直接 I 型串联 biquad：`y = (b0·x + b1·x1 + b2·x2 + a1s·y1 + a2s·y2) >> 28`；bypass 段系数为恒等 `[0, 2^28, 0, 0, 0, 0]`。
- 各预设活跃段数 1–6 段（44.1k 与 48k 块的活跃段与 flag 完全一致）：

| 预设 | 活跃段 | flag | 预设 | 活跃段 | flag |
|---|---|---|---|---|---|
| 1 | 0–4 | 3,3,3,3,1 | 12 | 0–1 | 7,7 |
| 2 | 0–5 | 3×6 | 13 | 0 | 7 |
| 3 | 0–5 | 3×6 | 14 | 0–4 | 7×5 |
| 4 | 0–3 | 3×4 | 15 | 0–5 | 7×6 |
| 5 | 0–3 | 3×4 | 16 | 0–4 | 7×5 |
| 6 | 0–4 | 3×5 | 17 | 0–4 | 7×5 |
| 7 | 0–4 | 3×5 | 18 | 0–5 | 7×6 |
| 8 | 0–2 | 7,7,9 | 19 | 0–2 | 7×3 |
| 9 | 0–3 | 7×4 | 20 | 0–4 | 7×5 |
| 10 | 0–4 | 7×5 | 21 | 0–3 | 7×4 |
| 11 | 0–3 | 8,7,7,9 | 22 | 0–5 | 7×6 |

- flag 枚举含义未解决，只观测到系数形状：flag 3 最常见（峰值型，b1 = −a1s 精确成立）；flag 7 也满足 b1 = −a1s 但 b0 与 b2 差异更大；flag 1 呈 b=[1,2,1]·k 的低通形；flag 8 的 a1s 与 −b1 有微小偏差；flag 9 形状近搁架；flag 0 为 bypass。**不要按 flag 名编造类型**，复现时应直接用表内系数（见 §6.2 的提取方法）。
- 另有 mode-3 专用参量 EQ 表（A/B 两组，活跃段 [0,2,3,4,5,6]，段 1 为恒等 bypass），音乐厅不走 mode 3，不用它。

### 2.4 音乐厅的 6 个数（已拿到）与换算成的内部系数

Dex 侧在 `audioeffect/f` 的 `<clinit>` 里找到本地混响预设串（packed-switch 目标偏移机器验证过），音乐厅 type 7 的串为 `6785,5254,1435,4702,6771,1024,`。按 §2.2 的映射公式换算（Q13，8192 = 1.0；wet_L/wet_R 按 wet_scaled = wet×3 计算）：

| acdb | 参数 | 原始值 | 换算后内部值 |
|---|---|---|---|
| [2] | roomsize | 6785 | feedback = 7711（≈0.941） |
| [3] | damp | 5254 | damp_scaled = 2117（≈0.258） |
| [4] | wet | 1435 | wet_scaled = 4305；wet_L = 3931，wet_R = 2526（width 6771 下左湿大于右湿） |
| [5] | dry | 4702 | dry_scaled = 9404（≈1.148，干声略大于 1.0） |
| [6] | width | 6771 | 见 wet_L/wet_R 分配 |
| [7] | gain | 1024 | 输入预增益 1024/8192 = 0.125 |

解读：音乐厅是**长混响尾（feedback 0.941，接近 0.99 的上限）、低阻尼（0.258，尾音偏亮）、湿声适中（wet 1435，干声反而更大）**的厅堂感。对比同为 mode 4 的其他 5 个本地预设（同样 6 个数，全部已拿到）：

| 音效 | 参数串（roomsize,damp,wet,dry,width,gain） | feedback | damp_scaled | wet×3 | dry×2 |
|---|---|---|---|---|---|
| KTV | 5447,4523,1242,4551,6702,1536 | 7330（0.895） | 1822（0.222） | 3726 | 9102 |
| 演唱会 | 6564,8192,1352,5120,8192,468 | 7648（0.934） | 3301（0.403） | 4056 | 10240 |
| 浴室 | 971,8192,2027,3758,2829,1858 | 6055（0.739） | 3301（0.403） | 6081 | 7516 |
| **音乐厅** | **6785,5254,1435,4702,6771,1024** | **7711（0.941）** | **2117（0.258）** | **4305** | **9404** |
| 健身房 | 2365,7685,1731,4349,6756,1731 | 6452（0.788） | 3096（0.378） | 5193 | 8698 |
| 图书馆 | 3294,7052,1140,5152,8192,704 | 6717（0.820） | 2841（0.347） | 3420 | 10304 |

音乐厅的 feedback 是 6 个空间类音效里最高的（0.941），damp 是最低的之一——尾最长、最亮。浴室的 roomsize 最小（971 → feedback 0.739），但 wet 最大（2027），符合小空间高反射。

**仍缺的 1 个数**：`acdb[1]`（是否叠加参量 EQ 预设、叠加哪一个），由系统侧 `com.vivo.audiofx` 填写，本 APK 内无从得知；要补需系统侧日志或抓 `com.vivo.audiofx` 的行为。

---

## 3. 其他 DSP 模块（复现用，全部常数见分报告）

### 3.1 图示 EQ（mode 5，10 段）

10 段 × IIR biquad，左右各 10 个；每档恰好 1 dB，钳制 ±15 档。中心频率 31 / 62 / 125 / 250 / 500 / 1000 / 2000 / 4000 / 8000 / 16000 Hz；段 0 低搁架、段 1–8 峰值、段 9 高搁架；中间段 Q ≈ 2.0、边缘段 Q ≈ 0.7（由系数推算）。系数表按采样率分三张（44.1k 0x12eb80、48k 0x1303c0、96k 0x131c00），每段步长 620 字节 = 31 档 × 20 字节。另有总补偿增益函数 `calc_gain_from_idxs`（邻段加权，dB 钳制 [−16, +9]）。

本地只有 10 个图示 EQ 预设的**名字**（蓝调/古典/乡村/自定义/舞曲/电子乐/爵士/流行/摇滚/慢歌），无频段数值。

### 3.2 虚拟低音 VBS（mode 2）

分频约 177 Hz（2 级相同 biquad 串联 × 低通/高通两链，共极点）；低带 mono → NLD（削波在 ±25% 满幅 + 多项式波形整形，8-int 多项式表 0x134120）→ 低通 ~354 Hz；原低带 mono 经全通 IIR（相位补偿）× origin_gain；高带左右各经全通 × high_band_gain；压缩后低音加回左右输出。`compressor_bass`：块峰值检测，目标增益分段（峰值 ≥0x16001 时 0x4800 ≈ 0.14，−17 dB），增益 slew 减小 >>7、增大 >>9。mode-2 预设表（基址 0x13466c）：`[clip_level=8192, nld_gain=4096, origin_gain=6144, high_band_gain=8192, nld_band_param[6]]`，条目 1/2/3 相同。

### 3.3 声场展宽 SWS（mode 1）

`difference_circuit`（左右各 3 级 IIR → 和/差信号滤波，side 增益默认 0x1000）→ `crossfeed_network`（约 490 Hz 全通直通；延迟交叉馈送 95 样本 @48k ≈ 1.98 ms → 1068 Hz 低通/高通对混回对侧）→ `early_reflector`（8 路 comb + 4 路 allpass + 212 Hz 高通 + dc_remove，与混响同一组 feedback/damp 映射公式）。mode 1 写死值：dc side 增益 0x1000、cfn 0x1000、er dry 0x1a00、wet 0x600、roomsize 0x1c00、damp 0x1000。

### 3.4 fivepone（mode 6，5.1 上混）、rotate（mode 9，3D 旋转）、ultra_freq（mode 7）

三者同族块 FFT 引擎（实数打包 → 位反转 → 基 2 蝶形 → 逐 bin 复数乘法 → IFFT → 交叠相加）：

- **fivepone**：N=1024；3 张 1024-float 系数表；输入 int32 ×2^−23 转 float，输出 ×2^23 回 int32；6 参数签名与其它模块相同，即 5.1 上混结果折回立体声输出。**三张表与虚拟声道的对应关系尚未精读，未确认。**
- **rotate**：N=512；每 bin 两次复数乘法，表索引 `k + (step−1)·N`，step 1..51；每步 80 块（每块 512 采样），完整一圈 51 步约 43 s @48k；4 张旋转表各 51×512 float。
- **ultra_freq**：N=512；6000 Hz 对应 bin（64 @48k）；疑似处理带 bins 18–131 @48k（约 1.69–12.28 kHz）；常数 0.0455 / 0.1 / 22.26 / −50.0 用途未确认。**逐 bin 操作尚未精读。**

### 3.5 lofi（mode 8）与 gramophone（黑胶）

**lofi**（已精读，可完整复现）：音乐过 Butterworth 带通 800–10000 Hz（order 2）；噪声为每采样 12 次 `rand()` 求和的 Irwin–Hall 近似高斯（×0.25，σ≈0.25），×0.15 电平，过 800 Hz 低通后与音乐相加（同一份单声道噪声加到左右）；每块每声道独立触发爆音（高斯值 > 0.5，约 2.3%/块，约 4.6 次/秒/声道），爆音波形为 36-float 表（0x134070，峰值 0.218 在 tap 10，先正后负），触发时盖在块首 36 个采样上。

**gramophone**：overdrive（三段：<1/3 满幅线性 ×4、1/3–2/3 抛物线软拐点、以上硬削 ±0x7fffff）→ bit_shift（低 16 位加回自身）→ elliptic（约 950 Hz @48k 陡峭带通，系数表 0x133d70）。**关键：`gramophone_process` 在已反编译调用图中没有任何调用者**，属导出但链路外函数——黑胶唱片是否真走它，未证实（见 §4）。

### 3.6 其余已确认存在的模块（未深读）

`iirecho`（延迟/反馈回声）、`audio_delay`、`notch`、`dynamic_range_control`、`smart_volume_control`、`channel_balance`、`compressor`、`speaker_boost_system`、`howling_canceling`、`fft_int`、定点 `exp/log/sqrt`。另有 ACDB 子结构 setter（reverb / VBS / SWS / pEQ / EQ / channel_balance / smart_volume），在库内无调用者，疑似供另一路 JNI 调用或遗留接口。

---

## 4. 16 个音效 × 原理 + 参数 + mode 映射表

**置信度说明**：✅ = 有 native/config/dex 三方证据；⚠️推断 = 按模块名与音效名对应，无参数证据；❓ = 无任何映射证据，只能给候选机制。本地类型（type 1–9、20–29）的 mode 映射已由 Dex 侧逐字节验证 packed-switch 目标；**服务端新类型（100–105、300、400、401）的 mode 由其服务端 `params` 内容推导**——`params` 含 `","` → mode 5，否则 mode = `parseInt(params)`——无服务端响应则无法确定。

| # | 音效 | type | 人数 | 本地资源 | 原理（一句话） | 关键参数（已知的） | mode / 模块映射 |
|---|---|---|---|---|---|---|---|
| 1 | 全景环绕 | 1 | 518w | `audio_effect_360` / Panoramic surround | 声场展宽：差分电路提侧向声 + crossfeed 延迟混响 + early reflector | SWS 写死值见 §3.3；总增益 0x1430；最终串形如 `1;1;0;`（params 为空串） | ✅ mode 1（SWS） |
| 2 | 超重低音（本地版） | 2 | —（服务端列表无此项） | `audio_effect_bass` / Mega bass | 虚拟低音：177 Hz 分频 + NLD 谐波生成 + 压缩 | 预设 `[8192, 4096, 6144, 8192, …]`；总增益 0x1200；最终串形如 `2;2;0;` | ✅ mode 2（VBS） |
| 3 | 清澈人声（本地版） | 3 | —（服务端列表无此项） | `audio_effect_voice` / Clear voice | 参量 EQ 预设（mode 3 专用表，活跃段 [0,2,3,4,5,6]） | mode-3 专用表见 native-side §3.3；最终串形如 `3;3;0;` | ✅ mode 3（参量 EQ） |
| 4 | KTV | 4 | 81.4w | `audio_effect_ktv` / KTV | 混响（mode 4，本地串） | `5447,4523,1242,4551,6702,1536`；feedback 0.895 | ✅ mode 4 |
| 5 | 演唱会 | 5 | 126.8w | `audio_effect_tour` / Concert | 混响（mode 4，本地串；damp 最高 0.403） | `6564,8192,1352,5120,8192,468`；feedback 0.934 | ✅ mode 4 |
| 6 | 浴室 | 6 | 33.9w | `audio_effect_bathroom` / Bathroom | 混响（mode 4，本地串；roomsize 最小、wet 最大） | `971,8192,2027,3758,2829,1858`；feedback 0.739 | ✅ mode 4 |
| 7 | **音乐厅** | 7 | 80.5w（**当前使用中**） | `audio_effect_concert_hall` / Concert hall | **混响（mode 4，本地串；feedback 最高 0.941、damp 最低之一）** | **`6785,5254,1435,4702,6771,1024`**；换算见 §2.4 | ✅ mode 4（数值已拿到；EQ 预设是否叠加未知，见 §2.1） |
| 8 | 健身房 | 8 | 18.2w | `audio_effect_gymnasium` / Gym | 混响（mode 4，本地串） | `2365,7685,1731,4349,6756,1731`；feedback 0.788 | ✅ mode 4 |
| 9 | 图书馆 | 9 | 49.1w | `audio_effect_library` / Library | 混响（mode 4，本地串；width 8192，wet 全偏左） | `3294,7052,1140,5152,8192,704`；feedback 0.820 | ✅ mode 4 |
| 10 | 5.1全景 | 100 | 67.7w | **本地无**（名字/图标/参数全靠服务端） | FFT 块处理 5.1 上混后折回立体声 | N=1024，三张 1024-float 表（首值见分报告 §5.2）；mode 由服务端 `params` 推导 | ⚠️推断 mode 6（fivepone）；服务端 `params` 未拿到 |
| 11 | HiFi现场 | 101 | 124.7w SVIP | `hi_fi_live` / Live Hi-Fi（本地只有名字与图标） | 未知（大概率混响 + EQ 预设模拟现场感） | 未知 | ❓未证实；服务端 `params` 未拿到 |
| 12 | 黑胶唱片 | 102 | 96.0w SVIP | `vinyl_records` / Turntable（本地只有名字与图标） | lofi 染色（带限 + 噪声 + 爆音）或 gramophone 链（过载 + 位染色 + 1 kHz 带通） | lofi 全套常数见 §3.5；gramophone 公式见 §3.5 | ⚠️推断 mode 8（lofi）；gramophone 无调用者，❓；服务端 `params` 未拿到 |
| 13 | 超重低音（服务端版） | 103 | 88.2w | —（与 type 2 同名 "Mega bass"，d2 名也撞值） | 虚拟低音（同 type 2 的 VBS，参数可能不同） | VBS 结构见 §3.2 | ⚠️推断 mode 2；服务端 `params` 未拿到 |
| 14 | 清澈人声（服务端版） | 104 | 285.8w | —（与 type 3 同名，d2 名 `PRESET_CLEAR_SOUND`） | 参量 EQ（同 type 3，参数可能不同） | 未知 | ⚠️推断 mode 3；服务端 `params` 未拿到 |
| 15 | 3D旋转 | 105 | 35.1w | **本地无** | FFT 逐 bin 复数旋转，声像 51 步、约 43 秒转一圈 | N=512，4 张 51×512 float 表 | ⚠️推断 mode 9（rotate）；服务端 `params` 未拿到 |
| 16 | 录音棚 | 300 | 13.2w SVIP | `recording_studio` / Recording studio（本地只有名字与图标） | 未知（可能为小混响 + 干声为主的 EQ，或 mode 4 小参数） | 未知 | ❓未证实；服务端 `params` 未拿到 |
| 17 | 民谣 | 400 | 1.5w SVIP | `ballad` / Folk（本地只有名字与图标） | 大概率参量 EQ 预设（暖声染色） | 未知 | ❓未证实（候选 mode 3）；服务端 `params` 未拿到 |
| 18 | 古风 | 401 | 13.3w SVIP | `ancient_style` / Antiquity（本地只有名字与图标） | 大概率参量 EQ 预设 | 未知 | ❓未证实（候选 mode 3）；服务端 `params` 未拿到 |

注：截图的 16 个音效对应上表 18 行中的 16 行——超重低音与清澈人声各有两个版本（本地 type 2/3 与服务端 type 103/104），截图只显示一个入口；本地版 type 2/3 不在服务端列表里。另有 type 0（未选择）与 type 20–29（10 个图示 EQ 预设，见下）不属于截图的 16 个。

### 4.1 图示 EQ 预设数组（type 20–29，mode 5，Dex 侧机器验证过）

10 段 int[10]，0–100，50 = 0 dB；下发时序列化为 `(v-50)/5` 的整数逗号串（带尾逗号），即每档 1 dB：

| type | 预设 | 10 段值（0–100） | 下发串 |
|---|---|---|---|
| 20 | 自定义 CUSTOM | 50×10 | `0,0,0,0,0,0,0,0,0,0,` |
| 21 | 流行 POP | 80,75,30,35,75,70,30,35,80,70 | `6,5,-4,-3,5,4,-4,-3,6,4,` |
| 22 | 摇滚 ROCK | 85,80,60,50,35,30,55,55,70,75 | `7,6,2,0,-3,-4,1,1,4,5,` |
| 23 | 舞曲 DANCE | 70,65,30,20,50,50,65,70,70,75 | `4,3,-4,-6,0,0,3,4,4,5,` |
| 24 | 蓝调 BLUE | 40,50,60,65,65,55,40,35,40,40 | `-2,0,2,3,3,1,-2,-3,-2,-2,` |
| 25 | 古典 CLASSIC | 80,85,55,60,50,55,40,35,20,15 | `6,7,1,2,0,1,-2,-3,-6,-7,` |
| 26 | 电子乐 ELECTRONIC | 90,80,60,50,30,35,50,50,65,75 | `8,6,2,0,-4,-3,0,0,3,5,` |
| 27 | 爵士 JAZZ | 75,30,35,40,65,60,60,50,60,60 | `5,-4,-3,-2,3,2,2,0,2,2,` |
| 28 | 慢歌 SLOW | 25,30,30,30,65,60,70,70,50,50 | `-5,-4,-4,-4,3,2,4,4,0,0,` |
| 29 | 乡村 COUNTRY | 30,25,30,35,65,70,75,70,35,35 | `-4,-5,-4,-3,3,4,5,4,-3,-3,` |

### 4.2 补充说明

- 14/16 个音效名在本地 ARSC 有据可查；仅 5.1全景、3D旋转在本地完全不存在。本地图标只有 5 个（HiFi现场/黑胶唱片/民谣/古风/录音棚），其余 11 个无专属图标。
- 6 个空间类音效（KTV/演唱会/浴室/音乐厅/健身房/图书馆）**只是同一 mode 4 下不同的 6 个混响数**，引擎结构完全相同，区别全在 §2.4 的表里。
- 语音同义词只覆盖 16 个中的 7 个（全景环绕、浴室、演唱会、健身房、KTV、图书馆、音乐厅），另有 `深空`、`hifi` 两个不在截图列表里的音效名；“深空”与 UUID 设备检测（`40050b20-6999-11e0-b0d8-0002a5d5c520`）的关系未证实。
- `VAFXHP` 是死常量：两个类里定义了该字符串，但 12 个 dex 里没有任何代码读它（0 引用），很可能是留给系统侧的参数键。
- 部分音效资源是按需下载的组件（文案：“首次使用需要先下载音效资源组件才能开启动感 DJ 模式”），不在 APK 内；DJ 组件接口为 `/dj/getEffectInfo.do`。

## 5. 音效列表与参数的来源

- **列表接口（已确认）**：`https://music.vivo.com.cn/member/soundeffect/list.do`——路径在 `common/k.N0`（`<clinit>` 机器确认），主机 `https://music.vivo.com.cn` 是同组常量；完整 URL 的最终拼串（是否加 query 参数/签名）未追踪到底，需抓包确认。请求无音效相关参数，通用头由 `vivosdk/d.f()` 提供。
- **参数形态**：`AudioEffectBean`（`soundEffectList: List<AudioEffectInfo>`、`vipType`）；每项含 `icon` / `name` / `number`（音效 ID）/ `params`（该音效的 vafx 参数串）/ `rightType`（权益，2/3 需 VIP/超级 VIP）/ `sequence`（排序）/ `type`（分类 1/2/3）。响应以 Gson 解析，缓存在 SP `"ae_list"`（`audioEffectNetList`）；无网络时读本地缓存回退。
- **参数串组装（`tool/d.r()`，packed-switch 目标逐字节验证）**：最终串 `"<type>;<mode>;<headsetType>;<params>"`，存入 SP `"audio_effect_params"`，日志 `"get params <串>"`。mode 推导：type 在服务端分类 2 的列表里 → `params` = 服务端 `params`，含 `","` 则 mode=5，否则 mode=`parseInt(params)`；在分类 1 的列表里 → mode=4；type==1 → mode=1；type==2 → mode=2；type==3 → mode=3；4 ≤ type < 20 → mode=4；type ≥ 20 → mode=5。params 取值：mode==4 → 6 个本地混响串之一（§2.4）；mode==5 → 本地 EQ 数组序列化（§4.1）；**mode 1/2/3 的 params 字段为空串 `""`**（如 `1;1;0;`）。
- **本地写死的参数只有两类**：6 个混响预设字符串（§2.4）与 10 段 EQ 的 11 组 int[10]（§4.1），均已机器验证。`VAFX_PARAMETERS_DEFAULT`（70 个 `"0"`）与 `VAFX_PART_COUNT = 70` 是 70 段 `vafxParam` 的默认值，与最终下发的 4 段串不是同一东西。
- **本地无参数**：`resources.arsc`（28,453 条字符串）、assets（225 文件）、res（混淆短名）、嵌套包 `assets/music_card.apk` 全部查过，**无任何 EQ 增益、混响 roomsize、damp、wet/dry 数值**；只有名字、UI 文案和 10 个图示 EQ 预设名。
- **播放链路**：`libvivomusicplayer.so` 依赖 `libvivomusicvafx.so`，导入 5 个 `vafx_hp_effect_*_extn` 函数；`libvivomusicsdl.so` 只是把处理后的 PCM 送 AudioTrack，不参与音效。参数最终由系统应用 `com.vivo.audiofx`（广播 `com.vivo.action.AUDIOFX_APP_STATE_CHANGED`，extra `key="NONE"`）消费，dex 之外。

## 6. 复现结论

### 6.1 引擎能不能用 Python / 常规 DSP 复现？

**能，结构层面已经够了；音乐厅的 6 个混响数已拿到，复现链只剩 1 个未知量（`acdb[1]` 是否叠加 EQ 预设）；真正缺参数的是 9 个服务端新类型（100–105/300/400/401）的 `params`。**

| 部分 | 复现难度 | 依据 |
|---|---|---|
| 混响（Freeverb） | ✅ 低：结构、延迟表、映射公式、默认增益全部已知 | §2.2；Python 可直接写 comb/allpass，或用 `scipy.signal.lfilter` |
| 图示 EQ（10 段） | ✅ 低：中心频率、类型、1 dB/档、系数表地址已知，可从 `.so` 直接提取系数 | §3.1；表地址 0x12eb80 / 0x1303c0 / 0x131c00 |
| 参量 EQ 预设（22 个） | ✅ 低：表地址、格式、每预设活跃段与 flag 已知，可从 `.so` 直接提取全部系数 | §2.3；表基址 0x134aec |
| 虚拟低音 VBS | ⚠️ 中：分频、NLD 递推式、预设表已知；NLD 多项式曲线未做数值仿真，compressor_bass 中段开方公式未完全逆向 | §3.2 |
| 声场 SWS | ⚠️ 中：架构与主要常数已知；difference_circuit 11 张 IIR 表只做了粗定性，完整传递函数未逐张算出 | §3.3 |
| lofi | ✅ 低：带通、噪声生成、爆音波形表全部已知，可逐行复现 | §3.5 |
| gramophone | ⚠️ 中：公式已知，但链路外无调用者，是否真被使用未证实 | §3.5 |
| fivepone / rotate / ultra_freq | ⚠️ 中–高：FFT 引擎架构、点数、表地址已知；逐 bin 系数的精确语义（表与声道的对应、ultra 的频带操作）尚未精读 | §3.4 |
| 总链路（状态机、平滑音量、压缩器） | ✅ 低–中：状态机与平滑公式已反编译；compressor 细节见分报告 | §1.3 |
| **每个音效的 `acdb` 参数值** | ⚠️ 部分已知：本地类型（type 1–9、20–29）的 6 个混响串与 11 组 EQ 数组已拿到；服务端 9 个新类型（100–105/300/400/401）的 `params` 仍缺 | §4、§5、§7 |

**没有闭源授权库挡路**：无 Dirac/Dolby/DTS；全部是 vivo 自研 DSP + 标准算法（Freeverb、biquad、NLD、FFT）。复现的瓶颈不是“算法黑盒”，而是“参数表在服务端”。

### 6.2 音乐厅 Python 复现链（参数已拿到，可直接实现）

按 `vivo_hp_effect_core_process` 的顺序，48 kHz 立体声、int16 输入。音乐厅下发串 `7;4;0;6785,5254,1435,4702,6771,1024,`：

```
1. int16 → int32（<<8，转 24-bit 域）
2. 参量 EQ 预设叠加：是否叠加、叠加哪一个，取决于系统侧填的 acdb[1]（未知，见 §2.1）。
   若 acdb[1] 在 1..22：取 §2.3 的预设表（48k 块），每声道 10 段串联 biquad（直接 I 型，
   Q28 系数，y = (b0·x+b1·x1+b2·x2+a1s·y1+a2s·y2)>>28），每声道输入先 ×8192>>13，
   只跑 flag>0 的活跃段。系数从 .so 提取（Ghidra 地址 = 文件偏移 + 0x100000，
   故预设表文件偏移 = 0x134aec − 0x100000 = 0x34aec）：
   python3 -c "import struct; d=open('libvivomusicvafx.so','rb').read();
     struct.unpack_from('<492i', d, 0x34aec + 0x2a48 + (preset-1)*0x1ec)"  # 48k 块 = 块 1（+0x2a48），每预设步长 0x1ec
   （按分报告 §3.3 的表结构核对后使用；已实测验证：44.1k/48k 预设读出 gain 8192、
    首段 flag 3 且 b1=−a1s 精确成立，96k 块全零）
   若 acdb[1] 不在 1..22：跳过本步。
3. 混响（mode 4，§2.2 全套，音乐厅参数已填）：
   roomsize=6785 → feedback=7711；damp=5254 → damp_scaled=2117；
   wet=1435 → wet_scaled=4305，wet_L=3931、wet_R=2526；dry=4702 → dry_scaled=9404；
   width=6771；gain=1024 → 输入预增益 0.125
   输入 ×0.125 → 每声道 8 路并联低通反馈 comb（延迟表 §2.2）
   → 4 路串联 allpass（g=0.5）→ wet/dry/width 混合（交叉混入对侧湿声）→ dc_remove（≈50 Hz 高通）
4. smart_volume / compressor：音乐厅链路中 compressor 无条件执行（总增益 0x1980 ≈ 0.797，
   即 compressor volume；其余压缩器细节见分报告 §4.5，缺中段开方公式精确形式）
5. 平滑音量（切换时淡入淡出；稳态增益 1.0）
6. int32 → int16（>>8 饱和）
```

**注意**：步骤 2 与步骤 3 的顺序以 `core_process` 为准（EQ 在混响之前）；`update_parameter` 的叠加逻辑是“mode 4 主链 + 满足条件时再叠加一份 param EQ 预设”，即两者是串联关系，不是二选一。**本链唯一的未知量就是 acdb[1]**——若系统侧填 0 或不出 1..22，则音乐厅就是纯 mode 4 混响，上面第 2 步直接跳过。

### 6.3 复现时不要踩的坑（已反编译确认）

- comb/allpass 延迟是**写死的采样数**，不随采样率变；采样率只影响查表索引（EQ 系数表、VBS 分频表、param EQ 预设块）。
- 96k/192k 下 param EQ 预设表全零、VBS 分频表 sr3 位置全零——96k 复现时不要直接套用 48k 表，要先确认 fallback 行为。
- `IIR_process_16` 定点缩放未解决；复现一律用 `_32` 版的缩放（输入饱和 ±0x40000000 再 `<<5`，输出 `>>5`）。
- pEQ flag 枚举含义未解决——复现时**直接用表内系数**，不要按 flag 猜滤波器类型。
- 音乐厅的 wet 内部 ×3、dry 内部 ×2、gain 默认 127（≈0.0155），这三个缩放不要漏，否则响度对不上。

---

## 7. 还缺什么、要靠什么样本补

| # | 缺什么 | 怎么补 |
|---|---|---|
| 1 | **服务端 9 个新类型的 `params`**：type 100（5.1全景）、101（HiFi现场）、102（黑胶唱片）、103（超重低音）、104（清澈人声）、105（3D旋转）、300（录音棚）、400（民谣）、401（古风）各自的 `params` 字符串与中文名 | 一次真实的 `GET https://music.vivo.com.cn/member/soundeffect/list.do` 响应（或 SP 里缓存的 `ae_list` JSON）。这是最直接的补法——拿到后 mode 推导（§5）立即能定，5.1/3D/黑胶等的 mode 之谜就解了 |
| 2 | **音乐厅的 `acdb[1]`**：系统侧是否给音乐厅叠加参量 EQ 预设、叠加哪一个 | 系统侧 `com.vivo.audiofx` 的行为或日志（`get params …` 的 logcat）；或开关对比录音：若实测 EQ 曲线与 22 个预设之一吻合，即可反推预设号 |
| 3 | **开关对比录音（交叉验证用）**：同一首歌、同一设备，音乐厅开 vs 关的内录音频 | 有了 §2.4 的数，录音不再是“拟合参数”的唯一办法，而是**验证**办法：实测混响尾长、干湿比、EQ 曲线是否与 7711/4305/9404 及预设表对得上 |
| 4 | **16 个音效 × 开关对比录音** | 同上，逐个切换录制；重点测 5.1全景（fivepone）、3D旋转（rotate）、黑胶唱片（lofi/gramophone）的特征，与服务端 `params` 拿到后交叉验证 |
| 5 | **参数串的最终消费者**：`com.vivo.audiofx` 系统应用如何把 `"<type>;<mode>;<headsetType>;<params>"` 转成 31-int `acdb` 数组（尤其 `acdb[1]` 的填写规则） | 该系统应用的 dex 或系统侧日志对照；Dex 内能看到的终点只是广播，转换逻辑在 dex 之外 |
| 6 | **fivepone/rotate/ultra 逐 bin 系数语义** | 精读 `fivepone_process` / `rotate_process` / `ultra_freq_process` 的 FFT 后混音段（Ghidra 输出已在 `work/ghidra-out/`，约 182 个 `.c` 文件），或用正弦扫频录音反推频域响应 |
| 7 | **完整 URL 拼串**：`processor/o` 最终是否加 query 参数/签名 | 抓包，或读 `base/http/processor/o.R()` 的实现 |

## 8. 证据与文件位置

- 本报告：`/home/hatch/workspace/rea-music-effects/REPORT.md`
- 分报告：`work/native-side.md`（592 行，native 反编译全量）、`work/config-side.md`（243 行，资源/配置/接口调查）、`work/dex-side.md`（47,975 字节，Dex/Java 侧：参数组装、类型映射、本地参数表，含 6 个混响串与 11 组 EQ 数组的机器验证）
- 反编译输出：`work/ghidra-out/*.c`（约 182 个函数）、`work/rea-out/code_*.c`（8 个核心函数）、`work/vafx_symbols.txt`（468 个导出符号）、`work/dex_strings.txt`（612,909 条 dex 字符串）
- 解包 APK：`work/apk/`（`lib/arm64-v8a/libvivomusicvafx.so` 为分析目标）
- 关键静态表地址（Ghidra 地址 = 文件偏移 + 0x100000）：param EQ 预设表 0x134aec、VBS 预设表 0x13466c、lofi 爆音表 0x134070、图示 EQ 表 0x12eb80 / 0x1303c0 / 0x131c00、elliptic 表 0x133d70、NLD 多项式表 0x134120
- 未确认事项完整清单见 `work/native-side.md` §8（13 项）、`work/config-side.md` §5（8 项）与 `work/dex-side.md` §9（8 项）；本报告 §2.4、§4、§6、§7 已把与音乐厅和复现直接相关的未确认项单独列出，不重复抄录
- 本报告只分析音效 DSP 与参数来源；不含任何原始源码摘录，反编译伪代码已改写为算法描述
