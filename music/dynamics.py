#!/usr/bin/env python3
"""vivo 音乐动态处理: 主压缩器 (compressor / dynamic_range_control) + 平滑音量.

依据 (不要自己编参数, 全部来自反编译; 机器码级复核见下):
  - work/native-side.md §1.4 (core_process 顺序: ... -> compressor_process
    (无条件) -> smooth_volume_process (恒调))
  - work/native-side.md §1.5 (平滑音量状态机与 smooth_volume_process 公式)
  - work/ghidra-out/compressor_init.c / compressor_process.c /
    dynamic_range_control_init.c / dynamic_range_control_process.c /
    find_current_max_drc.c / audio_delay_init.c / audio_delay_process.c /
    smooth_volume_init.c / smooth_volume_process.c /
    smooth_volume_set_volume.c / smooth_volume_set_soft_volume.c /
    smooth_volume_reset.c / vivo_hp_effect_update_smooth_status.c
  - work/rea-out/code_vivo_hp_effect_update_parameter.c
    (compressor_set_volume(comp, 各 mode 总增益): mode 3 = 0x18e0,
    其余 mode 由 iVar5 = 各 mode compressor volume 传入)

机器码复核 (v0.2.0, 直接反汇编 libvivomusicvafx.so, SHA-256
f368b7a6...ec16d, 用 capstone 读 AArch64):
  - 6 个 setter 的写偏移全部实测, 与 process 里读的偏移一一对应:
    set_threshold -> +0x00, set_denoise_threshold -> +0x20 (值 max(v,2),
    并把 +0x1c 平滑均值清 0), set_volume -> +0x0c 且 +0x10 = volume<<3
    (饱和), set_attact_order -> +0x04, set_release_order -> +0x08;
    compressor_set_volume -> compressor+0x04, 并调两路 DRC 的 set_volume。
  - smooth_volume_process 的 (target-cur)>>shift 经机器码确认:
    `sub w11, w9, w10; asr w17, w11, w8; add w7, w10, w17`
    即先减后移位。Ghidra 反编译印成 `target - cur >> shift` 是缺括号的
    打印 (按 C 优先级会读成 target-(cur>>shift), 那样会发散, 是错的)。
    DRC 里的同型表达式按同一读法处理。

主压缩器到底是什么 (如实结论, 不是"音乐压缩器"那种):
  compressor_process 只是每声道一个 dynamic_range_control (DRC),
  每 240 采样一块。它的动态行为只有三件:
  1. 静态音量: DRC 的 volume = 各 mode 的 compressor volume
     (mode 1/9: 0x1430, mode 2: 0x1200, mode 3: 0x18e0, mode 4: 0x1980,
     mode 5/6/7/8: 0x2000), 输出基本就是输入 × 该音量。
  2. 限幅器 (峰值跟随器 + cap 0x7800): 只在峰值 (>>8 域) ×volume>>13
     超过 0x7800 时才压增益。算一下: mode 4 (0x1980) 要峰值 > 38912
     才触发, 而峰值域最大值就是 0x7fff=32767, 所以 mode 1/2/3/4/9
     的限幅分支**永远走不到**; 只有 volume=0x2000 的 mode 5/6/7/8,
     且峰值 > 0.9375 满幅 (-0.56 dBFS) 时才触发, 且最多只压到约 0.91。
     这是个防削波软限幅, 不是音乐性压缩。
  3. 降噪门 (denoise): 平滑后的块均值 < 2 (24-bit 域, 即数字静音)
     时才把增益拉低 (最低 0x600/0x2000 = 0.1875); 有信号时门全开。
  另外: 1920 采样 (40 ms @48k) 前视延迟 + 3 块增益取最小,
  以及逐采样增益平滑 (变步长, 见 _smooth_gain)。启动时 comp 增益
  从 volume/2 淡入 (set_volume 把 +0x10 写成 volume<<3, 块级半程
  拉回), 门增益从 0.0625 淡入 (init 0x2000, 约 8 采样收敛)。

平滑音量 (smooth volume): init (cur=0, +0x04=2, target=8192, shift=7),
逐采样指数趋近 shift=7, 加速收敛与吸附 (见 SmoothVolume.process)。
参数切换状态机 (update_smooth_status): state<2 时 state=6、目标音量=0
(淡出), 若当前值==目标值则当前值:=0x2000 (该分支意图未确认, 按代码
原样实现); 2<=state<5 时 state=4; core_process 每块 state-1,
state==4 应用新参数, state==2 恢复目标音量 0x2000。单文件处理只走
启动淡入 (state=-1, 不触发切换), 状态机方法留给调用方。

定点约定: 内部全部 int32 24-bit (int16<<8), 增益 Q13 (8192=1.0),
comp/gate 平滑增益 Q17 (131072=1.0)。本模块用 Python int 精确转写
(C 整数除法只出现在非负数上, 用 // 等价; 算术右移 Python >> 与 ARM
ASR 同为向下取整)。float<->int24 转换在 Compressor.process 入口/
出口各做一次 (round 到最近, 钳制到 [-2**23, 2**23-1]); 模块链其余
部分仍是 float64, 与 v0.1.0 一致。

用法:
  from dynamics import Compressor, SmoothVolume, apply_dynamics
  out = apply_dynamics(audio_float64_nx2, volume_q13=0x1980, smooth=True)
"""
import numpy as np

