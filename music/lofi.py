#!/usr/bin/env python3
"""vivo 音乐 lofi (mode 8) Python 复现 (float64 转写).

依据 (不要自己编参数, 全部来自反编译报告与 .so):
  - REPORT.md §3.5 / work/native-side.md §6.1 (lofi_process / lofi_init)
  - work/ghidra-out/lofi_process.c / lofi_init.c / butter*.c /
    butter_setparameter.c / lookup_butter_table.c
  - 爆音波形表: .so Ghidra 地址 0x134070 (文件偏移 0x34070), 36 个 float,
    见同目录 lofi_tables.json (本模块内嵌同一份表, 导入时与 JSON 逐项核对,
    若 JSON 存在但不一致则报 ValueError, 不静默用错表)

链路 (lofi_process, 每块 240 帧, 输入为 24-bit 域 int32, ×2^-23 转 float):
  1. 音乐: L/R 各过 Butterworth 带通 800-10000 Hz, order 2
  2. 噪声: 每采样 12 次 rand() 求和的 Irwin-Hall 近似高斯
         n = (sum_{i=1..12} rand()*2^-31 - 6.0) * 0.25   (σ ≈ 0.25)
         再 × 0.15 (噪声电平, lofi_init [399], .so 内 float 0.15 已核对)
         过 Butterworth 低通后与音乐相加 (同一份单声道噪声加到左右)
  3. 爆音: 每块抽两次独立高斯值 g1, g2 (同上式, ×0.25);
         若 g2 > 0.5: out_L[0..35] += pop_table[i] * g1
         若 g1 > 0.5: out_R[0..35] += pop_table[i] * g2
         (注意交叉: 左声道的触发用 g2、幅度用 g1, 右声道反之,
         这是 lofi_process.c 末尾的原样逻辑, 不是笔误)
         触发概率约 2.3%/块/声道 (高斯 2σ); 240 帧/块 @48k → 约 4.6 次/秒/声道
  4. float × 2^23 回 int32 (本模块返回 float64, 不做 int 量化)
  总增益 mode 8 = 0x2000 (1.0, REPORT §1.4)

Butterworth 实现 (见下 "转写对照"):
  - 低通 (噪声滤波): 按 butter_low.c 逐字转写, order 2, 查表
    [1, √2, 1] (Butterworth 二阶多项式; √2 常量在 .so 文件偏移 0xd308,
    即 Ghidra 0x10d308, 已核对)。转写出的系数与 scipy.signal.butter(2, fc,
    btype='lowpass', fs=sr) 逐项一致 (最大差 2e-16, 48k 下 300/800 Hz 均已验证),
    所以低通没有用替代实现。
  - 带通 (音乐滤波): butter_bandpass() 在 ghidra-out 里没有单独的 .c 文件
    (只在 butter.c 里被调用), 无法逐字转写, 故用
    scipy.signal.butter(2, [800, 10000], btype='bandpass', fs=sr) 替代。
    这是同一设计 (二阶 Butterworth 原型经双线性变换), 且低通的转写与 scipy
    逐项一致, 支持两者等价; 若以后拿到 butter_bandpass.c, 可直接换掉
    _bandpass_sos() 而不改链路。
  滤波都用 scipy.signal.sosfilt (带 zi 状态跨块连续), 与 native 的
  butter_process 直接 I 型是同一传递函数 (系数相同、零初始状态,
  输出只差 float 舍入)。

噪声低通截止频率 -- 与报告不一致处, 如实记录 (见下):
  REPORT §6.1 / native-side §6.1 写噪声低通是 800 Hz, 但 lofi_init.c 原文是
  butter_setparameter(fs, 300, 800, butter, 2, 0), 而 butter_setparameter.c
  把第 2 个频率参数 (param_3 = 300) 存为 +0x40, butter.c 的 type=0 分支
  把 +0x40 传给 butter_low 作截止频率 (param_4 = 800 只存为 +0x38,
  低通分支不用它)。所以 native 代码实际用的是 300 Hz 低通, 不是 800 Hz。
  本模块默认 NOISE_LOWPASS_HZ = 300 (代码为准), 构造参数 noise_lowpass_hz
  可改回 800 做对照; describe() 会报告实际用的值, 验证脚本会实测噪声的
  -3 dB 点。

随机数: native 用 C 库 rand() (glibc, RAND_MAX = 2^31-1, rand()*2^-31 ∈ [0,1))。
本模块用 numpy Generator (PCG64) 的 uniform [0,1) 抽同一分布, 序列与 glibc
rand() 不同, 但统计特性相同; seed 固定 (默认 0) 保证验证可复现。
每块的抽取顺序与 native 一致: 先整块的噪声 (每采样 12 次), 再两次爆音高斯值。

只支持 44.1 kHz / 48 kHz / 96 kHz / 192 kHz 立体声 (n, 2) float64 输入。
Butterworth 滤波器按 fs 参数设计, 采样率只改变频率标度, 无查表;
800-10000 Hz 音乐带通与 300 Hz 噪声低通在 96k/192k 下照常用同一
Hz 值。爆音与噪声的块结构 (240 帧/块) 是采样数, 不随采样率变。
"""
import argparse
import json
import sys
import wave
from pathlib import Path

