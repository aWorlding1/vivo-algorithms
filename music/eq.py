#!/usr/bin/env python3
"""vivo 音乐 EQ 模块 Python 复现 (float64 转写, numpy + stdlib + scipy).

依据 (不要自己编参数, 全部来自反编译报告与 .so):
  - /home/hatch/workspace/rea-music-effects/REPORT.md §3.1, §4.1
  - /home/hatch/workspace/rea-music-effects/work/native-side.md §3.1-§3.3
  - /home/hatch/workspace/rea-music-effects/work/ghidra-out/
    equalizer_process_stereo.c, equalizer_set_param_index_44100.c,
    equalizer_set_param_index_48000.c, IIR_process_32.c, IIR_set_param.c,
    calc_gain_from_idxs.c, weighting_offset.c,
    parameter_equalizer_process_stereo.c, parameter_equalizer_init.c,
    parameter_equalizer_setparameter_left.c
  - /home/hatch/workspace/rea-music-effects/replica/concert_hall.py
    (ParamEQ 类与 Q13/Q28 约定; 本模块的 biquad 转写与之一致)

包含两个类:
  GraphicEQ     -- mode 5 图示 EQ: 10 段 biquad, 系数表见 graphic_eq_tables.json
  ParamEQMode3  -- mode 3 参量 EQ (清澈人声): 专用 A/B 表, 活跃段 [0,2,3,4,5,6]

定点约定: 增益 Q13 (8192 = 1.0); IIR biquad 系数 Q28 (2**28 = 1.0,
a 系数以取反形式存储, 即 stored a = -a').

IIR_process_32 的 float 等价 (见 iir_process_32_float):
  native 对每个采样做: x 先饱和到 +/-0x40000000 再 <<5;
  y_scaled = (c0*x_s + c1*x1_s + c2*x2_s + c3*y1_s + c4*y2_s) >> 28,
  其中 x_s 是 <<5 后的输入历史, y_s 是上次的 y_scaled 历史;
  输出 y = y_scaled >> 5.
  把 y_scaled = 32*y 代入, <<5 与 >>28、>>5 恰好抵消, 得到
  y = (b0*x + b1*x1 + b2*x2 + a1s*y1 + a2s*y2) / 2**28,
  即普通直接 I 型 biquad, 系数除以 2**28. 饱和 +/-0x40000000 在
  int32 域对应 128 倍 24-bit 满幅, 在 vivo 链路里到不了 (24-bit
  音频最大 2**23, 即使经过整体增益也远小于 2**30), 所以 float
  主路径不做逐采样饱和; iir_process_32_float 保留了字面转写
  (含饱和), 供对照验证. 主路径用 scipy.signal.lfilter 实现
  同一个 biquad: lfilter(b, a) 中 b = [c0,c1,c2]/2**28,
  a = [1, -c3/2**28, -c4/2**28], 因为 lfilter 算的是
  y = b.x - a1.y1 - a2.y2, 而 -(-a1s) = +a1s. 状态用 lfilter 的
  zi 在多次 process() 调用之间保持, 与 native 的 IIR 状态等价
  (零初值). scipy 1.11.4 已装好.

calc_gain_from_idxs 的转写说明 (calc_gain_from_idxs.c +
weighting_offset.c 的反汇编核对):
  weighting_offset(idx, x) 返回 float32 的 x * weight, 权重表
  [4, 18, 20, 22, 22, 20, 18, 12, 4, 1] (Ghidra 伪代码里的
  (uint) 截断是误反编译: 反汇编是 fmul 后直接 ret, 无截断;
  case 9 因 cmp #8 后 b.hi 直接返回原值, 权重 1, 但 calc 里
  传给 case 9 的是 0.0, 贡献恒为 0). 邻段系数 0.3, 负增益软化
  系数 0.0278、0.75 均取自 .so 字面常量 (float32). 全程 float32,
  最后 dB * 0.05 后转 double 做 pow(10, .) * 8192.0, 再向零截断
  为 int (fcvtzs), 即返回的 Q13 整体增益.
  注意一个反汇编核实的细节: calc_gain_from_idxs 只读 10 段数组
  的前 9 段 (偏移 0x00-0x20, 段 0-8), 段 9 (16 kHz) 完全不参与
  补偿增益, neg_flag (>8 dB 的段数) 也只数段 0-8. 报告 §3.1 的
  "段 9 贡献 0" 即指此事; 这不是本模块的取舍, 是 native 原样.

ParamEQMode3 的一个已知分歧 (如实记录, 不掩盖):
  native 的 parameter_equalizer_setparameter_left/right 按 flag>0
  计数 (+0x0c = 6), 而 parameter_equalizer_process_stereo 只跑
  前 N 个存储段, 即字面 native 会跑段 0-5 (其中段 1 是恒等
  bypass), 段 6 的系数存着却跑不到. 报告与本任务把活跃段定义
  为 flag>0 的段 [0,2,3,4,5,6], 本模块按此定义跑这 6 段
  (跳过恒等段 1). 若要字面 native 行为, 可把 active_segments
  改为 [0,1,2,3,4,5]. 两者在段 6 处相差一个峰值段, 验证时
  以本模块的定义为准, 并在报告里写明.

总增益 (compressor volume, Q13) 的处理:
  mode 5 图示 EQ: 0x2000 = 1.0, 记在 GraphicEQ.total_gain, 不影响输出.
  mode 3 参量 EQ: 0x18e0 / 8192 = 0.77734375, 记在 ParamEQMode3.total_gain,
  process() 里不应用 (由调用方在整条链路里应用, 与 concert_hall.py
  的 ConcertHall.total_gain 做法一致).

用法:
  from eq import GraphicEQ, ParamEQMode3, graphic_eq_for_preset
  eq = graphic_eq_for_preset("POP", sample_rate=48000)
  out = eq.process(audio)          # audio: float64 (n, 2)
  # 192k 的表选择 (v0.5.0): 默认 eq_192k="derived" 用推导表 (正确的
  # 192k 实现); eq_192k="native" 则用 48k 表, 复现手机 native 在
  # 192k 时的行为 (分发器把 SampleRateType 3 落到 48k 分支)。
  # CLI 见 vivo_effects.py 的 --eq-192k {derived,native}。
  peq = ParamEQMode3(sample_rate=48000)
  out = peq.process(audio)         # 不含 0.77734375 总增益
  out = out * peq.total_gain       # 调用方在链路里应用总增益
"""
import json
import math
from pathlib import Path

