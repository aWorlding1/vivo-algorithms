#!/usr/bin/env python3
"""vivo 音乐 smart_volume_control (SVC, 智能音量) 的备用 Python 转写.

!!! 默认关闭: 本模块在全部 16 个预设里都不运行, 见 SVC_REPORT.md.
    SmartVolumeControl 的 status 默认为 0 (native init 的写值),
    vivo_hp_effect_update_parameter() 对 mode 1-9 只会把它清 0,
    从来不置 1; core_process 只在 status != 0 时才调
    smart_volume_control_process(). 本模块只是把算法留下来备用.

依据 (不要自己编参数, 全部来自反编译; 机器码级复核见下):
  - work/native-side.md §1.3 (update_parameter 开头把 SVC status 清 0,
    全部 mode 1-9 分支里没有任何一个把它置 1)、§1.4 (core_process 顺序:
    ... -> smart_volume_control (status != 0) -> compressor_process
    (无条件) -> smooth_volume_process (恒调))、§1.6 (vivo_hp_effect_t
    +0x40 是 smart_volume_control_t*, 0x78 字节)、§1.7
    (smart_volume_control_param_acdb_t: +0 status, +4 level,
    +8 attack_order, +0xc release_order)
  - work/ghidra-out/smart_volume_control_init.c (0x121a60, Ghidra 地址)
    / smart_volume_control_process.c (0x121ec0)
    / vivo_hp_effect_svc_setparameter.c (0x127f8c)
    / vivo_hp_effect_svc_getparameter.c (0x127fd8)
    / vivo_hp_effect_core_process.c (0x1280bc)
    / work/rea-out/code_vivo_hp_effect_update_parameter.c
    / IIR_init.c / IIR_process_32.c / IIR_reset.c / sqrt_fixed.c
  - work/ghidra-out/vivo_hp_effect_init.c (malloc 0x78 + init)、
    vivo_hp_effect_reset.c (调 smart_volume_control_reset)、
    vivo_hp_effect_set_sample_rate.c (调 smart_volume_control_set_sample_rate)

机器码复核 (v0.1, 直接反汇编 libvivomusicvafx.so, SHA-256
f368b7a6...ec16d, 用 capstone 读 AArch64; .text 虚地址 == 文件偏移):
  - 4 个 setter/getter 的写偏移全部实测, 与 process 里读的偏移一一对应:
    setstatus -> +0x00; set_level -> +0x0c, 并联动写 +0x30/+0x38/+0x40
    (见 set_level)、+0x2c 清 0; set_attact_order (原文拼写 attact)
    -> +0x10; set_release_order -> +0x14; get_* 读同一偏移。
  - set_level 的联动公式实测 (set_level @ 0x21e58):
      smull level*level; x3 = 0x40290cb;
      +0x30 = level^2 * 0x40290cb >> 34;
      +0x38 = level^2 * 0x40290cb >> 26;
      +0x40 = level^2 * 0x40290cb >> 28.
    level=0x2000 (8192, Q13 1.0) 时正好算出 init 的 DAT 写值
    (+0x30=0x40290, +0x38=0x40290cb, +0x40=0x100a432), 与 init 互证。
  - 能量加权移位实测 (process 0x226bc-0x22774): L/R 各为
    (E_A >> 3) + (E_B >> 1) + (E_C >> 0) + (E_R >> 2),
    再取 max(L, R) >> 24; 移位量来自 +0x1c/+0x20/+0x24/+0x28
    (init 值 3/1/0/2, 取负后当移位数)。
  - 增益目标分支实测 (process 0x2277c-0x22830): 阈值比较、attack
    (+0x10) / release (+0x14) 平滑、sqrt 两路 (系数 0x1c0/0x280)、
    峰值封顶 (0xc000000/peak、0xe000000/peak, 封顶电平约 0.75/0.875 FS,
    见 _target_gain 注释)、目标 = 中间值 << 4、饱和 0x7fffffff,
    与 Ghidra .c 一致。
  - 逐采样增益 slew 实测 (0x22858-0x228c8): 下降 (cur-target)>>5,
    上升 (target-cur)>>7; 更新后 cur <= 0x1f 时 cur:=0 且该采样输出 0;
    输出 = in*cur>>17 后饱和到 int32, 且 -1 会被改写成 0
    (0x22878/0x22884 的 cmn+csel, 真实机器码, 不是 Ghidra 伪影)。
  - sqrt_fixed 实测转写 (见 _sqrt_fixed): 对 0..65025 与 math.isqrt
    逐值比对 0 误差; 输入 > 65025 时恒返回 255 (8 bit 结果位宽所限)。

SVC 到底是什么 (如实结论):
  一个"按频带加权能量估响度, 再把峰值封顶到目标电平"的自动增益,
  不是压缩器, 也不是响度归一化到固定 LUFS 那种东西:
  1. 三段低通滤波器组 (约 161 Hz / 约 644 Hz / 约 4.3 kHz, -3 dB 点
     由系数算出, 见 IIR_COEF 注释) 把每声道拆成 4 条能量
     (低带 / 中带 / 高带 / 高于 4.3 kHz 的残差), 加权求和
     (权重 1/8、1/2、1、1/4, 中频带占主导) 再取左右声道的最大值,
     作为"响度能量" E (>>24 缩放)。
  2. E 超过阈值 (level 决定, 默认 level=8192 时阈值 0x40290) 才动:
     平滑能量向 E 趋近 (上升 attack=3, 下降 release=7, 都是移位);
     平滑能量在参考值 ref (level 决定, 默认 0x40290cb) 的 [1/2, 2] 倍
     内时目标增益 = 1.0; 超出时按 sqrt(ref*k/smoothed) 算增益
     (k=0x1c0 偏小侧 / 0x280 偏大侧), 钳制到 [0x800, 0x8000]
     (即目标增益 0.25x..4x, 以 0x20000=1.0 计)。
  3. 再按块峰值封顶: 预测输出峰值落在 (0x8000, 0xc000] (>>8 域) 时
     把增益改成 0xe000000/peak (约 0.875 FS); 预测峰值 > 0xc000 时
     改成 0xc000000/peak (约 0.75 FS, 但峰值已 > 24576 时反而回落到
     1.0, 见 _target_gain 注释里的如实说明, 不要把这段理解成干净
     的限幅器)。
  4. E 不超阈值时增益冻结 (目标 = 当前增益低 4 位清零后的值)。
  5. 逐采样增益向目标 slew (下降 >>5 快、上升 >>7 慢), 输出
     = in * cur_gain >> 17 (cur_gain=0x20000 时为 1.0)。

定点约定: 内部全部 int32 24-bit (int16<<8), 增益 Q13 (8192=1.0)
用于 level, 目标/当前增益是 >>17 域 (0x20000=1.0), IIR 系数 Q28
(268435456=1.0)。本模块用 Python int 精确转写, C 整数除法用向零
截断 (_cdiv, ARM sdiv; 除数为 0 时 ARM 返回 0, 这里同样返回 0),
算术右移 Python >> 与 ARM ASR 同为向下取整。能量累加与平滑能量
用 int64 回绕 (_wrap64, 与 C 的 long 一致); 其余 int32 写回处用
_wrap32 / _sat32。float<->int24 转换在 SmartVolumeControl.process
入口/出口各做一次 (round 到最近, 钳制到 [-2**23, 2**23-1]);
process_int24() 直接走 int32 24-bit 域, 是精确转写入口。

未确认处 (明说, 不编):
  - +0x08 (init 写 0x20000): init 写入后, process / 全部 setter /
    reset 均不读写, 用途未确认; 这里只保存, 不参与计算。
  - +0x2c: 只在 E>阈值分支、set_level、reset 里被写 0, 在 process
    里从未被读; 疑似计数/保持位, 用途未确认; 这里只保存写操作。
  - 峰值封顶分支 (0xc000000 / 0xe000000 两档) 的设计意图是按"把峰值
    落到 0.75 / 0.875 FS"推算的, 但大峰值时回落到 1.0 的分支让它
    不像干净的限幅器; 转写按机器码原样, 解释标为推导。
  - IIR -3 dB 截止频率 (161 / 644 / 4335 Hz @48k) 是由系数数值算出
    的推导值, 不是库内注释; 三档采样率的系数表是直接从 .rodata
    读出的原始 int, 可信。
  - 本模块没有对照真实 vivo 机器跑过 (SVC 在预设里恒为 0, 无法从
    16 个音效的输出里验证); 只有自洽测试 (见 test_svc.py):
    set_level 与 init 互证、sqrt_fixed 逐值比对、直流增益 1.0、
    静音/恒定信号行为、确定性。

性能说明: filterbank 是逐采样 Python int 循环 (6 个 IIR),
约比 numpy 向量化实现慢 2 个数量级; 48000 采样约需数秒。
这是备用参考实现, 不是生产链路; 如需接进 vivo_effects.py,
先做 numpy/numba 加速再测, 不要直接上长音频。

用法:
  from svc import SmartVolumeControl, apply_svc
  svc = SmartVolumeControl()          # status=0, 默认关闭
  svc.set_status(1)                   # 显式开启才运行
  svc.set_level(0x2000)               # 默认 level, 可不调
  out = svc.process(audio_float64_nx2)
  # 或者一行 (默认 enabled=False, 原样返回):
  out = apply_svc(audio, enabled=True, level=0x2000)
"""
import numpy as np