Q13 = 8192
Q17 = 131072
INT24_MAX = 0x7FFFFF
INT24_MIN = -0x800000
BLOCK = 240  # native 每块 240 帧 (wrapper+0x1c = 0xf0)

# --- DRC / compressor 写死量 (compressor_init + drc_init + setters) -----------
DRC_THRESHOLD = 0x7800       # +0x00: 峰值跟随器 cap (set_threshold)
DRC_ATTACK_ORDER = 0         # +0x04: set_attact_order (原文拼写 attact)
DRC_RELEASE_ORDER = 7        # +0x08: set_release_order (init 默认 5, 被 compressor_init 改成 7)
DRC_DENOISE_THRESHOLD = 2    # +0x20: set_denoise_threshold(1) -> max(1,2) = 2
DRC_GATE_FLOOR = 0x600       # 门增益下限 (Q13)
DRC_LOOKAHEAD_BLOCKS = 2     # +0x24: 增益历史写下标 (3 块取最小)
DRC_DELAY_FACTOR = 0x3C0     # +0x28 = 960; 延迟线长 = 2*960 = 1920 采样
DRC_DELAY = DRC_LOOKAHEAD_BLOCKS * DRC_DELAY_FACTOR  # 1920 采样 = 40 ms @48k

# --- smooth volume 写死量 (smooth_volume_init: (0, 2, 8192, 7)) ---------------
SMOOTH_INIT_CURRENT = 0
SMOOTH_INIT_TARGET = 8192    # Q13 1.0
SMOOTH_SHIFT = 7


def sat32(x: int) -> int:
    """钳制到 int32 (Ghidra 的饱和惯用法)。"""
    if x > 0x7FFFFFFF:
        return 0x7FFFFFFF
    if x < -0x80000000:
        return -0x80000000
    return x


def _sat_shift_left(value: int, shift: int) -> int:
    """set_volume 里的饱和左移: sat32(value << shift)。"""
    return sat32(value << shift)


