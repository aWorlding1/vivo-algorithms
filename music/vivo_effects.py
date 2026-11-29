#!/usr/bin/env python3
"""vivo 音乐全部 16 个音效的统一 Python 复现入口.

依据 (不要自己编参数, 全部来自反编译报告):
  - /home/hatch/workspace/rea-music-effects/REPORT.md
  - /home/hatch/workspace/rea-music-effects/work/native-side.md
  - 各 mode 的实现模块 (同目录): eq.py / sws.py / vbs.py /
    reverb_presets.py / lofi.py / gramophone.py / fft_fx.py
  - 音乐厅复现 /home/hatch/workspace/rea-music-effects/replica/concert_hall.py

链路 (按 vivo_hp_effect_core_process 的顺序, REPORT §1.3):
  参量/图示 EQ (mode 3/5, 或 acdb[1] 在 1..22 时叠加到 mode 1/2/4 之前)
  -> SWS 与混响二选一 (mode 1 / mode 4)
  -> fivepone -> ultra_freq -> lofi -> rotate
  -> 压缩器 compressor_process (无条件, v0.2.0 起按 dynamics.py 实现,
     不再是总增益标量; --no-dynamics 回到 v0.1.0 的标量做法)
  -> 平滑音量 smooth_volume_process (恒调, 启动淡入; --no-smooth 关掉)

总增益约定 (各模块做法不一致, 在这里统一):
  - GraphicEQ.process() 内部已乘图示 EQ 整体增益 (calc_gain_from_idxs),
    其 mode 5 总增益 = 1.0, 链路不再另乘.
  - ReverbEffect 在本入口里 total_gain=False 构建, 其 mode 4 总增益
    0x1980 不在 process() 内应用, 而是作为压缩器的 volume 传给
    dynamics.apply_dynamics (与 native 的 compressor_set_volume 一致)。
    ReverbEffect 单独用时 (reverb_presets.py) 仍默认 total_gain=True。
  - ParamEQMode3 / SWS / VBS / Fivepone / UltraFreq / Rotate 的 process()
    不应用总增益, 链路在这里乘一次 (见 apply_effect 的 dynamics=False 分支)。
  - Lofi 总增益 1.0; Gramophone 无 mode, 无总增益.

只支持 44.1 kHz / 48 kHz / 96 kHz / 192 kHz 立体声 WAV
(采样率按 SampleRateType 查表, native-side.md §1.2)。
192 kHz 的限制见各模块: 图示 EQ 默认用 v0.4.0 推导表 (gen_graphic_eq_192k.py,
注意手机 native 在 192k 时实际用 48k 表, 推导表是"正确的 192k 实现",
不复现原生 192k 音色; v0.5.0 起 --eq-192k native 可改用 48k 表,
复现手机原生行为); SWS/VBS 读全零表, 输出为静音; 参量 EQ 预设
叠加全零, bypass; 其余模块按写死采样数 (混响延迟、FFT 点数、240 帧块、
1920 采样前视) 照常工作, 时间量随采样率缩短。

用法:
  python3 vivo_effects.py --list
  python3 vivo_effects.py --effect 音乐厅 input.wav output.wav
  python3 vivo_effects.py --effect 7 input.wav output.wav
  python3 vivo_effects.py --effect concert_hall input.wav output.wav
  python3 vivo_effects.py --effect 流行 input.wav output.wav   # mode 5 图示 EQ 预设
  python3 vivo_effects.py --effect ktv --acdb1 3 input.wav output.wav
  python3 vivo_effects.py --effect 黑胶唱片 input.wav output.wav  # mode 8 lofi; gramophone 链经 v0.4.0 核查为导出死代码, 黑胶不走它
  python3 vivo_effects.py --effect 民谣 input.wav output.wav        # mode 5 图示 EQ, 服务端参数已拿到
"""
import argparse
import json
import sys
import wave
from pathlib import Path

import numpy as np

import dynamics as dyn_mod
import svc as svc_mod

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import eq as eq_mod
import fft_fx
import gramophone as gram_mod
import lofi as lofi_mod
import reverb_presets
import sws as sws_mod
import vbs as vbs_mod

Q13 = 8192.0

# 采样率 -> SampleRateType (vivo_hp_effect_set_sample_rate):
# 44100->0, 48000->1, 96000->2, 192000->3 (native-side.md §1.2)。
SR_TYPE = {44100: 0, 48000: 1, 96000: 2, 192000: 3}

