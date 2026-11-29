# vivo 相册 8.8.2.6 — 编辑器全部算法总表

- **目标 APK**：`com.vivo.gallery` 8.8.2.6（87 MB），原文件 `/home/hatch/workspace/user/files/___8.8.2.6_com.vivo.gallery_8080206_11_19yo.apk`，解包于 `/home/hatch/workspace/rea-vivo-sharpness/apk/gallery/`（`classes.dex` ~ `classes7.dex`）。
- **范围**：只限相册编辑器里的图像调节 / 滤镜算法，只为学习算法。锐度已单独出过报告（`../REA-vivo-sharpness-report.md`），本表引用其结论，不重做。
- **方法**：Androguard 4.1.4 DEX 字节码级反编译（venv 在 `../venv/`），switch 一律按 payload 实算分支地址；assets 直接读 JSON / PNG / 二进制。4 份分报告在 `work/`：`01-registry.md`（注册表）、`02-assets-presets.md`（资产与预设）、`03-native-params.md`（native 参数映射）、`04-java-pixel-math.md`（Java 像素数学筛查）。本总表是四份报告的合成，**分报告互相矛盾处已由总表作者用原始 dump 现场复核并纠正，见 §8**。
- **日期**：2026-11-29。

## 0. 结论先行

1. **全部颜色调节在 Java 层都没有像素数学**。滑块 → 线性整数映射（`tools/l.b`）→ `presets/q` 转成 `ProcessParameter`（float progress）→ `presets/r/y/u/ai` 转成 `data.*Param` 或直接 float → `setEffectProp / setAdjustOption / setImageFilter` → native 引擎 `ImageProcessRenderEngine`（`loadLibrary("ImageProcess")`）。像素数学在 native 侧，而 **APK 内没有任何 `lib/*.so`**，所以全部调节的像素算法都给不出，只能还原到“Java 层发给 native 的 type 号 + 参数结构 + 滑块映射公式”这一层。
2. Java 层真正算像素的只有 3 处格式/合成搬运 + 1 处系统模糊调用 + 若干几何合成（见 §4），**没有一处是颜色调节数学**。`ColorMatrix` 全作用域 0 调用，`setPixels` 0 处，`GPUImage` 0 命中。
3. 调节项总数：UI 列表 15 项（自动 + 14 项基础调节，含条件追加的增强/去雾）+ 不上滑块列表的 HSL 色相、色彩平衡、XY 调节、虚拟镜头模糊、动态天空、LUT 滤镜、美颜、去噪（仅常量，无 UI、无参数类）等。**任务书里点的黑点、白点、噪点、晕影、结构在 APK 里查无此调节**：晕影 = 暗角（12293）有；黑点/白点/噪点/颗粒没有独立滑块；“结构”没有独立滑块，与锐度共用 Details 通道 12308；清晰度 = 去雾（32806）。
4. 两个已纠正的旧说法：`AdjustParam` 的 9 个 float 不是“色调”，而是高光/阴影/氛围/色温/亮度/对比度/饱和度/自然饱和度/曝光；色调（34049）不在其中，它单独以 `WhiteBalanceParam.tintValue`、native type 12291 发出。

## 1. 总表：全部调节项

`v` = 滑块 int 值（钳制到 min~max 后）；`progress` = 进 native 前的 float。type 分三层，见表头：滤镜 typeId（`filters/c.y()`）→ 参数 type（`ProcessParameter.getType()`）→ native prop type（`setEffectProp/setAdjustOption` 第一参数），多数相同，例外已标出。

