#!/usr/bin/env python3
"""svc.py 的自洽测试 (没有真实 vivo 机器可对照, 只验内部一致性)。
跑: python3 test_svc.py"""
import math
import sys

import numpy as np

import os

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import svc
from svc import SmartVolumeControl, _sqrt_fixed, apply_svc

fails = []


def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + ((" | " + str(detail)) if detail else ""))
    if not cond:
        fails.append(name)


# 1. set_level(0x2000) 与 init 的 DAT 写值互证
s = SmartVolumeControl()
check("init level=0x2000", s.level == 0x2000)
check("init threshold=0x40290", s.threshold == 0x40290, hex(s.threshold))
check("init ref=0x40290cb", s.ref == 0x40290CB, hex(s.ref))
check("init smoothed=0x100a432", s.smoothed == 0x100A432, hex(s.smoothed))
check("init status=0 (默认关闭)", s.status == 0)
check("init cur_gain=0", s.cur_gain == 0)
check("init peak=0", s.peak == 0)
s2 = SmartVolumeControl()
s2.set_level(0x1000)
check("set_level(0x1000) threshold 减半平方",
      s2.threshold == (0x1000 ** 2 * svc.LEVEL_K) >> 34, hex(s2.threshold))
check("set_level 改写 smoothed", s2.smoothed == (0x1000 ** 2 * svc.LEVEL_K) >> 28)

# 2. sqrt_fixed 与 math.isqrt 逐值比对
bad = [p for p in range(0, 65026) if _sqrt_fixed(p) != math.isqrt(p)]
check("sqrt_fixed 0..65025 == isqrt", not bad, bad[:5])
check("sqrt_fixed 大输入恒 255", all(_sqrt_fixed(p) == 255 for p in
      [65026, 100000, 10 ** 6, 2 ** 31 - 1, 2 ** 32 - 1]))

# 3. IIR 直流增益 1.0: 常数输入 -> 输出收敛到输入 (直接测 _IIR32,
#    不走 SVC: 常数信号过 SVC 会触发增益逻辑, 不是滤波器本身的增益)
for sr in (0, 1, 2):
    for fi in range(3):
        iir = svc._IIR32(svc.IIR_COEF[sr][fi])
        last = 0
        for _ in range(4800):
            last = iir.process(100000)
        check(f"sr{sr} filt{fi} 直流增益~1.0", abs(last - 100000) < 200,
              f"last={last}")
    # 顺带: 安静直流过 SVC 整机: 能量不超阈值 -> 增益冻结在初始 0,
    # 输出恒为 0 (冷启动静音, 见 SVC_REPORT.md §4)。这是转写原样的
    # 行为, 不是 bug: cur_gain 初值 0, 只有超阈值的块才能把它抬起来。
    sv = SmartVolumeControl(sample_rate_type=sr)
    sv.set_status(1)
    x = np.full(4800, 100000, dtype=np.int32)
    ol, _ = sv.process_int24(x, x)
    check(f"sr{sr} 安静直流保持静音 (冻结在 0)", sv.cur_gain == 0
          and int(ol[-1]) == 0, f"cur_gain={sv.cur_gain:#x}")
    # 大声直流则能抬起增益
    x = np.full(4800, 4000000, dtype=np.int32)
    ol, _ = sv.process_int24(x, x)
    check(f"sr{sr} 大声直流抬起增益", sv.cur_gain > 0,
          f"cur_gain={sv.cur_gain:#x} last_out={int(ol[-1])}")

# 4. 静音进 -> 静音出, 状态不动
sv = SmartVolumeControl()
sv.set_status(1)
z = np.zeros(2400, dtype=np.int32)
ol, orr = sv.process_int24(z, z)
check("静音输出全 0", np.all(ol == 0) and np.all(orr == 0))
check("静音 cur_gain 保持 0", sv.cur_gain == 0)
check("静音 smoothed 不变", sv.smoothed == 0x100A432)

