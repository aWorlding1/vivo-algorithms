#!/usr/bin/env python3
"""vivo 音乐「全景环绕」mode 1 (SWS 声场展宽) Python 复现 (float64 转写).

依据 (不要自己编参数, 全部来自反编译报告与 .so):
  - /home/hatch/workspace/rea-music-effects/REPORT.md §3.3/§1.3-1.4
  - /home/hatch/workspace/rea-music-effects/work/native-side.md §5.1/§1.7
  - work/ghidra-out/difference_circuit_{init,process_32}.c,
    crossfeed_network_{init,process_32}.c,
    early_reflector_{init,update,process_32,process_block}.c,
    stereo_widening_system_{init,process}.c, IIR_process_32.c,
    comb_process_24.c, allpass_process.c, audio_delay_process.c,
    dc_remove_process_16.c, comb_init.c, allpass_init.c
  - 系数表: sws_tables.json (从 libvivomusicvafx.so 提取, 见同目录)

链路 (stereo_widening_system_process, 逐采样):
    difference_circuit -> crossfeed_network -> early_reflector

mode 1 写死值 (vivo_hp_effect_update_parameter, case 1):
    dc side gain 0x1000, cfn gain 0x1000, er dry 0x1a00, wet 0x600,
    roomsize 0x1c00, damp 0x1000; 总增益 0x1430/8192 = 0.635 (compressor
    volume, 见下: process() 内不应用, 只作为 total_gain 属性暴露).

difference_circuit (11 个 IIR, Q28 系数):
    L 经 IIR[0..2] (3 级全通) -> Lf; R 经 IIR[3..5] -> Rf;
    mid = Lf+Rf 经 IIR[10] (141 Hz 低通) 与 IIR[9] (微分型) 混合,
    mid_term = (mid + IIR9(mid)/4 + IIR10(mid)) / 2;
    diff = Lf-Rf 经 IIR[7] (141 Hz 低通) 与 IIR[8] (5.7 kHz 高通),
    side = (1.5*IIR7(diff) + 0.5*diff + IIR8(diff)) * side_gain/8192;
    out_L = side + Lf/4 + mid_term; out_R = -side + Rf/4 + mid_term.
    IIR[6] (微分型) 在 init 里创建, 但 process_32 不用它 (见 sws_tables.json
    的注释; 可能 _16/process_block 版用它, 未反编译).

crossfeed_network:
    直通: 左右各经 1 个全通 (~490 Hz 极点);
    交叉: 对侧信号经 95->23 样本延迟 (见下) -> 1068 Hz 低通 -> x cfn_gain/8192
          混回本侧; 本侧信号另经 1068 Hz 高通 -> x cfn_gain/32768 加回本侧.
    out_L = AP(L) + LP(delay(R))*g/8192 + HP(L)*g/32768 (R 对称).

    延迟注意: crossfeed_network_init 用 95 样本, 但 vafx_hp_effect_init 在
    init 后立即调 vivo_hp_effect_set_sample_rate, 而
    crossfeed_network_set_sample_rate (已反汇编, 0xfa84) 把延迟改成查表值
    [23, 23, 47, 95] (Ghidra 0x12e760, 按 SampleRateType), 即 44.1k/48k 下
    有效延迟是 23 样本 (~0.5 ms), 不是 95. 本实现用查表值 (设备实际行为),
    init 默认 95 只记录在 sws_tables.json 里.

early_reflector (与混响同一组 feedback/damp 映射公式):
    输入 x/4 -> 212 Hz 高通 IIR -> 左右各 4 路低通反馈 comb (延迟 L
    1109/1399/1489/1777, R 1151/1423/1523/1801) 并联求和 -> 2 路 allpass
    串联 (L 241/337, R 269/367, g=0.5);
    out = in*dry/8192 + wet_sum*wet/8192, 再过 dc_remove (一阶高通).
    feedback = roomsize*0x91d>>13 + 0x1693 (roomsize 0x1c00 -> 7820, ~0.955);
    damp_scaled = damp*0xce5>>13 (damp 0x1000 -> 1650, ~0.201).

定点约定: Q13 (8192 = 1.0) 用于增益/反馈/阻尼; Q28 (2**28 = 1.0) 用于
biquad 系数. 本脚本全部用 float64 转写, 只在 WAV 读写时做 int16 转换
(见 replica/concert_hall.py 的同款约定).

用法:
  python3 sws.py input.wav output.wav [--sr 48000]
  (支持 44.1 kHz / 48 kHz / 96 kHz / 192 kHz 立体声/单声道 WAV;
  96 kHz 用 .so 里的 96k 系数表, crossfeed 延迟查表 47 样本;
  192 kHz 的 IIR 系数表在 .so 里全零, 按全零原样实现, 输出为
  静音——v0.5.0 已证实这是原生行为 (set_sample_rate 直乘索引,
  无 fallback), 见 __init__ 注释.)
"""
import argparse
import json
import sys
import wave
from pathlib import Path