| # | 调节（中文 / 英文 key） | 滤镜类 / 源码 | 滤镜 typeId | G() | 滑块 min/max/default | 滑块 → progress（`presets/q`） | native type / 参数对象与字段 | 复现类 |
|---|---|---|---|---|---|---|---|---|
| 1 | 自动 / `auto` | `d` / ImageFilterAutoAdjust | 33536 | — | 0/100/0 | 不是滑块（`onNewValue` 对 33536 提前返回） | 33536，`setAutoAdjustFilter(33536, AutoFixParam{brightness,contrast,saturation,temperature})`；`ai` 优化 1/2/3/5 型另补 `setAdjustOption(32805, false, 0.05/0.08/0.06)`，2 型补 `setAdjustOption(12291, false, 0.048)` | B（native） |
| 2 | 智能调节 / `auto` | `ag` / ImageFilterSmartAdjustAuto | −200（哨兵） | 1 | 0/100/80 | 无；`presets/q` 无 −200 分支，直接跳过；触发 `ImageSmartAdjust` 自动分析路径 | 无 native type | B（自动分析在 native/服务侧） |
| 3 | 曝光 / `exposure` | `r` / ImageFilterExposure | 32805 | 2 | −100/100/0 | `v/100.0`（double 除） | 12544（`AdjustParam.mFInsExposure`，见 §2.3）；另 `AdjustParameter(32805, v/100)` | B |
| 4 | 亮度 / `brightness` | `i` / ImageFilterBrightness | 12294 | 3 | −100/100/0 | `(float)v`（无缩放） | 12544（`mFInsBright`） | B |
| 5 | 对比度 / `contrast` | `o` / ImageFilterContrast | 12295 | 4 | −100/100/0 | `v/100` | 12544（`mFInsContrast`） | B |
| 6 | 高光 / `highlights` | `u` / ImageFilterHighLight | 12288 | 5 | −100/100/0 | `v/100` | 12544（`mFInsHighlight`） | B |
| 7 | 阴影 / `shadow` | `ad` / ImageFilterShadow | 12289 | 6 | −100/100/0 | `v/100` | 12544（`mFInsShadow`） | B |
| 8 | 饱和度 / `saturated` | `ac` / ImageFilterSaturated | 12296 | 7 | −100/100/0 | `(v+100)/100`，∈[0,2] | 12544（`mFInsSaturation`，默认 1.0） | B |
| 9 | 自然饱和度 / `nsaturated` | `x` / ImageFilterNaturalSaturation | 12297 | 8 | −100/100/0 | `v/100.0`（double 除） | 12544（`mFInsVibrance`，注意不是 Saturation 字段） | B |
| 10 | 色温 / `colortemp` | `n` / ImageFilterColorTemprature | −100（哨兵，非 FilterType 常量） | 9 | −100/100/0，双向滑块 | 基础 `0.006*(v+100)−0.6`，∈[−0.6,0.6]；有 `peview/as`（ProRAW 参数）时按 `tools/l.a` 锚点重算（见 §2.2） | 12544（`mFInsTemperature`）；`AdjustParameter(-100, …)` | B（锚点算法 `tools/l.a(IIFI)` 未解） |
| 11 | 色调 / `tone` | `ak` / ImageFilterTone | 34049 | 10 | −100/100/0，双向滑块 | 无 `as` 时 `(float)v`；有 `as` 时按 `tools/l.a` 锚点重算（±100 量级，见 §2.2） | **native type 被覆写为 12291**，`WhiteBalanceParam{tintValue=(int)progress, temperatureValue=0 恒定}`（见 §8 异常） | B |
| 12 | 锐度 / `sharpen` | `ae` / ImageFilterSharpen | 12292 | 11 | **0**/100/0（列表内 `ae.c(0)` 把 min 改为 0） | `AdjustParameter(12308, (float)v)`——**改标为 12308** | 12308，`DetailsParam{nSharpenStrength=0 恒定, nStructureStrength=(int)progress}`（4 处构造点一致：`presets/r、y、u、ai`） | B（见锐度报告；核半径/限幅/色调在 native 侧） |
| 13 | 褪色 / `colorfading` | `m` / ImageFilterColorFading | 32816 | 12 | 0/100/0 | `(float)v` | 32816，`ColorFadingParam{strengthValue=(int)progress}` | B |
| 14 | 暗角 / `vignette` | `al` / ImageFilterVignette | 12293 | 13 | 0/100/0 | `1.0−v/100` | 12293，`setAdjustOption(12293, false, progress)`（无参数对象） | B |
| 15 | 增强（氛围） / `enh` | `q` / ImageFilterEnhance | 12304 | 14 | −100/100/0 | `EnvEnhanceParameter(12304, v/100)`（`q/r.c`）；`u.c` 把它重标为 32806（见 §8） | 12544（`mFInsAmbiance`）；另 `setAdjustOption(12304, false, progress)`（`u/ai` 路径） | B |
| 16 | 去雾 / `dehaze` | `q` / ImageFilterEnhance | 32806 | 14（与增强共用类） | −100/100/0 | `EnvEnhanceParameter(32806, (float)v)` | 32806，`DehazeParam{dehazeValue=(int)(progress×0.75)}` | B |
| 17 | 色相 / HSL | `v` / ImageFilterHueSaturation | 32789 | —（无 G()，不上滑块列表） | —（HashMap 参数） | 无 progress；`HsvSaturationParameter.updateHsvValue(HashMap)` | 32789，`HueSaturationParam{mHsvParam[10]}`，每段 `{hue, sat, val, colorBase, bIsChanged}`；色相基准 `[0,25,60,105,180,240,295,333,0,0]` | B |
| 18 | 色彩平衡 | `l` / ImageFilterColorBalance | 32790 | — | —（HashMap 参数） | 无 progress；`ColorBalanceParameter.updateColorValue(HashMap)`，key 0→low、1→mid、2→high，内层 red/green/blue | 32790，`ColorBalanceParam{lowR/G/B, midR/G/B, highR/G/B}`（注意拼写 `hight*`） | B |
| 19 | XY 调节 | `an` / ImageFilterXYAdjust | 32792 | — | — | `XYAdjustParameter` 直接取对象，`setbIsNewSrc(1)` | 32792，`XYAdjustParam{portraitStyle, fInsAdjustX/Y, bIsNewMask, bIsNewSrc=1, maskBitmap, srcBitmap}` | B |
| 20 | 虚拟 / 镜头模糊 | `at` / VirtualFilter | 12306 | — | —（字段参数） | `VirtualParameter(K(), h()/100, u, s, t, w, v)`，模式 1/2/3 做 ±360° 归一化 | 24576，`LenBlurParam{blurShape, blurType, progress, angle, innerRadius=宽×scale×0.2, outerRadius=宽×scale×0.3, centerX/Y, scaleBitmap}` | B |
| 21 | 动态天空 | `dynamicsky/a` / DynamicSkyGesture | 33559 | — | — | `ImageLoopParameter`（构造器写死 type 33559） | 33559，`ImgLoopParam{bmpLock, lstPathPoint, nSpeed, nSaveFPS, bSaveMode}`（`GalleryRenderEngine` 侧先 `transform()`） | B |
| 22 | LUT 滤镜 | `as` / PhotoFilterFx | 36863（参数传入） | — | 0/100/80（`f`=80） | `FilterEffectParameter(Lookup.getId(), progress=h()/100)` | `setImageFilter / setImageFilterNoLookup(lookupId, bitmap, progress)`；LUT 本身是 64×64 RGB PNG（见 §5），像素查表在 native/GPU | B（LUT 图片本身可复用，见 §5） |
| 23 | 美颜（磨皮/美白/亮肤） | `e` / ImageFilterBeauty（`g` 肤色 12311） | 12310（`g` 肤色 12311） | — | — | 旧 `ImageFilterBeauty.a(Bitmap,F,Z)` 是 `"dont use"` stub，只打日志返回原图 | 12310，`BeautyParam{nFaceBrightnessStrength, nSkinSmoothStrength, nSkinWhiteStrength}`；真路径经 `beauty/util/b` 门面 → `BeautyJNI.nativeHangzhouBeautyProcessMultiParam2`（native）/ VAS 服务；美颜路径另有 `setAdjustOption(12292, false, 0.2f)` 与 `setEffectProp(32864/32857/32865, …)` 调用点（参数构造未解，见 §8） | B（磨皮数学在 native/服务侧；Java 只有 RGB→NV21 转换，见 §4） |
| 24 | 去噪 | —（无滤镜类载体） | 32821（仅 `FilterType` 常量，0x8035） | — | — | — | **无 `DenoiseParam` 类、无专属分支**；`presets/r/y` switch 里无 32821 key。引擎侧另有 `$DenoiseParam{colorDenoise, luminanceDenoise}`，Java 侧无入口 | B（不存在 Java 入口；native 是否接线未知） |
| 25 | 模糊（三型） | `h` / ImageFilterBlur | —（`BlurParameter` 由创建处 `setType` 补） | — | — | `BlurParameter` 经 `presets/a.a()` 造对象 | 24576（镜头模糊，同 20）；32852 动态模糊 `MotionBlurParam{nAngleValue=45 固定, nDistanceValue=(int)progress}`；32853 马赛克 `MosaicParam{nKernelSize=(int)progress}`；32854 径向模糊 `RadialBlurParam{nBlurNum=(int)progress, nType∈{0,1}}` | B |
| 26 | 自动优化（一键） | `ar` / OptimizeFilter（dex 中无 `<init>`） | —（`OptimizeParameter` type 1–5） | — | — | 1–5 型小整数 | 33536 `setAutoAdjustFilter` + 见总表第 1 行的补发；4 型 `setEffectProp(12310, BeautyParam)` | B |
| 27 | 星光 / 光效 / 自定义 | `aj` 风格化等 | 32823 / 32851 / 36865 | — | — | 各自参数对象原样 | 32823 `StarlightParam{nKiraCount（经 `presets/x.a` 映射，未解）, nKiraSize, bIsNewLookup, glittersBmp, …}`；32851 `InLightEffectParam{offsetX/Y, scaleXY, rotateZ, brightness, saturation, hsv, intensity, exposureStyle, maskCoordType, bIsNewMask, maskBitmap}`；36865 引擎 `CustomParam{assetManager, configFolderPath, intensity}` | B |