import numpy as np
from scipy.signal import lfilter, lfilter_zi

Q13 = 8192.0
Q28 = 268435456.0

CENTRES = [31.25, 62.5, 125, 250, 500, 1000, 2000, 4000, 8000, 16000]
# 中心频率是 16000/2^k (31.25/62.5 Hz, 不是报告写的 31/62 Hz):
# 峰值段联合拟合得 f0'=62.5024/62.5037/62.5105 Hz (44.1k/48k/96k),
# 段 0 原型反解 31.2510/31.2507 Hz (v0.4.0, 见 gen_graphic_eq_192k.py)。
BAND_TYPES = ["low-shelf"] + ["peaking"] * 8 + ["high-shelf"]

# 图示 EQ 系数表在 .so 里的位置 (Ghidra 地址 = 文件偏移 + 0x100000).
# 96 kHz 表在 0x131c00 (文件偏移 0x31c00), 已提取并通过自检
# (±15 dB 行在定义频率处给 ±15.00 dB, 0 dB 行给 0.00 dB, 见
# extract_graphic_eq.py); 192 kHz 在 .so 里没有对应的表
# (0x131c00 之后 6200 字节处是日志字符串/FFT 表等数据, 不是系数表,
# 也没有 equalizer_set_param_index_192000 函数; 分发器把
# SampleRateType 3 (192k) 落到 48k 分支, 即手机 native 在 192k 时
# 实际用 48k 表)。v0.4.0 起 192k 用推导表 (gen_graphic_eq_192k.py):
# 设计公式 + int(coef*(2^28-1)) 向零截断, 同一公式重算 44.1k/48k/96k
# 三张原表 4650/4650 个 int32 系数逐字相同, 故可信; 但它是"正确的
# 192k 实现", 不复现手机原生 192k 音色 (原生用 48k 表)。
# GRAPHIC_EQ_OFFSETS 只列 .so 里真实存在的三张表, 192k 没有偏移,
# 不要给它编一个; GraphicEQ 的 192k 系数走 graphic_eq_tables.json
# 的 blocks["192000"] (derived)。
GRAPHIC_EQ_OFFSETS = {44100: 0x2EB80, 48000: 0x303C0, 96000: 0x31C00}
GRAPHIC_EQ_BAND_STRIDE = 620   # 31 rows x 20 bytes
GRAPHIC_EQ_ROW_STRIDE = 20     # 5 int32

# mode 3 总增益 (compressor volume): 0x18e0 / 8192 = 0.77734375, process() 里不应用.
TOTAL_GAIN_MODE3 = 0x18E0 / Q13
# mode 5 总增益: 0x2000 / 8192 = 1.0.
TOTAL_GAIN_MODE5 = 0x2000 / Q13