class DynamicRangeControl:
    """单声道 dynamic_range_control (0x50 字节), compressor 的每声道实例。

    状态偏移 (见模块头): +0x00 threshold, +0x04 attack, +0x08 release,
    +0x0c volume, +0x10 comp 平滑增益 (Q17), +0x14 峰值跟随器,
    +0x18 gate 平滑增益 (Q17), +0x1c 平滑均值, +0x20 denoise 阈值,
    +0x24 历史写下标 (=2), +0x28 延迟因子 (=960), +0x30 增益历史 (3 int),
    +0x38/+0x3c/+0x40 前值记录 (只写不读, 不影响输出, 这里仍保存),
    +0x48 音频延迟线 (1920 采样, 零初值)。
    """

    __slots__ = ("volume", "attack", "release", "threshold", "denoise",
                 "comp_gain", "peak_follower", "gate_gain", "smooth_mean",
                 "history", "prev_gains")

    def __init__(self, volume_q13: int = 0x2000,
                 attack_order: int = DRC_ATTACK_ORDER,
                 release_order: int = DRC_RELEASE_ORDER,
                 threshold: int = DRC_THRESHOLD,
                 denoise_threshold: int = 1):
        # drc_init 的默认值, 再按 compressor_init 的 setter 顺序覆盖:
        # init: +0x00=0x7fff, +0x04=0, +0x08=5, +0x0c=0x2000, +0x10=0x20000,
        #   +0x14=0, +0x18=0x2000, +0x1c=0x7fff, +0x20=0x100, +0x24=2, +0x28=0x3c0
        # set_threshold(0x7800) -> +0x00; set_denoise_threshold(1) -> +0x20=2,
        #   +0x1c=0; set_volume(volume) -> +0x0c=volume, +0x10=volume<<3;
        #   set_attact_order(0) -> +0x04; set_release_order(7) -> +0x08。
        self.threshold = threshold
        self.attack = attack_order
        self.release = release_order
        self.volume = volume_q13
        self.denoise = max(denoise_threshold, 2)
        self.comp_gain = _sat_shift_left(volume_q13, 3)  # +0x10 = volume<<3
        self.peak_follower = 0                           # +0x14
        self.gate_gain = 0x2000                           # +0x18 (Q17, 启动时 0.0625)
        self.smooth_mean = 0                              # +0x1c (被 set_denoise_threshold 清 0)
        self.history = [0, 0, 0]                          # +0x30, 3 个 int
        self.prev_gains = [0, 0, 0]                       # +0x38/+0x3c/+0x40

    # -- 块级: find_current_max_drc + 峰值/门增益 --------------------------------
    @staticmethod
    def _block_stats(block) -> tuple:
        """find_current_max_drc: 返回 (峰值>>8, 均值 |x|)。
        block 为 int32 数组 (24-bit 域)。峰值 = max|x|>>8 (算术移位),
        均值 = sum|x|//n (非负, C 除法与 // 等价)。"""
        a = np.abs(block, dtype=np.int64)
        peak = int(a.max()) if len(a) else 0
        mean = int(a.sum() // len(a)) if len(a) else 0
        return peak >> 8, mean

    def _block_targets(self, block) -> tuple:
        """算一块的两个增益目标 (Q17): (comp 目标, gate 目标)。
        同时更新峰值跟随器 / 平滑均值 / 增益历史 (3 块取最小)。"""
        peak_q8, mean = self._block_stats(block)
        # 平滑均值: 上升 >>4, 下降 >>5 (C 写法 (mean-cur)>>s, 算术移位)
        cur = self.smooth_mean
        if cur < mean:
            cur += (mean - cur) >> 4
        else:
            cur += (mean - cur) >> 5
        self.smooth_mean = cur
        # 门增益 (Q13): 均值 < denoise 阈值才拉低, 下限 0x600
        gate_q13 = 0x2000
        if cur < self.denoise:
            gate_q13 = (cur * 0x2000) // self.denoise if self.denoise else 0
            if gate_q13 < DRC_GATE_FLOOR:
                gate_q13 = DRC_GATE_FLOOR
        # 峰值目标: sat32(peak_q8 * volume >> 13)
        target = sat32((peak_q8 * self.volume) >> 13)
        # 峰值跟随器: 上升按 attack (0, 即立即), 下降按 release (7)
        f = self.peak_follower
        if target <= f:
            f += (target - f) >> self.release
        else:
            f += (target - f) >> self.attack
        self.peak_follower = f
        # comp 增益目标 (Q13): 跟随器 <= 阈值走正常路, 否则钳制路
        if f <= self.threshold:
            u = self.comp_gain >> 4  # 当前平滑 comp 增益 (Q13)
            if u < self.volume:
                comp_q13 = u + ((self.volume - u) >> 1)  # 半程拉回
            else:
                comp_q13 = self.volume
        else:
            self.peak_follower = self.threshold
            tmp = (self.threshold * self.volume) // f if f else 0
            comp_q13 = (tmp * 0x1F00) >> 13
        comp_q17 = _sat_shift_left(comp_q13, 4)
        gate_q17 = _sat_shift_left(gate_q13, 4)
        # 增益历史: 写下标 2, 取 3 块最小, 左移两位
        self.history[DRC_LOOKAHEAD_BLOCKS] = comp_q17
        comp_target = min(self.history)
        self.history[0] = self.history[1]
        self.history[1] = self.history[DRC_LOOKAHEAD_BLOCKS]
        # +0x38/+0x3c/+0x40 前值记录 (只写不读, 保留)
        self.prev_gains[0] = self.prev_gains[1]
        self.prev_gains[1] = self.prev_gains[2]
        self.prev_gains[2] = comp_q17
        return comp_target, gate_q17

    # -- 逐采样增益平滑 ---------------------------------------------------------
    @staticmethod
    def _smooth_comp_gain(cur: int, target: int) -> int:
        """per-sample 的 comp 增益平滑 (+0x10), 变步长 (见模块头与
        dynamic_range_control_process.c 的逐采样循环)。"""
        diff = target - cur
        if abs(diff) <= 7:
            return cur
        if diff < 0:  # 增益下降 (attack 方向): 步长随 |diff| 分段
            d = -diff
            if d < 0x21:
                return cur - (d >> 3)
            if d >= 0x2001:
                shift = 10
            elif d > 0x1000:
                shift = 9
            elif d >= 0x801:
                shift = 8
            elif d > 0x400:
                shift = 6
            else:
                shift = 5
            min_step = (cur + (cur >> 1)) >> 11
            step = d >> shift
            if step < min_step:
                step = min_step
            new = cur - step
            return target if new < target else new
        # 增益上升 (release 方向)
        if diff < 0x41:
            return cur + (diff >> 3)
        if diff >= 0x4001:
            shift = 11
        elif diff >= 0x2001:
            shift = 10
        elif diff >= 0x1001:
            shift = 9
        elif diff >= 0x801:
            shift = 8
        elif diff > 0x400:
            shift = 7
        else:
            shift = 6
        min_step = cur >> 12
        step = diff >> shift
        if step < min_step:
            step = min_step
        new = cur + step
        return target if new > target else new

    @staticmethod
    def _smooth_gate_gain(cur: int, target: int) -> int:
        """per-sample 的 gate 增益平滑 (+0x18): 下降 >>5, 上升 >>3, 差 <8 吸附。"""
        d = target - cur
        if d < 1:
            return cur + (d >> 5)
        new = cur + (d >> 3)
        return target if d < 8 else new

    def process(self, x: np.ndarray) -> np.ndarray:
        """x: int32 一维数组 (24-bit 域), 返回同 shape int32。
        延迟线是固定 1920 采样移位 (零初值), 在这里用 numpy 平移实现
        (与环形缓冲逐采样等价)。增益轨迹逐块算, 块内逐采样平滑;
        两路增益都收敛到目标后, 块内剩余采样用 numpy 向量化乘。"""
        n = len(x)
        out = np.empty(n, dtype=np.int64)
        delayed = np.zeros(n, dtype=np.int64)
        if n > DRC_DELAY:
            delayed[DRC_DELAY:] = x[:-DRC_DELAY].astype(np.int64)
        # 注意: delayed 的前 DRC_DELAY 个采样为 0 (延迟线零初值)。
        for start in range(0, n, BLOCK):
            blk = x[start:start + BLOCK]
            comp_target, gate_target = self._block_targets(blk)
            cur_c = self.comp_gain
            cur_g = self.gate_gain
            m = len(blk)
            i = 0
            while i < m:
                if cur_c == comp_target and cur_g == gate_target:
                    # 已收敛: 块内剩余采样增益恒定, 向量化
                    if cur_g != 0x20000:
                        comb = sat32((cur_c * cur_g) >> 17)
                    else:
                        comb = cur_c
                    seg = delayed[start + i:start + m]
                    v = (seg * np.int64(comb)) >> 17
                    v = np.where(v == -1, 0, v)
                    out[start + i:start + m] = np.clip(v, -0x80000000, 0x7FFFFFFF)
                    break
                cur_c = self._smooth_comp_gain(cur_c, comp_target)
                cur_g = self._smooth_gate_gain(cur_g, gate_target)
                if cur_g != 0x20000:
                    comb = sat32((cur_c * cur_g) >> 17)
                else:
                    comb = cur_c
                v = (int(delayed[start + i]) * comb) >> 17
                v = sat32(int(v))
                out[start + i] = 0 if v == -1 else v
                i += 1
            self.comp_gain = cur_c
            self.gate_gain = cur_g
        return out.astype(np.int32)


class Compressor:
    """主压缩器: compressor_t (0x20 字节) = 两路 DRC (L/R)。
    compressor_init(t, volume_q13, 2): volume 存 compressor+0x04,
    两路 DRC 各 init(2, 0x3c0) 再按 setter 设阈值/门/音量/attack/release。
    compressor_process(comp, inL, inR, outL, outR, n) 每声道各调一次 DRC。
    """

    def __init__(self, volume_q13: int = 0x2000):
        self.volume_q13 = volume_q13
        self.left = DynamicRangeControl(volume_q13=volume_q13)
        self.right = DynamicRangeControl(volume_q13=volume_q13)

    def process(self, audio: np.ndarray) -> np.ndarray:
        """audio: float64 (n, 2), 值域约 [-1, 1]; 返回同 shape float64。
        入口 float->int24 (round 到最近, 钳制), 出口 int24->float。"""
        if audio.ndim != 2 or audio.shape[1] != 2:
            raise ValueError("输入须为 (n, 2) 立体声 float 数组")
        x24 = np.rint(audio * float(1 << 23)).astype(np.int64)
        np.clip(x24, INT24_MIN, INT24_MAX, out=x24)
        x24 = x24.astype(np.int32)
        out_l = self.left.process(x24[:, 0])
        out_r = self.right.process(x24[:, 1])
        out = np.empty(audio.shape, dtype=np.float64)
        out[:, 0] = out_l.astype(np.float64) / float(1 << 23)
        out[:, 1] = out_r.astype(np.float64) / float(1 << 23)
        return out


class SmoothVolume:
    """平滑音量 (smooth_volume_t, 0x10 字节)。
    init: (cur=0, +0x04=2, target=8192, shift=7)。逐采样:
      out = sat32(in * cur >> 13); 若 cur != target 则指数趋近
      (shift=7), |差| < 128 时加速 (>>(shift-2)), 仍 < 32 时吸附到 target。
    乘法用进入该采样时的 cur, 更新后再用于下一采样 (机器码确认)。
    状态机 (vivo_hp_effect_t +0x0c, init -1): on_parameter_change()
    实现 update_smooth_status; tick_block() 每 240 采样块后调一次
    (state>−1 时 state-=1; state==4 由调用方应用新参数, state==2 时
    恢复目标音量 0x2000)。单文件处理不触发切换, 只走启动淡入。
    """

    __slots__ = ("cur", "target", "shift", "state", "target_volume")

    def __init__(self, shift: int = SMOOTH_SHIFT):
        self.cur = SMOOTH_INIT_CURRENT
        self.target = SMOOTH_INIT_TARGET
        self.shift = shift
        self.state = -1
        self.target_volume = 0x2000

    def set_target(self, value: int):
        """smooth_volume_set_volume: +0x08 = value。"""
        self.target = value

    def set_current(self, value: int):
        """smooth_volume_set_soft_volume: +0x00 = value。"""
        self.cur = value

    def reset(self):
        """smooth_volume_reset: cur = 0x2000 - target。"""
        self.cur = 0x2000 - self.target

    def on_parameter_change(self):
        """vivo_hp_effect_update_smooth_status (参数变化时触发):
        state<2 -> state=6, target=0; 若 cur==target 则 cur:=0x2000
        (该分支意图未确认, 按代码原样实现); 2<=state<5 -> state=4。"""
        if self.state < 2:
            self.state = 6
            self.target = 0
            if self.cur == self.target:
                self.cur = 0x2000
        elif self.state < 5:
            self.state = 4

    def tick_block(self):
        """core_process 每块后的 state 递减: state>−1 时 state-=1;
        state==2 时恢复目标音量 (调用方在 state==4 时应用新参数)。
        返回当前 state, 供调用方判断是否到应用参数的时机。"""
        if self.state > -1:
            self.state -= 1
            if self.state == 2:
                self.target = self.target_volume
        return self.state

    def process(self, x: np.ndarray) -> np.ndarray:
        """x: int32 一维数组 (24-bit 域), 返回同 shape int32。
        cur 收敛到 target 后, 剩余采样向量化 (out = in*target>>13)。"""
        n = len(x)
        out = np.empty(n, dtype=np.int64)
        cur = self.cur
        target = self.target
        shift = self.shift
        i = 0
        while i < n:
            if cur == target:
                v = (x[i:].astype(np.int64) * np.int64(cur)) >> 13
                out[i:] = np.clip(v, -0x80000000, 0x7FFFFFFF)
                break
            v = sat32(int((int(x[i]) * cur) >> 13))
            out[i] = v
            # 更新 cur (机器码确认: (target-cur)>>shift, 见模块头)
            cur = cur + ((target - cur) >> shift)
            if abs(target - cur) < (1 << shift):
                cur = cur + ((target - cur) >> (shift - 2))
                if abs(target - cur) < (1 << (shift - 2)):
                    cur = target
            i += 1
        self.cur = cur
        return out.astype(np.int32)


def apply_dynamics(audio: np.ndarray, volume_q13: int,
                   smooth: bool = True) -> np.ndarray:
    """core_process 末尾的动态段 (float64 (n,2) -> float64 (n,2)):
    compressor_process (无条件) -> smooth_volume_process (恒调)。
    volume_q13 = 各 mode 的 compressor volume (Q13)。
    smooth=False 时跳过平滑音量 (只留压缩器, 供对照)。"""
    comp = Compressor(volume_q13=volume_q13)
    out = comp.process(audio)
    if smooth:
        sv = SmoothVolume()
        x24 = np.rint(out * float(1 << 23)).astype(np.int64)
        np.clip(x24, INT24_MIN, INT24_MAX, out=x24)
        x24 = x24.astype(np.int32)
        # L/R 共用同一个 cur (native 的 smooth_volume_process 是立体声
        # 同 cur, 每采样先乘 L 再乘 R, 再更新一次 cur), 所以走 _process_stereo。
        o_l, o_r = _process_stereo(sv, x24[:, 0], x24[:, 1])
        out = np.empty(audio.shape, dtype=np.float64)
        out[:, 0] = o_l.astype(np.float64) / float(1 << 23)
        out[:, 1] = o_r.astype(np.float64) / float(1 << 23)
    return out


def _process_stereo(sv: SmoothVolume, xl: np.ndarray,
                    xr: np.ndarray) -> tuple:
    """smooth_volume_process 的立体声版: L/R 共用同一个 cur,
    每采样先乘 L、再乘 R (都用进入该采样时的 cur), 再更新一次 cur。"""
    n = len(xl)
    ol = np.empty(n, dtype=np.int64)
    orr = np.empty(n, dtype=np.int64)
    cur = sv.cur
    target = sv.target
    shift = sv.shift
    i = 0
    while i < n:
        if cur == target:
            ol[i:] = np.clip((xl[i:].astype(np.int64) * np.int64(cur)) >> 13,
                             -0x80000000, 0x7FFFFFFF)
            orr[i:] = np.clip((xr[i:].astype(np.int64) * np.int64(cur)) >> 13,
                              -0x80000000, 0x7FFFFFFF)
            break
        ol[i] = sat32(int((int(xl[i]) * cur) >> 13))
        orr[i] = sat32(int((int(xr[i]) * cur) >> 13))
        cur = cur + ((target - cur) >> shift)
        if abs(target - cur) < (1 << shift):
            cur = cur + ((target - cur) >> (shift - 2))
            if abs(target - cur) < (1 << (shift - 2)):
                cur = target
        i += 1
    sv.cur = cur
    return ol.astype(np.int32), orr.astype(np.int32)