Q13 = 8192
INT24_MAX = 0x7FFFFF
INT24_MIN = -0x800000
BLOCK = 240  # native 每块 240 帧 (wrapper+0x1c = 0xf0), SVC 本身接受任意 n

LEVEL_K = 0x40290CB  # set_level 联动常数 (实测, 见模块头)

# --- IIR 系数表: 3 档采样率 x 3 个滤波器 x 5 个 int (Q28) -----------------
# 直接从 libvivomusicvafx.so .rodata 读出 (Ghidra 地址 = 文件偏移 + 0x100000):
#   sr1 (48k, init 默认) 0x1341e0 / 0x1341f4 / 0x134208
#   sr0 (44.1k)          0x134220 / 0x134234 / 0x134248
#   sr2 (96k)            0x134260 / 0x134274 / 0x134288
# 每组 [c0, c1, c2, c3, c4], 其中 c1 = 2*c0 (差 1 个单位是表内原值),
# c2 = c0, 即分子 (1 + z^-1)^2 形; c3/c4 是取反存储的 a 系数
# (与 eq.py 的 IIR 同一约定: y = (b.x + a_s.y) >> 28)。
# 直流增益均为 1.0 (已验算); -3 dB 截止频率 (由系数算出的推导值):
#   filt0 ~161 Hz (三档采样率相同), filt1 ~592/644/644 Hz,
#   filt2 ~4364/4335/4221 Hz。即频带: <161 / 161~644 / 644~4.3k / >4.3k 残差。
IIR_COEF = {
    # SampleRateType 0 = 44.1 kHz
    0: [
        [82205, 164410, 82205, 518080780, -249974146],
        [1015678, 2031357, 1015678, 470823151, -206450411],
        [29766420, 59532841, 29766420, 179315595, -29945823],
    ],
    # SampleRateType 1 = 48 kHz (init 默认; set_sample_rate 的 default 分支也用这组)
    1: [
        [69585, 139170, 69585, 519583177, -251426062],
        [1015678, 2031357, 1015678, 470823151, -206450411],
        [26099321, 52198643, 26099321, 202063902, -38025733],
    ],
    # SampleRateType 2 = 96 kHz
    2: [
        [17677, 35354, 17677, 528157472, -259792727],
        [269729, 539458, 269729, 502834479, -235477941],
        [8468602, 16937205, 8468602, 346155487, -111594444],
    ],
}

