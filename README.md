# vivo 算法复现 / vivo Algorithm Replicas

Python 复现 vivo 相册与 vivo 音乐 App 里的音频 / 图像算法。
全部参数来自对 APK 的静态反编译（Androguard + Ghidra），**只为了学习算法**。

Python replicas of the audio and image algorithms in vivo Gallery and vivo Music.
All parameters were recovered by static reverse engineering (Androguard + Ghidra),
for learning the algorithms only.

当前版本：**v0.5.0**（见 `CHANGELOG.md`）。

## 安装与快速上手

```bash
git clone https://github.com/aWorlding1/vivo-algorithms.git
cd vivo-algorithms
pip install -r requirements.txt   # numpy + scipy (图示 EQ / lofi 用 scipy)
```

跑一个音效（16-bit 立体声 WAV，44.1k / 48k / 96k / 192k）：

```bash
python3 music/vivo_effects.py --list
python3 music/vivo_effects.py --effect 音乐厅 input.wav output.wav
python3 music/vivo_effects.py --effect eq:POP input_192k.wav out.wav --eq-192k native
```

`--eq-192k` 只在 192k + 图示 EQ（mode 5，含民谣/古风）时有效：
`derived`（默认）用 v0.4.0 推导表——正确的 192k 实现；
`native` 用 48k 表——复现手机 native 在 192k 时的行为
（分发器把 192k 落到 48k 分支）。其它采样率/音效忽略该选项。

FFT 系数表 `music/fft_tables.npz`（5.1全景 / HiFi现场 / 3D旋转用）
不在仓库里：它是二进制文件，用你自己从 vivo 音乐 APK 里提取的
`libvivomusicvafx.so`（SHA-256 `f368b7a6…ec16d`）生成：

```bash
python3 music/extract_fft_tables.py /path/to/libvivomusicvafx.so
# 自检通过后在 music/ 下生成 fft_tables.npz + fft_tables.json
```

没有这张表时，5.1全景 / HiFi现场 / 3D旋转跑不起来（`--list` 以外
的 13 个音效不受影响）；验证脚本可用 `--allow-missing-fft-tables`
把这三项记为 skipped 而不是 error（CI 就是这么跑的，见
`.github/workflows/verify.yml`）。

验证（本地有表时去掉 `--allow-missing-fft-tables` 跑完整版）：

```bash
python3 music/verify_all.py        # 40 个用例 + dynamics 9 项 + 两专项
python3 music/verify_96k.py --root music --out /tmp/verification_96k.json
python3 music/verify_fft_fx.py     # FFT 三引擎
python3 music/test_svc.py          # SVC 备用模块
```

## 目录

| 目录 | 内容 |
|---|---|
| `music/` | vivo 音乐 16 个音效的 Python 复现（统一入口 `vivo_effects.py`） |
| `gallery/` | vivo 相册 8.8.2.6 编辑器全部 27 项调节的总表与分析报告 |

## 音乐音效（`music/`）

```bash
python3 music/vivo_effects.py --effect <音效名/类型号> input.wav output.wav
python3 music/vivo_effects.py --list   # 看 16 个音效的状态
```

支持 44.1k / 48k / 96k / 192kHz 立体声 WAV（96k 用 `.so` 里的真 96k
系数表；192k 图示 EQ 默认用 v0.4.0 推导表（`music/gen_graphic_eq_192k.py`，
设计公式重算三张原表 4650/4650 系数逐字相同），注意手机 native 在 192k
时实际用 48k 表，推导表是“正确的 192k 实现”——v0.5.0 起
`--eq-192k native` 可改用 48k 表复现手机原生行为；SWS/VBS 读全零表输出静音，
见 `music/README.md`）。依赖：numpy + scipy（见 `requirements.txt`）。

