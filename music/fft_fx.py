#!/usr/bin/env python3
"""vivo 音乐 FFT 音效 Python 复现 (float64 转写): mode 6 fivepone (5.1 上混),
mode 7 ultra_freq, mode 9 rotate (3D 旋转).

依据 (不要自己编参数, 全部来自反编译报告与 .so):
  - /home/hatch/workspace/rea-music-effects/REPORT.md §3.4
  - /home/hatch/workspace/rea-music-effects/work/native-side.md §5.2/§5.3/§5.4
  - work/ghidra-out/: fivepone_init.c, fivepone_process.c,
    rotate_init.c, rotate_process.c, ultra_freq_init.c,
    ultra_freq_process.c, fft_do_process.c, fft_int_init.c
  - 表: replica-all/fft_tables.npz (+ fft_tables.json), 由
    extract_fft_tables.py 从 libvivomusicvafx.so 提取
    (SHA-256 f368b7a6374dab8e4185cd42558f6e44692c2b7a144b72b7503657283a6ec16d)

共享块 FFT 引擎 (三者同族, 与 native 逐项对照):
  输入 int32 --x2^-23--> float, 写延迟线; 每 hop=N/2 个新采样满一块时:
  实数打包 FFT (偶位放信号、奇位置 0) -> 位反转 -> 基 2 迭代蝶形
  (twiddle 用 cosf/sinf 递推) -> 逐 bin 复数乘法 -> 高频 bin 置 0
  -> bin 0 x0.5 -> 位反转 -> IFFT -> 交叠相加 -> x2^23 回 int32。
  本实现用 numpy.fft.fft / ifft 代替手工蝶形: 二者是同一个 DFT,
  均为 e^{-i*theta} 正变换 / e^{+i*theta} 逆变换、均不归一化
  (numpy ifft 自带 1/N, 这里乘回 N), 所以数值等价 (只差 float32/
  float64 舍入)。输入是实信号, 故正变换的 0..N/2 bin 与
  numpy.fft.fft 的 0..N/2 bin 相同; 逆变换取实部。
  关键: native 的 IFFT 前把 N/2+1..N-1 bin 置 0 (不是共轭对称),
  所以中段 bin 只贡献一次 (而标准实数 irfft 会贡献两次); 用全复数
  fft/ifft + 取实部正好复现这一点, 不用 rfft/irfft 的修正因子。
  延迟线 / ready 缓冲 / OLA 缓冲 / 写指针的推进方式与 .c 逐字对应
  (见 _BlockFftEngine), 包括 N 采样 (2 hop) 的输出延迟: 一帧的后半
  只有在下一块的 OLA 左移后才进入 ready 缓冲 (identity 配置下实测
  脉冲在输入后第 N 个采样以幅值 1.0 出现, 见 verify_fft_fx.py)。

定点/缩放约定: 内部音频为 24-bit int32, 输入 x2^-23 转 float,
输出钳制到 [-1, 1] 再 x2^23 回 int32。本复现的 process() 以 float64
(n, 2) 为接口、值域 [-1, 1], 即已经是 x2^-23 后的 float 域, 所以
2^±23 缩放在接口处是恒等; 输出仍按 native 做 [-1, 1] 钳制
(对应 int32 饱和), 内部 ready/OLA 缓冲不钳制。
总增益 (compressor volume, Q13, 0x2000=1.0; REPORT §1.4) 以属性
``total_gain`` 暴露, 不在 process() 内应用: mode 6 = 0x2000,
mode 7 = 0x2000, mode 9 = 0x1430/8192。

只支持 44.1 kHz / 48 kHz / 96 kHz / 192 kHz (声道数必须为 2)。
FFT 点数 (fivepone 1024 / rotate 512 / ultra 512) 与 hop 是写死的
采样数, 不随采样率变 (native-side.md §5.2-§5.4); ultra 的
[0x2d]/[0x2e] slew 除数与 6000 Hz bin 号按 sr 公式算
(rise = sr*100//256000, fall = sr*700//256000,
bin6000 = int(512*6000/sr): 96k 下为 37/262/32, 192k 下为 75/525/16),
fivepone/rotate 的系数表与采样率无关。

用法:
  from fft_fx import Fivepone, UltraFreq, Rotate
  fx = Rotate(sample_rate=48000)
  out = fx.process(audio)          # audio: float64 (n, 2), 返回同 shape
  print(fx.describe())             # 含 "partial": 未确认事项清单
"""
import json
import math
import struct
from pathlib import Path