import numpy as np

Q13 = 8192.0
Q28 = 268435456.0

# --- mode 1 写死值 (native-side.md §1.3 / update_parameter case 1) -------------
MODE1 = dict(dc_side_gain=0x1000, cfn_gain=0x1000, er_dry_gain=0x1A00,
             er_wet_gain=0x600, er_roomsize=0x1C00, er_damp=0x1000)
# mode 1 总增益 (compressor volume): 0x1430 / 8192 = 0.635.
# 注意: 它是链路末级 compressor 的音量, 不属于 SWS 本体; process() 不应用它,
# 只作为 total_gain 属性暴露, 由调用方决定是否乘上去 (与 concert_hall.py
# 的 --no-total-gain 思路一致, 但这里默认不乘).
TOTAL_GAIN_MODE1 = 0x1430 / Q13

# 采样率 -> SampleRateType (vivo_hp_effect_set_sample_rate):
# 44100->0, 48000->1, 96000->2, 192000->3 (native-side.md §1.2)。
# 只影响查表索引, 不改变延迟采样数 (comb/allpass 延迟写死)。
SR_TYPE = {44100: 0, 48000: 1, 96000: 2, 192000: 3}

# dc_remove 系数: 0x3fbe76c / 2**26 (与 concert_hall.py 相同)
DC_R = 0x3FBE76C / 2 ** 26


