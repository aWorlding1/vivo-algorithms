#!/usr/bin/env python3
"""vivo 音乐 gramophone (黑胶/留声机) 链 Python 复现 -- 最佳努力实现, 映射已证实为假.

⚠ 结论 (v0.4.0, 交叉引用核查已证实): 黑胶唱片 (type 102) 走 lofi (mode 8),
不走 gramophone 链。`gramophone_process` 是导出但零调用的死代码:
  - 地址 (readelf -sW 实测, Ghidra 地址 = 文件偏移 + 0x100000):
    gramophone_process 0x117cc0、gramophone_init 0x117b50、
    gramophone_end 0x117b84、gramophone_setstatus 0x117bb8、
    gramophone_getstatus 0x117bc0、overdrive_process 0x117bfc、
    bit_shift_porocess 0x117bcc、elliptic_process 0x112334。
  - .text 全量扫描 (1630 条 BL + 865 条 B, 手工解码 + capstone 交叉验证):
    gramophone 五函数 BL/B 调用点 0 个; 对照组均命中 (overdrive ×4、
    bit_shift ×4 全在 gramophone_process 内; elliptic_process ×12,
    4 个在 gramophone_process 内、8 个在 remove_high_freq_process 内)。
  - 间接调用同样为零: .text 内 6 条 BLR/BR 全在 init stub / butter_*
    跳转表内; 176 条 ADRP + 51 条 ADR 没有任何一条取过 gramophone 等
    函数所在页的地址; .data/.rodata/.got/.init_array/.fini_array 内
    逐段搜 15 个目标地址值, 唯一命中是各函数自身的 .dynsym st_value;
    readelf -r 全库 25 条重定位无一指向相关函数。
  - APK 内其余 40 个 .so (nm -D + readelf + strings) 命中 0; dex
    字符串表 grep "gramophone" 命中 0。
  - 正向确认 lofi 链: update_parameter 的 mode 8 分支调
    lofi_init(sr, 2, 0xf0) (BL @文件偏移 0x2769c, Ghidra 0x12769c,
    指针存入 vivo_hp_effect_t+0x70); core_process 在 +0x70 非 NULL 时
    调 lofi_process (BL @0x281c8, Ghidra 0x1281c8)。服务端 type 102
    的 params 是 "8" → mode 8 (server_sound_effects.json), 与之闭环。
  - 唯一例外: elliptic_* 本身不是死代码, 它经 howling_canceling_*
    → remove_high_freq_process 活着, 但那条链与 gramophone 无关
    (啸叫抑制模块)。
  - 旧报告 config-side.md:213 写"黑胶唱片=gramophone"只是按符号名做的
    推测, 成文时服务端参数尚未拿到, 无调用点证据, 以本次结论为准。
  唯一未做的是真机运行时录音对照 (静态层面已无可再查的引用)。
本模块只是把导出的 gramophone_process 函数本身按反编译结果实现出来,
保留作最佳努力实现 (额外入口 --effect gramophone), 不要把它当成
"黑胶唱片音效"来用; vivo_effects.py 里黑胶 (vinyl) 仍走 lofi, 不改。

依据 (全部来自反编译, 不编参数):
  - work/ghidra-out/gramophone_process.c (单声道: overdrive -> bit_shift
    -> elliptic, 逐采样串联)
  - work/ghidra-out/gramophone_init.c (elliptic 系数表 DAT_00133d70)
  - work/ghidra-out/overdrive_process.c / bit_shift_porocess.c /
    elliptic_process.c / elliptic_init.c / elliptic_setcoef.c
  - native-side.md §6.2, REPORT.md §3.5
  - 系数表: .so Ghidra 地址 0x133d70 (文件偏移 0x33d70), 13 个 int,
    见同目录 lofi_tables.json (本模块内嵌同一份表, 导入时与 JSON 核对)

链 (单声道, 24-bit 域 int, 满幅 = 2^23):
  1. overdrive (软削波, overdrive_process.c 逐字转写):
       t = |2x|
       t < 0x2aaaaa (即 |x| < 满幅的 1/6):  out = x << 2        (线性 ×4)
       t < 0x555555 (即 |x| < 满幅的 1/3):  抛物线软拐点, 峰值 ±0x7fffff
           out = sign(x) * (0x7fffff - (2·0x7fffff - 6|x|)^2 >> 23 / 3)
           (Ghidra 原文用 0x5555555555555556 幻数做除 3; 已在取值范围内逐点
           核对幻数除法与 //3 完全一致, 故直接用 //3)
       否则: out = ±0x7fffff                                   (硬削波)
     在 |x| = 满幅/6 处线性段与抛物线段连续 (均为满幅的 2/3),
     在 |x| = 满幅/3 处抛物线达到峰值 ±0x7fffff。
  2. bit_shift (bit_shift_porocess.c 逐字转写, 低 16 位加回自身):
       x >= 0: out = x + (x & 0xffff)
       x <  0: out = x - ((~x) & 0xffff)
  3. elliptic (elliptic_process.c 逐字转写, 整数域):
       状态 13 个 int: [0..6] 为输入历史 (x 存为 <<5),
       [7..12] 为输出历史 (存为累加器 >>20, 即 y<<5 外加 5 bit 分数进位)。
       每采样: acc = Σ_{k=0..12} state[k] * coef[k]
               y_full = acc >> 20 (算术移位)
               out = y_full >> 5, 其中 out == -1 时按原文置 0;
               若 (y_full 按 uint32 截断) == 0xffffffff, 则 out = 0 且
               state[7] = 0 (原文的溢出分支, 正常信号几乎不触发)
               状态移位: 输出历史右移一位, state[7] = y_full;
               输入历史右移一位, state[0] = acc & 0x1fff
               (state[0] 的这个值下次调用即被新输入覆盖, 是死存储,
               这里仍按原文写上, 不作"优化")。
       系数: FIR 抽头 [617, -1060, 268, 0, -268, 1060, -617] (反对称,
       直流增益 0), 反馈 [5909563, -13956198, 17678109, -12667477,
       4868827, -784265] (和 1048559 ≈ 2^20)。
       *** Q20 缩放假设是 DERIVED (推导值, 不是 .so 里写明的): ***
       即 y = (Σ b_k·x + Σ a_k·y) / 2^20, 也就是 H(z) = B(z)/(1 - Σa·z^-k)。
       证据: 用此假设算出的频率响应峰值约 946 Hz @48k, 100 Hz 处 -54 dB、
       500/3000 Hz 处约 -21 dB, 与 native-side §6.2 的推算
       ("峰值约 950 Hz @48k, 500/3000 Hz 处约 -23 dB, 100 Hz 处 -56 dB")
       吻合; 反号 (分母 1+Σa) 的响应则完全不对 (极点模长 7.68, 不稳定)。
       但缩放仍是假设, 若以后拿到实测录音对不上, 先怀疑这里。

输入/输出: 本模块的 process_mono / process_stereo 接受 float64,
值域约 [-1, 1], 其中 1.0 对应 24-bit 满幅 2^23 (native 链路里 int16 先
<<8 转 24-bit 域, 满幅 2^23; gramophone 本身没有调用者, 所以它的输入
定标只能按链路惯例假设, 同样记在这里)。
输出为 float64, 不削波 (bit_shift 后可略超 1.0, elliptic 峰值增益约 1.28,
链路总峰值增益约 4×1.28, 小信号下约 5.1 倍; 用前请自行留 headroom 或归一化)。

只用 numpy + 标准库; 逐采样整数运算, 速度约为实时的量级 (短测试信号够用)。
"""
import argparse
import json
import sys
import wave
from pathlib import Path