# --- init 默认值 (smart_volume_control_init, DAT 0x121bb0-0x121bd0) --------
SVC_DEFAULT_LEVEL = 0x2000    # +0x0c: level, Q13 1.0
SVC_DEFAULT_ATTACK = 3        # +0x10: attack_order (移位)
SVC_DEFAULT_RELEASE = 7       # +0x14: release_order (移位)
SVC_DEFAULT_UNITY = 0x20000   # +0x08: init 写 0x20000, process 不读 (用途未确认)
SVC_BAND_SHIFTS = (3, 1, 0, 2)  # +0x1c/+0x20/+0x24/+0x28: 能量加权移位 (取负后用)

# --- 峰值封顶写死量 (process 增益目标段, 机器码实测) ----------------------
PEAK_MID_LO = 0x8000          # 预测峰值 <= 此值: 用 sqrt 增益
PEAK_MID_HI = 0xC000          # 预测峰值 <= 此值: 封顶到约 0.875 FS
PEAK_CAP_MID = 0xE000000      # 中档封顶分子 (0xe000000/peak)
PEAK_CAP_HI = 0xC000000       # 高档封顶分子 (0xc000000/peak)
PEAK_CAP_FLOOR = 0x2000       # 高档: cap < 此值时回落到 1.0 (i29=0x8000)
PEAK_CAP_MID_FLOOR = 0x1FFF   # 中档: cap > 此值时才用 cap, 否则 1.0
GAIN_MIN = 0x800              # sqrt 增益钳制下限 (目标增益 0.25x)
GAIN_MAX = 0x8000             # sqrt 增益钳制上限 (目标增益 4x)
GAIN_UNITY = 0x20000          # 目标/当前增益 1.0 (>>17 域)


def _sat32(x: int) -> int:
    """钳制到 int32。"""
    if x > 0x7FFFFFFF:
        return 0x7FFFFFFF
    if x < -0x80000000:
        return -0x80000000
    return x


def _wrap32(x: int) -> int:
    """回绕到 int32 (C 的 int 溢出在 ARM 上实际表现)。"""
    x &= 0xFFFFFFFF
    return x - 0x100000000 if x >= 0x80000000 else x


def _wrap64(x: int) -> int:
    """回绕到 int64 (C 的 long 溢出在 ARM 上实际表现, 能量累加用)。"""
    x &= 0xFFFFFFFFFFFFFFFF
    return x - 0x10000000000000000 if x >= 0x8000000000000000 else x


def _int16(x: int) -> int:
    """取低 16 位当 int16 (process 读 +0x1c 等移位量时用的 (short) 转换)。"""
    x &= 0xFFFF
    return x - 0x10000 if x >= 0x8000 else x


def _cdiv(a: int, b: int) -> int:
    """C 整数除法: 向零截断; ARM sdiv 除数为 0 时返回 0 (非陷阱)。
    Python // 是向下取整, 负数被除数时结果不同, 所以不能直接用 //。"""
    if b == 0:
        return 0
    q = abs(a) // abs(b)
    return q if (a < 0) == (b < 0) else -q


def _mp_int_abs(x: int) -> int:
    """MP_INT_ABS: |x|, 但 x == INT_MIN 时返回 0 (Ghidra 峰值循环的写法)。"""
    if x == -0x80000000:
        return 0
    return -x if x < 0 else x


def _sat_sub(a: int, b: int) -> int:
    """饱和减法 (process 里残差的写法: 异号溢出时钳到 ±2^31)。"""
    d = a - b
    if d > 0x7FFFFFFF:
        return 0x7FFFFFFF
    if d < -0x80000000:
        return -0x80000000
    return d


