#!/usr/bin/env python3
"""vivo 音乐「超重低音」mode 2 (VBS 虚拟低音) Python 复现 (float64 转写).

依据 (不要自己编参数, 全部来自反编译报告与 .so):
  - /home/hatch/workspace/rea-music-effects/REPORT.md §3.2/§1.3-1.4
  - /home/hatch/workspace/rea-music-effects/work/native-side.md §4/§1.7
  - work/ghidra-out/virtual_bass_system_{init,process,reset,
    set_sample_rate,set_nld_band_param}.c,
    spectral_band_split_{init,process,reinit}.c,
    NLD_{init,process}.c, clip_process.c, multiplier_process.c,
    IIR_process_32.c, compressor_bass_{init,process}.c,
    find_current_max_bass.c, sqrt_fixed.c
  - 系数表: vbs_tables.json (从 libvivomusicvafx.so 提取, 见同目录)

链路 (virtual_bass_system_process, 逐采样, 每块 240 帧):
    L/R 各经 spectral_band_split -> 低带 / 高带 (2 级相同 biquad 串联);
    低带左右平均 -> mono;
      mono -> NLD (削波在 ±25% 满幅 + Horner 多项式波形整形)
           -> ~354 Hz (极点) 低通 IIR (系数 = 预设的 nld_band_param)
           -> x nld_gain/8192;
      mono -> 全通 IIR (相位补偿) -> x origin_gain/8192;
      两路相加 -> 临时 mono 低音缓冲;
    高带左右各经全通 IIR -> x high_band_gain/8192 -> 直接输出;
    临时 mono 低音缓冲经 compressor_bass 压缩后加回左右输出.

mode 2 预设 (update_parameter case 2, 查表 0x13466c, 按 SampleRateType 索引;
条目 1/2/3 相同, 条目 0 仅 nld_band_param 不同):
    clip_level=8192, nld_gain=4096, origin_gain=6144, high_band_gain=8192,
    nld_band_param (44.1k) = [324108, 648216, 324108, 509844742, -242705718, 0]
    nld_band_param (48k)   = [274666, 549332, 274666, 512037650, -244700858, 0]
    总增益 0x1200/8192 = 0.563 (compressor volume, 见下: process() 内不应用,
    只作为 total_gain 属性暴露).

分频器: 低通/高通共极点, 极点频率 ~177 Hz (48k); 各 2 级相同 biquad 串联,
级联后低通 -3dB ~200 Hz、高通 -3dB ~312 Hz、等增益交点 ~250 Hz.
NLD 低通极点 ~354 Hz (单级 -3dB ~500 Hz).

NLD (multiplier_process.c 逐字转写, float 域):
    t_k = x*c_k/32768 (c_k 为 8-int 多项式表 0x134120);
    p_0 = t_0; p_k = p_{k-1} * t_k; out = p_0 + ... + p_7.
    (native 的 int32 式为 t_k = x*c_k>>15, p_k = p_{k-1}*t_k>>23; 把
    x、t_k、p_k 都除以 2**23 归一化后即得上式. 注意不要漏了这一步归一化,
    否则输出会大 2**23 倍.)
    在 |x| <= 0.25 (削波后) 时它基本是一条近乎线性的增益曲线:
    小信号增益 256*123008/2**23 = 3.754, 满幅 0.25 处增益 ~3.66-3.69,
    即轻微软压缩 (另带少量偶次谐波); 谐波成分未做单独的频谱拟合,
    只按递推式原样实现.

clip_process: 电平状态每采样向目标 (clip_level<<8) 以 >>7 slew, 再硬削波
到 ±电平; init 时电平已等于目标 (0x200000 = 24-bit 域的 0.25), 所以稳态
下 slew 是空操作, 这里仍按原样实现.

compressor_bass (compressor_bass_process.c 逐字转写, 含已验证的精确开方):
    每块 (240 帧) 先求峰值 = 块内 max|x| >> 8 (即 float 峰值 x 32768);
    峰值状态上升立即跟随、下降按 >>5 平滑;
    目标增益分段 (峰值状态 ps, 块峰值 bp):
      ps >= 0x16001            -> 0x4800  (~0.141)
      0x10001 <= ps < 0x16001  -> 0xb800  (~0.359)
      0x8001 <= ps < 0x10001   -> 0x11800 (~0.547)
      ps < 0x8001 且 bp < 0x6001 -> 保持 0x20000 (1.0, 初值)
      ps < 0x8001 且 bp >= 0x6001 -> 整数开方软拐点 (见下, 精确, 非近似)
    每采样增益向目标 slew (减小 >>7、增大 >>9); 增益 < 0x20 时置 0;
    输出 = in * gain / 131072.
    (注意: REPORT.md §4.5 把中间两档的 0xb800/0x11800 写反了,
    以 compressor_bass_process.c 为准: 0x8001-0x10000 -> 0x11800,
    0x10001-0x16000 -> 0xb800.)
    开方软拐点 (已用逐位整数开方逐字转写并验证, 见 _knee_target):
      x = (bp << 14) // 0x6000; s1 = round_isqrt(x) * 512;
      s2 = round_isqrt(s1);
      target = (s2 * 0xF00 * (0x18000000 // bp)) >> 17
    其中 round_isqrt 为向最近整数舍入的整数开方 (余数 > 根则进 1);
    已对 bp 在 [0x6001, 0x8000] 全区间验证与反编译的逐位开方逐位一致
    (8192/8192), 并对两个开方块各做 20000 个随机数对照.

定点约定: Q13 (8192 = 1.0) 用于增益; Q28 (2**28 = 1.0) 用于 biquad 系数;
内部音频为 24-bit int32 (float 1.0 = 2**23). 本脚本全部用 float64 转写,
只在 WAV 读写时做 int16 转换.

用法:
  python3 vbs.py input.wav output.wav [--sr 48000]
  (支持 44.1 kHz / 48 kHz / 96 kHz / 192 kHz 立体声/单声道 WAV;
  96 kHz 用 .so 里的 96k 分频系数表; 192 kHz 的分频表在 .so 里
  全零, 按全零原样实现, 输出为静音——v0.5.0 已证实这是原生行为
  (set_sample_rate 直乘索引, 无 fallback), 见 __init__ 注释.)
"""
import argparse
import json
import math
import sys
import wave
from pathlib import Path