# --------------------------------------------------------------------------
# 16 个音效总表 (REPORT §4; 本地已知的写实数, 服务端未知的写"未知")
# status: implemented = 本地参数 + 引擎都已实现; partial = 引擎已实现但该音效
#   的参数/映射未证实 (用最接近的本地模块近似, 见 note); unknown = 无参数,
#   无法复现 (CLI 拒绝并说明缺什么, 不编造).
# --------------------------------------------------------------------------
EFFECTS = [
    # key, 中文名, type, mode, status, builder, note
    dict(key="surround", name_zh="全景环绕", name_en="Panoramic surround",
         type=1, mode=1, status="implemented", param_string="1;1;0;",
         builder="sws", note="SWS 声场展宽, 写死值见 REPORT §3.3"),
    dict(key="voice", name_zh="清澈人声", name_en="Clear voice",
         type=3, mode=3, status="implemented", param_string="3;3;0;",
         builder="peq_mode3", note="本地版 type 3; 服务端版 type 104 params \"3\" -> mode 3, 与本地版相同"),
    dict(key="hifi", name_zh="HiFi现场", name_en="Live Hi-Fi",
         type=101, mode=7, status="implemented", param_string="101;7;0;7",
         builder="ultra", note="服务端 list.do 2026-11-29: params \"7\" -> mode 7 ultra_freq "
         "(最高 bin 追踪 + 镜像/前向谱平铺 + -50 dB 斜坡, 见 fft_fx.py)"),
    dict(key="vinyl", name_zh="黑胶唱片", name_en="Turntable",
         type=102, mode=8, status="implemented", param_string="102;8;0;8",
         builder="lofi", note="服务端 list.do 2026-11-29: params \"8\" -> mode 8 lofi "
         "(带限+噪声+爆音)。gramophone 链经 v0.4.0 交叉引用核查为导出死代码 "
         "(gramophone_process @0x117cc0 零调用, 见 gramophone.py), 黑胶只走 lofi"),
    dict(key="folk", name_zh="民谣", name_en="Folk",
         type=400, mode=5, status="implemented", param_string="400;5;0;-6,-3,-3,-2,2,0,3,2,2,0,",
         builder="graphic_eq_idxs:-6,-3,-3,-2,2,0,3,2,2,0",
         note="服务端 list.do 2026-11-29: params 含逗号 -> mode 5 图示 EQ, 10 段增益即 params 本身"),
    dict(key="ancient", name_zh="古风", name_en="Antiquity",
         type=401, mode=5, status="implemented", param_string="401;5;0;-5,-5,0,3,3,0,-2,4,0,-3,",
         builder="graphic_eq_idxs:-5,-5,0,3,3,0,-2,4,0,-3",
         note="服务端 list.do 2026-11-29: params 含逗号 -> mode 5 图示 EQ, 10 段增益即 params 本身"),
    dict(key="fivepone", name_zh="5.1全景", name_en="5.1 Panoramic",
         type=100, mode=6, status="implemented", param_string="100;6;0;6",
         builder="fivepone", note="服务端 list.do 2026-11-29: params \"6\" -> mode 6 fivepone "
         "(引擎已实现; 但 T2/T3 对应哪几个 5.1 虚拟声道未证实, 见 fft_fx.py)"),
    dict(key="bass", name_zh="超重低音", name_en="Mega bass",
         type=2, mode=2, status="implemented", param_string="2;2;0;",
         builder="vbs", note="本地版 type 2; 服务端版 type 103 params \"2\" -> mode 2, 与本地版相同"),
    dict(key="rotate", name_zh="3D旋转", name_en="3D Rotation",
         type=105, mode=9, status="implemented", param_string="105;9;0;9",
         builder="rotate", note="服务端 list.do 2026-11-29: params \"9\" -> mode 9 rotate "
         "(旋转角设计意图未证实; 一圈约 21.07 s @48k)"),
    dict(key="studio", name_zh="录音棚", name_en="Recording studio",
         type=300, mode=4, status="implemented", param_string="300;4;0;593,552,400,4813,7764,1669,",
         builder="reverb:studio", note="服务端 list.do 2026-11-29: type=1 -> mode 4 混响, "
         "6 个数 593,552,400,4813,7764,1669; roomsize 最小, feedback 最低"),
    dict(key="ktv", name_zh="KTV", name_en="KTV",
         type=4, mode=4, status="implemented", param_string="4;4;0;5447,4523,1242,4551,6702,1536,",
         builder="reverb:ktv", note="混响 5447,4523,1242,4551,6702,1536; feedback 0.895"),
    dict(key="concert", name_zh="演唱会", name_en="Concert",
         type=5, mode=4, status="implemented", param_string="5;4;0;6564,8192,1352,5120,8192,468,",
         builder="reverb:concert", note="混响 6564,8192,1352,5120,8192,468; feedback 0.934; damp 最高 0.403"),
    dict(key="bathroom", name_zh="浴室", name_en="Bathroom",
         type=6, mode=4, status="implemented", param_string="6;4;0;971,8192,2027,3758,2829,1858,",
         builder="reverb:bathroom", note="混响 971,8192,2027,3758,2829,1858; feedback 0.739; wet 最大"),
    dict(key="concert_hall", name_zh="音乐厅", name_en="Concert hall",
         type=7, mode=4, status="implemented", param_string="7;4;0;6785,5254,1435,4702,6771,1024,",
         builder="reverb:concert_hall", note="混响 6785,5254,1435,4702,6771,1024; feedback 最高 0.941; RT60 3.59 s @48k"),
    dict(key="gym", name_zh="健身房", name_en="Gym",
         type=8, mode=4, status="implemented", param_string="8;4;0;2365,7685,1731,4349,6756,1731,",
         builder="reverb:gym", note="混响 2365,7685,1731,4349,6756,1731; feedback 0.788"),
    dict(key="library", name_zh="图书馆", name_en="Library",
         type=9, mode=4, status="implemented", param_string="9;4;0;3294,7052,1140,5152,8192,704,",
         builder="reverb:library", note="混响 3294,7052,1140,5152,8192,704; feedback 0.820; width 8192"),
]