def _sqrt_fixed(p: int) -> int:
    """sqrt_fixed 的字面转写 (Ghidra .c @ 0x10a47c, 逐位开方, 8 bit 结果)。
    实测: 0..65025 与 math.isqrt 逐值一致; 输入 > 65025 时恒返回 255。"""
    p &= 0xFFFFFFFF
    u1 = p
    if 0x3FFF < p:
        u1 = (p - 0x4000) & 0xFFFFFFFF
    i5 = 0x4000
    if p < 0x4000:
        i5 = 0
    u2 = (i5 + 0x1000) & 0xFFFFFFFF
    u4 = u1
    if u2 <= u1:
        u4 = (u1 - u2) & 0xFFFFFFFF
    u2 = ((i5 >> 1) + (1 if u2 <= u1 else 0) * 0x1000) & 0xFFFFFFFF
    u1 = (u2 + 0x400) & 0xFFFFFFFF
    u3 = u4
    if u1 <= u4:
        u3 = (u4 - u1) & 0xFFFFFFFF
    u2 = ((u2 >> 1) + (1 if u1 <= u4 else 0) * 0x400) & 0xFFFFFFFF
    u1 = (u2 + 0x100) & 0xFFFFFFFF
    u4 = u3
    if u1 <= u3:
        u4 = (u3 - u1) & 0xFFFFFFFF
    u2 = ((u2 >> 1) + (1 if u1 <= u3 else 0) * 0x100) & 0xFFFFFFFF
    u1 = (u2 + 0x40) & 0xFFFFFFFF
    u3 = u4
    if u1 <= u4:
        u3 = (u4 - u1) & 0xFFFFFFFF
    u2 = ((u2 >> 1) + (1 if u1 <= u4 else 0) * 0x40) & 0xFFFFFFFF
    u1 = (u2 + 0x10) & 0xFFFFFFFF
    u4 = u3
    if u1 <= u3:
        u4 = (u3 - u1) & 0xFFFFFFFF
    u2 = ((u2 >> 1) + (1 if u1 <= u3 else 0) * 0x10) & 0xFFFFFFFF
    u1 = (u2 + 4) & 0xFFFFFFFF
    u3 = u4
    if u1 <= u4:
        u3 = (u4 - u1) & 0xFFFFFFFF
    u1 = ((u2 >> 1) + (1 if u1 <= u4 else 0) * 4) & 0xFFFFFFFF
    u4 = u1 >> 1
    u2 = u4 + 1
    if u3 < u1 + 1:
        u2 = u4
    return u2 & 0xFFFFFFFF


class _IIR32:
    """IIR_process_32 的一个实例 (0x10 字节: 系数指针 + 状态指针)。

    状态: x[0..2] 是 <<5 后的输入历史 (x0 最新), y[0..1] 是 >>28 后
    的输出历史 (y0 最新)。系数 [c0..c4] Q28, c3/c4 是取反存储的 a。
    """

    __slots__ = ("coef", "x", "y")

    def __init__(self, coef5):
        self.coef = list(coef5)
        self.x = [0, 0, 0]
        self.y = [0, 0]

    def reset(self):
        """IIR_reset: 5 个 int 状态清 0。"""
        self.x = [0, 0, 0]
        self.y = [0, 0]

    def set_coef(self, coef5):
        """set_sample_rate 换系数 (IIR_set_param 行为, 状态不重置)。"""
        self.coef = list(coef5)

    def process(self, sample: int) -> int:
        """IIR_process_32 @ 0x11acc4 的字面转写, 返回 >>5 后的输出。"""
        # 输入饱和: Ghidra 的分段检查 ladder 等价于 sat32(x << 5)
        # (已逐段核对: 正侧 x>=2^26 饱和, 负侧 x<-2^26 饱和)。
        xs = _sat32(sample << 5)
        c = self.coef
        acc = (c[0] * xs + c[1] * self.x[1] + c[2] * self.x[2]
               + c[3] * self.y[0] + c[4] * self.y[1])
        y_scaled = acc >> 28  # long >> 28, 算术移位
        if y_scaled > 0x7FFFFFFF:
            y = 0x7FFFFFFF
            out = y >> 5
        elif y_scaled < -0x80000000:
            y = -0x80000000
            out = y >> 5  # = -0x4000000
        elif y_scaled == -1:
            # 原样保留的怪癖: 累加 >>28 恰好为 -1 时, y 与输出都置 0
            # (不是 -1>>5 = -1)。
            y = 0
            out = 0
        else:
            y = y_scaled
            out = y >> 5  # 算术移位, Python >> 与 ASR 同为向下取整
        self.x[2], self.x[1] = self.x[1], xs
        self.y[1], self.y[0] = self.y[0], y
        return out