import numpy as np

Q13 = 8192.0
Q28 = 268435456.0

# --- mode 2 总增益 (compressor volume): 0x1200 / 8192 = 0.563 ---------------
# 注意: 它是链路末级 compressor 的音量, 不属于 VBS 本体; process() 不应用它,
# 只作为 total_gain 属性暴露, 由调用方决定是否乘上去.
TOTAL_GAIN_MODE2 = 0x1200 / Q13

# native 每块处理 240 帧 (vafx wrapper +0x1c = 0xf0); compressor_bass 的
# 块峰值与目标增益都按 240 帧块算, 本实现同样按块切分.
BLOCK_FRAMES = 240

# 采样率 -> SampleRateType (vivo_hp_effect_set_sample_rate):
# 44100->0, 48000->1, 96000->2, 192000->3 (native-side.md §1.2)。
SR_TYPE = {44100: 0, 48000: 1, 96000: 2, 192000: 3}

# NLD 多项式表 (Ghidra 0x134120, 8 个 int; 见模块 docstring 的递推式)
NLD_POLY = [123008, -511, 699050, -345, 310689, -288, 116508, -256]


# --------------------------------------------------------------------------
# DSP 元件 (逐字转写自 work/ghidra-out/*.c; Biquad 与 sws.py 同款)
# --------------------------------------------------------------------------
class Biquad:
    """IIR_process_32 的 float64 转写 (直接 I 型, Q28 系数, a 以取反形式存储).

    y = (b0*x + b1*x1 + b2*x2 + a1s*y1 + a2s*y2) / 2**28
    """

    __slots__ = ("b0", "b1", "b2", "a1s", "a2s", "x1", "x2", "y1", "y2")

    def __init__(self, coef):
        self.b0, self.b1, self.b2, self.a1s, self.a2s = (c / Q28 for c in coef)
        self.x1 = self.x2 = self.y1 = self.y2 = 0.0

    def process(self, x: float) -> float:
        y = (self.b0 * x + self.b1 * self.x1 + self.b2 * self.x2
             + self.a1s * self.y1 + self.a2s * self.y2)
        self.x2, self.x1 = self.x1, x
        self.y2, self.y1 = self.y1, y
        return y


