#!/usr/bin/env python3
"""vivo 音乐 mode 4 混响: 全部 6 个本地预设 (KTV / 演唱会 / 浴室 / 音乐厅 / 健身房 / 图书馆).

依据 (不要自己编参数, 全部来自反编译报告):
  - /home/hatch/workspace/rea-music-effects/REPORT.md §2.2/§2.4/§4
    (6 个预设的 6 个数, Dex 侧 audioeffect/f <clinit> 本地混响串)
  - work/native-side.md §2 (Freeverb 结构、延迟表、参数映射公式)
  - work/ghidra-out/reverb_process_stereo_24.c / allpass_process.c /
    comb_process_24 (结构转写, 见下)

DSP 元件 (LowpassComb / Allpass / DCBlocker / Reverb) 是从
../replica/concert_hall.py 逐字复制的 (音乐厅已完成, 这里只复用, 不重新推导):
  - allpass 按 Ghidra 原文: y = buf[idx] + g*x ; buf[idx] = x - g*y , g = 0.5
    (分报告 §2.3 写的 y = -g*x + buf 是符号相反的等价写法, 见 replica/README.md)
  - dc_remove 系数: R = 0x3FBE76C / 2**26 = 0.996
    (分报告写的 0.99293 是算错了, 按字面常量算是 0.996)
  - 混响映射 (Q13 整数运算再转 float):
    feedback = roomsize*0x91d>>13 + 0x1693
    damp_scaled = damp*0xce5>>13 ; wet_scaled = wet*3 ; dry_scaled = dry*2
    wet_L = wet_scaled*(width/2+0x1000)>>13
    wet_R = wet_scaled*(0x2000-width/2)>>13
    输入预增益 in*gain>>13

链路 (mode 4, 按 vivo_hp_effect_core_process 的顺序):
  [可选] 参量 EQ 预设叠加 -- 仅 acdb[1] 在 1..22 时, 在混响之前串联
  混响本体 -> 压缩器 (volume 0x1980, dynamics.py, v0.2.0 起实现)
  -> 平滑音量 (启动淡入, v0.2.0 起实现)。
  ReverbEffect 单独用时 total_gain=True 仍是旧做法 (process() 内乘
  0.797 标量); vivo_effects.py 与本文件 main() 默认走动态段
  (total_gain=False 构建 + apply_dynamics), --no-dynamics 回到标量。

定点约定: Q13 (8192 = 1.0) 用于增益/反馈/阻尼. 本脚本全部用 float64 转写,
只在 WAV 读写时做 int16 转换.

用法:
  python3 reverb_presets.py input.wav output.wav [--preset concert_hall]
  python3 reverb_presets.py input.wav output.wav --preset ktv
  python3 reverb_presets.py input.wav output.wav --params 4096,4096,2730,0,8192,127
  python3 reverb_presets.py input.wav output.wav --acdb1 3 --vafx-so libvivomusicvafx.so

只支持 44.1 kHz / 48 kHz / 96 kHz / 192 kHz 立体声 WAV。
混响本体的延迟是写死的采样数, 不随采样率变 (native-side.md §2.2),
所以采样率越高, 同样的延迟对应的时间越短, RT60 会变短, 实测见
verify_96k.py。acdb[1] 叠加: 96k/192k 的预设块全零, 但 native 不是
bypass——update_parameter (0x1273f0) 仍启用 PEQ 并拷入 gain 0, 输出
静音 (v0.5.0 已证实, 见 eq.peq_overlay 的注释)。
"""
import argparse
import json
import sys
import wave
from pathlib import Path

import numpy as np

import eq as eq_mod

Q13 = 8192.0