import numpy as np

# ---------------------------------------------------------------------------
# 常数 (全部来自 .so / 报告, 见各类的注释)
# ---------------------------------------------------------------------------
Q13 = 8192.0
SCALE_IN = 2.0 ** -23   # int32 -> float (native DAT 0x117a48 / 0x121950 / 0x1266e8)
SCALE_OUT = 2.0 ** 23   # float -> int32 (native DAT 0x117a70 / 0x121980 / 0x126700)
# mode 总增益 (compressor volume, Q13; REPORT §1.4 / native-side.md §1.3)
TOTAL_GAIN_MODE6 = 0x2000 / Q13   # fivepone
TOTAL_GAIN_MODE7 = 0x2000 / Q13   # ultra_freq
TOTAL_GAIN_MODE9 = 0x1430 / Q13   # rotate

# ultra_freq 常数 (ultra_freq_init.c, DAT_00125078..8c, float32 原值)
ULTRA_THRESHOLD = float(np.float32(0.0455))   # +0xa0: 0.045523952692747116
ULTRA_SHIFT_BASE = float(np.float32(22.26))   # +0xac: 22.260000228881836
ULTRA_SHIFT_SLOPE = float(np.float32(0.1))    # +0xa8: 0.10000000149011612
ULTRA_RAMP_DB = -50.0                          # +0xb0
ULTRA_BIN6000_HZ = 6000.0                      # +0x26/+0x27 的 bin 号来源


def _load_tables(path=None):
    """读 replica-all/fft_tables.npz (float32), 返回 dict[str, ndarray]."""
    if path is None:
        path = Path(__file__).with_name("fft_tables.npz")
    else:
        path = Path(path)
    if not path.exists():
        raise FileNotFoundError(
            f"FFT 系数表不存在: {path}\n"
            "先跑 python3 extract_fft_tables.py (从 libvivomusicvafx.so 提取)。")
    with np.load(path) as z:
        return {k: z[k] for k in z.files}