class SpectralBandSplit:
    """spectral_band_split_process: 低通链 2 级相同 biquad 串联 -> 低带,
    高通链 2 级相同 biquad 串联 -> 高带."""

    def __init__(self, lp_coef, hp_coef):
        self.lp = [Biquad(lp_coef), Biquad(lp_coef)]
        self.hp = [Biquad(hp_coef), Biquad(hp_coef)]

    def process_frame(self, x: float):
        low = x
        for b in self.lp:
            low = b.process(low)
        high = x
        for b in self.hp:
            high = b.process(high)
        return low, high


class NLD:
    """NLD_process = clip_process + multiplier_process (逐字转写).

    clip: 电平状态 level (float 域, 1.0 = 2**23) 每采样向目标 slew
    (target-level)/128, 再硬削波到 ±level. init 时 level == target.
    multiplier: t_k = x*c_k/32768, p_0 = t_0, p_k = p_{k-1}*t_k,
    out = sum(p_0..p_7) (native int32 式归一化后的等价形式, 见模块 docstring).
    """

    def __init__(self, clip_level: int):
        # NLD_set_clip_level: 目标电平 = clip_level << 8 (24-bit 域);
        # float 域 (1.0 = 2**23) 即 clip_level / 32768.
        self.target = clip_level / 32768.0
        self.level = self.target  # NLD_init: 内部电平初值 0x200000 = 目标值
        self.clip_flag = 1

    def process(self, x: float) -> float:
        if self.clip_flag:
            self.level += (self.target - self.level) / 128.0
            if x > self.level:
                x = self.level
            elif x < -self.level:
                x = -self.level
        # multiplier_process (Horner 型级联, 见模块 docstring;
        # float 域: t_k = x*c_k/32768, p_k = p_{k-1} * t_k)
        t0 = x * (NLD_POLY[0] / 32768.0)
        p = t0
        out = p
        for k in range(1, 8):
            tk = x * (NLD_POLY[k] / 32768.0)
            p = p * tk
            out += p
        return out


def _round_isqrt(x: int) -> int:
    """向最近整数舍入的整数开方 (compressor_bass 内联开方的等价形式).

    r = floor(sqrt(x)); 若余数 x - r*r > r 则 r += 1.
    已验证: 与 compressor_bass_process.c 里的两个逐位整数开方块逐位一致
    (各 20000 个随机数 + 膝盖区全区间对照, 见模块 docstring)."""
    r = math.isqrt(x)
    if x - r * r > r:
        r += 1
    return r