# --------------------------------------------------------------------------
# 图示 EQ 预设 (REPORT.md §4.1, Dex 侧机器验证过; type 20-29 共 10 组.
# 注意: 任务描述写 "11 个预设", 但 type 20-29 只有 10 个类型, 名字也
# 只有 10 个, 这里按 REPORT 的 10 组实现, 不多编一组.)
# 值是下发串里的 dB 档位 (每档 1 dB), 即 (0-100 值 - 50) / 5.
# --------------------------------------------------------------------------
PRESETS = {
    "CUSTOM":     {"type": 20, "idxs": [0, 0, 0, 0, 0, 0, 0, 0, 0, 0]},
    "POP":        {"type": 21, "idxs": [6, 5, -4, -3, 5, 4, -4, -3, 6, 4]},
    "ROCK":       {"type": 22, "idxs": [7, 6, 2, 0, -3, -4, 1, 1, 4, 5]},
    "DANCE":      {"type": 23, "idxs": [4, 3, -4, -6, 0, 0, 3, 4, 4, 5]},
    "BLUE":       {"type": 24, "idxs": [-2, 0, 2, 3, 3, 1, -2, -3, -2, -2]},
    "CLASSIC":    {"type": 25, "idxs": [6, 7, 1, 2, 0, 1, -2, -3, -6, -7]},
    "ELECTRONIC": {"type": 26, "idxs": [8, 6, 2, 0, -4, -3, 0, 0, 3, 5]},
    "JAZZ":       {"type": 27, "idxs": [5, -4, -3, -2, 3, 2, 2, 0, 2, 2]},
    "SLOW":       {"type": 28, "idxs": [-5, -4, -4, -4, 3, 2, 4, 4, 0, 0]},
    "COUNTRY":    {"type": 29, "idxs": [-4, -5, -4, -3, 3, 4, 5, 4, -3, -3]},
}
_PRESETS_BY_TYPE = {v["type"]: k for k, v in PRESETS.items()}

# --------------------------------------------------------------------------
# mode-3 专用参量 EQ 表 (native-side.md §3.3, update_parameter.c).
#   A 组 (+0x14 == 0, 44.1 kHz): 左 0x134714, 右 0x134804
#   B 组 (48 kHz):               左 0x134904, 右 0x1349f4
# 每表 10 段 x 6 int, 段格式 [flag, b0, b1, b2, a1s, a2s] (Q28).
# 左右声道系数逐项相同 (已实测核对), 这里只存一份, 两声道共用.
# 活跃段 (flag > 0): [0, 2, 3, 4, 5, 6]; 段 1 与段 7-9 为恒等 bypass
# [0, 2**28, 0, 0, 0, 0]. 段 6 与字面 native 行为的分歧见模块头注释.
# --------------------------------------------------------------------------
_IDENTITY_SEG = [0, 268435456, 0, 0, 0, 0]
_MODE3_TABLES = {
    44100: [  # 表 A
        [3, 268066611, -533162405, 265217574, 533162405, -264848730],
        _IDENTITY_SEG,
        [3, 273889338, -513009689, 241000554, 513009689, -246454437],
        [3, 270303755, -521351713, 255363679, 521351713, -257231979],
        [3, 279672072, -474161933, 218776040, 474161933, -230012657],
        [3, 280026353, -436683975, 217210322, 436683975, -228801219],
        [3, 257264264, -326110058, 203105838, 326110058, -191934646],
        _IDENTITY_SEG,
        _IDENTITY_SEG,
        _IDENTITY_SEG,
    ],
    48000: [  # 表 B
        [3, 268096392, -533470927, 265477386, 533470927, -265138322],
        _IDENTITY_SEG,
        [3, 273463854, -515012221, 243140887, 515012221, -248169285],
        [3, 270155593, -522906065, 256400317, 522906065, -258120454],
        [3, 278844413, -480635463, 222433820, 480635463, -232842778],
        [3, 279214545, -448447664, 220798046, 448447664, -231577136],
        [3, 257901324, -349404558, 206831395, 349404558, -196297263],
        _IDENTITY_SEG,
        _IDENTITY_SEG,
        _IDENTITY_SEG,
    ],
}
_MODE3_TABLE_ADDRS = {  # Ghidra 地址 (左/右表基址), 供 extract_mode3_from_so 核对
    44100: (0x134714, 0x134804),
    48000: (0x134904, 0x1349F4),
}


def extract_mode3_from_so(so_path):
    """从 .so 直接读 mode-3 专用表, 返回 {sr: {"left": [...], "right": [...]}}.

    每表 10 段 x 6 int32, 段格式 [flag, b0, b1, b2, a1s, a2s].
    用于核对 eq.py 里内嵌的 _MODE3_TABLES (左右应相同).
    """
    import struct
    data = Path(so_path).read_bytes()
    out = {}
    for sr, (addr_l, addr_r) in _MODE3_TABLE_ADDRS.items():
        entry = {}
        for key, addr in (("left", addr_l), ("right", addr_r)):
            vals = struct.unpack_from("<60i", data, addr - 0x100000)
            entry[key] = [list(vals[i * 6:(i + 1) * 6]) for i in range(10)]
        out[sr] = entry
    return out


# --------------------------------------------------------------------------
# calc_gain_from_idxs: 图示 EQ 总补偿增益 (calc_gain_from_idxs.c)
# --------------------------------------------------------------------------
_WEIGHTS = [4.0, 18.0, 20.0, 22.0, 22.0, 20.0, 18.0, 12.0, 4.0, 1.0]
_F32 = np.float32