class SmartVolumeControl:
    """smart_volume_control_t (0x78 字节)。

    状态偏移 (init / setter / process / reset 实测, 见模块头):
      +0x00 status (init 0; 全部预设里恒为 0)
      +0x04 当前增益 cur_gain (>>17 域, 0x20000=1.0; init 0)
      +0x08 0x20000 (init 写, process/全部 setter/reset 均不读, 用途未确认)
      +0x0c level (Q13; set_level 联动 +0x30/+0x38/+0x40)
      +0x10 attack_order (移位; init 3)
      +0x14 release_order (移位; init 7)
      +0x18 块峰值跟随器 (>>8 域; 上升立即, 下降 >>9)
      +0x1c/+0x20/+0x24/+0x28 能量加权移位 (init 3/1/0/2, 无 setter)
      +0x2c 只写不读 (E>阈值/set_level/reset 时写 0, 用途未确认)
      +0x30 能量阈值 threshold (level 决定)
      +0x38 参考能量 ref (level 决定, 约 = 4 * 初始平滑能量)
      +0x40 平滑能量 smoothed (init = level^2*K>>28; reset 清 0)
      +0x48/+0x50/+0x58 左声道 IIR (filt0/1/2)
      +0x60/+0x68/+0x70 右声道 IIR (filt0/1/2)
    """

    __slots__ = ("status", "cur_gain", "reserved_08", "level", "attack",
                 "release", "peak", "band_shifts", "hold", "threshold",
                 "ref", "smoothed", "iir_l", "iir_r", "sample_rate_type")

    def __init__(self, level: int = SVC_DEFAULT_LEVEL,
                 attack_order: int = SVC_DEFAULT_ATTACK,
                 release_order: int = SVC_DEFAULT_RELEASE,
                 sample_rate_type: int = 1):
        # smart_volume_control_init 的写值 (DAT 0x121bb0-0x121bd0 展开):
        # +0x00=0, +0x04=0, +0x08=0x20000, +0x0c=0x2000, +0x10=3,
        # +0x14=7, +0x18=0, +0x1c=3, +0x20=1, +0x24=0, +0x28=2,
        # +0x2c=0, +0x30=0x40290, +0x38=0x40290cb, +0x40=0x100a432。
        # 其中 +0x30/+0x38/+0x40 恰好等于 set_level(0x2000) 的算值,
        # 所以这里直接走 set_level 的公式, 不硬抄 DAT。
        self.status = 0
        self.cur_gain = 0
        self.reserved_08 = SVC_DEFAULT_UNITY
        self.attack = attack_order
        self.release = release_order
        self.peak = 0
        self.band_shifts = SVC_BAND_SHIFTS
        self.hold = 0
        self.level = 0
        self.threshold = 0
        self.ref = 0
        self.smoothed = 0
        self.sample_rate_type = sample_rate_type
        coef = IIR_COEF[sample_rate_type if sample_rate_type in IIR_COEF
                        else 1]
        self.iir_l = [_IIR32(coef[0]), _IIR32(coef[1]), _IIR32(coef[2])]
        self.iir_r = [_IIR32(coef[0]), _IIR32(coef[1]), _IIR32(coef[2])]
        self.set_level(level)

    # -- setter / getter (与导出符号一一对应) ------------------------------
    def set_status(self, value: int):
        """smart_volume_control_setstatus: +0x00 = value。"""
        self.status = value

    def get_status(self) -> int:
        """smart_volume_control_getstatus: 读 +0x00。"""
        return self.status

    def set_level(self, value: int):
        """smart_volume_control_set_level @ 0x21e58 (机器码实测):
        +0x0c = level; +0x2c = 0;
        +0x30 = level^2 * 0x40290cb >> 34 (能量阈值);
        +0x38 = level^2 * 0x40290cb >> 26 (参考能量);
        +0x40 = level^2 * 0x40290cb >> 28 (平滑能量初值/当前值)。
        注意: set_level 会改写 +0x40 (平滑能量), 即改 level 会重置
        能量状态; 但不碰 +0x04 当前增益与 +0x18 峰值跟随器。"""
        v2 = value * value  # smull: 64-bit level^2
        prod = v2 * LEVEL_K
        self.level = value
        self.hold = 0
        self.threshold = _wrap64(prod >> 34)
        self.ref = _wrap64(prod >> 26)
        self.smoothed = _wrap64(prod >> 28)

    def get_level(self) -> int:
        """smart_volume_control_get_level: 读 +0x0c。"""
        return self.level

    def set_attack_order(self, value: int):
        """smart_volume_control_set_attact_order (原文拼写 attact): +0x10。"""
        self.attack = value

    def get_attack_order(self) -> int:
        return self.attack

    def set_release_order(self, value: int):
        """smart_volume_control_set_release_order: +0x14。"""
        self.release = value

    def get_release_order(self) -> int:
        return self.release

    def set_sample_rate(self, sample_rate_type: int):
        """smart_volume_control_set_sample_rate @ 0x21bd8 (机器码实测):
        sr==0 -> 44.1k 系数组; sr==2 -> 96k 系数组; 其余 (含 1 与 3)
        -> 48k 系数组。只换 6 个 IIR 的系数, 不重置状态。
        (vivo_hp_effect_set_sample_rate 的映射: 44100->0, 48000->1,
        96000->2, 192000->3。)"""
        self.sample_rate_type = sample_rate_type
        if sample_rate_type == 0:
            coef = IIR_COEF[0]
        elif sample_rate_type == 2:
            coef = IIR_COEF[2]
        else:
            coef = IIR_COEF[1]
        for i in range(3):
            self.iir_l[i].set_coef(coef[i])
            self.iir_r[i].set_coef(coef[i])

    def reset(self):
        """smart_volume_control_reset @ 0x21d20 (机器码实测):
        +0x40 平滑能量 = 0, +0x18 峰值跟随器 = 0, +0x2c = 0,
        +0x04 当前增益 = 0, 6 个 IIR 状态清 0。
        注意: reset 不恢复 +0x40 的 init 值 (0x100a432), 而是清 0;
        也不碰 level / threshold / ref / attack / release / status。"""
        self.smoothed = 0
        self.peak = 0
        self.hold = 0
        self.cur_gain = 0
        for iir in self.iir_l + self.iir_r:
            iir.reset()

    # -- 内部: sqrt 增益 ---------------------------------------------------
    def _sqrt_gain(self, k: int) -> int:
        """两路 sqrt 增益的公共段 (process 0x22ac8 / 0x22bc4, 机器码实测):
        q = (ref * k) / smoothed (int64 sdiv, 除 0 得 0);
        s = sqrt_fixed((q << 1) & 0xffffffff);
        g = (s & 0xffff) * 0x100; 钳制: >0x7fff -> 0x8000, <=0x7ff -> 0x800。
        k=0x280 是平滑能量远高于 ref 的一路, k=0x1c0 是远低于 ref 的一路。"""
        q = _cdiv(_wrap64(self.ref * k), self.smoothed)
        s = _sqrt_fixed(_wrap32(q << 1) & 0xFFFFFFFF)
        g = (s & 0xFFFF) * 0x100
        if g > 0x7FFF:
            return 0x8000
        if g <= 0x7FF:
            return 0x800
        return g

    def _finish_target(self, i29: int) -> int:
        """目标增益收尾 (process LAB_0012281c, 机器码实测):
        target = i29 << 2, 但 i29*2 > 0x3fffffff 时饱和到 0x7fffffff。"""
        if i29 * 2 > 0x3FFFFFFF:
            return 0x7FFFFFFF
        return i29 << 2

    def _target_gain(self, energy: int) -> int:
        """一块的目标增益 (process 0x2277c-0x22830, 机器码实测)。
        energy 是加权能量 E (已 >>24); 返回 >>17 域的目标增益
        (0x20000 = 1.0)。

        分支原样 (不要按"干净限幅器"去脑补, 见注释):
        - E <= threshold: 增益冻结, target = (cur_gain>>4) << 4。
        - E > threshold: 平滑能量向 E 趋近 (上升 attack, 下降 release,
          均为 (E-smoothed)>>order, 移位数 & 0x3f); 再看平滑能量与
          ref 的关系: 在 [ref/2, ref*2] 内 -> 增益 0x2000 (中间值,
          经峰值封顶后一般落到目标 0x20000 = 1.0); 高于 2*ref ->
          sqrt(0x280 路); 低于 ref/2 -> sqrt(0x1c0 路)。
        - 峰值封顶 (pred = peak * gain >> 13, peak 是 >>8 域的块峰值):
          pred <= 0x8000 -> 用 sqrt 增益 (target = gain<<4);
          0x8001..0xc000 -> cap = 0xe000000/peak, cap > 0x1fff 才用
            cap (target = cap<<4, 约把峰值落到 0.875 FS), 否则 1.0;
          pred > 0xc000 (或溢出) -> cap = 0xc000000/peak, cap >= 0x2000
            才用 cap (target = cap<<4, 约把峰值落到 0.75 FS),
            cap < 0x2000 时反而回落到 1.0 (target = 0x20000)。
          后一条是机器码原样 (0x2295c: cap<=0x1fff 直接跳 2281c,
          此时 i29=0x8000), 不是笔误: 峰值已经很大 (>24576) 时,
          封顶增益会比 1.0 还小, 代码却选了 1.0。设计意图未确认,
          转写时不要"修正"它。"""
        base = self.cur_gain >> 4  # (int)uVar23>>4, 算术移位
        if energy <= self.threshold:
            return self._finish_target(base << 2)
        self.hold = 0
        smoothed = self.smoothed
        if smoothed < energy:
            smoothed = _wrap64(smoothed + ((energy - smoothed)
                                            >> (self.attack & 0x3F)))
            self.smoothed = smoothed
            if smoothed > _wrap64(self.ref << 1):
                gain = self._sqrt_gain(0x280)
            elif smoothed < (self.ref >> 1):
                gain = self._sqrt_gain(0x1C0)
            else:
                gain = 0x2000
        else:
            smoothed = _wrap64(smoothed + ((energy - smoothed)
                                            >> (self.release & 0x3F)))
            self.smoothed = smoothed
            if smoothed <= _wrap64(self.ref << 1):
                if smoothed < (self.ref >> 1):
                    gain = self._sqrt_gain(0x1C0)
                else:
                    gain = 0x2000
            else:
                gain = self._sqrt_gain(0x280)
        pred = (self.peak * gain) >> 13
        if pred > 0x7FFFFFFF or pred > PEAK_MID_HI:
            cap = _cdiv(PEAK_CAP_HI, self.peak)
            if cap < PEAK_CAP_FLOOR:
                return self._finish_target(0x8000)
            return self._finish_target(cap << 2)
        if pred < -0x80000000 or pred <= PEAK_MID_LO:
            return self._finish_target(gain << 2)
        cap = _cdiv(PEAK_CAP_MID, self.peak)
        if cap > PEAK_CAP_MID_FLOOR:
            return self._finish_target(cap << 2)
        return self._finish_target(0x8000)

    # -- 主入口 -------------------------------------------------------------
    def process_int24(self, xl: np.ndarray, xr: np.ndarray):
        """smart_volume_control_process 的分块调用。

        native 的 wrapper 每调一次 core_process 只送 240 帧, SVC 的
        能量/峰值/目标增益都是按这 240 帧一块算的; 直接拿几万采样
        一次调 process 会让能量和比 native 大 200 倍, 增益全错。
        所以这里按 240 采样分块, 每块调一次 _process_block, 状态
        (IIR / 峰值跟随器 / 平滑能量 / 当前增益) 跨块保留, 与
        core_process 每块调一次 SVC 一致。末块不足 240 时按实际长度调。
        xl/xr: int32 一维数组 (24-bit 域); 返回 (out_l, out_r) int32。
        调用方须保证 status 已置 1 (core_process 在 status==0 时根本
        不调本函数; 本函数自身不检查 status, 与 native 一致)。"""
        xl = np.asarray(xl, dtype=np.int32)
        xr = np.asarray(xr, dtype=np.int32)
        n = len(xl)
        out_l = np.zeros(n, dtype=np.int32)
        out_r = np.zeros(n, dtype=np.int32)
        for start in range(0, n, BLOCK):
            stop = min(start + BLOCK, n)
            ol, orr = self._process_block(xl[start:stop], xr[start:stop])
            out_l[start:stop] = ol
            out_r[start:stop] = orr
        if n == 0:
            # 空输入也要走一次 n<1 分支 (峰值跟随器衰减, 见 _process_block)。
            self._process_block(xl, xr)
        return out_l, out_r

    def _process_block(self, xl: np.ndarray, xr: np.ndarray):
        """smart_volume_control_process @ 0x121ec0 的字面转写 (单次调用,
        正常为 240 采样一块)。

        xl/xr: int32 一维数组 (24-bit 域, 与 native 的 int* 缓冲一致)。
        返回 (out_l, out_r) int32 数组。
        注意: 输入在滤波/能量阶段只读, 输出在最后的逐采样循环里写,
        所以 in-place 调用 (out 与 in 同一缓冲, 如 core_process)
        与分开调用结果相同。"""
        xl = np.asarray(xl, dtype=np.int32)
        xr = np.asarray(xr, dtype=np.int32)
        n = len(xl)
        out_l = np.zeros(n, dtype=np.int32)
        out_r = np.zeros(n, dtype=np.int32)

        if n < 1:
            # param_6<1 分支 (0x22690): 峰值跟随器向 0 衰减 >>9,
            # 全部能量为 0, 仍走增益目标计算, 但不跑逐采样循环。
            if self.peak < 0:
                self.peak = 0
            else:
                self.peak = self.peak + ((-self.peak) >> 9)
            self._target_gain(0)
            return out_l, out_r

        # -- 1. 块峰值 (NEON 向量化 max-abs 的标量等价) -------------------
        peak_l = 0
        for v in xl:
            a = _mp_int_abs(int(v))
            if a > peak_l:
                peak_l = a
        peak_r = 0
        for v in xr:
            a = _mp_int_abs(int(v))
            if a > peak_r:
                peak_r = a
        peak_q8 = peak_l >> 8
        if (peak_r >> 8) > peak_q8:
            peak_q8 = peak_r >> 8
        if self.peak < peak_q8:
            self.peak = peak_q8  # 上升: 立即跟随
        else:
            self.peak = self.peak + ((peak_q8 - self.peak) >> 9)

        # -- 2. 三段滤波器组 + 残差 + 能量和 ------------------------------
        # 每声道: filt0 -> 残差1 -> filt1 -> 残差2 -> filt2 -> 残差3;
        # 能量: E_A=|filt0|^2, E_B=|filt1|^2, E_C=|filt2|^2, E_R=|残差3|^2。
        e_a_l = e_b_l = e_c_l = e_r_l = 0
        e_a_r = e_b_r = e_c_r = e_r_r = 0
        il0, il1, il2 = self.iir_l
        ir0, ir1, ir2 = self.iir_r
        for i in range(n):
            x = int(xl[i])
            a = il0.process(x)
            r1 = _sat_sub(x, a)
            b = il1.process(r1)
            r2 = _sat_sub(r1, b)
            c = il2.process(r2)
            r3 = _sat_sub(r2, c)
            e_a_l = _wrap64(e_a_l + a * a)
            e_b_l = _wrap64(e_b_l + b * b)
            e_c_l = _wrap64(e_c_l + c * c)
            e_r_l = _wrap64(e_r_l + r3 * r3)
            x = int(xr[i])
            a = ir0.process(x)
            r1 = _sat_sub(x, a)
            b = ir1.process(r1)
            r2 = _sat_sub(r1, b)
            c = ir2.process(r2)
            r3 = _sat_sub(r2, c)
            e_a_r = _wrap64(e_a_r + a * a)
            e_b_r = _wrap64(e_b_r + b * b)
            e_c_r = _wrap64(e_c_r + c * c)
            e_r_r = _wrap64(e_r_r + r3 * r3)

        # -- 3. 加权能量: (E_A>>s0)+(E_B>>s1)+(E_C>>s2)+(E_R>>s3), 取 max>>24
        # 移位量 = -(short)band_shifts[k]; init 值 (3,1,0,2) 全部 >=0,
        # 所以实际是 >>3 / >>1 / >>0 / >>2 (权重 1/8、1/2、1、1/4)。
        # _band_energy 按机器码的通用形式写 (正值为 <<, 负值为 >>)。
        def _band_energy(e_a, e_b, e_c, e_r):
            total = _shift_band(e_a, self.band_shifts[0])
            total = _wrap64(total + _shift_band(e_b, self.band_shifts[1]))
            total = _wrap64(total + _shift_band(e_c, self.band_shifts[2]))
            total = _wrap64(total + _shift_band(e_r, self.band_shifts[3]))
            return total

        energy_l = _band_energy(e_a_l, e_b_l, e_c_l, e_r_l)
        energy_r = _band_energy(e_a_r, e_b_r, e_c_r, e_r_r)
        energy = (energy_l if energy_l >= energy_r else energy_r) >> 24

        # -- 4. 目标增益 ----------------------------------------------------
        target = self._target_gain(energy)

        # -- 5. 逐采样增益 slew + 应用 --------------------------------------
        # cur 更新在先、应用在后; 下降 (cur-target)>>5, 上升 (target-cur)>>7;
        # 更新后 cur <= 0x1f 时 cur:=0 且该采样输出 0; 输出 = in*cur>>17,
        # 饱和到 int32, 且 -1 改写成 0 (机器码实测, 见模块头)。
        cur = self.cur_gain
        for i in range(n):
            if cur > target:
                cur = _wrap32(cur - ((cur - target) >> 5))
            else:
                cur = _wrap32(cur + ((target - cur) >> 7))
            self.cur_gain = cur
            if cur <= 0x1F:
                self.cur_gain = 0
                cur = 0
                out_l[i] = 0
                out_r[i] = 0
                continue
            v = (int(xl[i]) * cur) >> 17
            out_l[i] = _sat_out(v)
            v = (int(xr[i]) * cur) >> 17
            out_r[i] = _sat_out(v)
        return out_l, out_r

    def process(self, audio: np.ndarray) -> np.ndarray:
        """float64 (n, 2) -> float64 (n, 2), 与 dynamics.Compressor.process
        同一 float<->int24 约定。status==0 时 (默认) 原样返回,
        与 native 的 core_process 跳过 SVC 一致。
        注意: process_int24() 是精确转写入口 (不检查 status);
        这个 wrapper 只负责"关了就直通"与 float 换算。"""
        audio = np.asarray(audio, dtype=np.float64)
        if audio.ndim != 2 or audio.shape[1] != 2:
            raise ValueError("输入须为 (n, 2) 立体声 float 数组")
        if self.status == 0:
            return audio.copy()
        x24 = np.rint(audio * float(1 << 23)).astype(np.int64)
        np.clip(x24, INT24_MIN, INT24_MAX, out=x24)
        x24 = x24.astype(np.int32)
        out_l, out_r = self.process_int24(x24[:, 0], x24[:, 1])
        out = np.empty(audio.shape, dtype=np.float64)
        out[:, 0] = out_l.astype(np.float64) / float(1 << 23)
        out[:, 1] = out_r.astype(np.float64) / float(1 << 23)
        return out


