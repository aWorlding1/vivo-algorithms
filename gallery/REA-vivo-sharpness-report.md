# vivo 相册 8.8.2.6「调节 → 锐度」算法 — REA 反编译报告

只分析锐度，只为学习算法。目标 APK：`com.vivo.gallery 8.8.2.6`（87MB）。
方法：APK 解包 + dex 字符串/元数据定位（2 个子代理）+ Androguard DEX 字节码反编译；
REA 6.8.0 + Ghidra 12.1.4 已部署并验收通过，但 REA 明确拒绝 DEX（见 §5）。

## 0. 结论先行

**锐化的数学实现不在这个 APK 里。** 这个 APK 根本没有 `lib/*.so`，
Java 层只把滑块值线性映射成一个 int，包进 `DetailsParam` 交给 native 引擎；
native 引擎的 `.so` 不在包内（分包 APK / 系统 / vendor 库里）。
所以：**滑块 → native 的整条 Java 链已经完整还原，但核半径、限幅、色调等
数学细节在 native 侧，本 APK 给不出。**

最关键的一个反直觉发现：Java 层每次构造 `DetailsParam` 时，
`nSharpenStrength` 都被写死为 **0**，滑块值进的是 `nStructureStrength`。
也就是说 native 的 "Details（细节）" 效果只收到一个 int，
锐度在 native 侧是和“结构”共用一个强度通道实现的，不是独立的 USM 系数。

## 1. 调用链（Java 层，classes5.dex → classes4.dex）

```
滑块 UI
  com.vivo.photoeditormodule.imageshow.ImageShow.onProgressChanged
  com.vivo.photoeditormodule.imageshow.ImageSmartAdjust.onProgressChanged
    → parameter = min + (max-min) * seekProgress / seekMax      (tools/l.b, 纯线性整数映射)
    → updateFilterParameter(parameter) 写 filters/c.i (当前值)
滤镜
  com.vivo.photoeditormodule.filters.ae  (源码 ImageFilterSharpen.java)
    super filters/k = ImageFilterColor, super filters/c = ImageFilter
    <init>: m = q = "Sharpen", l (typeId) = 12292
    G() = 11，只是它在调节列表里的序号（同组：曝光 2、亮度 3、对比 4、
           高光 5、阴影 6、饱和 7、色温 9、色调 10、锐度 11）
    本身没有任何像素数学；filters/k.a(Bitmap, F, Z) 转交给 GPU 预设管线 presets/s
转换（核心）
  com.vivo.photoeditormodule.presets.q.getRenderParamList(ArrayList, f, boolean)
    sparse-switch (filter.y() = typeId):
      12292 (SHARPEN) → AdjustParameter(type=12308, progress=(float)clampedParam)
      12308 (结构/Enhance, filters/q) → EnvEnhanceParameter(type=12308, progress)
    即：锐度被重标为 12308，与“结构”共用一个参数类型
渲染（离屏 CPU 路径）
  com.vivo.photoeditormodule.presets.r.a(ArrayList, GalleryOffRender)
  com.vivo.photoeditormodule.presets.y.a(GalleryOffRender, ArrayList, Bitmap)
    sparse-switch (parameter.getType()):
      12308 → DetailsParam{ nSharpenStrength = 0, nStructureStrength = (int)progress }
              → GalleryOffRender.setEffectProp(12308, detailsParam)
    同款分支也见于 presets/u.a / presets/ai.a (EnvEnhance 自动增强路径)，
    每次 nSharpenStrength 都是 const 0
参数打包
  com.vivo.imageprocess_api.data.DetailsParam.transform()
    只做原样复制：两个 int → ImageProcessRenderEngine$DetailsParam
引擎入口（native，声明在 dex，实现不在包内）
  com.vivo.imageprocess.ImageProcessRenderEngine
    nativeSetEffectProp(J, I, Object) / nativeSetImageFilter /
    nativeSetAdjustOption / nativeRender / nativeRenderToTexture
  引擎内没有任何名为 *Sharp* 的 native 方法
```