# --- 6 个本地混响预设 (REPORT.md §2.4, Dex audioeffect/f <clinit>) -----------
# 顺序: roomsize, damp, wet, dry, width, gain. type 为 Dex 侧的音效类型号.
REVERB_PRESETS = {
    "ktv": dict(
        name_zh="KTV", name_en="KTV", type=4,
        params=(5447, 4523, 1242, 4551, 6702, 1536),
        param_string="4;4;0;5447,4523,1242,4551,6702,1536,"),
    "concert": dict(
        name_zh="演唱会", name_en="Concert", type=5,
        params=(6564, 8192, 1352, 5120, 8192, 468),
        param_string="5;4;0;6564,8192,1352,5120,8192,468,"),
    "bathroom": dict(
        name_zh="浴室", name_en="Bathroom", type=6,
        params=(971, 8192, 2027, 3758, 2829, 1858),
        param_string="6;4;0;971,8192,2027,3758,2829,1858,"),
    "concert_hall": dict(
        name_zh="音乐厅", name_en="ConcertHall", type=7,
        params=(6785, 5254, 1435, 4702, 6771, 1024),
        param_string="7;4;0;6785,5254,1435,4702,6771,1024,"),
    "gym": dict(
        name_zh="健身房", name_en="Gym", type=8,
        params=(2365, 7685, 1731, 4349, 6756, 1731),
        param_string="8;4;0;2365,7685,1731,4349,6756,1731,"),
    "library": dict(
        name_zh="图书馆", name_en="Library", type=9,
        params=(3294, 7052, 1140, 5152, 8192, 704),
        param_string="9;4;0;3294,7052,1140,5152,8192,704,"),
    # 录音棚 (type 300, 服务端 list.do 响应 2026-11-29:
    #   params "593,552,400,4813,7764,1669,"、type=1 -> mode 4 混响。
    #   roomsize 593 是 7 个混响预设里最小的, feedback 最低。)
    "studio": dict(
        name_zh="录音棚", name_en="Recording studio", type=300,
        params=(593, 552, 400, 4813, 7764, 1669),
        param_string="300;4;0;593,552,400,4813,7764,1669,"),
    # 混响 init 默认值 (native-side.md §2.4), 仅作对照, 不是某个音效的预设.
    "default": dict(
        name_zh="默认值", name_en="default", type=None,
        params=(4096, 4096, 2730, 0, 8192, 127),
        param_string=None),
}
_PRESET_ALIASES = {
    "KTV": "ktv", "ktv": "ktv",
    "演唱会": "concert", "Concert": "concert", "concert": "concert",
    "浴室": "bathroom", "Bathroom": "bathroom", "bathroom": "bathroom",
    "音乐厅": "concert_hall", "ConcertHall": "concert_hall",
    "Concert hall": "concert_hall", "concert_hall": "concert_hall",
    "健身房": "gym", "Gym": "gym", "gym": "gym",
    "图书馆": "library", "Library": "library", "library": "library",
    "录音棚": "studio", "Recording studio": "studio", "studio": "studio",
    "default": "default",
}

# --- 延迟表, 写死的采样数, 不随采样率变 (native-side.md §2.2) -----------------
COMB_DELAYS = {
    0: [1115, 1399, 1481, 1777, 1979, 2069, 2269, 2557],  # L
    1: [1151, 1423, 1523, 1801, 1999, 2099, 2293, 2581],  # R
}
ALLPASS_DELAYS = {
    0: [619, 523, 337, 241],  # L
    1: [643, 547, 367, 269],  # R
}
ALLPASS_G = 0.5  # Q13 0x1000

# dc_remove 系数: 0x3fbe76c / 2**26 = 0.996 (见 replica/README.md 转写对照)
DC_R = 0x3FBE76C / 2 ** 26

# mode 4 总增益 (compressor volume): 0x1980 / 8192
TOTAL_GAIN_MODE4 = 0x1980 / Q13