import numpy as np
from scipy import signal

# --- lofi 常数 (lofi_init.c / lofi_process.c) --------------------------------
BLOCK_FRAMES = 240          # 每块 240 帧 (wrapper+0x1c = 0xf0)
MUSIC_BP_LOW = 800.0        # 音乐带通下限 (Hz)
MUSIC_BP_HIGH = 10000.0     # 音乐带通上限 (Hz)
MUSIC_BP_ORDER = 2
# 噪声低通截止: 见模块头 "与报告不一致处" -- native 代码实际用 300 Hz。
# (REPORT §6.1 写 800 Hz 是误读; lofi_init.c 传的是 (300, 800), 低通分支
#  只用第 1 个参数 300。) 构造参数 noise_lowpass_hz 可覆盖。
NOISE_LOWPASS_HZ = 300.0
NOISE_LOWPASS_ORDER = 2
NOISE_LEVEL = 0.15          # lofi_init [399]; .so 内 float 0.15 已核对
POP_THRESHOLD = 0.5         # lofi_init [400] = 0x3f000000
POP_LEN = 36

# mode 8 总增益 (compressor volume): 0x2000 / 8192 = 1.0
TOTAL_GAIN_MODE8 = 0x2000 / 8192.0

# 爆音波形表 (.so Ghidra 0x134070, 文件偏移 0x34070; 与 lofi_tables.json 同源,
# 全 float32 精度, 不要四舍五入 -- 报告里的 4 位小数只是显示)
POP_TABLE = [
    0.01272599957883358, 0.01690700091421604, 0.023375999182462692,
    0.033417001366615295, 0.04672199860215187, 0.06536900252103806,
    0.09085100144147873, 0.12567099928855896, 0.16912800073623657,
    0.2139890044927597, 0.217957004904747, 0.17465199530124664,
    0.13443000614643097, 0.10516399890184402, 0.08212299644947052,
    0.05169700086116791, 0.012206999585032463, -0.029663000255823135,
    -0.06646700203418732, -0.09323100000619888, -0.10955800116062164,
    -0.11685200035572052, -0.1167910024523735, -0.11202999949455261,
    -0.10476700216531754, -0.09567300230264664, -0.08569300174713135,
    -0.07516500353813171, -0.06460600346326828, -0.05419899895787239,
    -0.0442500002682209, -0.03512600064277649, -0.027039000764489174,
    -0.019744999706745148, -0.013000000268220901, -0.006988999899476767,
]


def _check_pop_table_against_json():
    """若同目录 lofi_tables.json 存在, 核对内嵌爆音表与之逐项一致."""
    p = Path(__file__).with_name("lofi_tables.json")
    if not p.exists():
        return
    table = json.loads(p.read_text())["pop_table"]["values"]
    if len(table) != len(POP_TABLE) or any(
            abs(a - b) > 1e-6 for a, b in zip(table, POP_TABLE)):
        raise ValueError(
            "内嵌爆音表与 lofi_tables.json 不一致, 拒绝运行 (请检查 .so 提取)")


_check_pop_table_against_json()