# 别名: 中文名 / 英文 key / type 号 / 拼音近似 -> EFFECTS 的 key
_ALIASES = {}
for _e in EFFECTS:
    _ALIASES[_e["key"].lower()] = _e["key"]
    _ALIASES[_e["name_zh"].lower()] = _e["key"]
    _ALIASES[_e["name_en"].lower()] = _e["key"]
    _ALIASES[str(_e["type"])] = _e["key"]
_ALIASES.update({
    "surround_360": "surround", "360": "surround", "全景": "surround",
    "clear_voice": "voice", "人声": "voice",
    "hifi_live": "hifi", "live_hifi": "hifi",
    "turntable": "vinyl", "黑胶": "vinyl",
    "ballad": "folk",
    "antiquity": "ancient",
    "51": "fivepone", "5.1": "fivepone", "five_pone": "fivepone",
    "mega_bass": "bass", "bass": "bass", "低音": "bass",
    "3d": "rotate", "rotation": "rotate", "旋转": "rotate",
    "recording_studio": "studio", "录音": "studio",
    "tour": "concert", "演唱": "concert",
    "bath": "bathroom",
    "hall": "concert_hall", "concerthall": "concert_hall",
    "gymnasium": "gym", "健身": "gym",
    "图书": "library",
    # 额外入口 (不在截图 16 个内, 但模块已实现, 供对照/调试)
    "lofi": "vinyl", "gramophone": "gramophone", "黑胶链": "gramophone",
})

# 不在截图 16 个内的额外入口
EXTRA_EFFECTS = {
    "gramophone": dict(key="gramophone", name_zh="留声机链 (gramophone, 导出死代码)",
                       name_en="gramophone", type=None, mode=None, status="partial",
                       param_string=None, builder="gramophone",
                       note="导出但零调用的死代码 (v0.4.0 交叉引用核查证实), "
                            "黑胶唱片不走此链, 只走 lofi; 本入口为最佳努力实现, 保留作对照"),
    "eq_pop": dict(key="eq_pop", name_zh="图示 EQ 流行", name_en="Graphic EQ POP",
                   type=21, mode=5, status="implemented", param_string=None,
                   builder="graphic_eq:POP", note="mode 5 图示 EQ 预设 POP"),
    "eq_rock": dict(key="eq_rock", name_zh="图示 EQ 摇滚", name_en="Graphic EQ ROCK",
                    type=22, mode=5, status="implemented", param_string=None,
                    builder="graphic_eq:ROCK", note="mode 5 图示 EQ 预设 ROCK"),
    "eq_classic": dict(key="eq_classic", name_zh="图示 EQ 古典", name_en="Graphic EQ CLASSIC",
                       type=25, mode=5, status="implemented", param_string=None,
                       builder="graphic_eq:CLASSIC", note="mode 5 图示 EQ 预设 CLASSIC"),
}