**查无此调节（APK 里没有，不要再找）**：黑点、白点、噪点（独立滑块）、颗粒、结构（独立滑块）、曲线（`FILTER_TYPE_CURVE`=12290 只在 `FilterType` 枚举里，无 UI 列表项、无滤镜类载体）、鲜艳度另一路（32802，仅常量）、白平衡独立滑块（12291 无滤镜类载体，见 §8）。arsc 检索 0 命中的词：黑点、白点、噪点、晕影、结构、颗粒（“锐化”在 arsc 里也只有 1 处描述性命中，无独立词条）。

## 2. 调用链（Java 层，全调节共用）

```
滑块 UI
  ImageShow.onProgressChanged / ImageSmartAdjust.onProgressChanged
    → parameter = min + (max-min)*seek/seekMax        (tools/l.b，整数线性，无曲线)
    → updateFilterParameter(parameter) → filters/c.a(I) 置当前值 i
    特殊：色温/色调在 ImageSmartAdjust 里先置 h=true；base preset 为 presets/d 且 z()==100001 时走另一路径
滤镜
  filters/c (ImageFilter，基类，a=max 100, b=min -100, f=默认 0, i=当前 0)
    → filters/k (ImageFilterColor，颜色类，w=7) → 17 个颜色子类（无一重写 a(Bitmap,F,Z)，只定 typeId 与 G()）
    → k.a(Bitmap,F,Z) 只做路由：取 presets/s.c(list) → d(list) → s.a(bitmap)，无像素调用
转换
  presets/q.getRenderParamList (GPUParameterCreater)：22 个 key 的 sparse-switch，见 §2.1
  presets/r.c / y.c：实例版转换器，公式与 q 逐项相同
  presets/u.c：EnvEnhance 专用转换器，只认 12304/12308/32806
  presets/w / ab：只转 LUT（y()==36863 的 as 实例）
渲染（离屏 / 屏上两条路，行为相同，transform 规则不同，见 §6）
  presets/r.a (onscreen) / y.a (offscreen)：先发 AdjustParam(12544)，再 8 个 key 的 sparse-switch
  presets/u.a / ai.a(EnvEnhanceParameter)：12304/12308/32806 三分支 + 默认传 Float
  presets/ai：缩略图/offscreen 路径，按 instanceof 分发（自动优化/星光/光效/XY/模糊/LUT/自定义）
引擎
  ImageProcessRenderEngine：51 个 native 方法，<clinit> 只 loadLibrary("ImageProcess")
    nativeSetEffectProp(J, I, Object) / nativeSetAdjustOption(J, I, Z, F) / nativeSetImageFilter(…) / setAutoAdjustFilter(J, I, AutoFixParam)
```