def calc_gain_from_idxs(idxs):
    """按 native 的 calc_gain_from_idxs 算整体增益.

    输入: 钳制后的 10 段 dB 档位 (int, 每段 -15..+15).
    返回 dict: gain_q13 (int, Q13 整体增益, 即 equalizer_t +0x04),
    gain (float, gain_q13 / 8192), db (float, 钳制后的补偿 dB),
    total_offset (float, 钳制后的加权和), neg_flag (int, >8 dB 的段数).
    全程按 native 的 float32 运算, 最后 pow 用 double, 截断向零.
    """
    idx = [int(v) for v in idxs]
    if len(idx) != 10:
        raise ValueError(f"calc_gain_from_idxs 需要 10 段, 得到 {len(idx)}")
    # native 只读前 9 段 (段 9 不参与, 见模块头注释).
    neg_flag = sum(1 for v in idx[:9] if v > 8)
    c_soft, c_lin = _F32(0.0278), _F32(0.75)
    if neg_flag < 2:
        # idx <= 0 时软化: (0.0278*idx + 0.75) * idx; 否则原值.
        loc = [((c_soft * _F32(v) + c_lin) * _F32(v)) if v <= 0
               else _F32(v) for v in idx]
    else:
        # >=2 段 >8 dB 时: 负/零段贡献 0, 正段原值.
        loc = [_F32(0.0) if v <= 0 else _F32(v) for v in idx]
    k = _F32(0.3)
    # weighting_offset(idx, arg) 的 10 个邻段加权参数 (见模块头注释).
    # 注意 arg[7]/arg[8] 用的是段 8, 不是段 9: native 的第 10 个
    # 局部量就是段 8, 段 9 从不进入本函数.
    args = [
        loc[0] + k * loc[1],
        loc[1] + k * loc[0] + k * loc[2],
        loc[2] + k * loc[1] + k * loc[3],
        loc[3] + k * loc[2] + k * loc[4],
        loc[4] + k * loc[3] + k * loc[5],
        loc[5] + k * loc[4] + k * loc[6],
        loc[6] + k * loc[5] + k * loc[7],
        loc[7] + k * loc[6] + k * loc[8],
        loc[8] + k * loc[7],
        _F32(0.0),
    ]
    total = _F32(0.0)
    for a, w in zip(args, _WEIGHTS):
        total = _F32(total + _F32(_F32(a) * _F32(w)))
    total = _F32(max(_F32(-1680.0), min(_F32(1680.0), total)))
    db = _F32(total * _F32(-0.0125))
    db = _F32(max(_F32(-16.0), min(_F32(9.0), db)))
    # native: pow(10.0, (double)(float32)(db * 0.05f)) * 8192.0, 向零截断.
    exponent = float(_F32(db * _F32(0.05)))
    gain_q13 = int(10.0 ** exponent * 8192.0)
    return {
        "gain_q13": gain_q13,
        "gain": gain_q13 / Q13,
        "db": float(db),
        "total_offset": float(total),
        "neg_flag": neg_flag,
    }


# --------------------------------------------------------------------------
# biquad 工具
# --------------------------------------------------------------------------
def _lfilter_coefs(coef5):
    """5 个 Q28 int 系数 -> scipy lfilter 的 (b, a).

    coef5 必须是 [c0, c1, c2, c3, c4] (不含 flag; 参量 EQ 的 6-int
    段 [flag, b0, b1, b2, a1s, a2s] 要先取 [1:] 再传进来).
    y = (b0*x + b1*x1 + b2*x2 + a1s*y1 + a2s*y2) / 2**28, 其中
    a1s/a2s 是取反存储的 a 系数; lfilter 的分母是 [1, -a1s, -a2s]/2**28.
    """
    if len(coef5) != 5:
        raise ValueError(f"lfilter 系数需要 5 个 int, 得到 {len(coef5)} 个: {coef5}")
    c = [v / Q28 for v in coef5]
    b = np.array(c[:3], dtype=np.float64)
    a = np.array([1.0, -c[3], -c[4]], dtype=np.float64)
    return b, a


def iir_process_32_float(x_int, coef5, state):
    """IIR_process_32 的字面 float 转写 (逐采样, int32 域, 供对照验证).

    x_int: float, int32 域的输入采样 (native 的 int32 缓冲值).
    coef5: [c0, c1, c2, c3, c4] int (Q28).
    state: dict, 含 x1s, x2s (<<5 后的输入历史) 与 y1s, y2s
    (>>28 后的输出历史, 即 y_scaled 历史), 初值全 0.
    返回 int32 域的输出采样 (即 native 的 *param_3, >>5 之后的值).
    链路: 输入饱和到 +/-0x40000000 再 <<5; 累加 >>28; 输出 >>5.
    """
    c = coef5
    # clamp(x, -2**30, 2**30) << 5. 正侧 2**30 在 Ghidra 的分段饱和里
    # 会落到 0x7fffffff>>5 的等价值, 与 2**30 只差 1 个 int32 单位,
    # 实测链路中到不了该边界, 差别可忽略.
    xs = min(max(x_int, -1073741824.0), 1073741824.0) * 32.0
    y_scaled = (c[0] * xs + c[1] * state["x1s"] + c[2] * state["x2s"]
                + c[3] * state["y1s"] + c[4] * state["y2s"]) / Q28
    y = y_scaled / 32.0
    state["x2s"], state["x1s"] = state["x1s"], xs
    state["y2s"], state["y1s"] = state["y1s"], y_scaled
    return y