def resolve_effect(name: str) -> dict:
    key = str(name).strip().lower()
    if key in _ALIASES:
        key = _ALIASES[key]
    for e in EFFECTS:
        if e["key"] == key:
            return dict(e)
    if key in EXTRA_EFFECTS:
        return dict(EXTRA_EFFECTS[key])
    # 图示 EQ 预设: eq:<名> 或 eq<type号>
    if key.startswith("eq:") or key.startswith("eq"):
        preset = key[3:].strip(":").upper() if key.startswith("eq:") else key[2:].upper()
        if preset in eq_mod.PRESETS:
            return dict(key="graphic_eq", name_zh=f"图示 EQ {preset}",
                        name_en=f"Graphic EQ {preset}", type=None, mode=5,
                        status="implemented", param_string=None,
                        builder=f"graphic_eq:{preset}",
                        note=f"mode 5 图示 EQ 预设 {preset}")
        if preset.isdigit() and 20 <= int(preset) <= 29:
            pname = list(eq_mod.PRESETS)[int(preset) - 20]
            return dict(key="graphic_eq", name_zh=f"图示 EQ {pname}",
                        name_en=f"Graphic EQ {pname}", type=int(preset), mode=5,
                        status="implemented", param_string=None,
                        builder=f"graphic_eq:{pname}",
                        note=f"mode 5 图示 EQ 预设 {pname} (type {preset})")
    raise ValueError(
        f"未知音效 {name!r}。用 --list 看 16 个音效, 或 --effect eq:POP / eq:21 用图示 EQ 预设。")


def build_effect(effect: dict, sample_rate: int, acdb1: int = 0, seed: int = 0,
                 eq_192k: str = "derived"):
    """返回 (module_obj, total_gain_float, total_gain_q13, describe_dict)。
    total_gain_float / total_gain_q13 是该 mode 的 compressor volume
    (update_parameter 调 compressor_set_volume 传入的值), 在链路里由
    dynamics.apply_dynamics 作为压缩器音量, 或在 dynamics=False 时
    作为标量乘一次 (v0.1.0 做法)。ReverbEffect 在这里 total_gain=False
    构建, 其 0x1980 不在 process() 内应用 (见模块头约定)。
    eq_192k (v0.5.0): 只影响 mode 5 图示 EQ 在 192k 时的表选择,
    "derived" (默认) 用推导表, "native" 用 48k 表 (复现手机行为)。"""
    b = effect["builder"]
    if b == "sws":
        m = sws_mod.StereoWidening(sample_rate)
        return m, m.total_gain, 0x1430, m.describe()
    if b == "vbs":
        m = vbs_mod.VirtualBass(sample_rate)
        return m, m.total_gain, 0x1200, m.describe()
    if b == "peq_mode3":
        m = eq_mod.ParamEQMode3(sample_rate)
        return m, m.total_gain, 0x18E0, m.describe()
    if b and b.startswith("graphic_eq:"):
        preset = b.split(":", 1)[1]
        m = eq_mod.graphic_eq_for_preset(preset, sample_rate, eq_192k=eq_192k)
        return m, m.total_gain, 0x2000, m.describe()
    if b and b.startswith("graphic_eq_idxs:"):
        idxs = [int(v) for v in b.split(":", 1)[1].split(",")]
        m = eq_mod.graphic_eq_for_idxs(idxs, sample_rate, eq_192k=eq_192k)
        return m, m.total_gain, 0x2000, m.describe()
    if b and b.startswith("reverb:"):
        preset = b.split(":", 1)[1]
        m = reverb_presets.ReverbEffect(
            preset, sample_rate, acdb1=acdb1, total_gain=False,
            peq_json=HERE / "peq_presets.json")
        return m, 0x1980 / Q13, 0x1980, m.describe()
    if b == "lofi":
        m = lofi_mod.Lofi(sample_rate, seed=seed)
        return m, m.total_gain, 0x2000, m.describe()
    if b == "gramophone":
        m = gram_mod.Gramophone()
        return m, 1.0, 0x2000, m.describe()
    if b == "fivepone":
        m = fft_fx.Fivepone(sample_rate)
        return m, m.total_gain, 0x2000, m.describe()
    if b == "rotate":
        m = fft_fx.Rotate(sample_rate)
        return m, m.total_gain, 0x1430, m.describe()
    if b == "ultra":
        m = fft_fx.UltraFreq(sample_rate)
        return m, m.total_gain, 0x2000, m.describe()
    raise ValueError(f"音效 {effect['name_zh']} 无法构建 (builder={b!r})")