### 2.1 `presets/q` 22 分支全表（滑块 → progress）

`v` 为钳制后滑块 int。`AdjustParameter(type, progress)` / `EnvEnhanceParameter(type, progress)`。

| 滤镜 type | 参数 type | progress 公式 |
|---|---|---|
| −100 色温 | −100 | 基础 `0.006*(v+100)−0.6`；有 `peview/as` 时重锚定（§2.2） |
| 12288 高光 | 12288 | `v/100` |
| 12289 阴影 | 12289 | `v/100` |
| 12291 白平衡（无滤镜类载体） | 12291 | `0.006*(v+100)−0.6`，∈[−0.6,0.6] |
| 12292 锐度 | **12308** | `(float)v`（改标） |
| 12293 暗角 | 12293 | `1.0−v/100` |
| 12294 亮度 | 12294 | `(float)v` |
| 12295 对比度 | 12295 | `v/100` |
| 12296 饱和度 | 12296 | `(v+100)/100`，∈[0,2] |
| 12297 自然饱和度 | 12297 | `v/100.0`（double 除） |
| 12304 增强 | 12304 | `v/100` |
| 12306 虚拟 | 12306 | `VirtualParameter`（字段算出，非滑块公式） |
| 12308 结构 | 12308 | `(float)v` |
| 32789 色相 | 32789 | 无 progress，`updateHsvValue(HashMap)` |
| 32790 色彩平衡 | 32790 | 无 progress，`updateColorValue(HashMap)` |
| 32792 XY 调节 | 32792 | 直接取对象，`setbIsNewSrc(1)` |
| 32805 曝光 | 32805 | `v/100.0`（double 除） |
| 32806 去雾 | 32806 | `(float)v`（与 12308 共用分支） |
| 32816 褪色 | 32816 | `(float)v` |
| 33559 动态天空 | 33559 | `ImageLoopParameter` |
| 34049 色调 | 34049 | 无 `as` 时 `(float)v`；有 `as` 时重锚定（§2.2） |
| 36863 LUT | — | `FilterEffectParameter(Lookup id, progress=v/100)`；`isNil` 时只打日志 |

### 2.2 色温 / 色调的重锚定（`peview/as` + `tools/l.a`，仅 ProRAW 场景）

- 色调 34049：`anchor = tools/l.a(200, min, min(as.a,150), 34049)`；`anchor==v` → progress=`(float)v`；`anchor<v` → `(v−anchor)/(max−anchor)*100`；`anchor>v` → `(anchor−v)/(anchor−min)*(−100)`。
- 色温 −100：基础 `base = 0.006*(v+100)−0.6`；`anchor = tools/l.a(200, min, (float)as.b, −100)`；`anchor==v` → base；`anchor<v` → `(v−anchor)/(max−anchor)*0.6`；`anchor>v` → `(anchor−v)/(anchor−min)*(−0.6)`。
- `tools/l.a(IIFI)` 的锚点算法本身未解；无 `as` 时两项都是纯滑块函数。

### 2.3 `AdjustParam`：9 个 float 的并集发送（type 12544）

`AdjustUnionParameter.getAdjustParam(list)` 把 9 类参数折进一个 `AdjustParam`，各字段 = 对应 `AdjustParameter.getProgress()` **原样复制，无缩放**（缩放已在 §2.1 做完）：

| 参数 type | `AdjustParam` 字段 | 默认值 |
|---|---|---|
| −100 色温 | `mFInsTemperature` | 0.0 |
| 12304 增强 | `mFInsAmbiance` | 0.0 |
| 32805 曝光 | `mFInsExposure` | 0.0 |
| 12288 高光 | `mFInsHighlight` | 0.0 |
| 12289 阴影 | `mFInsShadow` | 0.0 |
| 12294 亮度 | `mFInsBright` | 0.0 |
| 12295 对比度 | `mFInsContrast` | 0.0 |
| 12296 饱和度 | `mFInsSaturation` | **1.0** |
| 12297 自然饱和度 | `mFInsVibrance` | 0.0 |

全默认（饱和度 1.0、其余 0）时返回 null，不发送。`presets/r.a/y.a` 循环前发一次真实 `AdjustParam`；循环后若 `w==true`（发过任何 prop），**再发一次默认值**（饱和度 1.0、其余 0）——发送顺序与内容按字节码写清，意图未定（为何发完真实值又发默认值，APK 内无证据）。

### 2.4 `presets/r.a / y.a` 8 分支全表（参数 → native）

