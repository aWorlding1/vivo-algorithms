# vivo 音乐 FFT 音效复现 (mode 6 / 7 / 9)

`fft_fx.py` — `Fivepone` (mode 6, 5.1 上混)、`UltraFreq` (mode 7)、
`Rotate` (mode 9),float64 + numpy + stdlib,与 `replica/concert_hall.py`
同风格。表在 `fft_tables.npz` (+ `fft_tables.json`),由
`extract_fft_tables.py` 从 `libvivomusicvafx.so` 提取。

```python
from fft_fx import Fivepone, UltraFreq, Rotate
fx = Rotate(sample_rate=48000)
out = fx.process(audio)   # float64 (n, 2), 值域 [-1, 1]
print(fx.describe())      # 含 "partial": 未确认事项清单
```

总增益以 `total_gain` 属性暴露, 不在 `process()` 内应用:
mode 6 = 1.0, mode 7 = 1.0, mode 9 = 0x1430/8192 ≈ 0.635。

## 共享块 FFT 引擎

N 点 FFT、hop = N/2、正弦窗 (分析+合成)、交叠相加、增益 2/N;
逐 bin 操作后 bins > N/2 置 0、bin 0 单独 x0.5、IFFT 取实部。
用 `numpy.fft.fft/ifft` (全复数) 代替手工蝶形: 同一个 DFT
(正变换 e^{-iθ}、逆变换 e^{+iθ}、均不归一化),数值等价;
不用 rfft/irfft,因为 native 把上半 bin 置 0 而不是共轭对称。
输出延迟为 N 采样 (2 hop):一帧的后半只有在下一块 OLA 左移后
才进入 ready 缓冲 (identity 配置实测: 脉冲在输入后第 N 个采样
以幅值 1.0 出现, 尾 < 0.002)。验证见 `verify_fft_fx.py`
(+ `verification_results.json`)。

## 报告勘误 (以 .c 为准, 报告的说法是错的)

- **表地址规则**: REPORT/native-side 称 “Ghidra 地址 = 文件偏移 +
  0x100000”, 只对第一 LOAD 段成立; FFT 表在 `.data` (第二 LOAD 段),
  正确换算是 **文件偏移 = Ghidra 地址 − 0x110000**。
  证据: 以 −0x110000 读出的 fivepone T1、rotate-mid、ultra 表都是
  精确的 sin(πk/N) (误差 < 1e-7); 以 −0x100000 读出的是无规律值,
  且 ultra 表地址 0x1bc810 − 0x100000 已超出 710,272 字节的文件。
  报告引的 “fivepone T1 前几个值” 实际是 rotate T1 第 26 步行的
  实部系数。
- **rotate 步进**: 计数器初值 1、阈值 80,故每步实际 **79 块**
  (不是 80 块); step 到 51 立即回 1,故实际用 **step 1..50**
  (不是 1..51); 完整一圈 50×79 块 × 256 采样 ≈ **21.07 s @48k**
  (不是报告的 51×80×512 采样约 43 s; 报告把窗长 512 当成了 hop)。
  step 51 那行表是死数据。
- **ultra [0x2d]/[0x2e]**: 是跟踪器的升/降 slew 除数
  (rise 18 / fall 131 @48k),不是报告所猜的 “1.69–12.28 kHz
  处理带边界”; [0x26]/[0x27] 的 6000 Hz bin (64 @48k) 只是
  跟踪器初值, 不是处理带边界; `.c` 里唯一的 bin 范围条件是
  扫描时的 k>32 门限。
- **ultra 逐 bin 操作已解出** (不是报告所说的 “尚未精读”):
  最高有效 bin 跟踪 + 频谱镜像延拓 + −50 dB 斜坡, 见
  `UltraFreq` 的类文档; 另有两处 caveat 见下。

## 各模块的未确认项 (PARTIAL, 也在 `describe()["partial"]` 里)

- **fivepone**: 混合公式已由 `.c` 逐字确认
  (newL=0.5·(XL·T2+XR·T3), newR=0.5·(XL·T3+XR·T2)),
  但 T2/T3 对应哪几个 5.1 虚拟声道在 `.so` 内无任何标注;
  辅助缓冲 +0x90 在 `.so` 内 calloc 后无任何写入路径 (恒为 0),
  本来用途未知; Nyquist bin 512 的系数读出表外
  (T2 溢出到 T3 开头、T3 溢出到 rotate-mid 开头), 是对代码的
  忠实转写, 不是设计值。
- **rotate**: 每步系数按 `.c` 原样使用, 但每步对应的旋转角 /
  HRTF 设计意图无标注; 每行后 255 个值 (bin 257..511) 从未被读。
- **ultra_freq**: Ghidra 的奇数段分支把斜坡增益错反编译为
  powf(10, g+g) (字面会得约 10^1.9 的巨幅提升, 与上下文矛盾),
  这里按 do-loop 的统一公式实现; B=0 或 B<S+1 的启动期 native
  会读写缓冲外, 这里以钳制 + 越界源 bin 置 0 代替。
  另: 阈值 0.0455 是绝对值, 跟踪器对信号电平敏感; 无显著高频
  内容时扫描不到任何 bin, 按 `.c` 的 `local_c = 0xff` 初值
  默认回 255 (实测和弦信号 B 末值 255), 延拓只铺泄漏量级的值,
  故输出基本等于输入 (各分频增益 1.00)。
- 三者共有: native 为 float32, 本复现为 float64 (舍入微差);
  bin 0 单独 x0.5 已由反汇编确认, 设计意图未说明。

## 验证结果 (48k, 见 verification_results.json)

- 引擎自检 (identity 配置): fivepone 脉冲在第 1024 采样以 1.0000
  出现、尾 < 0.001; rotate 单声道脉冲在第 512 采样以 1.0000
  出现、L==R — OLA 管道与增益正确。
- 脉冲响应 (−60 dB): fivepone 25.4 ms (1218 采样)、ultra 15.8 ms
  (756)、rotate 14.5 ms (694) — 都是 OLA 拖尾, 不是混响尾巴。
- 探针音增益 (125 Hz–16 kHz): fivepone 0.52–1.24、ultra 全 1.00、
  rotate 0.50–2.96 (4 kHz 处 2.96, 系数大, 会削波)。
- rotate 时变: 和弦的 L/R 相关系数随步从 −0.536 (step 1)
  变到 +0.740 (step 10),L RMS 0.184→0.142、R RMS 约 0.117 不变;
  首 0.85 s 窗口相关 −0.519,1.70–2.55 s 窗口 +0.050。
- rotate 对 0.5 幅 sweep/探针会削波 (sweep 16904 采样满幅,
  探针 6854 采样满幅), 系数模长可达 ~4.9 所致; native 同样
  在转 int32 前钳制到 [−1, 1]。
- ultra 对和弦有启动瞬态 (峰值 0.65 @0.020 s, 稳态 0.50),
  来自跟踪器初值 B=64 时的延拓; 稳态后峰值即输入峰值。