# ---------------------------------------------------------------------------
# 共享块 FFT 引擎
# ---------------------------------------------------------------------------
class _BlockFftEngine:
    """三者同族的块 FFT 引擎 (fivepone/rotate/ultra_freq_process.c 共用结构).

    状态 (每声道一套, 全部 calloc 置 0, 与 *_init.c 的 calloc 对应):
      delay  (N floats): 输入延迟线; 写指针 w 从 hop 起, 到 N 时回 hop
                         并触发一块 FFT; 块尾 delay[0:hop] = delay[hop:N]
      ready  (hop floats): 已就绪的输出采样; 每采样读 ready[w-hop]
      ola    (N floats): 交叠相加缓冲; 每块 ola += 帧*窗*增益,
                         然后 ready = ola[:hop], ola 左移 hop 并补 0
    每块触发后由子类的 _block_fft() 做 FFT/逐 bin 操作/IFFT, 返回两路
    实帧; process() 内部按“段”向量化: 每段是到下一次块触发为止的连续
    采样, 段内延迟线写与 ready 读都是连续切片, 与 .c 的逐采样循环等价。
    """

    def __init__(self, n: int, window: np.ndarray, ola_gain: float):
        self._N = int(n)
        self._hop = self._N // 2
        self._win = np.asarray(window, dtype=np.float64)
        if self._win.shape != (self._N,):
            raise ValueError(f"窗长须为 N={self._N}, 得到 {self._win.shape}")
        self._ola_gain = float(ola_gain)
        self._delay_l = np.zeros(self._N)
        self._delay_r = np.zeros(self._N)
        self._ready_l = np.zeros(self._hop)
        self._ready_r = np.zeros(self._hop)
        self._ola_l = np.zeros(self._N)
        self._ola_r = np.zeros(self._N)
        self._wptr = self._hop  # 写指针初值 = hop (init [0xb] = N/2)
        self.blocks = 0         # 已处理块数 (native +0x08 计数器, 仅诊断用)

    def reset(self):
        """回到 init 后的全零状态 (写指针 = hop, 其余全 0)。"""
        self._delay_l.fill(0.0)
        self._delay_r.fill(0.0)
        self._ready_l.fill(0.0)
        self._ready_r.fill(0.0)
        self._ola_l.fill(0.0)
        self._ola_r.fill(0.0)
        self._wptr = self._hop
        self.blocks = 0

    # -- 子类实现: 对当前 delay 线做 FFT/逐 bin 操作/IFFT, 返回两路实帧 --
    def _block_fft(self):
        raise NotImplementedError

    def _fire_block(self):
        """一块 FFT + 交叠相加 + ready 填充 + 缓冲移位 (三者相同)。"""
        frame_l, frame_r = self._block_fft()
        win = self._win
        g = self._ola_gain
        # OLA: ola += IFFT实部 * 窗(合成窗, 与分析窗同一张表) * 增益 2/N
        self._ola_l += frame_l * win * g
        self._ola_r += frame_r * win * g
        # ready = ola 前 hop 个采样 (native: +0x58 -> +0x48 的 256/512 float 拷贝)
        self._ready_l[:] = self._ola_l[:self._hop]
        self._ready_r[:] = self._ola_r[:self._hop]
        # OLA 缓冲左移 hop (native memmove), 尾部补 0
        self._ola_l[:-self._hop] = self._ola_l[self._hop:]
        self._ola_l[-self._hop:] = 0.0
        self._ola_r[:-self._hop] = self._ola_r[self._hop:]
        self._ola_r[-self._hop:] = 0.0
        # 延迟线左移 hop (native: delay[0:hop] = delay[hop:N])
        self._delay_l[:self._hop] = self._delay_l[self._hop:]
        self._delay_r[:self._hop] = self._delay_r[self._hop:]
        self.blocks += 1

    def process(self, audio: np.ndarray) -> np.ndarray:
        """audio: float64 (n, 2), 值域约 [-1, 1]; 返回同 shape 的 float64
        (按 native 在转 int32 前钳制到 [-1, 1])。状态跨调用保留。"""
        audio = np.asarray(audio, dtype=np.float64)
        if audio.ndim != 2 or audio.shape[1] != 2:
            raise ValueError("输入须为 (n, 2) 立体声 float 数组")
        n = audio.shape[0]
        out = np.empty_like(audio)
        hop = self._hop
        N = self._N
        i = 0
        while i < n:
            room = N - self._wptr          # 到下一次块触发的采样数
            m = room if room < n - i else n - i
            w0 = self._wptr
            # 写延迟线 (native: delay[w] = in; w++)
            self._delay_l[w0:w0 + m] = audio[i:i + m, 0]
            self._delay_r[w0:w0 + m] = audio[i:i + m, 1]
            # 读 ready 缓冲 (native: out = ready[w - hop])
            r0 = w0 - hop
            out[i:i + m, 0] = self._ready_l[r0:r0 + m]
            out[i:i + m, 1] = self._ready_r[r0:r0 + m]
            self._wptr += m
            i += m
            if self._wptr >= N:
                self._wptr = hop
                self._fire_block()
        # native 输出转换: clamp 到 [-1, 1] 再 x2^23 (饱和到 int32)
        return np.clip(out, -1.0, 1.0)