| 参数 type key | native 调用 | 参数构造 |
|---|---|---|
| 12291 白平衡 | `setAdjustOption(12291, false, progress)` | 无参数对象，boolean 恒 false |
| 12293 暗角 | `setAdjustOption(12293, false, progress)` | 同上（与 12291 共用分支体） |
| 12308 细节/锐度 | `setEffectProp(12308, DetailsParam)` | `nStructureStrength=(int)progress`，`nSharpenStrength=0` |
| 32789 色相 | `setEffectProp(32789, HueSaturationParam)` | 经 `HsvSaturationParameter.getRenderEngineParam()` |
| 32790 色彩平衡 | `setEffectProp(32790, ColorBalanceParam)` | 经 `ColorBalanceParameter.getRenderEngineParam()` |
| 32806 去雾 | `setEffectProp(32806, DehazeParam)` | `dehazeValue=(int)(progress×0.75)` |
| 32816 褪色 | `setEffectProp(32816, ColorFadingParam)` | `strengthValue=(int)progress` |
| 34049 色调 | `setEffectProp(12291, WhiteBalanceParam)` | `tintValue=(int)progress`，`temperatureValue` 恒 0（全 dex 无写入点） |

不在 switch 中的类型（12288、12289、12294、12295、12296、12297、12304、32805、−100 等）在循环里无分支——它们已被折进 §2.3 的 `AdjustParam`。`presets/r.a/y.a` 的排序表（18 项）：`[12289, −100, 12294, 12295, 12296, 12297, 32805, 12288, 12304, 32806, 12293, 12292, 12308, 32789, 32790, 12291, 34049, 32816]`。

## 3. 逐项小结：每项能不能复现

**复现难度分级**：A = Java 层公式完整，可直接写 Python；B = Java 层只给 type + 参数，像素数学在 native `.so`（包外）里，不可复现；C = 连 Java 入口都不完整。

| 调节 | 难度 | 说明 |
|---|---|---|
| 曝光、亮度、对比度、高光、阴影、饱和度、自然饱和度、色温（无 as 时）、增强 | B | 滑块→progress 公式完整（§2.1），但 9 个 float 是打包进 `AdjustParam` 交给 native 的，native 内部怎么把这 9 个 float 变成像素，APK 给不出 |
| 色温/色调（有 ProRAW `as` 时） | C | 还要 `tools/l.a` 锚点算法，未解 |
| 色调 | B | 公式完整，但 native type 被覆写为 12291 且 `temperatureValue` 恒 0，见 §8 |
| 锐度 | B | 详见锐度报告；黑盒拟合（色调 0.948·in+5.4、两尺度 USM MAE 6.87）方向对、像素不对 |
| 褪色、暗角、去雾 | B | 参数构造完整（§2.4），像素数学在 native |
| 色相、色彩平衡、XY 调节 | B | HashMap/对象结构完整，像素数学在 native |
| 虚拟镜头模糊、动态天空、LUT、星光、光效、自定义、模糊三型、自动优化 | B | 参数对象字段完整（§1），像素数学在 native/GPU |
| 美颜 | B | 只传 3 个 int（`BeautyParam`）；磨皮数学在 native/服务侧 |
| 去噪 | C | 只有 `FilterType` 常量 32821，无 UI、无 `DenoiseParam` 类、无分支；native 是否接线未知 |
| 曲线 | C | 只有 `FilterType` 常量 12290，无 UI、无滤镜类 |

**Python 复刻能写到哪一步（以曝光为例）**：`slider → v → progress = v/100 → AdjustParam.mFInsExposure = progress → setEffectProp(12544, AdjustParam)`，这条 Java 链可以 1:1 复现；但 `AdjustParam` 进 native 之后曝光到底是乘 `2^progress`、还是 `progress*某系数`、还是走曲线，**无法从本 APK 知道**，任何数字都是猜的。

## 4. A 类：Java 层真正算像素的地方（全部与颜色调节无关）

| # | 位置 | 公式 / 做法 | 用途 | 可复现 |
|---|---|---|---|---|
| A1 | `com/vivo/beauty/util/d.a([B [I I I)V`（classes3.dex） | RGB→NV21，BT.601：`Y=((66R+129G+25B+128)>>8)+16`，`U=((-38R−74G+112B+128)>>8)+128`，`V=((112R−94G−18B+128)>>8)+128`，clamp 0~255，VU 交错 2×2 采样 | 美颜 VAS 管线输入转换 | ✅ 完全可复现 |
| A2 | `photoeditormodule/c/d.a(Bitmap)[B`（`STUtils.getBGRFromBitmap`） | 逐行 `getPixels`，ARGB→BGR byte[] 重排 | SenseTime 人脸/人体 native 算法输入 | ✅ 完全可复现 |
| A3 | `photoeditormodule/peview/h.a(Bitmap, ArtFilterInterface)` | `out[i] = (orig[i] & 0xFF000000) \| (flt[i] & 0x00FFFFFF)`（保留原图 Alpha，RGB 取滤镜结果） | 艺术滤镜 Alpha 移植；滤镜本身在第三方 `ArtFilterInterface` 实现里 | ✅ 合成行可复现，滤镜本身不可 |
| A4 | `photoeditormodule/tools/i.a(Context, Bitmap, F, Z)` | `ScriptIntrinsicBlur`，半径原样透传 | AI 构图 + 预览的模糊；**不是**编辑器模糊滤镜（那走 B 类 24576） | ⚠️ 半可复现（核在 Android 系统 intrinsic 内） |
| A5 | 几何合成 | `filters/ah` 方形画布 `scale=max(H/x,W/w)`，超 2048 等比缩；`filters/t` 几何裁剪 `RectF→Rect` + Matrix `drawBitmap`；`filters/ab` 修复前 4 字节对齐裁剪 `(w>>2)<<2`；`filters/ap` 光效前等比缩小 | 画布/裁剪/修复预处理 | ✅ 几何部分可复现；修复像素本身在 native |