# --------------------------------------------------------------------------
# DSP 元件 (逐字转写自 work/ghidra-out/*.c; 与 concert_hall.py 同款)
# --------------------------------------------------------------------------
class Biquad:
    """IIR_process_32 的 float64 转写 (直接 I 型, Q28 系数, a 以取反形式存储).

    y = (b0*x + b1*x1 + b2*x2 + a1s*y1 + a2s*y2) / 2**28
    (native 另有输入饱和到 ±0x40000000 再 <<5、输出 >>5 的定点缩放,
    在 float 域里正好约掉, 只剩上式; lVar5 == -1 时输出 0 的特殊分支
    是定点下溢处理, float 里无对应物, 忽略.)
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


class LowpassComb:
    """低通反馈 comb (comb_process_24; 与 concert_hall.py 的 LowpassComb 相同).

    tap = buf[idx];  z = damp*z + (1-damp)*tap;  buf[idx] = in + feedback*z
    (native 的 buf 以 x32 尺度存, 返回 tap>>5; 归一化后与上式等价.)
    """

    __slots__ = ("buf", "idx", "delay", "feedback", "damp", "damp1", "z")

    def __init__(self, delay: int, feedback: float, damp: float):
        self.buf = [0.0] * delay
        self.idx = 0
        self.delay = delay
        self.feedback = feedback
        self.damp = damp
        self.damp1 = 1.0 - damp
        self.z = 0.0

    def process(self, x: float) -> float:
        buf = self.buf
        i = self.idx
        tap = buf[i]
        z = self.damp * self.z + self.damp1 * tap
        self.z = z
        buf[i] = x + self.feedback * z
        i += 1
        if i >= self.delay:
            i = 0
        self.idx = i
        return tap


class Allpass:
    """Schroeder allpass (allpass_process.c; 与 concert_hall.py 相同).

    y = buf[idx] + g*x ;  buf[idx] = x - g*y ;  g = 0x1000/8192 = 0.5
    """

    __slots__ = ("buf", "idx", "delay", "g")

    def __init__(self, delay: int, g: float = 0.5):
        self.buf = [0.0] * delay
        self.idx = 0
        self.delay = delay
        self.g = g

    def process(self, x: float) -> float:
        buf = self.buf
        i = self.idx
        y = buf[i] + self.g * x
        buf[i] = x - self.g * y
        i += 1
        if i >= self.delay:
            i = 0
        self.idx = i
        return y


class DCBlocker:
    """直流阻断 (dc_remove_process_16.c; 与 concert_hall.py 相同).

    y[n] = R * (y[n-1] + x[n] - x[n-1]),  R = 0x3fbe76c / 2**26
    (early_reflector 用的是 dc_remove_process_24, 未反编译, 但 _16 版的
    递推式与之一致, float 域里是同一式子.)
    """

    __slots__ = ("x_prev", "y_prev", "r")

    def __init__(self, r: float = DC_R):
        self.x_prev = 0.0
        self.y_prev = 0.0
        self.r = r

    def process(self, x: float) -> float:
        y = self.r * (self.y_prev + x - self.x_prev)
        self.x_prev = x
        self.y_prev = y
        return y


class DelayLine:
    """audio_delay_process: 固定长度环形延迟 (crossfeed 用, 长度按采样率查表)."""

    __slots__ = ("buf", "idx", "delay")

    def __init__(self, delay: int):
        self.buf = [0.0] * delay
        self.idx = 0
        self.delay = delay

    def process(self, x: float) -> float:
        buf = self.buf
        i = self.idx
        y = buf[i]
        buf[i] = x
        i += 1
        if i >= self.delay:
            i = 0
        self.idx = i
        return y


# --------------------------------------------------------------------------
# 三个子模块
# --------------------------------------------------------------------------
class DifferenceCircuit:
    """difference_circuit_process_32 (11 个 IIR, 见模块 docstring 与
    sws_tables.json 的 iir_roles; IIR[6] 按 init 创建但 process_32 不用)."""

    def __init__(self, coef_sets, side_gain: int):
        self.iir = [Biquad(c) for c in coef_sets]
        self.side_gain = side_gain / Q13

    def process_frame(self, lin: float, rin: float):
        lf = lin
        for i in (0, 1, 2):
            lf = self.iir[i].process(lf)
        rf = rin
        for i in (3, 4, 5):
            rf = self.iir[i].process(rf)
        mid = lf + rf
        mid_lp = self.iir[10].process(mid)
        mid_d = self.iir[9].process(mid)
        mid_term = (mid + mid_d * 0.25 + mid_lp) * 0.5
        diff = lf - rf
        diff_lp = self.iir[7].process(diff)
        diff_hp = self.iir[8].process(diff)
        side = (1.5 * diff_lp + 0.5 * diff + diff_hp) * self.side_gain
        out_l = side + lf * 0.25 + mid_term
        out_r = -side + rf * 0.25 + mid_term
        return out_l, out_r


class CrossfeedNetwork:
    """crossfeed_network_process_32.

    out_L = AP(L) + LP(delay(R))*g/8192 + HP(L)*g/32768 (R 对称);
    g = cfn_gain (mode 1 为 0x1000, 即交叉 0.5、本侧高通 0.125).
    """

    def __init__(self, coef, delay_samples: int, gain: int):
        self.ap = [Biquad(coef["allpass"]), Biquad(coef["allpass"])]
        self.lp = [Biquad(coef["lp"]), Biquad(coef["lp"])]
        self.hp = [Biquad(coef["hp"]), Biquad(coef["hp"])]
        self.delay = [DelayLine(delay_samples), DelayLine(delay_samples)]
        self.gain = gain / Q13
        self.delay_samples = delay_samples

    def process_frame(self, lin: float, rin: float):
        ap_l = self.ap[0].process(lin)
        ap_r = self.ap[1].process(rin)
        hp_l = self.hp[0].process(lin)
        hp_r = self.hp[1].process(rin)
        dl = self.delay[0].process(lin)
        dr = self.delay[1].process(rin)
        lp_dl = self.lp[0].process(dl)
        lp_dr = self.lp[1].process(dr)
        g = self.gain
        out_l = ap_l + lp_dr * g + hp_l * (g * 0.25)
        out_r = ap_r + lp_dl * g + hp_r * (g * 0.25)
        return out_l, out_r


class EarlyReflector:
    """early_reflector_process_32.

    in/4 -> 212 Hz 高通 -> 左右各 4 路 comb 并联 -> 2 路 allpass 串联;
    out = in*dry/8192 + wet*wet_gain/8192, 再过 dc_remove.
    feedback/damp 用与混响同一组映射公式 (early_reflector_update).
    """

    def __init__(self, hp_coef, comb_delays, dry_gain: int, wet_gain: int,
                 roomsize: int, damp: int):
        # 映射公式 (与 reverb_setroomsize / reverb_setdamp 相同, 按 Q13 整数
        # 运算再转 float, 与 REPORT §2.4 的换算一致)
        self.feedback = ((roomsize * 0x91D >> 13) + 0x1693) / Q13
        self.damp = ((damp * 0xCE5) >> 13) / Q13
        self.hp = [Biquad(hp_coef), Biquad(hp_coef)]
        self.combs = [
            [LowpassComb(d, self.feedback, self.damp) for d in comb_delays[ch]]
            for ch in (0, 1)
        ]
        # allpass 延迟: L 241 -> 337, R 269 -> 367 (early_reflector_init)
        self.allpasses = [
            [Allpass(241), Allpass(337)],
            [Allpass(269), Allpass(367)],
        ]
        self.dry = dry_gain / Q13
        self.wet = wet_gain / Q13
        self.dc = [DCBlocker(), DCBlocker()]

    def derived(self) -> dict:
        return dict(feedback=self.feedback, damp=self.damp,
                    dry=self.dry, wet=self.wet)

    def process_frame(self, lin: float, rin: float):
        wet = [0.0, 0.0]
        for ch, x in ((0, lin), (1, rin)):
            s = self.hp[ch].process(x * 0.25)
            tot = 0.0
            for c in self.combs[ch]:
                tot += c.process(s)
            for a in self.allpasses[ch]:
                tot = a.process(tot)
            wet[ch] = tot
        out_l = lin * self.dry + wet[0] * self.wet
        out_r = rin * self.dry + wet[1] * self.wet
        out_l = self.dc[0].process(out_l)
        out_r = self.dc[1].process(out_r)
        return out_l, out_r


# --------------------------------------------------------------------------
# 表加载
# --------------------------------------------------------------------------
def load_sws_tables(tables_json: Path | None) -> dict:
    if tables_json is None:
        tables_json = Path(__file__).with_name("sws_tables.json")
    if not tables_json.exists():
        raise FileNotFoundError(
            f"SWS 系数表不存在: {tables_json}\n"
            "它是随本模块一起交付的 sws_tables.json (从 libvivomusicvafx.so 提取)。")
    return json.loads(tables_json.read_text())


# --------------------------------------------------------------------------
# SWS 效果器
# --------------------------------------------------------------------------
class StereoWidening:
    """全景环绕 = mode 1 SWS 声场展宽 (参数全部写死, 见 MODE1)."""

    def __init__(self, sample_rate: int = 48000,
                 tables_json: Path | None = None):
        if sample_rate not in SR_TYPE:
            raise ValueError(
                f"采样率 {sample_rate} 不支持: SWS 表只覆盖 "
                "44.1k/48k/96k/192k (SampleRateType 0..3)。")
        self.sample_rate = sample_rate
        self.params = dict(MODE1)
        # mode 1 总增益: 只暴露, process() 内不应用 (见模块 docstring)
        self.total_gain = TOTAL_GAIN_MODE1
        tables = load_sws_tables(tables_json)
        sr_key = str(sample_rate)
        dc_sets = tables["difference_circuit"]["sets"][sr_key]
        # 192k 注意: .so 里 sr3 的全部 IIR 系数表全零
        # (difference 11 张、crossfeed 3 张、early-reflector 1 张,
        # 共 75 个 int 全为 0, 见 sws_tables.json; 已逐字节核对)。
        # 这里按全零原样实现: 全零 biquad 输出恒为 0, 故 192k 下 SWS
        # 输出为静音。v0.5.0 已证实 native 无 fallback:
        # vivo_hp_effect_set_sample_rate (0x1271b4) 把 192000 映成
        # SampleRateType 3 不钳制; stereo_widening_system_set_sample_rate
        # (0x124a80) 原样转发; difference_circuit (0x1102e8) /
        # crossfeed_network (0xfa84) / early_reflector (0x11186c) 的
        # set_sample_rate 都是 param_2*0x14 直乘索引, 无分支;
        # IIR_reinit (0x11aab0) 原样拷 5 个 int——全零系数即原生静音。
        # 与图示 EQ 分发器 (0x113694, 192k 显式落到 48k) 形成对比。
        self.tables_all_zero = all(
            c == 0 for coef in dc_sets for c in coef)
        self.dc = DifferenceCircuit(dc_sets, MODE1["dc_side_gain"])
        cfn = tables["crossfeed_network"]
        delay = cfn["delay_samples_by_sr"][sr_key]
        self.cfn = CrossfeedNetwork(cfn["sets"][sr_key], delay,
                                    MODE1["cfn_gain"])
        er = tables["early_reflector"]
        comb_delays = [er["comb_delays"]["L"], er["comb_delays"]["R"]]
        self.er = EarlyReflector(er["sets"][sr_key], comb_delays,
                                 MODE1["er_dry_gain"], MODE1["er_wet_gain"],
                                 MODE1["er_roomsize"], MODE1["er_damp"])

    def describe(self) -> dict:
        return dict(param_string="1;1;0;",
                    sample_rate=self.sample_rate,
                    mode1_params=self.params,
                    total_gain=self.total_gain,
                    total_gain_applied_in_process=False,
                    crossfeed_delay_samples=self.cfn.delay_samples,
                    tables_all_zero=self.tables_all_zero,
                    tables_all_zero_note=(
                        "192k 时为 True: .so 里 sr3 的 IIR 系数表全零, "
                        "按全零原样实现, 输出为静音; v0.5.0 已证实 native "
                        "无 fallback (set_sample_rate 直乘索引, 见 __init__ "
                        "注释), 静音即原生行为。"
                        if self.tables_all_zero else None),
                    crossfeed_delay_note=(
                        "init 默认 95 样本, 但 vafx_hp_effect_init 调 "
                        "set_sample_rate 后按表取延迟: 44.1k/48k 为 23 样本, "
                        "96k 为 47 样本, 192k 为 95 样本; 本实现用查表值"),
                    early_reflector_derived=self.er.derived())

    def process(self, audio: np.ndarray) -> np.ndarray:
        """audio: float64 (n, 2), 值域约 [-1, 1]; 返回同 shape 的 float64.
        注意: 不含 mode 1 总增益 0.635 (见 total_gain 属性, 调用方自乘)."""
        if audio.ndim != 2 or audio.shape[1] != 2:
            raise ValueError("输入须为 (n, 2) 立体声 float 数组")
        out = np.empty_like(audio)
        dc, cfn, er = self.dc, self.cfn, self.er
        for n in range(audio.shape[0]):
            l, r = dc.process_frame(float(audio[n, 0]), float(audio[n, 1]))
            l, r = cfn.process_frame(l, r)
            l, r = er.process_frame(l, r)
            out[n, 0] = l
            out[n, 1] = r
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
    ap = argparse.ArgumentParser(description="vivo 音乐「全景环绕」mode 1 SWS 声场展宽 Python 复现")
    ap.add_argument("input", help="输入 WAV (44.1k/48k/96k/192k, 单声道或立体声)")
    ap.add_argument("output", help="输出 WAV (16-bit 立体声)")
    ap.add_argument("--sr", type=int, default=None, help="采样率 (默认用输入 WAV 的采样率)")
    ap.add_argument("--apply-total-gain", action="store_true",
                    help="乘上 mode 1 总增益 0.635 (默认不乘, 只暴露为 total_gain 属性)")
    args = ap.parse_args(argv)

    sr, audio = read_wav(Path(args.input))
    if args.sr is not None:
        sr = args.sr
    fx = StereoWidening(sample_rate=sr)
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