| 状态 | 音效 |
|---|---|
| ✅ 已实现 16 个 | 全部 16 个音效都有参数、都能跑：全景环绕、清澈人声、超重低音、KTV / 演唱会 / 浴室 / 音乐厅 / 健身房 / 图书馆 / 录音棚（7 个混响预设）、HiFi现场（ultra）、黑胶唱片（lofi）、5.1全景（fivepone）、3D旋转（rotate）、民谣 / 古风（图示 EQ） |
| ⚠️ 仍有未证实处 | 5.1全景 T2/T3 对应哪几个虚拟声道、3D旋转的绝对角度与前后（转角意图 v0.4.0 已证实为匀速整圈旋转、一圈 21.07 秒；黑胶链 v0.4.0 已证实：只走 lofi，gramophone 是导出死代码） |

音乐厅实测（48kHz）：RT60 3.59s；7 个混响预设 RT60：KTV 2.00、演唱会 2.39、
浴室 0.74、音乐厅 3.59、健身房 0.90、图书馆 0.91、录音棚 0.92 秒。
96k 下混响 RT60 正好减半（音乐厅 1.80s）。
验证：`python3 music/verify_all.py`，40 个用例 + 9 项 dynamics 专项全通过
（见 `music/verification_results.json`）；96k/192k 见
`python3 music/verify_96k.py --root music --out music/verification_96k.json`。

v0.2.0 起链路默认过压缩器 + 平滑音量（`music/dynamics.py`，按 Ghidra
反编译 + 机器码实测转写，置信度约 90%）：峰值跟随器限幅、3 块增益取最小、
40ms 前视延迟、降噪门、启动淡入。`--no-dynamics` 回到 v0.1.0 的总增益
标量做法，`--no-smooth` 只关平滑音量。注意：输出开头约 40ms 会比
v0.1.0 轻（压缩器前视延迟 + 启动淡入，是 native 行为，不是 bug）。

注意：`fft_tables.npz`（fivepone / ultra / rotate 用的系数表）不在仓库里，
它是二进制文件；用你自己从 APK 里提取的 `libvivomusicvafx.so` 跑
`python3 music/extract_fft_tables.py` 即可重新生成。

详细分析见 `music/ANALYSIS_REPORT.md`。

## 相册调节（`gallery/`）

`gallery/ALL_ALGORITHMS.md`：27 项调节的总表——type 号、滑块范围、
滑块→参数的映射公式、native 参数结构。`gallery/work/` 是四份分报告。

核心结论：**全部颜色调节在 Java 层都没有像素数学**。滑块只是线性映射成
一个整数发给 native 引擎 `ImageProcess`，而 APK 里没有 `.so`，
所以像素算法给不出来，只能还原到 type 号 + 参数结构这一层。
黑点 / 白点 / 噪点 / 颗粒没有独立滑块；“结构”与锐度共用 Details 通道 12308。
要继续，需要含 `libImageProcess.so` 的分包 APK 或系统库。

## 已知不完整

- `acdb[1]`（各音效实际叠加哪一份参量 EQ 预设）未知，默认 0；需系统侧数据。
  96k/192k 下预设块全零时的行为 v0.5.0 已证实：无 fallback，PEQ 仍启用
  并拷入 gain 0，输出静音（不是 bypass，见 `music/eq.py` 的 `peq_overlay`
  注释与 `CHANGELOG.md` v0.5.0）。
- 192k：图示 EQ 在 `.so` 里没有系数表，v0.4.0 起默认用推导表（见上；
  与手机原生行为不同，原生在 192k 时用 48k 表）；v0.5.0 起
  `--eq-192k native` 可改用 48k 表复现原生行为；SWS/VBS 的 sr3 表
  全零，输出为静音——v0.5.0 已证实这是原生行为（set_sample_rate 直乘
  索引、无 fallback），不是表缺失。
- SVC（smart_volume_control）在全部 16 个预设里恒为 0、从来不运行；
  v0.3.0 起有按反编译转写的备用模块 `music/svc.py`（默认关闭，
  `--svc` 可显式打开，仅供研究）。
- 压缩器转写置信度约 90%（见 `CHANGELOG.md` v0.2.0）：平滑音量状态机
  里 state<2 分支的 `当前值:=0x2000` 意图未确认。

## License

MIT，见 `LICENSE`。