def apply_effect(effect: dict, audio: np.ndarray, sample_rate: int,
                 acdb1: int = 0, seed: int = 0, dynamics: bool = True,
                 smooth: bool = True, svc: bool = False,
                 eq_192k: str = "derived") -> tuple:
    """跑一个音效, 返回 (output, describe_dict, total_gain_applied)。
    dynamics=True (默认): 模块输出 -> compressor (volume = 该 mode 的
    compressor volume, Q13) -> smooth_volume (启动淡入, 除非 smooth=False)。
    dynamics=False: v0.1.0 做法, 模块输出直接乘总增益标量, 不过压缩器
    和平滑音量。total_gain_applied 是链路乘/用的总增益 (dynamics 开时
    它已含在压缩器里, 这里返回它供调用方记录, 不再另乘)。
    svc=True: 在模块输出与压缩器之间 (native core_process 顺序: rotate
    之后、compressor 之前) 再过一遍 smart_volume_control。默认 False,
    因为 SVC 在全部 16 个预设里恒为 0、从来不运行 (见 svc.py);
    只供以后研究用, 性能慢 (逐采样 Python int 循环), 长音频慎用。
    eq_192k (v0.5.0): 只影响 mode 5 图示 EQ 在 192k 时的表选择
    ("derived" 默认, 用推导表; "native" 用 48k 表, 复现手机行为)。"""
    if effect["status"] == "unknown":
        raise ValueError(
            f"音效 {effect['name_zh']} (type {effect['type']}) 无法复现: "
            f"{effect['note']} 要补需一次真实的 "
            "GET https://music.vivo.com.cn/member/soundeffect/list.do 响应 "
            "(或 SP 里缓存的 ae_list JSON), 拿到它的 params 字符串。")
    module, total_gain, volume_q13, desc = build_effect(
        effect, sample_rate, acdb1, seed, eq_192k=eq_192k)
    out = module.process(audio)
    if svc:
        out = svc_mod.apply_svc(out, enabled=True,
                                sample_rate_type=SR_TYPE[sample_rate])
        desc = dict(desc, svc=dict(enabled=True,
                                    sample_rate_type=SR_TYPE[sample_rate]))
    if dynamics:
        out = dyn_mod.apply_dynamics(out, volume_q13=volume_q13, smooth=smooth)
        desc = dict(desc, dynamics=dict(compressor_volume_q13=volume_q13,
                                         smooth_volume=smooth))
    else:
        if total_gain != 1.0:
            out = out * total_gain
    return out, desc, total_gain


# --------------------------------------------------------------------------
# WAV 读写 (只用标准库 wave + numpy, 与 concert_hall.py 一致)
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
    clipped = int(np.sum(np.abs(audio) >= 1.0))
    pcm = np.clip(audio, -1.0, 1.0 - 1.0 / 32768.0)
    ints = (pcm * 32768.0).astype("<i2")
    with wave.open(str(path), "wb") as w:
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(sr)
        w.writeframes(ints.tobytes())
    return clipped