死代码：`filters/aa`（ImageFilterRS，RenderScript 3×3 卷积）——无子类、无 `new-instance`、核 `setCoefficients` 0 次调用、`J()` 为空实现，**不计入**。`getPixels` 全作用域仅 3 处（A2 + A3），`setPixels` 0 处。

## 5. 资产与预设：唯一带调节数值的 JSON + LUT

### 5.1 `assets/search/photoeditoradjustparams.json`（version `20200213`）

21 个滤镜，每款固定 14 个分量（12 个标量 + 色相 + 色彩平衡）。标量全表（`type_value`，整数）：

| 滤镜 | 曝光 32805 | 自然饱和 12297 | 饱和度 12296 | 亮度 12294 | 对比度 12295 | 高光 12288 | 色温 −100 | 阴影 12289 | 暗角 12293 | 色调 34049 | 褪色 32816 | 锐化 12292 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| food1 | 10 | 0 | 10 | 0 | 0 | −20 | 2 | 0 | 0 | 0 | 0 | 20 |
| food2 | 0 | 0 | 24 | 30 | 10 | 0 | 6 | 35 | 0 | 10 | 0 | 0 |
| scene1 | 25 | 0 | 10 | 0 | 20 | 0 | 0 | 10 | 0 | 0 | 0 | 0 |
| scene2 | 0 | 0 | 35 | 40 | 0 | 0 | −18 | 0 | 5 | 0 | 0 | 0 |
| scene3 | 0 | 0 | 13 | 15 | −22 | 0 | 6 | −13 | 0 | 0 | 0 | 0 |
| scene4 | 0 | 0 | 10 | 15 | 21 | 0 | 6 | −8 | 0 | 0 | 0 | 0 |
| common1 | 8 | 18 | 0 | 15 | 11 | −19 | 0 | 0 | 0 | 0 | 0 | 2 |
| street1 | 12 | 0 | 0 | 25 | 6 | 0 | 5 | −5 | 0 | 0 | 0 | 0 |
| building1 | 0 | −26 | 10 | 12 | 26 | 17 | −12 | 0 | 0 | 0 | 0 | 0 |
| human1 | 5 | 5 | 5 | 15 | 0 | 0 | −4 | 0 | 0 | 0 | 0 | 0 |
| human2 | 18 | 0 | 0 | 51 | −47 | 20 | 0 | −24 | 0 | 0 | 0 | 0 |
| animal1 | 18 | 0 | 33 | 32 | −22 | 25 | 0 | 38 | 0 | 4 | 0 | 0 |
| pet1 | 18 | 0 | 33 | 32 | −22 | 25 | 0 | 38 | 0 | 4 | 0 | 0 |
| fun1 | 0 | 0 | 20 | 34 | 10 | 0 | −18 | −30 | 0 | 0 | 0 | 0 |
| sport1 | 20 | 0 | −30 | 0 | 18 | 8 | 0 | −10 | 30 | 0 | 0 | 0 |
| indoor1 | 0 | 0 | 0 | 42 | 0 | 0 | 12 | 0 | 0 | 0 | 0 | 0 |
| indoor2 | −5 | 0 | 5 | 10 | 0 | 0 | 0 | 0 | 0 | 6 | 0 | 20 |
| clothes1 | 3 | 20 | 0 | 15 | 11 | −19 | 0 | 0 | 0 | 0 | 0 | 0 |
| transport1 | 3 | 20 | 0 | 15 | 11 | −19 | 0 | 0 | 0 | 0 | 0 | 30 |
| word1 | 3 | 20 | 0 | 15 | 11 | −19 | 0 | 0 | 0 | 0 | 0 | 30 |
| electronic1 | 3 | 18 | 0 | 15 | 11 | −19 | −12 | 0 | 0 | 0 | 0 | 30 |

要点：锐化非零仅 6 款（food1/indoor2=20，transport1/word1/electronic1=30，common1=2）；暗角仅 sport1=30；褪色 21 款全 0；animal1 与 pet1 14 项逐项相同；clothes1/transport1/word1 标量高度重合，仅锐化不同。`_ex` 变体与主文件相比**仅 human1 不同**（曝光 5→6、自然饱和 5→0、饱和度 5→8、对比度 0→10、高光 0→−14，色相红/橙/黄三元组变化），其余 20 款相同。色相全表 189 行、色彩平衡全表 63 行见 `work/02-assets-presets.md` §2.3–2.4（无省略）。

### 5.2 LUT 与其他数值资产