def _new_state():
    return {"x1s": 0.0, "x2s": 0.0, "y1s": 0.0, "y2s": 0.0}


def _check_stereo(audio):
    audio = np.asarray(audio, dtype=np.float64)
    if audio.ndim != 2 or audio.shape[1] != 2:
        raise ValueError("输入须为 (n, 2) 立体声 float 数组")
    return audio


def _run_lfilter_chain(audio, stages, zi_state):
    """对 (n, 2) 音频按顺序跑一组 biquad 段.

    stages: 每段一个 (b, a); zi_state: [声道][段] 的 zi 数组 (len 2),
    就地更新, 供下次 process() 调用续跑. 返回新的 (n, 2) 数组.
    """
    out = np.array(audio, dtype=np.float64, copy=True)
    for ch in (0, 1):
        x = out[:, ch]
        for si, (b, a) in enumerate(stages):
            zi = zi_state[ch][si]
            y, zo = lfilter(b, a, x, zi=zi)
            zi_state[ch][si] = zo
            x = y
        out[:, ch] = x
    return out


# --------------------------------------------------------------------------
# GraphicEQ (mode 5)
# --------------------------------------------------------------------------
def load_graphic_eq_tables(tables_path=None):
    """读 graphic_eq_tables.json (默认与 eq.py 同目录)."""
    path = (Path(tables_path) if tables_path is not None
            else Path(__file__).with_name("graphic_eq_tables.json"))
    if not path.exists():
        raise FileNotFoundError(
            f"图示 EQ 系数表不存在: {path}\n"
            "先跑 python3 extract_graphic_eq.py (从 libvivomusicvafx.so 提取)。")
    return json.loads(path.read_text())