### 滑块映射（已还原，线性）
- `ImageShow.onProgressChanged`：`parameter = tools/l.b(seek, min, max, seekMax)`
  = `min + (max-min)*seek/seekMax`（整数运算，无曲线、无查表、无限幅，
  只有 `l.a(III)I` 的 min/max 钳制）。
- 反向（选中时滑块复位）：`tools/l.a(IIII)I` = `ceil(seekMax*(param-min)/(max-min))`。
- 滤镜默认值（`filters/c.<init>`）：`a(max)=100, b(min)=-100, f(默认)=0, i(当前)=0`。
  注意：锐度实例在 `AdjustViewData$1` / `SmartAdjustViewData$1` 里只 `new` 出来、
  没有改过 min/max；UI 的 seekMax 未在 dex 内定死，**滑块 100 档对应 native int
  是 100 还是 50（若 seekMax=200 且范围 -100~100），本 APK 内无法最后确认，
  属于待验证点**。
- `filters/c.j()F` = `0.5 * i / (max-min)`，归一化进度，仅供 UI 用。

### 各类型 id（已核对三处一致）
| 含义 | 值 |
|---|---|
| FILTER_TYPE_SHARPEN（滤镜类型） | 12292（0x3004）— `ae.<init>`、`FilterType`、预设 json 三处一致 |
| 细节/结构参数类型（进 native 的 type） | 12308（0x3014） |
| 白平衡 | 12291；亮度 12288；对比 12289；去雾 32806；色调 34049 |

### 滤镜预设里的锐度分量
`assets/search/photoeditoradjustparams.json`（version 20200213）：
21 个滤镜各含 `{"type_name":"FILTER_TYPE_SHARPEN","type_id":12292,"type_value":N}`，
值分布 0×15、20×2（food1、indoor2）、30×3（transport1、word1、electronic1）、2×1（common1）。
这是滤镜预设分量，不是编辑器滑块本身。

## 2. 黑盒实测结论对照

| 黑盒结论 | Java 层能否解释 |
|---|---|
| 色调 `0.948*in+5.4`（100 档） | 不能。Java 层锐度路径没有任何色调代码；色调 9 个 float 在 `AdjustParam`（`AdjustUnionParameter.getAdjustParam`，类型 12288~12297 等），与锐度是两条线。色调变化只能发生在 native 的 Details 效果内部（和锐化同一个 type 12308），即色调和锐化在 native 侧是同一个效果。 |
| 小阶跃过冲 0.88×、大阶跃 0.027×（非线性限幅） | 不能。Java 只传一个 int，无任何曲线/限幅/归一化（除 min/max 钳制和 float→int 截断）。非线性必然在 native 侧。 |
| 光晕尾 20~30px | 不能。Java 层没有任何半径/核参数。 |
| 高频相对增益 +1.5~2% | 不能。native 侧。 |
| 线性 USM 模型 PvZ MAE 6.87、对不上 | 得到解释：Java 层根本不传 USM 系数，只传一个“细节强度”int；native 效果不是线性 USM（且 `nSharpenStrength` 恒为 0，说明 native 侧把这个 int 当作结构/细节强度统一处理）。线性 USM 从结构上就不对。 |
| 滑块低端行为 | 部分：映射是线性的（`b(IIII)`），无死区代码；但端点对应值待验证（见 §1）。 |

## 3. Python 复刻：能不能写、参数表

能写“Java 层等价”的复刻（滑块 → native 输入 int），**写不出像素级复刻**，
因为像素数学在缺失的 native `.so` 里。