import numpy as np

# --- 常数 --------------------------------------------------------------------
FULL = 1 << 23            # 24-bit 满幅 2^23 = 8388608 (int 域的 1.0)
MAX24 = 0x7FFFFF          # 8388607, 24-bit 最大正值
OVERDRIVE_T1 = 0x2AAAAA   # |2x| 第一拐点 (= 2^23/3, 对应 |x| = 满幅/6)
OVERDRIVE_T2 = 0x555555   # |2x| 第二拐点 (= 2·2^23/3, 对应 |x| = 满幅/3)

# elliptic 系数表 (.so Ghidra 0x133d70, 文件偏移 0x33d70; 与 lofi_tables.json 同源)
ELLIPTIC_FIR = [617, -1060, 268, 0, -268, 1060, -617]
ELLIPTIC_FB = [5909563, -13956198, 17678109, -12667477, 4868827, -784265]
ELLIPTIC_COEF = ELLIPTIC_FIR + ELLIPTIC_FB  # 13 个 int, 前 7 FIR, 后 6 反馈
ELLIPTIC_SCALE = 1 << 20  # Q20 缩放 -- DERIVED 假设, 见模块头


def _check_elliptic_table_against_json():
    """若同目录 lofi_tables.json 存在, 核对内嵌 elliptic 表与之逐项一致."""
    p = Path(__file__).with_name("lofi_tables.json")
    if not p.exists():
        return
    table = json.loads(p.read_text())["elliptic_table"]
    if table["values"] != ELLIPTIC_COEF:
        raise ValueError(
            "内嵌 elliptic 表与 lofi_tables.json 不一致, 拒绝运行 (请检查 .so 提取)")