# ---------------------------------------------------------------------------
# mode 6: fivepone (5.1 上混)
# ---------------------------------------------------------------------------
class Fivepone(_BlockFftEngine):
    """5.1 上混 (mode 6, fivepone_init/process.c)。

    N=1024, hop=512。左右各做一次 FFT, 都用 T1 (正弦窗) 加窗;
    逐 bin 混合 (fivepone_process.c, 循环内两式, 经复数展开核对):
        newL[k] = 0.5 * (XL[k]*T2[k] + XR[k]*T3[k])
        newR[k] = 0.5 * (XL[k]*T3[k] + XR[k]*T2[k])
    其中 T2/T3 为交错复系数 [re0, im0, re1, im1, ...], k=0..512
    (含 Nyquist bin 512); bins 513..1023 置 0; bin 0 再 x0.5;
    IFFT 取实部, 再用 T1 作合成窗交叠相加 (增益 2/N = 1/512)。
    另有 +0x90 的 2048-float 缓冲以系数 1.0 加到两路谱上
    (init [0xb0]=[0xb4]=1.0f), 但它 calloc 后在 .so 内任何代码路径下
    都不被写入, 故恒为 0, 这里以零数组原样保留这一项。
    """

    def __init__(self, sample_rate: int = 48000, tables=None,
                 tables_path=None):
        if sample_rate not in (44100, 48000, 96000, 192000):
            raise ValueError(
                f"采样率 {sample_rate} 不支持: FFT 音效只支持 "
                "44.1k/48k/96k/192k。")
        self.sample_rate = sample_rate
        self.mode = 6
        self.total_gain = TOTAL_GAIN_MODE6  # 0x2000/8192 = 1.0, 不在 process 内应用
        if tables is None:
            tables = _load_tables(tables_path)
        t1 = tables["fivepone_t1"].astype(np.float64)
        t2 = tables["fivepone_t2"].astype(np.float64)
        t3 = tables["fivepone_t3"].astype(np.float64)
        rotmid = tables["rotate_mid"].astype(np.float64)
        # 交错复系数, bins 0..511; bin 512 读出表外 (见 PARTIAL 说明):
        #   T2[1024..1025] = T3[0..1], T3[1024..1025] = rotate_mid[0..1]
        #   (三张表在 .data 里相邻, .c 的循环 k=0..512 照原样越界读)
        self._t2c = np.empty(513, dtype=np.complex128)
        self._t2c[:512] = t2[0::2] + 1j * t2[1::2]
        self._t2c[512] = t3[0] + 1j * t3[1]
        self._t3c = np.empty(513, dtype=np.complex128)
        self._t3c[:512] = t3[0::2] + 1j * t3[1::2]
        self._t3c[512] = rotmid[0] + 1j * rotmid[1]
        # +0x90 辅助缓冲: calloc 全零, .so 内无任何写入路径, 恒为 0
        self._aux90 = np.zeros(2 * 1024)
        super().__init__(1024, t1, 2.0 / 1024.0)

    def _block_fft(self):
        N = self._N
        XL = np.fft.fft(self._win * self._delay_l)
        XR = np.fft.fft(self._win * self._delay_r)
        t2 = self._t2c
        t3 = self._t3c
        ZL = np.zeros(N, dtype=np.complex128)
        ZR = np.zeros(N, dtype=np.complex128)
        ZL[:513] = 0.5 * (XL[:513] * t2 + XR[:513] * t3)
        ZR[:513] = 0.5 * (XL[:513] * t3 + XR[:513] * t2)
        # +0x90 项: x1.0 加到两路 (恒为 0, 保留对应关系; buf90 按交错复数
        # 索引, 即 Z[k] += buf90[2k] + i*buf90[2k+1])
        aux = self._aux90[0:1026:2] + 1j * self._aux90[1:1026:2]
        ZL[:513] += aux
        ZR[:513] += aux
        # bins 513..1023 已为 0; bin 0 x0.5 (三模块共有的反汇编确认行为)
        ZL[0] *= 0.5
        ZR[0] *= 0.5
        yL = (np.fft.ifft(ZL) * N).real
        yR = (np.fft.ifft(ZR) * N).real
        return yL, yR

    def describe(self) -> dict:
        return {
            "mode": 6,
            "name": "fivepone (5.1 上混)",
            "sample_rate": self.sample_rate,
            "N": 1024,
            "hop": 512,
            "window": "fivepone_t1 = sin(pi*k/1024) (分析+合成窗)",
            "total_gain": self.total_gain,
            "total_gain_note": "mode 6 compressor volume 0x2000/8192, "
                               "仅作属性暴露, 不在 process() 内应用",
            "partial": [
                "表与声道的对应: 混合公式本身已由 .c 逐字确认 "
                "(newL=0.5*(XL*T2+XR*T3), newR=0.5*(XL*T3+XR*T2), "
                "即 T2 为同侧系数、T3 为交叉系数), 但 T2/T3 对应哪几个"
                " 5.1 虚拟声道 (前/中/环绕) 在 .so 内没有任何文字标注, "
                "无法从代码确认, 不要按声道名编造。",
                "辅助缓冲 +0x90 (2048 floats) 在 .so 内 calloc 后没有任何"
                "写入路径, 恒为 0; 它本来的用途 (疑似中心声道或反馈)"
                "未知, 这里只保留其零贡献。",
                "Nyquist bin 512 的系数读出表外: T2[1024..1025]="
                "T3[0..1], T3[1024..1025]=rotate_mid[0..1] "
                "(表在 .data 里相邻, .c 循环 k=0..512 照原样读); "
                "这是对代码的忠实转写, 不是设计值。",
                "bin 0 单独 x0.5: 三模块共有、反汇编已确认 (仅 bin 0 的"
                "实/虚部各乘 0.5, 其余 bin 不动), 但设计意图未在代码中"
                "说明; 效果上它使直流增益恰为 1.0。",
                "native 为 float32 运算, 本复现为 float64, 舍入有微差。",
            ],
        }