class GraphicEQ:
    """图示 EQ (mode 5, equalizer_t).

    10 段 biquad 串联, 左右声道各 10 个 (系数相同); 每段增益 -15..+15 dB
    (整型, 1 dB/档, 超界钳制); 段 0 低搁架、段 1-8 峰值、段 9 高搁架;
    中心频率 31/62/125/250/500/1000/2000/4000/8000/16000 Hz.
    处理顺序与 native 的 equalizer_process_stereo 一致: 先整体增益
    (calc_gain_from_idxs 的 Q13 值, x gain >> 13), 再 10 段串联.
    total_gain (mode 5 compressor volume 0x2000) = 1.0, 不影响输出.
    """

    def __init__(self, sample_rate=48000, idxs=None, preset=None,
                 tables=None, tables_path=None, eq_192k="derived"):
        # v0.4.0 起 192000 可用推导表 (blocks["192000"], derived)。
        # v0.5.0 起 eq_192k 开关: "derived" (默认, 正确的 192k 实现)
        # 或 "native" (192k 时用 48k 表, 复现手机 native 行为, 因为
        # 分发器把 SampleRateType 3 落到 48k 分支, 见模块头)。
        # eq_192k 只在 sample_rate == 192000 时有意义, 其它采样率
        # 下忽略 (describe 里仍记录传入值)。
        if eq_192k not in ("derived", "native"):
            raise ValueError(
                f"eq_192k 须为 'derived' 或 'native', 得到 {eq_192k!r}")
        self.eq_192k = eq_192k
        if sample_rate not in (44100, 48000, 96000, 192000):
            raise ValueError(
                f"采样率 {sample_rate} 不支持: 图示 EQ 表只有 44.1 kHz / "
                "48 kHz / 96 kHz 原表 (96 kHz 表在 .so 0x131c00 处) + "
                "192 kHz 推导表 (gen_graphic_eq_192k.py)。")
        if preset is not None and idxs is not None:
            raise ValueError("preset 与 idxs 只能给一个")
        self.sample_rate = sample_rate
        self.preset_name = None
        if preset is not None:
            if isinstance(preset, int):
                if preset not in _PRESETS_BY_TYPE:
                    raise ValueError(f"图示 EQ 预设 type 须在 20..29, 得到 {preset}")
                self.preset_name = _PRESETS_BY_TYPE[preset]
            else:
                self.preset_name = str(preset).upper()
                if self.preset_name not in PRESETS:
                    raise ValueError(
                        f"未知图示 EQ 预设 {preset!r}, 可选: {sorted(PRESETS)}")
            idxs = PRESETS[self.preset_name]["idxs"]
        if idxs is None:
            idxs = [0] * 10
        if len(idxs) != 10:
            raise ValueError(f"图示 EQ 需要 10 段增益, 得到 {len(idxs)} 段")
        # equalizer_set_param_index_*: 每段钳制到 +/-15, 行号 = idx + 15.
        self.idxs = [max(-15, min(15, int(v))) for v in idxs]
        if tables is None:
            tables = load_graphic_eq_tables(tables_path)
        # 192k 的表选择 (v0.5.0 --eq-192k): derived 用 blocks["192000"]
        # (推导表); native 用 blocks["48000", 即手机 native 在 192k 时
        # 实际用的表 (分发器把 SampleRateType 3 落到 48k 分支)。
        table_sr = str(sample_rate)
        if sample_rate == 192000 and eq_192k == "native":
            table_sr = "48000"
        bands = tables["blocks"][table_sr]["bands"]
        self.table_sr_used = int(table_sr)
        self.coeffs = [list(bands[b][self.idxs[b] + 15]) for b in range(10)]
        self.stages = [_lfilter_coefs(c) for c in self.coeffs]
        gain = calc_gain_from_idxs(self.idxs)
        self.overall_gain_q13 = gain["gain_q13"]
        self.overall_gain = gain["gain"]
        self.calc_gain = gain
        self.total_gain = TOTAL_GAIN_MODE5
        # 每声道每段的 lfilter zi (零初值, 与 native 的 IIR_reset 一致).
        self._zi = [[np.zeros(2, dtype=np.float64) for _ in range(10)]
                    for _ in range(2)]

    def reset(self):
        """清零全部 biquad 状态 (对应 equalizer_reset / IIR_reset)."""
        self._zi = [[np.zeros(2, dtype=np.float64) for _ in range(10)]
                    for _ in range(2)]

    def describe(self):
        if self.sample_rate == 192000:
            if self.eq_192k == "native":
                table_source = ("48k table (native phone behaviour at 192k: "
                                "the .so dispatcher falls back to the 48k "
                                "branch for SampleRateType 3; "
                                "--eq-192k native)")
            else:
                table_source = ("derived (gen_graphic_eq_192k.py, NOT an "
                                "original .so table; native at 192k uses "
                                "the 48k table)")
        else:
            table_source = "extracted from libvivomusicvafx.so"
        return {
            "mode": 5,
            "sample_rate": self.sample_rate,
            "eq_192k": self.eq_192k,
            "table_sr_used": self.table_sr_used,
            "table_source": table_source,
            "preset": self.preset_name,
            "preset_type": (PRESETS[self.preset_name]["type"]
                            if self.preset_name else None),
            "idxs_db": list(self.idxs),
            "centres_hz": list(CENTRES),
            "band_types": list(BAND_TYPES),
            "overall_gain_q13": self.overall_gain_q13,
            "overall_gain": self.overall_gain,
            "calc_gain_db": self.calc_gain["db"],
            "calc_gain_total_offset": self.calc_gain["total_offset"],
            "calc_gain_neg_flag": self.calc_gain["neg_flag"],
            "total_gain": self.total_gain,
            "coeffs_q28": [list(c) for c in self.coeffs],
        }

    def process(self, audio):
        """audio: float64 (n, 2); 返回同 shape 的 float64.

        先整体增益 (x overall_gain, 即 native 的 gain * in >> 13),
        再 10 段 biquad 串联. total_gain = 1.0, 不再另乘.
        """
        audio = _check_stereo(audio)
        out = audio * self.overall_gain
        return _run_lfilter_chain(out, self.stages, self._zi)


def graphic_eq_for_preset(name_or_type, sample_rate=48000, **kwargs):
    """按预设名 (如 "POP") 或 type (20-29, 如 21) 建一个 GraphicEQ."""
    return GraphicEQ(sample_rate=sample_rate, preset=name_or_type, **kwargs)


def graphic_eq_for_idxs(idxs, sample_rate=48000, **kwargs):
    """按 10 段增益 (dB, 每段 -15..+15) 直接建一个 GraphicEQ
    (供服务端下发的 mode 5 音效用: 民谣/古风的 params 就是 10 段增益串,
    见 music/server_sound_effects.json)。"""
    return GraphicEQ(sample_rate=sample_rate, idxs=list(idxs), **kwargs)