def list_effects():
    print("vivo 音乐 16 个音效 (截图列表) — 状态: implemented=已实现, "
          "partial=引擎已实现但该音效参数/映射未证实, unknown=无参数无法复现")
    for e in EFFECTS:
        print(f"  type {str(e['type']):>4}  mode {str(e['mode']):>4}  "
              f"[{e['status']:>11}]  {e['name_zh']} ({e['name_en']})")
        print(f"           {e['note']}")
    print("额外入口: --effect gramophone (留声机链, 导出死代码, 黑胶不走此链), "
          "--effect eq:POP|ROCK|DANCE|BLUE|CLASSIC|ELECTRONIC|JAZZ|SLOW|COUNTRY|CUSTOM "
          "或 eq:21..eq:29 (mode 5 图示 EQ 预设)")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="vivo 音乐全部音效 Python 复现 (统一入口)")
    ap.add_argument("--effect", "-e", default=None, help="音效名/中文名/type 号, 如 音乐厅 / 7 / ktv / eq:POP")
    ap.add_argument("--list", action="store_true", help="列出 16 个音效总表")
    ap.add_argument("input", nargs="?", help="输入 WAV (44.1k/48k/96k/192k, 单声道或立体声)")
    ap.add_argument("output", nargs="?", help="输出 WAV (16-bit 立体声)")
    ap.add_argument("--acdb1", type=int, default=0,
                    help="mode 1/2/4 时是否叠加参量 EQ 预设 (0=不叠加, 默认; 1..22=叠加该预设; "
                         "各音效实际的 acdb[1] 由系统侧填写, APK 内未知)")
    ap.add_argument("--no-total-gain", action="store_true",
                    help="关掉总增益 (compressor volume 标量与动态段一并关掉, "
                         "回到 v0.1.0 之前的链路: 只留模块本体)")
    ap.add_argument("--no-dynamics", action="store_true",
                    help="关掉压缩器 + 平滑音量, 改乘总增益标量 (v0.1.0 做法, 供对照)")
    ap.add_argument("--no-smooth", action="store_true",
                    help="关掉平滑音量 (只留压缩器; 启动淡入消失, 供对照)")
    ap.add_argument("--smooth", action="store_true",
                    help="打开平滑音量 (默认就是开的, 与 --no-smooth 相反)")
    ap.add_argument("--seed", type=int, default=0, help="lofi 噪声/爆音随机种子 (默认 0)")
    ap.add_argument("--svc", action="store_true",
                    help="在模块与压缩器之间再过一遍 smart_volume_control "
                         "(默认关: SVC 在全部 16 个预设里恒为 0, 见 svc.py; "
                         "只供研究, 逐采样循环很慢)")
    ap.add_argument("--eq-192k", choices=("derived", "native"),
                    default="derived",
                    help="192k 时图示 EQ (mode 5) 用哪张表: derived (默认) "
                         "用 v0.4.0 推导表 (正确的 192k 实现); native 用 "
                         "48k 表, 复现手机 native 在 192k 时的行为 "
                         "(分发器把 SampleRateType 3 落到 48k 分支)。只在 "
                         "192k + 图示 EQ 时有效, 其它采样率/音效忽略。")
    args = ap.parse_args(argv)

    if args.list:
        list_effects()
        return 0
    if not args.effect or not args.input or not args.output:
        ap.error("--effect、输入、输出三个都要给, 或用 --list 只看总表")

    effect = resolve_effect(args.effect)
    if effect["status"] == "unknown":
        print(f"音效 {effect['name_zh']} (type {effect['type']}) 无法复现: {effect['note']}")
        print("要补需一次真实的 GET https://music.vivo.com.cn/member/soundeffect/list.do "
              "响应 (或 SP 里缓存的 ae_list JSON), 拿到它的 params 字符串。")
        return 2

    sr, audio = read_wav(Path(args.input))
    if sr not in (44100, 48000, 96000, 192000):
        print(f"采样率 {sr} 不支持: 只支持 44.1k/48k/96k/192k。")
        return 2

    use_dynamics = not args.no_total_gain and not args.no_dynamics
    use_smooth = use_dynamics and not args.no_smooth
    out, desc, tg_applied = apply_effect(
        effect, audio, sr, acdb1=args.acdb1, seed=args.seed,
        dynamics=use_dynamics, smooth=use_smooth, svc=args.svc,
        eq_192k=args.eq_192k)

    clipped = write_wav(Path(args.output), sr, out)
    print(json.dumps(dict(effect={k: effect[k] for k in
                                 ("key", "name_zh", "name_en", "type", "mode", "status",
                                  "param_string")},
                         describe=desc), indent=2, ensure_ascii=False, default=str))
    print(f"in: {args.input} ({sr} Hz, {audio.shape[0]} 帧, "
          f"峰值 {float(np.max(np.abs(audio))):.4f})")
    print(f"out: {args.output} (峰值 {float(np.max(np.abs(out))):.4f}, "
          f"RMS {float(np.sqrt(np.mean(out ** 2))):.4f}, 削波点数 {clipped})")
    if effect["status"] == "partial":
        print(f"注意: {effect['name_zh']} 为近似/部分实现 — {effect['note']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