_check_elliptic_table_against_json()


# --------------------------------------------------------------------------
# 单步函数 (逐字转写, 整数域)
# --------------------------------------------------------------------------
def overdrive_int(x: int) -> int:
    """overdrive_process.c 逐字转写 (x 为 24-bit 域 int, 返回同域 int)。"""
    t = abs(2 * x)
    if t < OVERDRIVE_T1:
        return x << 2
    if t < OVERDRIVE_T2:
        # v = -6x + 0xfffffe (x>0) 或 6x + 0xfffffe (x<0), 两者都是
        # 2*0x7fffff - 6|x|; 幻数除 3 已核对等于 //3 (见模块头)
        v = 2 * MAX24 - 6 * abs(x)
        knee = ((v * v) >> 23) // 3
        return (MAX24 - knee) if x > 0 else (knee - MAX24)
    return MAX24 if x > 0 else -MAX24


def bit_shift_int(x: int) -> int:
    """bit_shift_porocess.c 逐字转写 (原文拼写 porocess, 保留原名含义)。"""
    if x >= 0:
        return x + (x & 0xFFFF)
    return x - ((~x) & 0xFFFF)


class Elliptic:
    """elliptic_process.c 逐字转写 (整数域, 13 个 int 状态)。

    state[0..6]: 输入历史 (x << 5); state[7..12]: 输出历史 (acc >> 20)。
    """

    __slots__ = ("state", "coef")

    def __init__(self):
        self.state = [0] * 13
        self.coef = ELLIPTIC_COEF

    def process(self, x: int) -> int:
        s = self.state
        coef = self.coef
        s[0] = x << 5
        acc = 0
        for i in range(13):
            acc += s[i] * coef[i]
        y_full = acc >> 20  # 算术移位 (Python 的 >> 对负数向下取整, 与 C 的算术移位一致)
        if (y_full & 0xFFFFFFFF) == 0xFFFFFFFF:
            # 原文的溢出分支: (uint)(acc>>20) == 0xffffffff 时输出 0, state[7] = 0
            out = 0
            y_stored = 0
        else:
            out = y_full >> 5
            if out == -1:
                out = 0
            y_stored = y_full
        # 状态移位 (memmove 原样; state[0] 的 acc&0x1fff 下次即被覆盖, 仍按原文写)
        s[8:13] = s[7:12]
        s[7] = y_stored
        s[1:7] = s[0:6]
        s[0] = acc & 0x1FFF
        return out