# --------------------------------------------------------------------------
# DSP 元件 (逐字复制自 ../replica/concert_hall.py, 见本文件头)
# --------------------------------------------------------------------------
class LowpassComb:
    """低通反馈 comb (comb_process_16/24).

    tap = buf[idx]                       (返回的输出就是这个抽头)
    z   = damp*z + (1-damp)*tap          (一阶低通在反馈环内)
    buf[idx] = in + feedback*z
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
    """Schroeder allpass (allpass_process.c, 按 Ghidra 原文的符号).

    y = buf[idx] + g*x ;  buf[idx] = x - g*y ;  g = 0.5
    """

    __slots__ = ("buf", "idx", "delay", "g")

    def __init__(self, delay: int, g: float = ALLPASS_G):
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
    """直流阻断 (dc_remove_process_16.c 转写).

    y[n] = R * (y[n-1] + x[n] - x[n-1]),  R = 0x3fbe76c / 2**26 = 0.996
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


class Reverb:
    """Freeverb 式混响 (reverb_process_stereo_24.c 转写)."""

    def __init__(self, params):
        if isinstance(params, dict):
            roomsize = params["roomsize"]
            damp = params["damp"]
            wet = params["wet"]
            dry = params["dry"]
            width = params["width"]
            gain = params["gain"]
        else:  # 6 元组 (roomsize, damp, wet, dry, width, gain)
            roomsize, damp, wet, dry, width, gain = params
        # 参数映射 (native-side.md §2.4, 全部按 Q13 整数运算再转 float,
        # 与 REPORT §2.4 的换算表逐项对过)
        self.feedback = ((roomsize * 0x91D >> 13) + 0x1693) / Q13
        damp_scaled = (damp * 0xCE5) >> 13
        self.damp = damp_scaled / Q13
        wet_scaled = wet * 3
        self.wet_l = (wet_scaled * (width // 2 + 0x1000) >> 13) / Q13
        self.wet_r = (wet_scaled * (0x2000 - width // 2) >> 13) / Q13
        self.dry = (dry * 2) / Q13
        self.gain = gain / Q13
        self.combs = [
            [LowpassComb(d, self.feedback, self.damp) for d in COMB_DELAYS[ch]]
            for ch in (0, 1)
        ]
        self.allpasses = [
            [Allpass(d) for d in ALLPASS_DELAYS[ch]]
            for ch in (0, 1)
        ]
        self.dc = [DCBlocker(), DCBlocker()]

    def derived(self) -> dict:
        return dict(feedback=self.feedback, damp=self.damp,
                    wet_l=self.wet_l, wet_r=self.wet_r,
                    dry=self.dry, gain=self.gain)

    def process_frame(self, lin: float, rin: float):
        # 输入预增益 (in * gain >> 13)
        il = lin * self.gain
        ir = rin * self.gain
        wet = [0.0, 0.0]
        for ch, x in ((0, il), (1, ir)):
            s = 0.0
            for c in self.combs[ch]:
                s += c.process(x)
            for a in self.allpasses[ch]:
                s = a.process(s)
            wet[ch] = s
        # 混合 (out = (wet*wetGain + dry*in + 对侧 wet*wetGain) >> 13,
        # 左右交叉混入对侧湿声, 即 width 立体声扩展)
        out_l = wet[0] * self.wet_l + lin * self.dry + wet[1] * self.wet_r
        out_r = wet[1] * self.wet_l + rin * self.dry + wet[0] * self.wet_r
        out_l = self.dc[0].process(out_l)
        out_r = self.dc[1].process(out_r)
        return out_l, out_r


# --------------------------------------------------------------------------
# 预设效果器
# --------------------------------------------------------------------------
def resolve_preset(name: str) -> str:
    """把预设名 (英文 key / 中文名 / 别名) 归一化为 REVERB_PRESETS 的 key."""
    if name in REVERB_PRESETS:
        return name
    if name in _PRESET_ALIASES:
        return _PRESET_ALIASES[name]
    raise ValueError(f"未知混响预设 {name!r}, 可选: {sorted(REVERB_PRESETS)}")


def _load_peq(acdb1: int, sample_rate: int, peq_json, vafx_so):
    """acdb[1] 叠加用的参量 EQ: 复用本目录 eq.py 的加载逻辑。

    只在 acdb1 != 0 时调用。96k/192k 的预设块全零时返回 gain 0 /
    0 段的 ParamEQPreset, 其 process_frame 乘 0 即静音——native 正是
    这样 (update_parameter 0x1273f0 启用 PEQ 并拷入 gain 0, 无
    fallback; 见 eq.peq_overlay), 不是 bypass, 也不用 48k 表冒充。
    --vafx-so 路径需要 replica 的 extract_peq, 本副本不带, 给明错。
    """
    if vafx_so is not None:
        raise RuntimeError(
            "--vafx-so 需要 replica/extract_peq.py, 本副本不带该文件; "
            "请用本地 peq_presets.json (默认) 或 --peq-json 指定。")
    peq, info = eq_mod.peq_overlay(
        acdb1, sample_rate,
        Path(peq_json) if peq_json else None)
    return peq, info


class ReverbEffect:
    """mode 4 混响效果器: 任一本地预设 (+ 可选的 acdb[1] 参量 EQ 预设叠加).

    acdb1 默认为 0, 即纯 mode 4 混响. 各预设实际的 acdb[1] 由系统侧
    com.vivo.audiofx 填写, 本 APK 内无从得知 (见 REPORT §2.1);
    acdb1 在 1..22 时在混响之前串联一份参量 EQ 预设 (native 侧的叠加路径).
    """

    def __init__(self, preset_name: str = "concert_hall", sample_rate: int = 48000,
                 acdb1: int = 0, total_gain: bool = True,
                 peq_json: Path | None = None, vafx_so: Path | None = None):
        if sample_rate not in (44100, 48000, 96000, 192000):
            raise ValueError(
                f"采样率 {sample_rate} 不支持: 混响只支持 "
                "44.1k/48k/96k/192k (延迟是写死的采样数, 不随采样率变)。")
        self.preset_key = resolve_preset(preset_name)
        self.preset = REVERB_PRESETS[self.preset_key]
        self.sample_rate = sample_rate
        self.acdb1 = acdb1
        # mode 4 总增益 (compressor volume) 0x1980/8192 = 0.797, 以属性暴露
        self.total_gain = TOTAL_GAIN_MODE4 if total_gain else 1.0
        self.params = dict(zip(
            ("roomsize", "damp", "wet", "dry", "width", "gain"),
            self.preset["params"]))
        self.peq = None
        self.peq_info = None
        if acdb1 != 0:
            if not 1 <= acdb1 <= 22:
                raise ValueError(f"acdb[1] 预设号须在 1..22, 得到 {acdb1}")
            self.peq, self.peq_info = _load_peq(
                acdb1, sample_rate, peq_json, vafx_so)
        self.reverb = Reverb(self.params)

    def describe(self) -> dict:
        d = dict(preset=self.preset_key,
                 name_zh=self.preset["name_zh"], name_en=self.preset["name_en"],
                 type=self.preset["type"],
                 param_string=self.preset["param_string"],
                 sample_rate=self.sample_rate, acdb1=self.acdb1,
                 params=self.params, derived=self.reverb.derived(),
                 total_gain=self.total_gain)
        if self.peq_info is not None:
            d["peq_overlay"] = self.peq_info
        if self.peq is not None:
            d["peq_segments"] = [len(s) for s in self.peq.segs]
        return d

    def process(self, audio: np.ndarray) -> np.ndarray:
        """audio: float64 (n, 2), 值域约 [-1, 1]; 返回同 shape 的 float64."""
        if audio.ndim != 2 or audio.shape[1] != 2:
            raise ValueError("输入须为 (n, 2) 立体声 float 数组")
        out = np.empty_like(audio)
        peq = self.peq
        rev = self.reverb
        tg = self.total_gain
        for n in range(audio.shape[0]):
            l = float(audio[n, 0])
            r = float(audio[n, 1])
            if peq is not None:
                l, r = peq.process_frame(l, r)
            l, r = rev.process_frame(l, r)
            out[n, 0] = l * tg
            out[n, 1] = r * tg
        return out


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


def parse_params(text: str) -> dict:
    vals = [int(v) for v in text.split(",")]
    if len(vals) != 6:
        raise ValueError("--params 需要 6 个整数: roomsize,damp,wet,dry,width,gain")
    return dict(zip(("roomsize", "damp", "wet", "dry", "width", "gain"), vals))


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="vivo 音乐 mode 4 混响 (6 个本地预设)")
    ap.add_argument("input", help="输入 WAV (44.1k/48k/96k/192k, 单声道或立体声)")
    ap.add_argument("output", help="输出 WAV (16-bit 立体声)")
    ap.add_argument("--preset", default="concert_hall",
                    help="预设: ktv/concert/bathroom/concert_hall/gym/library/default, "
                         "也接受中文名 (默认 concert_hall)")
    ap.add_argument("--acdb1", type=int, default=0,
                    help="是否叠加参量 EQ 预设 (0=不叠加, 纯 mode 4 混响, 默认; 1..22=叠加该预设)")
    ap.add_argument("--params", default=None,
                    help="自定义 6 个混响数, 覆盖 --preset: roomsize,damp,wet,dry,width,gain")
    ap.add_argument("--no-total-gain", action="store_true",
                    help="关掉 mode 4 总增益 0.797 (只留混响本体; 动态段也一并关掉)")
    ap.add_argument("--no-dynamics", action="store_true",
                    help="关掉压缩器 + 平滑音量, 改乘总增益标量 0.797 (v0.1.0 做法, 供对照)")
    ap.add_argument("--no-smooth", action="store_true",
                    help="关掉平滑音量 (只留压缩器; 启动淡入消失, 供对照)")
    ap.add_argument("--peq-json", default=None, help="参量 EQ 预设表 JSON (默认本目录 peq_presets.json)")
    ap.add_argument("--vafx-so", default=None, help="从 libvivomusicvafx.so 直接读预设表")
    args = ap.parse_args(argv)

    use_dynamics = not args.no_total_gain and not args.no_dynamics
    # 先读 WAV 再建效果器: acdb[1] 叠加的预设块按输入采样率选
    # (96k 输入若先按默认 48k 建, 会错用 48k 预设块)。
    sr, audio = read_wav(Path(args.input))
    if sr not in (44100, 48000, 96000, 192000):
        raise ValueError(f"采样率 {sr} 不支持, 只支持 44.1k/48k/96k/192k")
    # 动态段开时总增益不在 process() 内乘, 而是作为压缩器的 volume
    # (0x1980) 由 apply_dynamics 应用, 与 vivo_effects.py 的做法一致;
    # 动态段关时恢复 v0.1.0 的做法 (process() 内乘标量)。
    fx = ReverbEffect(preset_name=args.preset, sample_rate=sr,
                      acdb1=args.acdb1,
                      total_gain=(not use_dynamics and not args.no_total_gain),
                      peq_json=Path(args.peq_json) if args.peq_json else None,
                      vafx_so=Path(args.vafx_so) if args.vafx_so else None)
    if args.params:
        # 自定义参数时仍用同一 Reverb 本体, 只换 6 个数
        fx.params = parse_params(args.params)
        fx.reverb = Reverb(fx.params)
    print(json.dumps(fx.describe(), indent=2, ensure_ascii=False))
    out = fx.process(audio)
    if use_dynamics:
        # v0.2.0: 混响本体之后过压缩器 (volume 0x1980) + 平滑音量,
        # 与 vivo_hp_effect_core_process 的顺序一致。
        from dynamics import apply_dynamics
        out = apply_dynamics(out, volume_q13=0x1980, smooth=not args.no_smooth)
    clipped = write_wav(Path(args.output), sr, out)
    peak = float(np.max(np.abs(out)))
    print(f"in: {args.input} ({sr} Hz, {audio.shape[0]} 帧, "
          f"峰值 {float(np.max(np.abs(audio))):.4f})")
    print(f"out: {args.output} (峰值 {peak:.4f}, "
          f"RMS {float(np.sqrt(np.mean(out ** 2))):.4f}, 削波点数 {clipped})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