def _knee_target(block_peak: int) -> int:
    """compressor_bass 的 <0x8001 / >=0x6001 软拐点目标增益 (精确公式).

    x = (bp << 14) // 0x6000; s1 = round_isqrt(x) * 512;
    s2 = round_isqrt(s1); target = (s2 * 0xF00 * (0x18000000 // bp)) >> 17.
    bp 在 [0x6001, 0x8000] 时 target 从 ~0.937 (0x1dff8) 平滑降到 ~0.755."""
    x = (block_peak << 14) // 0x6000
    s1 = _round_isqrt(x) * 0x200
    s2 = _round_isqrt(s1)
    return (s2 * 0xF00 * (0x18000000 // block_peak)) >> 17


class CompressorBass:
    """compressor_bass_process (逐字转写, 增益/峰值状态按 int 保持, 与
    native 的 >>7/>>9/>>5 整数 slew 一致; 乘法在 float 域).

    输出 = in * gain / 131072, gain 初值 0 (compressor_bass_init +0x08=0),
    所以低音从静音开始约 512 采样淡入; 保持目标 0x20000 (1.0).
    """

    __slots__ = ("keep_gain", "gain", "peak_state")

    def __init__(self):
        self.keep_gain = 0x20000
        self.gain = 0
        self.peak_state = 0

    def target_gain(self, block_peak: int) -> int:
        ps = self.peak_state
        if ps < 0x8001:
            if block_peak < 0x6001:
                return self.keep_gain
            return _knee_target(block_peak)
        if ps < 0x10001:
            return 0x11800
        if ps < 0x16001:
            return 0xB800
        return 0x4800

    def process_block(self, block):
        """block: list[float] (原地压缩, 返回 None)."""
        if not block:
            return
        # find_current_max_bass: max|x_int32| >> 8; float 域即 max|x| * 32768
        block_peak = int(max(abs(v) for v in block) * 32768.0)
        # 峰值状态: 上升立即跟随, 下降按 >>5 平滑
        if block_peak <= self.peak_state:
            self.peak_state -= (self.peak_state - block_peak) >> 5
        else:
            self.peak_state = block_peak
        target = self.target_gain(block_peak)
        gain = self.gain
        for i, x in enumerate(block):
            if target < gain:
                gain -= (gain - target) >> 7
            else:
                gain += (target - gain) >> 9
            if gain < 0x20:
                gain = 0
                block[i] = 0.0
            else:
                block[i] = x * gain / 131072.0
        self.gain = gain


# --------------------------------------------------------------------------
# 表加载
# --------------------------------------------------------------------------
def load_vbs_tables(tables_json: Path | None) -> dict:
    if tables_json is None:
        tables_json = Path(__file__).with_name("vbs_tables.json")
    if not tables_json.exists():
        raise FileNotFoundError(
            f"VBS 系数表不存在: {tables_json}\n"
            "它是随本模块一起交付的 vbs_tables.json (从 libvivomusicvafx.so 提取)。")
    return json.loads(tables_json.read_text())


# --------------------------------------------------------------------------
# VBS 效果器
# --------------------------------------------------------------------------
class VirtualBass:
    """超重低音 = mode 2 VBS 虚拟低音 (预设按采样率查表, 见模块 docstring)."""

    def __init__(self, sample_rate: int = 48000,
                 tables_json: Path | None = None):
        if sample_rate not in SR_TYPE:
            raise ValueError(
                f"采样率 {sample_rate} 不支持: VBS 表只覆盖 "
                "44.1k/48k/96k/192k (SampleRateType 0..3)。")
        self.sample_rate = sample_rate
        # mode 2 总增益: 只暴露, process() 内不应用 (见模块 docstring)
        self.total_gain = TOTAL_GAIN_MODE2
        tables = load_vbs_tables(tables_json)
        sr_key = str(sample_rate)
        self.preset = tables["preset_entries"][sr_key]
        # 192k 注意: 预设条目 (clip/nld/origin/high-band/nld_band_param)
        # 与 48k 相同 (native-side.md §4.3: 条目 1/2/3 完全相同, 已逐字节
        # 核对), 但分频表 (lp/hp/nld_lp/allpass, 20 个 int) 在 .so 里
        # sr3 位置全零。这里按全零原样实现: 全零 biquad 输出恒为 0, 故
        # 192k 下 VBS 输出为静音。v0.5.0 已证实 native 无 fallback:
        # virtual_bass_system_set_sample_rate (0x126930) 是
        # param_2*0x14 直乘索引, 无分支; IIR_reinit 原样拷系数——
        # 全零即原生静音 (与图示 EQ 分发器 192k 落到 48k 形成对比)。
        sets = tables["spectral_band_split"]["sets"][sr_key]
        self.tables_all_zero = all(
            c == 0 for k in ("lp", "hp", "nld_lp", "allpass")
            for c in sets[k])
        p = self.preset
        self.clip_level = p["clip_level"]
        self.nld_gain = p["nld_gain"] / Q13
        self.origin_gain = p["origin_gain"] / Q13
        self.high_band_gain = p["high_band_gain"] / Q13
        self.split = [SpectralBandSplit(sets["lp"], sets["hp"]),
                      SpectralBandSplit(sets["lp"], sets["hp"])]
        self.nld = NLD(p["clip_level"])
        # NLD 输出低通 IIR (+0x30): 系数 = 预设的 nld_band_param 前 5 个 int
        # (set_nld_band_param 覆盖了按采样率查到的 NLD-LP 表; 第 6 个 int 不用)
        self.nld_lp = Biquad(p["nld_band_param"][:5])
        # 高带 / 原低带全通 IIR (+0x38/+0x40/+0x48, 同一套系数)
        self.ap_high = [Biquad(sets["allpass"]), Biquad(sets["allpass"])]
        self.ap_low = Biquad(sets["allpass"])
        self.comp = CompressorBass()

    def describe(self) -> dict:
        return dict(param_string="2;2;0;",
                    sample_rate=self.sample_rate,
                    preset=self.preset,
                    total_gain=self.total_gain,
                    total_gain_applied_in_process=False,
                    nld_clip_level_float=self.nld.target,
                    block_frames=BLOCK_FRAMES,
                    tables_all_zero=self.tables_all_zero,
                    tables_all_zero_note=(
                        "192k 时为 True: .so 里 sr3 的分频表全零, "
                        "按全零原样实现, 输出为静音; v0.5.0 已证实 native "
                        "无 fallback (set_sample_rate 直乘索引), 静音即"
                        "原生行为。"
                        if self.tables_all_zero else None))

    def _process_block(self, audio, start: int, end: int, out):
        """处理 [start, end) 一块 (240 帧): 逐采样链路 + 块内 compressor."""
        bass = []
        for n in range(start, end):
            lin = float(audio[n, 0])
            rin = float(audio[n, 1])
            low_l, high_l = self.split[0].process_frame(lin)
            low_r, high_r = self.split[1].process_frame(rin)
            mono = (low_l + low_r) * 0.5
            nld_out = self.nld.process(mono)
            nld_lp = self.nld_lp.process(nld_out)
            ap_low = self.ap_low.process(mono)
            bass.append(ap_low * self.origin_gain + nld_lp * self.nld_gain)
            out[n, 0] = self.ap_high[0].process(high_l) * self.high_band_gain
            out[n, 1] = self.ap_high[1].process(high_r) * self.high_band_gain
        self.comp.process_block(bass)
        for i, n in enumerate(range(start, end)):
            out[n, 0] += bass[i]
            out[n, 1] += bass[i]

    def process(self, audio: np.ndarray) -> np.ndarray:
        """audio: float64 (n, 2), 值域约 [-1, 1]; 返回同 shape 的 float64.
        注意: 不含 mode 2 总增益 0.563 (见 total_gain 属性, 调用方自乘)."""
        if audio.ndim != 2 or audio.shape[1] != 2:
            raise ValueError("输入须为 (n, 2) 立体声 float 数组")
        out = np.empty_like(audio)
        n_frames = audio.shape[0]
        for start in range(0, n_frames, BLOCK_FRAMES):
            self._process_block(audio, start, min(start + BLOCK_FRAMES, n_frames), out)
        return out


# --------------------------------------------------------------------------
# WAV 读写 (与 replica/concert_hall.py 同款, 只用标准库 wave + numpy)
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
    ap = argparse.ArgumentParser(description="vivo 音乐「超重低音」mode 2 VBS 虚拟低音 Python 复现")
    ap.add_argument("input", help="输入 WAV (44.1k/48k/96k/192k, 单声道或立体声)")
    ap.add_argument("output", help="输出 WAV (16-bit 立体声)")
    ap.add_argument("--sr", type=int, default=None, help="采样率 (默认用输入 WAV 的采样率)")
    ap.add_argument("--apply-total-gain", action="store_true",
                    help="乘上 mode 2 总增益 0.563 (默认不乘, 只暴露为 total_gain 属性)")
    args = ap.parse_args(argv)

    sr, audio = read_wav(Path(args.input))
    if args.sr is not None:
        sr = args.sr
    fx = VirtualBass(sample_rate=sr)
    print(json.dumps(fx.describe(), indent=2, ensure_ascii=False))
    out = fx.process(audio)
    if args.apply_total_gain:
        out = out * fx.total_gain
    clipped = write_wav(Path(args.output), sr, out)
    peak = float(np.max(np.abs(out)))
    print(f"in: {args.input} ({sr} Hz, {audio.shape[0]} 帧, "
          f"峰值 {float(np.max(np.abs(audio))):.4f})")
    print(f"out: {args.output} (峰值 {peak:.4f}, "
          f"RMS {float(np.sqrt(np.mean(out ** 2))):.4f}, 削波点数 {clipped})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