- **滤镜 LUT 是 PNG，不是数值表**：全包无 `.cube`/`.3dl`；`collage_editor_filters/` 55 个滤镜的 LUT 是 64×64 RGB PNG（明文版 40 个）+ 同名 `_encrypt` 加密版（40 对逐比对 0 对字节相同，文件头非 PNG magic，Pillow 打不开）；55 个 `effectGeneralConfig.json` 全为 `lutFilter`、`intensity` 恒为 1.0，无强度曲线。`filters/b`（FilterConfig）注册 8 组 LUT（人像/夜景/美食/日系/胶片/风格/黑白等，Lookup id 见 `work/01-registry.md` §11）。
- `assets/beauty/nti_beauty_lut.dat`（58,956 B）：无头、无 ASCII；大小恰好 `3×17³×4`，但按 float32 解读前值为非规格化垃圾值——**不能从 assets 认定结构**，需 native 侧确认。
- `stylize/` 20 个艺术特效的配置里有数值 uniform（intensity/value/iTime/sides/distanceX/Y 等），但全是几何/叠加参数，与调节滑杆无关。
- **明确无**：锐化核/强度映射表、结构/清晰度/去雾曲线表、黑点/白点/噪点/晕影数值表、美颜滑杆默认值表。

## 6. 引擎与参数类

- `ImageProcessRenderEngine`（classes4.dex）：`<clinit>` 只 `loadLibrary("ImageProcess")`；除 `setEffectNotify` 外全部 51 个 native 方法（14 static + 36 实例 native* + `setAutoAdjustFilter`），实现不在 APK 内。入口：`nativeSetEffectProp(J,I,Object)`、`nativeSetAdjustOption(J,I,Z,F)`、`nativeSetImageFilter(J,I,Z,Bitmap,I,I,Bitmap,I,I,F)`、`nativeSetImageFilterNoLookup(J,I,Bitmap,F)`、`setAutoAdjustFilter(J,I,AutoFixParam)`，另有 `nativeSetTonalContrastFilter`（`TonalContrastParam{lowTones,midTones,highTones,protectShadows,protectHighlights}`，Java 侧调用点未核实）、`nativeSetHealingOption`、`nativeGetHistogram`（直方图计算在 native，Java 无循环）。
- `imageprocess_api/data/*Param` 共 30 个类：`transform()` 除 3 个数组类（CustomFilter/HueSaturation 逐元素 transform）外全部逐字段原样复制；唯一改名 `ImageHumanParam → $GetHumanParam`；`CommonParam`/`DeformMode` 直接继承引擎类、无 transform。另有 18 个仅引擎侧有的 `$Param` 类（`ExposureParam`、`DenoiseParam{colorDenoise,luminanceDenoise}`、`VibranceParam`、`WhiteGradationParam{nBlackValue,nWhiteValue}`、`TonalContrastParam`、`MatchColorParam`、`OilPaintParam` 等），Java 侧无入口或调用点未核实——**黑点/白点可能对应 `WhiteGradationParam`，但 Java 侧无任何调用证据，不要据此认定**。
- transform 规则（Java 层事实）：离屏路径（`ImageProcessOffscreenRender.setEffectProp`）**不做 transform，直通 native**；屏上路径（`GallerySurfaceViewManage.setEffectProp`）先 `transform()` 再下发；`GalleryEffect.setCustomEffectProp` 仅 type 36864 时 transform；`GalleryRenderEngine` 仅 type 33559 时 transform。

## 7. `setEffectProp / setAdjustOption` type 全集（经分支核实）

`setEffectProp`：12544 `AdjustParam`、12308 `DetailsParam`、32789 `HueSaturationParam`、32790 `ColorBalanceParam`、32806 `DehazeParam`、32816 `ColorFadingParam`、12291 `WhiteBalanceParam`（key 34049 时覆写）、12310 `BeautyParam`、24576 `LenBlurParam`、32851 `InLightEffectParam`、32792 `XYAdjustParam`、32823 `StarlightParam`、36865 引擎 `CustomParam`、32852 `MotionBlurParam`、32853 `MosaicParam`、32854 `RadialBlurParam`、33559 `ImgLoopParam`、36867 `WarpParam`，另有默认分支直接传 `Float`（已知转换器产物上不可达）。
`setAdjustOption(type, false, float)`（boolean 在核实到的调用里恒为 false）：12291、12293、12304、32805（固定 0.05/0.08/0.06）、12292（美颜路径固定 0.2f）、任意 `AdjustParameter` type（`ai.processOnThumbnail` 分发）。
只定位、未分支级还原的类型（不展开）：32817、32864/32857/32865、12322、refocus 各类、`presets/aa`/`af` 等调用点、视频/拼贴模块。

## 8. 异常、纠正与未解清单

### 8.1 字节码异常（按原样记录，不“纠正”）

1. **色调 → 白平衡覆写**：`presets/r` 与 `y` 的 34049（Tone）分支目标是 `WhiteBalanceParam{tintValue}` → `setEffectProp(12291, …)`，而 12291 本身走 `setAdjustOption`。两处 payload 一致，运行时行为未验证。
2. **`WhiteBalanceParam.temperatureValue` 恒为 0**：classes4+classes5 全 dex 无任何写入点；`r/y` 路径发出的白平衡参数只有 `tintValue` 被赋值。
3. **色温伪类型 −100**：无任何 `FilterType` 常量与之对应（api 类的 `COLORTEMPERATURE=156` 是另一个常量，不要混淆）；它只在转换与 `AdjustUnionParameter` 映射里作为色温的 key。
4. **`u.c` 与 `q/r.c` 对 12304 的重标不一致**：`q/r.c` 里 12304 保持为 `EnvEnhanceParameter(12304, v/100)`，`u.c` 把它写成 32806；两条转换路径入口不同，字节码未说明哪条优先。
5. **Smart 列表命名疑似错位一位**：`q(12304)` 取名自 `a[12]`（暗角串），`q(32806)` 取名自 `a[13]`（增强串）；Adjust 列表用 `a[13]`/`a[14]`。
6. **`setAdjustOption` 布尔参数是 false 不是 true**：`y` 的 `v1` 在地址 120 处 `const/4 0`，至调用点未再赋值；`r` 同构。旧摘要称 true 是错的。
7. **`presets/u` 不是一律发 32806**：12304 → `setAdjustOption`，12308 → `DetailsParam`，32806 → `DehazeParam`，其他 → 直接传 `Float`。