# ---------------------------------------------------------------------------
# mode 9: rotate (3D 旋转)
# ---------------------------------------------------------------------------
class Rotate(_BlockFftEngine):
    """3D 旋转 (mode 9, rotate_init/process.c)。

    N=512, hop=256。只对 mid=(L+R)/2 做一次 FFT (用 rotate_mid 正弦窗
    加窗, 另有 x0.5 即 (L+R)/2); 逐 bin 两次复数乘法
    (rotate_process.c 循环, 表索引 k+(step-1)*N, k=0..256):
        outL[k] = (T1[idx] + i*T2[idx]) * X[k]
        outR[k] = (T3[idx] + i*T4[idx]) * X[k]
    bins 257..511 置 0; bin 0 x0.5; 各自 IFFT 取实部, 再用 rotate_mid
    作合成窗交叠相加 (增益 2/N = 1/256)。
    步进 (rotate_process.c, 计数器部分, 见 PARTIAL 说明): 每块计数器+1,
    到 80 时 step+1、计数器回 1; step 到 51 时回 1。计数器初值 1,
    故每步实际 79 块, 使用的 step 为 1..50 (step 51 从未被任一块用到)。
    """

    # 步进常数 (rotate_init.c: [0x30]=80 阈值, [0x31]=1 初步, [0x32]=1 初计)
    STEP_THRESHOLD = 80
    STEP_RESET = 51

    def __init__(self, sample_rate: int = 48000, tables=None,
                 tables_path=None):
        if sample_rate not in (44100, 48000, 96000, 192000):
            raise ValueError(
                f"采样率 {sample_rate} 不支持: FFT 音效只支持 "
                "44.1k/48k/96k/192k。")
        self.sample_rate = sample_rate
        self.mode = 9
        self.total_gain = TOTAL_GAIN_MODE9  # 0x1430/8192, 不在 process 内应用
        if tables is None:
            tables = _load_tables(tables_path)
        mid = tables["rotate_mid"].astype(np.float64)
        self._t1 = tables["rotate_t1"].astype(np.float64)
        self._t2 = tables["rotate_t2"].astype(np.float64)
        self._t3 = tables["rotate_t3"].astype(np.float64)
        self._t4 = tables["rotate_t4"].astype(np.float64)
        self._step = 1       # +0xc4, init 1
        self._counter = 1    # +0xc8, init 1
        super().__init__(512, mid, 2.0 / 512.0)

    def reset(self):
        super().reset()
        self._step = 1
        self._counter = 1

    @property
    def step(self) -> int:
        """当前旋转步 (1..50; .c 的步进逻辑下 step 51 从未被使用)。"""
        return self._step

    @property
    def step_counter(self) -> int:
        """当前步内已过的块数计数器 (init 1, 到 80 时进位)。"""
        return self._counter

    def _block_fft(self):
        N = self._N
        mid = 0.5 * (self._delay_l + self._delay_r)
        X = np.fft.fft(self._win * mid)
        # 表索引 k + (step-1)*N, k=0..256 (含 Nyquist); 每步只用行内前 257 个值
        base = (self._step - 1) * N
        idx = base + np.arange(257)
        cL = self._t1[idx] + 1j * self._t2[idx]
        cR = self._t3[idx] + 1j * self._t4[idx]
        ZL = np.zeros(N, dtype=np.complex128)
        ZR = np.zeros(N, dtype=np.complex128)
        ZL[:257] = cL * X[:257]
        ZR[:257] = cR * X[:257]
        # 步进 (rotate_process.c: 先用当前 step 做本块, 再计步):
        #   counter += 1; 若 counter == 80: step += 1, counter = 1
        #   若 step == 51: step = 1
        self._counter += 1
        if self._counter == self.STEP_THRESHOLD:
            self._step += 1
            self._counter = 1
        if self._step == self.STEP_RESET:
            self._step = 1
        # bins 257..511 已为 0; bin 0 x0.5
        ZL[0] *= 0.5
        ZR[0] *= 0.5
        yL = (np.fft.ifft(ZL) * N).real
        yR = (np.fft.ifft(ZR) * N).real
        return yL, yR

    def describe(self) -> dict:
        # 按 .c 的步进逻辑: 每步 79 块, 50 步一圈, 每块 hop=256 采样
        blocks_per_circle = 50 * 79
        seconds = blocks_per_circle * self._hop / self.sample_rate
        return {
            "mode": 9,
            "name": "rotate (3D 旋转)",
            "sample_rate": self.sample_rate,
            "N": 512,
            "hop": 256,
            "window": "rotate_mid = sin(pi*k/512) (mid 的分析窗 + 两路合成窗)",
            "total_gain": self.total_gain,
            "total_gain_note": "mode 9 compressor volume 0x1430/8192, "
                               "仅作属性暴露, 不在 process() 内应用",
            "step": self._step,
            "step_counter": self._counter,
            "blocks_per_step_as_read": 79,
            "steps_used_as_read": "1..50",
            "seconds_per_circle_as_read": seconds,
            "partial": [
                "步进时序与报告不符, 以 .c 为准: 计数器初值 1、阈值 80, "
                "故每步实际 79 块 (不是报告的 80 块); step 到 51 时立即"
                "回 1, 故实际使用的 step 为 1..50 (不是 1..51); "
                f"完整一圈 50*79 块 x 256 采样 = {seconds:.2f} s "
                f"@{self.sample_rate} Hz (不是报告的 51*80*512 采样约 43 s;"
                " 报告把 FFT 窗长 512 当成了每块推进的采样数, 实际 hop "
                "为 256)。step 51 那行表是死数据, 从未被读。",
                "系数表的语义: 每步 257 个复系数按 .c 原样使用, 但每步"
                "对应的旋转角 / HRTF 设计意图在 .so 内无任何标注, "
                "无法确认; 每行后 255 个值 (bin 257..511) 从未被读。",
                "0x158010 表的角色已由 .c 确认: 它是正弦窗 (不是报告"
                "所疑的相位扰动), 乘在 mid 上做分析窗、又乘在两路 IFFT "
                "输出上做合成窗; 其值与 sin(pi*k/512) 逐点一致 "
                "(max err < 1e-7)。",
                "bin 0 单独 x0.5: 三模块共有、反汇编已确认, 设计意图未说明。",
                "native 为 float32 运算, 本复现为 float64, 舍入有微差。",
            ],
        }