| 参数 | 值 / 来源 |
|---|---|
| 滑块 → 滤镜参数 | `param = min + (max-min)*seek/seekMax`，默认 min=-100、max=100、默认 0；纯线性 |
| 滤镜类型 id | 12292（仅用于路由，不进 native） |
| 进 native 的参数类型 | 12308 |
| `DetailsParam.nSharpenStrength` | **恒为 0**（全部 4 处构造点：presets/r、y、u、ai） |
| `DetailsParam.nStructureStrength` | `(int)param`（float→int 截断） |
| 色调 / 半径 / 限幅 / 归一化 | Java 层无，native 侧未知 |
| 已有黑盒拟合（供参考，非反编译结果） | 色调 0.948·in+5.4；两尺度 USM 最佳 MAE 6.87（PvZ vs vivo100），方向对、像素不对 |

也就是说复刻的缺口只剩一块：**native 的 Details 效果（type 12308）内部**。
拿到它的 `.so` 后，用 REA + Ghidra 反编译 `nativeSetEffectProp` 的处理函数，
才能得到半径、限幅曲线、色调项。

## 4. 音乐 APK（bbk 音乐 10.7.6.0，次要目标）

不含 vivo 锐化代码。dex 里只有长视频清晰度档位枚举
（`SHARPNESS_HARD/NORMAL/SOFT`、`LongVideoSharpness`）；
41 个 `.so` 里只有 3 个命中，全部是第三方通用库：
`libstatic-webp.so`（`WebPSharpYUV*`）、`libvivomusicffmpeg.so`
（FFmpeg 自带 `ff_vf_unsharp`）、`libpag.so`（`mSharpColors`）。未深挖。

## 5. REA / Ghidra 使用记录与限制

- REA 6.8.0 + Ghidra 12.1.4 + JDK 21 已部署，验收 8/8 通过。
- 对 `classes5.dex` 跑 `rea analyze`：**失败**，
  `target_unavailable / unsupported_target / "Cannot open artifact: unsupported binary format"`。
  REA/Ghidra 只支持 native ELF/PE，不支持 Dalvik DEX。
  因此本报告的 Java 层反编译改用 Androguard 4.1.4（venv 内）做 DEX 字节码级还原，
  每条结论都标注了类/方法/指令地址，可复核。
- 真正需要 REA/Ghidra 的目标是 native `.so`，但本 APK 内没有。
  dex 里唯一的两处 `System.loadLibrary` 是 `galleryimagecodec`
  （`VivoImageCodec.java:24`，只做图片解码）和 `qspower-2.0`；
  `ImageProcessRenderEngine` 的 `.so` 在 dex 里找不到加载点，
  最可能在分包 APK（config.arm64 的 split APK）或系统/vendor 库里。
- 下一步要拿到的东西：含照片编辑 native 库的分包 APK 或系统库
  （搜 `libimageprocess` / `galleryimagecodec` 之外的渲染库），
  拿到后对 `nativeSetEffectProp`（type 12308）做 REA + Ghidra 反编译。

## 6. 产物清单（都在 /home/hatch/workspace/rea-vivo-sharpness/）

- `dex-sharp-search.txt` — dex 关键词定位（2 个子代理之一）
- `assets-native-search.txt` — assets/zip/native 定位 + 音乐筛查（2 个子代理之二）
- `java-sharp-decompile.txt` — 16 个关键类的 DEX 字节码（ae/k/c/a、ImageSmartAdjust/ImageAdjust、DetailsParam/AdjustParam、FilterType、ImageProcessRenderEngine、AdjustParameter/ProcessParameter）
- `xref-sharp.txt` — nSharpenStrength / DetailsParam / nativeSetEffectProp 全 dex 引用
- `preset-sharp.txt` — presets/r、y、ai、u 与 ImageShow（含 onProgressChanged）
- `q-sharp.txt` — presets/q.getRenderParamList（滤镜→参数转换器，switch 映射已算出）
- `param-types.txt`、`more-sharp.txt`、`last-sharp.txt`、`as-sharp.txt` — 参数类、tools/l 映射函数、$1 列表类、LUT 滤镜 as
- `dump_*.py`、`venv/` — 复现脚本与 Androguard 环境
- 本报告：`REA-vivo-sharpness-report.md`
