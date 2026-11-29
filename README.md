# vivo 算法复现 / vivo Algorithm Replicas

Python 复现 vivo 相册与 vivo 音乐 App 里的音频 / 图像算法。
全部参数来自对 APK 的静态反编译（Androguard + Ghidra），**只为了学习算法**。

Python replicas of the audio and image algorithms in vivo Gallery and vivo Music.
All parameters were recovered by static reverse engineering (Androguard + Ghidra),
for learning the algorithms only.

当前版本：**v0.2.0**（见 `CHANGELOG.md`）。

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

只支持 44.1k / 48kHz 立体声 WAV。依赖只有 numpy。

| 状态 | 音效 |
|---|---|
| ✅ 已实现 9 个 | 全景环绕（SWS）、清澈人声（本地版）、超重低音（本地版）、KTV / 演唱会 / 浴室 / 音乐厅 / 健身房 / 图书馆（6 个混响预设） |
| ⚠️ 部分实现 3 个 | 黑胶唱片（lofi 近似）、5.1全景（fivepone 引擎，声道映射未证实）、3D旋转（rotate 引擎，一圈约 21.07s） |
| ❌ 无法复现 4 个 | HiFi现场、民谣、古风、录音棚——参数在服务端，APK 里没有，CLI 会直接拒绝，不编造参数 |

音乐厅实测（48kHz）：RT60 3.59s；6 个混响预设 RT60：KTV 2.00、演唱会 2.39、
浴室 0.74、音乐厅 3.59、健身房 0.90、图书馆 0.91 秒。
验证：`python3 music/verify_all.py`，32 个用例 + 9 项 dynamics 专项全通过
（见 `music/verification_results.json`）。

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

- `acdb[1]`（是否叠加参量 EQ 预设）未知，默认 0；需系统侧数据（真实的
  `GET https://music.vivo.com.cn/member/soundeffect/list.do` 响应或 SP
  缓存的 `ae_list` JSON）。
- 4 个服务端音效（HiFi现场、民谣、古风、录音棚）无参数，CLI 拒绝，不编造。
- 96k / 192k 不支持。
- 压缩器转写置信度约 90%（见 `CHANGELOG.md` v0.2.0）：平滑音量状态机
  里 state<2 分支的 `当前值:=0x2000` 意图未确认；SVC 恒为 0 不运行。

## License

MIT，见 `LICENSE`。