### 8.2 本次合成时纠正的分报告错误（总表作者用原始 dump 复核）

1. **曝光 32805 与自然饱和度 12297 的除数是 100 不是 200**：`01-registry.md` §2/§5 写 `param/200` 是错的。原始指令为 `div-double v4, v11`，其中 `v11` = `const-wide/high16 4636737291354636288` = 100.0（double），即 `progress = v/100.0`。`03-native-params.md` 的 `/100` 是对的。
2. **色温基础常数是 −0.6 不是 −0.56**：`01-registry.md` §5 写 `(param+100)*0.006−0.56` 是错的。原始指令为 `(v+100)*1.2/200` 再加常量位模式 `−1088841318` = −0.6f，即 `0.006*(v+100)−0.6`。`03-native-params.md` 的 −0.6 是对的。
3. **`0x8015` 是色相 32789，不是去噪 32821**：`04-java-pixel-math.md` B3/B4 写 “switch key `0x8015`（32821 去噪）”是进制换算错——0x8015 = 32789（HUE_SATURATION），去噪 32821 = 0x8035。`presets/q` 的 sparse-switch payload 实际 keys 为 `-64, 3000, 3001, 3003, 3004, 3005, 3006, 3007, 3008, 3009, 3010, 3012, 3014, 8015, 8016, 8018, 8025, 8026, 8030, 8317, 8501, 8fff`（十六进制），其中无 8035。去噪“无专属参数类、无专属分支”的定性不受影响。
4. **`04` 的 B1 表里 `ag/ak/m/n` 的 type 号“未定”是该任务未追踪，不是不存在**：按 `01` 的结果，`ag`=−200、`ak`=34049、`m`=32816、`n`=−100（另 `d`=33536、`l`=32790、`r`=32805、`v`=32789）。

### 8.3 未解清单（没有的不要编）

- native 侧一切未知：51 个 native 方法的实现、每个 type 的内部处理（包括 12308 的半径/限幅/色调）都不在 APK 内。
- 滑块 100 对应 native int 100 还是 50：`SeekBar.getMax()` 步数值由布局/初始化设定，dex 常量中未找到。
- `tools/l.a(IIFI)` 锚点算法、`presets/x.a(I)`（星光 `nKiraCount` 映射）、`r.a/y.a` 循环后发默认 `AdjustParam` 的意图、`AdjustUnionParameter.DEFAULT_VALUE/SAT_DEFAULT_VALUE` 静态值。
- §7 末尾只定位未还原的类型；`filters/c.A()`（HashMap）里 HSL/色彩平衡预设数值的消费侧 key 结构已还原，具体数值在 §5.1 的 JSON 表里。
- 100 个 `_encrypt` LUT 文件需解密方法；`nti_beauty_lut.dat` 结构待 native 确认。

## 9. 要拿到什么才能继续

缺口只剩一块：**含 `ImageProcess` native 库的分包 APK 或系统/vendor 库**（搜 `libImageProcess.so` / `libimageprocess*`）。拿到后用已部署的 REA 6.8.0 + Ghidra 12.1.4 反编译 `nativeSetEffectProp`，按本表的 type 号逐个还原：12544（9 个 float 的像素公式）、12308（细节/锐度）、32789/32790（HSL/色彩平衡）、32806（去雾）、32816（褪色）、12291（白平衡，含恒为 0 的 temperatureValue 是不是 native 侧另有赋值）。

## 10. 证据索引

- 本总表：`ALL_ALGORITHMS.md`（本文件）。
- 分报告与原始证据：`work/01-registry.md` + `work/scratch/`（注册表证据）、`work/02-assets-presets.md`（资产与预设全表，含 HUE 189 行、色彩平衡 63 行）、`work/03-native-params.md` + `work/01-presets.txt`、`02-data-classes.txt`、`03-processparameter.txt`、`06-switches.txt`、`07-transforms.txt`、`08-renderengineparam.txt`、`09-callsites.txt`、`10-transform-summary.txt`、`11-filtertype.txt`、`12-offrender.txt`、`13-last.txt`（参数映射证据）、`work/04-java-pixel-math.md` + `work/scratch/`（像素数学筛查证据）。
- 锐度单项报告：`../REA-vivo-sharpness-report.md`（`dex-sharp-search.txt`、`java-sharp-decompile.txt`、`xref-sharp.txt`、`preset-sharp.txt`、`q-sharp.txt` 等）。
- 方法注：`presets/q` 的 sparse-switch payload keys 为十六进制（`-64, 3000…8fff`）；十进制换算见 §8.2 第 3 条。`FilterType` 有 `com.vivo.imageprocess` 与 `com.vivo.imageprocess_api.filter` 两套并存枚举，个别常量值不同（如 LOOKUP 12287 vs 255）；native type 以 `imageprocess/FilterType` 为准。