# --------------------------------------------------------------------------
# 效果器
# --------------------------------------------------------------------------
class Gramophone:
    """gramophone 链: overdrive -> bit_shift -> elliptic (单声道链, 见模块头警告)。

    process_stereo() 对左右声道各跑一条独立的单声道链 (状态不共享),
    因为 gramophone_process 本身就是单声道的。
    """

    def __init__(self):
        self.elliptic_l = Elliptic()
        self.elliptic_r = Elliptic()

    def describe(self) -> dict:
        return dict(
            effect="gramophone",
            confirmed=False,
            warning="gramophone_process 是导出但零调用的死代码 "
                    "(v0.4.0 交叉引用核查: .text 1630 BL + 865 B 全量扫描, "
                    "BL/B/BLR/BR/ADRP/ADR、.data/.rodata/.got 指针表、重定位、"
                    "其余 40 个 .so、dex 字符串表六路全阴性); 黑胶唱片走 lofi "
                    "(mode 8), 不走此链 (vinyl_uses_gramophone=False)",
            vinyl_uses_gramophone=False,
            vinyl_chain="lofi (mode 8, type 102 params '8')",
            chain=["overdrive", "bit_shift", "elliptic"],
            overdrive_thresholds_hex=["0x2aaaaa", "0x555555"],
            overdrive_clip=MAX24,
            elliptic_fir=ELLIPTIC_FIR,
            elliptic_feedback=ELLIPTIC_FB,
            elliptic_scaling="Q20 (DERIVED assumption, see module docstring)",
            elliptic_table_ghidra="0x133d70")

    def process_mono_sample(self, x_int: int, elliptic: Elliptic) -> int:
        """单采样整数链 (供测试直接调用): overdrive -> bit_shift -> elliptic。"""
        y = overdrive_int(x_int)
        y = bit_shift_int(y)
        return elliptic.process(y)

    def process_mono(self, audio: np.ndarray) -> np.ndarray:
        """audio: float64 (n,), 值域约 [-1, 1]; 返回同 shape 的 float64。"""
        if audio.ndim != 1:
            raise ValueError("process_mono 输入须为 (n,) 单声道 float 数组")
        ell = Elliptic()
        out = np.empty_like(audio, dtype=np.float64)
        for n in range(audio.shape[0]):
            x = int(round(float(np.clip(audio[n], -1.0, 1.0)) * FULL))
            if x > MAX24:
                x = MAX24
            elif x < -FULL:
                x = -FULL
            out[n] = self.process_mono_sample(x, ell) / FULL
        return out

    def process_stereo(self, audio: np.ndarray) -> np.ndarray:
        """audio: float64 (n, 2); 左右声道各跑一条独立单声道链, 返回同 shape。"""
        if audio.ndim != 2 or audio.shape[1] != 2:
            raise ValueError("输入须为 (n, 2) 立体声 float 数组")
        out = np.empty_like(audio, dtype=np.float64)
        ell_l = Elliptic()
        ell_r = Elliptic()
        for n in range(audio.shape[0]):
            for ch, ell in ((0, ell_l), (1, ell_r)):
                x = int(round(float(np.clip(audio[n, ch], -1.0, 1.0)) * FULL))
                if x > MAX24:
                    x = MAX24
                elif x < -FULL:
                    x = -FULL
                out[n, ch] = self.process_mono_sample(x, ell) / FULL
        return out

    # 别名: 与其他效果器一致的 process() 即立体声版
    def process(self, audio: np.ndarray) -> np.ndarray:
        return self.process_stereo(audio)


# --------------------------------------------------------------------------
# WAV 读写 (只用标准库 wave + numpy, 与 ../replica/concert_hall.py 相同)
# --------------------------------------------------------------------------
def read_wav(path: Path):
    with wave.open(str(path), "rb") as w:
        nch, sw, sr, n = w.getnchannels(), w.getsampwidth(), w.getframerate(), w.getnframes()
        raw = w.readframes(n)
    if sw == 2:
        data = np.frombuffer(raw, dtype="<i2").astype(np.float64) / 32768.0
    elif sw == 4:
        data = np.frombuffer(raw, dtype="<i4").astype(np.float64) / 2147483648.0
    elif sw == 1:
        data = (np.frombuffer(raw, dtype=np.uint8).astype(np.float64) - 128.0) / 128.0
    else:
        raise ValueError(f"不支持的采样位宽: {sw} 字节")
    if nch == 1:
        data = np.repeat(data[:, None], 2, axis=1)
    elif nch == 2:
        data = data.reshape(-1, 2)
    else:
        raise ValueError(f"不支持的声道数: {nch}")
    return sr, data


def write_wav(path: Path, sr: int, audio: np.ndarray) -> int:
    """float64 (n,2) -> 16-bit PCM; 返回削波的采样点数 (单声道计)."""
    clipped = int(np.sum(np.abs(audio) >= 1.0))
    pcm = np.clip(audio, -1.0, 1.0 - 1.0 / 32768.0)
    ints = (pcm * 32768.0).astype("<i2")
    with wave.open(str(path), "wb") as w:
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(sr)
        w.writeframes(ints.tobytes())
    return clipped


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(
        description="vivo gramophone 链 Python 复现 (导出死代码, 黑胶不走此链, 见模块头)")
    ap.add_argument("input", help="输入 WAV (单声道或立体声)")
    ap.add_argument("output", help="输出 WAV (16-bit 立体声)")
    args = ap.parse_args(argv)

    sr, audio = read_wav(Path(args.input))
    fx = Gramophone()
    print(json.dumps(fx.describe(), indent=2, ensure_ascii=False))
    out = fx.process(audio)
    clipped = write_wav(Path(args.output), sr, out)
    print(f"in: {args.input} ({sr} Hz, {audio.shape[0]} 帧, "
          f"峰值 {float(np.max(np.abs(audio))):.4f})")
    print(f"out: {args.output} (峰值 {float(np.max(np.abs(out))):.4f}, "
          f"RMS {float(np.sqrt(np.mean(out ** 2))):.4f}, 削波点数 {clipped})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