def _shift_band(energy: int, stored: int) -> int:
    """能量加权移位 (process 0x226bc-0x22774, 机器码实测):
    s = -(short)stored; s>0 时 <<s (int64 回绕), s<0 时 >>(-s),
    s==0 不动。移位数按 ARM 惯例 & 0x3f。"""
    s = -_int16(stored)
    if s > 0:
        return _wrap64(energy << (s & 0x3F))
    if s < 0:
        return energy >> ((-s) & 0x3F)
    return energy


def _sat_out(v: int) -> int:
    """逐采样输出饱和 (process 0x228c8-0x22924, 机器码实测):
    钳到 int32; 且 -1 改写成 0。"""
    if v > 0x7FFFFFFF:
        return 0x7FFFFFFF
    if v < -0x80000000:
        return -0x80000000
    if v == -1:
        return 0
    return v


def apply_svc(audio: np.ndarray, enabled: bool = False,
              level: int = SVC_DEFAULT_LEVEL,
              attack_order: int = SVC_DEFAULT_ATTACK,
              release_order: int = SVC_DEFAULT_RELEASE,
              sample_rate_type: int = 1) -> np.ndarray:
    """一行的 SVC 调用。enabled=False (默认) 时原样返回输入,
    与 native 预设里 SVC 恒为 0 的行为一致; enabled=True 时跑完整
    SVC (level/attack/release/sample_rate_type 与 setter 对应)。
    注意: SVC 是有状态的 (IIR / 峰值跟随器 / 平滑能量 / 当前增益),
    每次调用新建实例, 即从 init 状态开始; 长音频请直接用
    SmartVolumeControl 实例分块调 process_int24 / process。"""
    svc = SmartVolumeControl(level=level, attack_order=attack_order,
                             release_order=release_order,
                             sample_rate_type=sample_rate_type)
    if enabled:
        svc.set_status(1)
    return svc.process(audio)