# --------------------------------------------------------------------------
# ParamEQMode3 (mode 3, 清澈人声)
# --------------------------------------------------------------------------
class ParamEQMode3:
    """参量 EQ, mode 3 专用表 (parameter_equalizer_t, 清澈人声).

    表 A (44.1 kHz) / 表 B (48 kHz), 每声道 10 段, 段格式
    [flag, b0, b1, b2, a1s, a2s] (Q28), 直接 I 型串联 biquad.
    96 kHz / 192 kHz 按 native 的二分选择用表 B (见 __init__ 注释),
    不是用 48 kHz 表冒充 96 kHz, 是 update_parameter 原文的分支。
    活跃段 (flag > 0): [0, 2, 3, 4, 5, 6]; 段 1 与段 7-9 为恒等 bypass.
    每声道输入先 x gain (左/右均为 0x2000, 即 1.0) >> 13.
    total_gain = 0x18e0 / 8192 = 0.77734375 是 mode 3 的 compressor
    volume, 以属性暴露, process() 里不应用 (由调用方在链路里应用).
    与字面 native 在段 6 上的分歧见模块头注释.
    """

    def __init__(self, sample_rate=48000, so_path=None):
        if sample_rate not in (44100, 48000, 96000, 192000):
            raise ValueError(
                f"采样率 {sample_rate} 不支持: mode-3 表只有 A/B 两组, "
                "见下。")
        self.sample_rate = sample_rate
        # native 的表选择是二分的 (native-side.md §1.3/§3.3):
        # +0x14 == 0 (44.1k) 用表 A, 否则 (48k/96k/192k) 用表 B。
        # 所以 96k 与 192k 的 mode-3 都用表 B 的系数, 这不是 fallback
        # 编造, 是 update_parameter 原文的分支。
        if sample_rate == 44100:
            self.table_name = "A"
            table_sr = 44100
        elif sample_rate == 48000:
            self.table_name = "B"
            table_sr = 48000
        elif sample_rate == 96000:
            self.table_name = "B (96k, +0x14==2)"
            table_sr = 48000
        else:
            self.table_name = "B (192k, +0x14==3)"
            table_sr = 48000
        if so_path is not None:
            extracted = extract_mode3_from_so(so_path)
            left = extracted[table_sr]["left"]
            right = extracted[table_sr]["right"]
            if left != _MODE3_TABLES[table_sr] or \
                    right != _MODE3_TABLES[table_sr]:
                raise ValueError(
                    f".so 里的 mode-3 表与 eq.py 内嵌表不一致 "
                    f"(table_sr={table_sr}), 拒绝使用")
            segments = left
        else:
            segments = _MODE3_TABLES[table_sr]
        self.segments = [list(s) for s in segments]
        self.active_segments = [i for i, s in enumerate(self.segments)
                                if s[0] > 0]
        self.gain_left = 0x2000 / Q13
        self.gain_right = 0x2000 / Q13
        self.total_gain = TOTAL_GAIN_MODE3
        self.stages = [_lfilter_coefs(self.segments[i][1:])
                       for i in self.active_segments]
        self._zi = [[np.zeros(2, dtype=np.float64)
                     for _ in self.active_segments] for _ in range(2)]

    def reset(self):
        """清零全部 biquad 状态 (对应 parameter_equalizer_reset)."""
        self._zi = [[np.zeros(2, dtype=np.float64)
                     for _ in self.active_segments] for _ in range(2)]

    def describe(self):
        return {
            "mode": 3,
            "sample_rate": self.sample_rate,
            "table": self.table_name,
            "gain_left": self.gain_left,
            "gain_right": self.gain_right,
            "active_segments": list(self.active_segments),
            "segments": [list(s) for s in self.segments],
            "total_gain": self.total_gain,
            "total_gain_applied_in_process": False,
        }

    def process(self, audio):
        """audio: float64 (n, 2); 返回同 shape 的 float64.

        每声道先 x 1.0 (gain 0x2000), 再跑活跃段 [0,2,3,4,5,6] 的
        biquad 串联. total_gain (0.77734375) 不在这里应用.
        """
        audio = _check_stereo(audio)
        out = np.empty_like(audio)
        out[:, 0] = audio[:, 0] * self.gain_left
        out[:, 1] = audio[:, 1] * self.gain_right
        return _run_lfilter_chain(out, self.stages, self._zi)


# --------------------------------------------------------------------------
# acdb[1] 叠加用的参量 EQ 预设 (mode 1/2/4 之前串联的那一份)
# --------------------------------------------------------------------------
def load_peq_presets(peq_json=None):
    """读本地 peq_presets.json, 返回 {sr: [22 个预设 dict]}。

    JSON 里已有 44100/48000/96000/192000 四个块; 其中 96000 与
    192000 块全零 (native-side.md §3.3: 块 2/3 共 2706 个 int 全为 0)。
    """
    path = (Path(peq_json) if peq_json is not None
            else Path(__file__).with_name("peq_presets.json"))
    if not path.exists():
        raise FileNotFoundError(
            f"参量 EQ 预设表不存在: {path}")
    table = json.loads(path.read_text())
    return {int(sr): table["blocks"][str(sr)] for sr in table["blocks"]}