# ---------------------------------------------------------------------------
# mode 7: ultra_freq
# ---------------------------------------------------------------------------
class UltraFreq(_BlockFftEngine):
    """ultra_freq (mode 7, ultra_freq_init/process.c)。

    N=512, hop=256。左右各做一次 FFT (ultra_win 正弦窗); 逐 bin 操作
    (ultra_freq_process.c, 见下); bins 257..511 置 0; bin 0 x0.5;
    IFFT 取实部, 再用 ultra_win 作合成窗交叠相加 (增益 2/N = 1/256)。

    逐 bin 操作 (由 .c 解出, 不是报告猜的“频带门”):
    1. 找最高有效 bin B_target: 从 bin 255 向下扫左声道谱, 第一个
       |X[k]| > 0.0455 (float32 0.0455, +0xa0) 且 k > 32 的 bin;
       一个都没有时 B_target = 255 (local_c 初值 0xff)。
    2. 平滑跟踪 (float32 标量, 见 PARTIAL 的初值 quirk):
       若 B_target > B: f = (B_target-B)/rise + acc, rise = [0x2d]
           = sr*100//256000 (18 @48k, 17 @44.1k)
       若 B_target < B: f = (B_target-B)/fall + acc, fall = [0x2e]
           = sr*700//256000 (131 @48k, 120 @44.1k)
       相等时不更新; acc = f, B = int(f) (向零截断, 钳制到 [0,255])。
       [0x2d]/[0x2e] 是跟踪的升/降 slew 除数, 不是报告所猜的
       “1.69-12.28 kHz 处理带边界”; [0x26]/[0x27] 的 6000 Hz bin
       (64 @48k, 69 @44.1k) 只是跟踪器的初值, 不是处理带边界。
    3. 移位量 S = int(22.26 + 1.0 + 0.1*B) (float32 运算)。
    4. 频谱扩展: 把 B-1 以上的 bin 用 [B-S-1, B-1] 这 S+1 个 bin
       交替做镜像/正向拷贝铺满 (每 S 个 bin 一段, 段间重叠 1 bin),
       等价于以 2S 为周期的三角波反射延拓; 左右两路谱都做。
    5. -50 dB 斜坡: bin (B-1+j) 乘 10^(-50*(j+1)/(20*C)),
       j=0..C-1, C = (首个 >=256 的段尾 - B + 1), 即从约 0 dB
       渐变到 -50 dB (最后一段 bin 顶到 -50 dB)。
    """

    def __init__(self, sample_rate: int = 48000, tables=None,
                 tables_path=None):
        if sample_rate not in (44100, 48000, 96000, 192000):
            raise ValueError(
                f"采样率 {sample_rate} 不支持: FFT 音效只支持 "
                "44.1k/48k/96k/192k。")
        self.sample_rate = sample_rate
        self.mode = 7
        self.total_gain = TOTAL_GAIN_MODE7  # 0x2000/8192 = 1.0, 不在 process 内应用
        if tables is None:
            tables = _load_tables(tables_path)
        win = tables["ultra_win"].astype(np.float64)
        # 跟踪器初值 (ultra_freq_init.c):
        #   fVar9 = 512.0 * 6000.0 / sr; [0x26] = [0x27] = int(fVar9)
        bin6000 = int(512.0 * ULTRA_BIN6000_HZ / sample_rate)
        self._bin6000 = bin6000
        # [0x2d] / [0x2e]: 整数除法 sr*100//256000 与 sr*700//256000
        self._rise_div = (sample_rate * 100) // 256000
        self._fall_div = (sample_rate * 700) // 256000
        # +0x98 的 float 累加器: init 存的是 int(bin6000), process 按
        # float 读, 即 int 64 的位模式当 float32 (约 9e-44, 实际为 0);
        # +0x9c 的 int 初值才是 bin6000。忠实保留这一 quirk。
        self._acc = np.float32(
            struct.unpack("<f", struct.pack("<i", bin6000))[0])
        self._b_int = bin6000
        super().__init__(512, win, 2.0 / 512.0)

    def reset(self):
        super().reset()
        self._acc = np.float32(
            struct.unpack("<f", struct.pack("<i", self._bin6000))[0])
        self._b_int = self._bin6000

    @property
    def tracked_bin(self) -> int:
        """当前平滑跟踪的最高有效 bin B (init 为 6000 Hz 对应 bin)。"""
        return int(self._b_int)

    def _find_highest_bin(self, XL: np.ndarray) -> int:
        """从 bin 255 向下找第一个 |X[k]| > 阈值且 k > 32 的 bin;
        没有时返回 255 (native local_c 初值 0xff)。只看左声道谱。"""
        mag = np.abs(XL[33:256])
        above = np.nonzero(mag > ULTRA_THRESHOLD)[0]
        if above.size == 0:
            return 255
        return int(above[-1]) + 33

    def _extend(self, X: np.ndarray, B: int, S: int):
        """频谱扩展 (ultra_freq_process.c 的移位循环, 向量化转写)。

        目标 bin d 从 B-1 起, 每 S 个 bin 一段交替镜像/正向拷贝源块
        [B-S-1, B-1], 直到段尾 >= N/2; 返回 (扩展后谱, 段尾 final_dest)。
        源 bin 的三角波反射: src = (B-1) - tri(d-(B-1)),
        tri 为周期 2S、峰 S 的三角波。越界源 bin (B < S+1 的启动期)
        在 native 里会读出缓冲外, 这里以 0 代替 (见 PARTIAL)。
        """
        N = self._N
        half = N // 2
        B_eff = max(B, 1)  # B=0 时 native 会写 bin -1 (越界), 这里钳制
        m = (half - B_eff + S - 1) // S  # 段数 = ceil((256-B)/S)
        if m < 1:
            m = 1
        final_dest = B_eff + m * S
        out = X.copy()
        d = np.arange(B_eff - 1, final_dest)
        j = d - (B_eff - 1)
        mm = j % (2 * S)
        tri = np.where(mm <= S, mm, 2 * S - mm)
        src = (B_eff - 1) - tri
        ok_d = (d >= 0) & (d < N)
        ok_s = (src >= 0) & (src < N)
        ok = ok_d & ok_s
        out[d[ok]] = X[src[ok]]
        out[d[ok_d & ~ok_s]] = 0.0  # 越界源 bin -> 0 (native 读堆外, 见注)
        return out, final_dest

    def _block_fft(self):
        N = self._N
        XL = np.fft.fft(self._win * self._delay_l)
        XR = np.fft.fft(self._win * self._delay_r)
        # 1-2. 最高有效 bin 跟踪 (float32 标量, 与 native 同运算顺序)
        target = self._find_highest_bin(XL)
        if target > self._b_int:
            f = np.float32((target - self._b_int) / self._rise_div) + self._acc
            self._acc = np.float32(f)
            self._b_int = min(255, max(0, int(self._acc)))
        elif target < self._b_int:
            f = np.float32((target - self._b_int) / self._fall_div) + self._acc
            self._acc = np.float32(f)
            self._b_int = min(255, max(0, int(self._acc)))
        # 相等时不更新 (native 的 else-if 结构)
        B = int(self._b_int)
        # 3. 移位量 S = int(22.26 + 1.0 + 0.1*B) (float32 运算)
        S = int(np.float32(np.float32(ULTRA_SHIFT_BASE) + np.float32(1.0)
                           + np.float32(ULTRA_SHIFT_SLOPE) * np.float32(B)))
        # 4. 频谱扩展 (两路谱都做)
        XL, final_dest = self._extend(XL, B, S)
        XR, _ = self._extend(XR, B, S)
        # 5. -50 dB 斜坡: bin (B-1+j) x 10^(-50*(j+1)/(20*C)), C=段尾-B+1
        B_eff = max(B, 1)
        C = final_dest - B_eff + 1
        jj = np.arange(C, dtype=np.float64)
        bins = (B_eff - 1) + jj.astype(int)
        gains = 10.0 ** (-50.0 * (jj + 1.0) / (20.0 * C))
        valid = (bins >= 0) & (bins < N)
        XL[bins[valid]] *= gains[valid]
        XR[bins[valid]] *= gains[valid]
        # bins 257..511 置 0 (bin 256 保留); bin 0 x0.5
        XL[257:] = 0.0
        XR[257:] = 0.0
        XL[0] *= 0.5
        XR[0] *= 0.5
        yL = (np.fft.ifft(XL) * N).real
        yR = (np.fft.ifft(XR) * N).real
        return yL, yR

    def describe(self) -> dict:
        return {
            "mode": 7,
            "name": "ultra_freq",
            "sample_rate": self.sample_rate,
            "N": 512,
            "hop": 256,
            "window": "ultra_win = sin(pi*k/512) (分析+合成窗)",
            "total_gain": self.total_gain,
            "total_gain_note": "mode 7 compressor volume 0x2000/8192, "
                               "仅作属性暴露, 不在 process() 内应用",
            "threshold": ULTRA_THRESHOLD,
            "bin6000_init": self._bin6000,
            "rise_div": self._rise_div,
            "fall_div": self._fall_div,
            "tracked_bin": self._b_int,
            "partial": [
                "逐 bin 操作已由 ultra_freq_process.c 解出 (非报告所说的"
                "“尚未精读”): 最高有效 bin 跟踪 + 频谱镜像延拓 + "
                "-50 dB 斜坡; 但 Ghidra 输出经高度展开, 其中奇数段分支"
                "的一行增益表达式被错反编译为 powf(10, g+g) (g 为线性"
                "增益, 字面会得约 10^1.9 的巨幅提升, 与上下文矛盾), "
                "这里按 do-loop 的统一公式 (bin B-1+j 得 10^(-50*(j+1)/"
                "(20*C))) 实现; 若原码另有他意, 斜坡形状会差一个因子。",
                "报告的“[0x2d]/[0x2e] 处理带边界 18-131 @48k "
                "(1.69-12.28 kHz)”是错的: .c 里 [0x2d]/[0x2e] 是跟踪器"
                "的升/降 slew 除数 (rise 18 / fall 131 @48k), 不是带"
                "边界; .c 里唯一的 bin 范围条件是扫描时的 k>32 门限。",
                "[0x26]/[0x27] 的 6000 Hz bin (64 @48k) 只是跟踪器的"
                "初值, 不是处理带边界; 跟踪器初值另有 quirk: +0x98 "
                "的 float 累加器初值为 int(64) 的位模式当 float32 "
                "(约 9e-44, 实际为 0), 而 +0x9c 的 int 初值为 64, "
                "首块更新后两者才一致。",
                "B=0 或 B<S+1 的启动期: native 的移位循环会读写缓冲外"
                "(负 bin 索引); 本复现把 B 钳制到 >=1、越界源 bin 以 0 "
                "代替, 避免未定义行为。实测音乐信号的 B 通常远大于此。",
                "bin 0 单独 x0.5: 三模块共有、反汇编已确认, 设计意图未说明。",
                "跟踪器与 S 的标量运算按 native 的 float32 做, 音频通路"
                "为 float64; 其余舍入与 native 的 float32 有微差。",
            ],
        }