# 5. 默认关闭 = 直通
rng = np.random.default_rng(0)
audio = rng.uniform(-0.5, 0.5, size=(4800, 2))
out = apply_svc(audio)  # enabled=False 默认
check("默认关闭原样返回", np.array_equal(out, audio))
sv = SmartVolumeControl()
out2 = sv.process(audio)  # status=0
check("status=0 process 直通", np.array_equal(out2, audio))

# 6. 开启后: 大声正弦, 输出有界、增益收敛到 1.0 附近、不崩
t = np.arange(48000) / 48000.0
sig = (0.9 * np.sin(2 * np.pi * 1000 * t))[:, None] * np.ones((1, 2))
sv = SmartVolumeControl()
sv.set_status(1)
out = sv.process(sig)
check("大声正弦输出有界 |x|<=1", np.max(np.abs(out)) <= 1.0 + 1e-9,
      float(np.max(np.abs(out))))
check("大声正弦增益曾启动", sv.cur_gain > 0, hex(sv.cur_gain))
check("大声正弦输出非零", np.max(np.abs(out)) > 0.1)
# 确定性: 同一输入两次结果一致
sv_a = SmartVolumeControl(); sv_a.set_status(1)
sv_b = SmartVolumeControl(); sv_b.set_status(1)
check("确定性", np.array_equal(sv_a.process(sig), sv_b.process(sig)))

# 7. 小声信号: E 超阈值时 SVC 会往上提增益 (向参考能量靠拢),
#    而不是冻结在 1.0; 检查提增益后输出仍有界、且增益 > 1.0。
#    注意: 启动时 cur_gain 从 0 淡入, 前段会被压; 只看后半段。
sig_q = (0.05 * np.sin(2 * np.pi * 440 * t))[:, None] * np.ones((1, 2))
sv = SmartVolumeControl(); sv.set_status(1)
out = sv.process(sig_q)
tail_in, tail_out = sig_q[24000:], out[24000:]
ratio = np.max(np.abs(tail_out)) / max(np.max(np.abs(tail_in)), 1e-12)
check("小声信号后半段被提增益 (1x..4.5x)", 1.0 < ratio < 4.5,
      round(float(ratio), 4))
check("小声信号 cur_gain > 1.0", sv.cur_gain > 0x20000, hex(sv.cur_gain))

# 8. reset(): 平滑能量/峰值/当前增益清 0, level 不变
sv = SmartVolumeControl(); sv.set_status(1)
sv.process(sig)
assert sv.smoothed != 0 or sv.cur_gain != 0
sv.reset()
check("reset smoothed=0", sv.smoothed == 0)
check("reset peak=0", sv.peak == 0)
check("reset cur_gain=0", sv.cur_gain == 0)
check("reset 不动 level", sv.level == 0x2000)
check("reset 不动 threshold", sv.threshold == 0x40290)

# 9. n=0 不崩; 任意长度 (非 240 倍数) 不崩
sv = SmartVolumeControl(); sv.set_status(1)
ol, orr = sv.process_int24(np.zeros(0, dtype=np.int32), np.zeros(0, dtype=np.int32))
check("n=0 返回空", len(ol) == 0 and len(orr) == 0)
x = (np.sin(np.arange(100) * 0.1) * 100000).astype(np.int32)
ol, orr = sv.process_int24(x, x)
check("n=100 不崩且等长", len(ol) == 100)

# 10. set_sample_rate 换系数 (三档不同)
sv = SmartVolumeControl(sample_rate_type=1)
c48 = [list(f.coef) for f in sv.iir_l]
sv.set_sample_rate(0)
c44 = [list(f.coef) for f in sv.iir_l]
sv.set_sample_rate(2)
c96 = [list(f.coef) for f in sv.iir_l]
check("三档采样率系数不同", c48 != c44 and c44 != c96 and c48 != c96)
check("sr3 回落到 48k 组", (sv.set_sample_rate(3), [list(f.coef) for f in sv.iir_l])[1] == c48)

print()
print("FAILURES:" if fails else "ALL PASS", fails if fails else "")
sys.exit(1 if fails else 0)