# --------------------------------------------------------------------------
# Butterworth 系数
# --------------------------------------------------------------------------
def native_lowpass_ba(order: int, fc: float, fs: float):
    """按 butter_low.c 逐字转写的二阶低通系数 (b, a), a[0] = 1.

    butter_low(order, table, K, 2*fs, b, a), 其中 K = tan(ω/2)*2*fs,
    ω = 2π*fc/fs, table 为 Butterworth 多项式系数:
      order 2: table = [1, √2, 1]  (s^2 + √2·s + 1; √2 常量在 .so 偏移 0xd308)
      a0 = (2fs/K)^2·1 + (2fs/K)·√2 + 1
      b  = [1, 2, 1] / a0
      a  = [1, 2·(1-(2fs/K)^2)/a0, ((2fs/K)^2+1-(2fs/K)·√2)/a0]
    只支持 order 2 (lofi 只用 order 2); 已验证与 scipy.signal.butter
    (2, fc, btype='lowpass', fs=fs) 逐项一致 (最大差 2e-16)。
    """
    if order != 2:
        raise ValueError("native_lowpass_ba 只转写了 order 2 (lofi 只用 order 2)")
    k = 2.0 * fs * np.tan(np.pi * fc / fs)  # butter_setparameter 的 +0x40
    ratio = (2.0 * fs) / k                  # = 1 / tan(ω/2), butter_low 的 param_4/param_3
    local30 = ratio * np.sqrt(2.0)          # (param_4/param_3) * table[1]
    local28 = ratio ** 2 * 1.0              # (param_4/param_3)^2 * table[2]
    a0 = local30 + 1.0 + local28
    b = np.array([1.0, 2.0, 1.0]) / a0
    a = np.array([1.0, 2.0 * (1.0 - local28) / a0,
                  (local28 + 1.0 - local30) / a0])
    return b, a


def _bandpass_sos(fs: float):
    """音乐带通 800-10000 Hz, order 2 -- scipy 替代实现, 见模块头。

    butter_bandpass() 在 ghidra-out 里没有单独的 .c 文件, 无法逐字转写;
    scipy 用同一设计 (二阶 Butterworth 原型经双线性变换), 输出为 4 阶 SOS
    (与 native butter_process type>=2 分支把阶数翻倍一致)。
    """
    return signal.butter(MUSIC_BP_ORDER, [MUSIC_BP_LOW, MUSIC_BP_HIGH],
                         btype="bandpass", fs=fs, output="sos")


def _lowpass_sos(fc: float, fs: float):
    """噪声低通 -- 用上面转写的 native 系数, 再转 SOS (同一传递函数)。"""
    b, a = native_lowpass_ba(NOISE_LOWPASS_ORDER, fc, fs)
    return signal.tf2sos(b, a)