class ParamEQPreset:
    """一份 acdb[1] 参量 EQ 预设 (parameter_equalizer_t, 逐采样直接 I 型)。

    与 replica/concert_hall.py 的 ParamEQ 同算法: 每声道输入先
    x gain/8192 (gain 取自预设条目, 44.1k/48k 下均为 8192),
    再跑前 N 段, N = flag>0 的段数 (只取 segs[:N])。
    """

    def __init__(self, preset: dict):
        self.gain_l = preset["gain_left"] / Q13
        self.gain_r = preset["gain_right"] / Q13
        self.segs = []
        for ch in (0, 1):
            key = "segments_left" if ch == 0 else "segments_right"
            segs = preset[key]
            n = sum(1 for s in segs if s[0] > 0)
            self.segs.append([
                (s[1] / Q28, s[2] / Q28, s[3] / Q28, s[4] / Q28, s[5] / Q28)
                for s in segs[:n]
            ])
        self.state = [
            [[0.0, 0.0, 0.0, 0.0] for _ in self.segs[ch]]
            for ch in (0, 1)
        ]

    def process_frame(self, lin: float, rin: float):
        out = []
        for ch, x in ((0, lin), (1, rin)):
            x = x * (self.gain_l if ch == 0 else self.gain_r)
            for i, (b0, b1, b2, a1s, a2s) in enumerate(self.segs[ch]):
                x1, x2, y1, y2 = self.state[ch][i]
                y = b0 * x + b1 * x1 + b2 * x2 + a1s * y1 + a2s * y2
                self.state[ch][i] = [x, x1, y, y1]
                x = y
            out.append(x)
        return out[0], out[1]


def peq_overlay(acdb1: int, sample_rate: int, peq_json=None):
    """acdb[1] 叠加: 返回 (ParamEQPreset 或 None, 说明 dict)。

    全零块的处理 (96k/192k, v0.5.0 已证实, 不再是 bypass):
    预设条目的 gain 与全部 60+60 个系数 int 全为 0。但 native 并不是
    bypass——`vivo_hp_effect_update_parameter` (Ghidra 0x1273f0) 在
    mode ∉ {3,5} 且 acdb[1] ∈ 1..22 时, 先 `parameter_equalizer_reset`
    再 `setstatus(PEQ, 1)`, 然后把 gain 与系数从
    `0x134aec + sr_type*0x2a48 + (acdb1-1)*0x1ec` 原样拷进 PEQ——
    sr_type 直接乘, **无任何钳制 / fallback 分支** (与图示 EQ 分发器
    `equalizer_set_param_index` 0x113694 的显式分支形成对比, 那边
    192k 确实落到 48k)。96k/192k 下拷进去的是全零条目: gain_L =
    gain_R = 0, 活跃段 0 段。`core_process` (0x1280bc) 见 PEQ status=1
    就跑 PEQ (不跑图示 EQ), 而 `parameter_equalizer_process_stereo`
    (0x11dac4) 先算 `(gain * in) >> 13` = 0, 再因 0 活跃段跳过全部
    biquad——输出恒为 0, 即**静音, 不是 bypass**。这里如实实现:
    返回 gain 0 / 0 段的 ParamEQPreset (process_frame 乘 0 即静音),
    不再返回 None。96k/192k 下 acdb[1] 的行为至此与 native 一致。
    另: 全零块已逐字节核对 (.so 文件偏移 0x34aec + 块*0x2a48: 96k 块
    22 个预设全零; 192k 块 1..21 号全零, 22 号仅末尾 4 字节填充为
    后续字符串 "vivo..." 的前 4 字节, 功能字段全零)。
    """
    if not 1 <= acdb1 <= 22:
        raise ValueError(f"acdb[1] 预设号须在 1..22, 得到 {acdb1}")
    presets = load_peq_presets(peq_json)
    if sample_rate not in presets:
        raise ValueError(
            f"参量 EQ 预设表没有 {sample_rate} Hz 块, 得到 {sorted(presets)}")
    preset = presets[sample_rate][acdb1 - 1]
    all_zero = (preset["gain_left"] == 0 and preset["gain_right"] == 0
                and all(c == 0 for seg in preset["segments_left"]
                        for c in seg)
                and all(c == 0 for seg in preset["segments_right"]
                        for c in seg))
    if all_zero:
        return ParamEQPreset(preset), dict(
            acdb1=acdb1, sample_rate=sample_rate,
            overlay="applied_zero_gain_silence",
            reason="preset block all zero: native update_parameter "
                   "(0x1273f0) still enables PEQ (status=1) and loads "
                   "gain 0, so parameter_equalizer_process_stereo "
                   "(0x11dac4) outputs silence ((gain*in)>>13 = 0, "
                   "0 active segments); no fallback to the 48k table "
                   "(sr_type is used directly, no clamp branch).")
    return ParamEQPreset(preset), dict(
        acdb1=acdb1, sample_rate=sample_rate, overlay="applied",
        gain_left=preset["gain_left"], gain_right=preset["gain_right"],
        active_segments_left=sum(1 for s in preset["segments_left"]
                                 if s[0] > 0))