# --------------------------------------------------------------------------
# lofi 效果器
# --------------------------------------------------------------------------
class Lofi:
    """lofi (mode 8): 带限音乐 + 低通噪声 + 随机爆音。"""

    def __init__(self, sample_rate: int = 48000, seed: int | None = 0,
                 noise_lowpass_hz: float = NOISE_LOWPASS_HZ):
        if sample_rate not in (44100, 48000, 96000, 192000):
            raise ValueError(
                f"采样率 {sample_rate} 不支持: lofi 只支持 "
                "44.1k/48k/96k/192k。")
        self.sample_rate = sample_rate
        self.seed = 0 if seed is None else seed
        self.noise_lowpass_hz = float(noise_lowpass_hz)
        self.total_gain = TOTAL_GAIN_MODE8  # 1.0
        self.rng = np.random.default_rng(self.seed)
        # 三个 Butterworth: 音乐带通 L/R 各一 (状态独立), 噪声低通一个
        self._bp_sos = _bandpass_sos(sample_rate)
        self._bp_zi = [signal.sosfilt_zi(self._bp_sos) * 0.0,
                       signal.sosfilt_zi(self._bp_sos) * 0.0]
        self._lp_sos = _lowpass_sos(self.noise_lowpass_hz, sample_rate)
        self._lp_zi = signal.sosfilt_zi(self._lp_sos) * 0.0
        self._pop = np.array(POP_TABLE, dtype=np.float64)
        # 爆音计数 (验证用): 每声道触发次数与每次的 g 值
        self.pop_count_l = 0
        self.pop_count_r = 0
        self.pop_events = []  # (block_index, channel, g_trigger, g_amplitude)
        self._block_index = 0

    def _gauss(self) -> float:
        """一次 Irwin-Hall 近似高斯: (sum 12×U[0,1) - 6) * 0.25, σ≈0.25。"""
        return float((self.rng.random(12).sum() - 6.0) * 0.25)

    def _noise_block(self, n: int) -> np.ndarray:
        """一整块的噪声 (未滤波): 每采样 12 次 rand(), ×0.25, 再 ×0.15 电平。"""
        u = self.rng.random((n, 12)).sum(axis=1)  # sum 12×U[0,1)
        return NOISE_LEVEL * 0.25 * (u - 6.0)

    def describe(self) -> dict:
        return dict(
            mode=8, effect="lofi", sample_rate=self.sample_rate, seed=self.seed,
            music_bandpass_hz=[MUSIC_BP_LOW, MUSIC_BP_HIGH],
            music_bandpass_order=MUSIC_BP_ORDER,
            music_bandpass_impl="scipy.signal.butter (替代, 见模块头)",
            noise_lowpass_hz=self.noise_lowpass_hz,
            noise_lowpass_order=NOISE_LOWPASS_ORDER,
            noise_lowpass_impl="native butter_low.c 转写 (与 scipy 差 < 2e-16)",
            noise_level=NOISE_LEVEL, pop_threshold=POP_THRESHOLD,
            pop_table_len=POP_LEN, total_gain=self.total_gain,
            pop_count_l=self.pop_count_l, pop_count_r=self.pop_count_r,
            blocks_processed=self._block_index)

    def process(self, audio: np.ndarray) -> np.ndarray:
        """audio: float64 (n, 2), 值域约 [-1, 1]; 返回同 shape 的 float64。

        按 240 帧分块处理 (native 每块 240 帧); 滤波器状态跨块连续,
        最后一块不足 240 帧也按一块处理 (仍抽一次爆音)。
        """
        if audio.ndim != 2 or audio.shape[1] != 2:
            raise ValueError("输入须为 (n, 2) 立体声 float 数组")
        out = np.empty_like(audio, dtype=np.float64)
        n_total = audio.shape[0]
        for start in range(0, n_total, BLOCK_FRAMES):
            blk = audio[start:start + BLOCK_FRAMES]
            n = blk.shape[0]
            # 1. 音乐过带通 (L/R 各自独立的状态)
            mus = np.empty_like(blk)
            for ch in (0, 1):
                mus[:, ch], self._bp_zi[ch] = signal.sosfilt(
                    self._bp_sos, blk[:, ch], zi=self._bp_zi[ch])
            # 2. 噪声: 生成 -> 低通 -> 同一份单声道噪声加到左右
            noise = self._noise_block(n)
            noise, self._lp_zi = signal.sosfilt(
                self._lp_sos, noise, zi=self._lp_zi)
            out_blk = mus + noise[:, None]
            # 3. 爆音: 两次独立高斯值, 交叉触发/幅度 (lofi_process.c 原样)
            g1 = self._gauss()
            g2 = self._gauss()
            m = min(POP_LEN, n)
            if g2 > POP_THRESHOLD:
                out_blk[:m, 0] += self._pop[:m] * g1
                self.pop_count_l += 1
                self.pop_events.append((self._block_index, "L", g2, g1))
            if g1 > POP_THRESHOLD:
                out_blk[:m, 1] += self._pop[:m] * g2
                self.pop_count_r += 1
                self.pop_events.append((self._block_index, "R", g1, g2))
            out[start:start + n] = out_blk * self.total_gain
            self._block_index += 1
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


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="vivo 音乐 lofi (mode 8) Python 复现")
    ap.add_argument("input", help="输入 WAV (44.1k/48k/96k/192k, 单声道或立体声)")
    ap.add_argument("output", help="输出 WAV (16-bit 立体声)")
    ap.add_argument("--seed", type=int, default=0, help="随机种子 (默认 0, 可复现)")
    ap.add_argument("--noise-lowpass-hz", type=float, default=NOISE_LOWPASS_HZ,
                    help="噪声低通截止 Hz (默认 300, 见模块头与报告不一致处; 可改 800 对照)")
    args = ap.parse_args(argv)

    sr, audio = read_wav(Path(args.input))
    fx = Lofi(sample_rate=sr, seed=args.seed,
              noise_lowpass_hz=args.noise_lowpass_hz)
    print(json.dumps(fx.describe(), indent=2, ensure_ascii=False))
    out = fx.process(audio)
    clipped = write_wav(Path(args.output), sr, out)
    print(f"in: {args.input} ({sr} Hz, {audio.shape[0]} 帧, "
          f"峰值 {float(np.max(np.abs(audio))):.4f})")
    print(f"out: {args.output} (峰值 {float(np.max(np.abs(out))):.4f}, "
          f"RMS {float(np.sqrt(np.mean(out ** 2))):.4f}, 削波点数 {clipped}, "
          f"爆音 L {fx.pop_count_l} 次 / R {fx.pop_count_r} 次)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
