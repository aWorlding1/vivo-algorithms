# vivo 相册 native 参数映射 — Java 层完整还原

> 只做参数结构还原，不做像素数学、不分析 assets 预设、不推测 native 内部算法。
> 目标 APK：`com.vivo.gallery 8.8.2.6`，解包于 `apk/gallery/`（`classes.dex`～`classes7.dex`，共 27,175 个类）。
> 方法：Androguard 4.1.4（`venv/`）DEX 字节码级反编译；switch 一律用 payload 的 `keys`/`targets` 实算目标地址
> （目标地址 = switch 指令地址 + target×2，单位为 16-bit code unit），`if-eq` 按 Dalvik 语义“相等才跳转”解读；
> 浮点常量按 IEEE-754 解码。锐度部分（type 12308）只引用已完成的结论，不重做。
> 依据报告：`REA-vivo-sharpness-report.md`（锐度：`DetailsParam{nSharpenStrength=0, nStructureStrength=(int)progress}`，type 12308）。
>
> 地址写法：`类.方法 @字节偏移`，偏移是该方法字节码内的字节地址（与原始 dump 一致，可复核）。
> 原始 dump 在本目录：`01-presets.txt`（r/y/u/ai/s/q）、`02-data-classes.txt`（data.* 与引擎 `$Param`）、
> `03-processparameter.txt`、`06-switches.txt`（全部 switch 的 keys/targets/分支体）、`07-transforms.txt`、
> `08-renderengineparam.txt`、`09-callsites.txt`（全 dex `setEffectProp`/`setAdjustOption` 调用点扫描，139 处）、
> `10-transform-summary.txt`、`11-filtertype.txt`、`12-offrender.txt`、`13-last.txt`；脚本 `dump2.py`/`analyze.py`/`analyze_switch2.py`/`dump_ft.py`/`dump_offrender.py`/`dump_last2.py`。

## 0. 命名总表（FilterType 常量）

两个 `FilterType` 类（`com.vivo.imageprocess.FilterType` 与 `com.vivo.imageprocess_api.filter.FilterType`，均在 `classes4.dex`）
对本任务相关的 id 取值一致。`type` 在三层含义不同，务必区分：

- **滤镜类型 id**（`filters/c.y()`，进 `presets/q` 与 `r.c/y.c/u.c` 的 switch key）；
- **参数类型 id**（`ProcessParameter.getType()`，进 `presets/r.a/y.a` 的 switch key；多数与滤镜类型相同，例外见 §1）；
- **native prop 类型**（`setEffectProp(type, …)` / `setAdjustOption(type, …)` 的第一个 int 参数；多数等于参数类型，例外：34049→12291）。

| id（十进制 / 十六进制） | FilterType 常量名 | 中文调节项 |
|---|---|---|
| -100 | （无常量，是伪类型） | 色温（temperature，见 §5） |
| 12288 / 0x3000 | FILTER_TYPE_HIGHLIGHT | 高光 |
| 12289 / 0x3001 | FILTER_TYPE_SHADOW | 阴影 |
| 12291 / 0x3003 | FILTER_TYPE_WHITEBALANCE | 白平衡 |
| 12292 / 0x3004 | FILTER_TYPE_SHARPEN | 锐度 |
| 12293 / 0x3005 | FILTER_TYPE_DARKCORNER | 暗角 |
| 12294 / 0x3006 | FILTER_TYPE_BRIGHTNESS | 亮度 |
| 12295 / 0x3007 | FILTER_TYPE_CONTRAST | 对比度 |
| 12296 / 0x3008 | FILTER_TYPE_SATURATION | 饱和度 |
| 12297 / 0x3009 | FILTER_TYPE_NATURALSATURATION | 自然饱和度（鲜艳度） |
| 12304 / 0x3010 | FILTER_TYPE_AMBIANCE | 氛围 |
| 12306 / 0x3012 | FILTER_TYPE_RECTIFY_HOR（api 类作 FILTER_TYPE_VIRTUALE） | 虚拟（镜头模糊参数载体） |
| 12308 / 0x3014 | FILTER_TYPE_DETAILS | 细节 / 结构 |
| 12310 / 0x3016 | FILTER_TYPE_BEAUTY | 美颜 |
| 12544 / 0x3100 | FILTER_TYPE_ADJUST / FILTER_TYPE_ADJUSTUNION | 调节并集（AdjustUnion，见 §5） |
| 24576 / 0x6000 | FILTER_TYPE_BLUR | 模糊 |
| 32789 / 0x8015 | FILTER_TYPE_HUE_SATURATION | HSL 饱和度 |
| 32790 / 0x8016 | FILTER_TYPE_COLOR_BALANCE | 色彩平衡 |
| 32792 / 0x8018 | FILTER_TYPE_X_Y_ADJUST | XY 调节（人像换天/局部） |
| 32802 / 0x8022 | FILTER_TYPE_VIBRACE | 鲜艳度（另一路，未在 presets 转换中出现） |
| 32805 / 0x8025 | FILTER_TYPE_EXPOSURE | 曝光 |
| 32806 / 0x8026 | FILTER_TYPE_DEHAZE | 去雾 |
| 32816 / 0x8030 | FILTER_TYPE_COLORFADING | 褪色 |
| 32823 / 0x8037 | FILTER_TYPE_STARLIGHT | 星光 |
| 32851 / 0x8043 | FILTER_TYPE_IN_LIGHTEFFECT | 光效（内光） |
| 32852 / 0x8054 | FILTER_TYPE_MOTION_BLUR | 动态模糊 |
| 32853 / 0x8055 | FILTER_TYPE_MOSAIC | 马赛克 |
| 32854 / 0x8056 | FILTER_TYPE_RADIAL_BLUR | 径向模糊 |
| 33536 / 0x8300 | FILTER_TYPE_AUTOADJUST / AUTO_ADJUST | 自动调节 |
| 33559 / 0x8317 | FILTER_TYPE_IMG_LOOP / DYNAMIC_SKY | 动态天空（循环图） |
| 34049 / 0x8501 | FILTER_TYPE_COLOR_TONE | 色调 |
| 36863 / 0x8fff | FILTER_TYPE（api 类） | 哨兵：无参数（isNil 时只打日志） |
| 36864 / 0x9000 | FILTER_TYPE_CUSTOM | 自定义 |
| 36865 / 0x9001 | FILTER_TYPE_CUSTOM_FILTER | 自定义滤镜 |
| 36867 / 0x9003 | FILTER_TYPE_DEFORM | 变形 |

注意：api 类另有 `FILTER_TYPE_COLORTEMPERATURE = 156`（0x9c），与伪类型 `-100` 不是同一个常量，不要混淆（见 §5 末）。

---

## 1. 滤镜值 → 参数对象：`presets/q.getRenderParamList` 与 `presets/r.c / y.c`

### 1.1 入口与公共前处理

- `presets/q.a(ArrayList, f, boolean)`（`classes5.dex`，`q.java` 的 `getRenderParamList`，@0–1076）为静态转换器；
  `presets/r.c(ArrayList)`（@0–924）与 `presets/y.c(ArrayList)`（@0–924）是实例版转换器，三者公式逐项相同（`r.c`/`y.c` 的 if-eq 预检 + 3 个 packed-switch 与 `q` 的一个 sparse-switch 等价）。
- 每个滤镜 `filters/c` 取：`v = h()`（当前值 int），并钳制到 `[s(), k()]`（min/max）——`q` @164–176，`r.c` @102–114。
  常量：`v10 = 200`（int），`v11 = 100.0`（double），`v13 = 200.0f`，`v14 = 1.0f`，`v15 = 100.0f`（`q` @178–196）。
- 两个工厂：`q.b(I,F)` / `r.b(I,F)` / `y.b(I,F)`：`new AdjustParameter(type)` + `setProgress(progress)`（`q` @末尾，`r.b` @76–80）；
  `q.a(I,F)` / `r.a(I,F)` / `u.a(I,F)`：`new EnvEnhanceParameter(type)` + `setProgress(progress)`。

### 1.2 完整映射表（`q` sparse-switch @200，payload @1076，22 个 key）

`v` 为钳制后的滤镜 int 值；`progress` 为 `AdjustParameter/EnvEnhanceParameter.mProgress`（float）。

| 滤镜类型 key | 目标参数类与 type | progress 计算公式（逐条指令还原） | 分支地址 |
|---|---|---|---|
| -100（色温） | `AdjustParameter(-100)` | 基础：`1.2f*(v+100)/200.0f - 0.6f`，即 `0.006*(v+100)-0.6`，∈[-0.6, 0.6]；若 `peview/as` 存在则按 §1.3 重锚定 | `q` @900–1028；`r.c` @744–864 |
| 12288 HIGHLIGHT | `AdjustParameter(12288)` | `(float)v / 100.0f` | `q` @874；`r.c` @568 |
| 12289 SHADOW | `AdjustParameter(12289)` | `(float)v / 100.0f` | `q` @848；`r.c` @546 |
| 12291 WHITEBALANCE | `AdjustParameter(12291)` | `((v+100)*6000/200.0f + 2000.0f - 5000.0f) * 0.0002f`，即 `0.006*(v+100)-0.6`，∈[-0.6, 0.6] | `q` @792；`r.c` @490 |
| 12292 SHARPEN | `AdjustParameter(12308)`（**重标为 DETAILS**） | `(float)v`（无缩放） | `q` @768；`r.c` @466 |
| 12293 DARKCORNER | `AdjustParameter(12293)` | `1.0f - (float)v/100.0f` | `q` @740；`r.c` @438 |
| 12294 BRIGHTNESS | `AdjustParameter(12294)` | `(float)v`（无缩放） | `q` @716；`r.c` @414 |
| 12295 CONTRAST | `AdjustParameter(12295)` | `(float)v / 100.0f` | `q` @690；`r.c` @388 |
| 12296 SATURATION | `AdjustParameter(12296)` | `(v+100)*2.0f/200.0f`，即 `(v+100)/100`，∈[0, 2] | `q` @654；`r.c` @352 |
| 12297 NATURALSATURATION | `AdjustParameter(12297)` | `(double)v / 100.0` 再转 float | `q` @626；`r.c` @324 |
| 12304 AMBIANCE | `EnvEnhanceParameter(12304)` | `(float)v / 100.0f` | `q` @600；`r.c` @722 |
| 12306 RECTIFY_HOR | `VirtualParameter`（见 §1.4） | 由 `filters/at` 的字段算出，非滑块公式 | `q` @578 |
| 12308 DETAILS | `EnvEnhanceParameter(12308)` | `(float)v / 1.0f`（即 `(float)v`） | `q` @556 |
| 32789 HUE_SATURATION | `HsvSaturationParameter`（type 固定 32789，见 §7） | 无 progress；`updateHsvValue(filters/c.A())`（HashMap，见 §7） | `q` @522 |
| 32790 COLOR_BALANCE | `ColorBalanceParameter`（type 固定 32790） | 无 progress；`updateColorValue(filters/c.A())`（见 §7） | `q` @488 |
| 32792 X_Y_ADJUST | `XYAdjustParameter` | `filters/an.L()` 直接取对象，再 `setbIsNewSrc(1)` | `q` @458 |
| 32805 EXPOSURE | `AdjustParameter(32805)` | `(double)v / 100.0` 再转 float | `q` @428 |
| 32806 DEHAZE | `EnvEnhanceParameter(32806)` | `(float)v / 1.0f`（与 12308 共用 @556 分支） | `q` @556 |
| 32816 COLORFADING | `AdjustParameter(32816)` | `(float)v`（无缩放） | `q` @402 |
| 33559 IMG_LOOP | `ImageLoopParameter` | `q.a(filters/c)`：`new ImageLoopParameter((dynamicsky/a) filter)` | `q` @384 |
| 34049 COLOR_TONE | `AdjustParameter(34049)` | 无 `peview/as` 时 progress = `(float)v`；有则按 §1.3 重锚定（量级 ±100） | `q` @262–380；`r.c` @590–698 |
| 36863（0x8fff） | 无参数 | 仅当 `filter.c()`（isNil）时打日志 `getRenderParamList: filter.isNil.`，不产生参数对象 | `q` @208 |
| （默认分支） | `FilterEffectParameter` | 不在 switch 中的类型（如 LUT 类滤镜）落到 @232：progress = `(float)v*1.0f/100.0f`，`q.a(filters/as, progress)`：`new FilterEffectParameter(lookup.getId(), lookup.getEnName())` + `setProgress(progress)`；lookup 为 null 时返回 null、不入列 | `q` @232–260 |

### 1.3 34049 与 -100 的 peview/as 重锚定（`tools/l.a`）

当 `f.ar()` 返回的 `peview/as`（ProRAW 参数对象）非空时，基础公式会被重算；`tools/l.a(IIFI)I` 本身只返回一个 int 锚点（其内部算法本次未解），重锚定的算术在 `q`/`r.c` 内已完整还原：

- **34049（`q` @262–380，`r.c` @590–698）**：`anchor = tools/l.a(200, filter.s(), min(as.a, 150), 34049)`。
  若 `anchor == v` → progress = `(float)v`；若 `anchor < v` → progress = `(v-anchor)/(k()-anchor) * 100.0f`；
  若 `anchor > v` → progress = `(anchor-v)/(anchor-s()) * (-100.0f)`。
- **-100（`q` @900–1028，`r.c` @744–864）**：基础值 `base = 1.2f*(v+100)/200.0f-0.6f`；
  `anchor = tools/l.a(200, filter.s(), (float)as.b, -100)`。若 `anchor == v` → progress = base；
  若 `anchor < v` → progress = `(v-anchor)/(k()-anchor) * 0.6f`；若 `anchor > v` → progress = `(anchor-v)/(anchor-s()) * (-0.6f)`。
  （`q` @916 的 `-0.6f` 常量位模式 `-1088841318`，`0.6f` 为 `1058642330`。）

### 1.4 12306 → VirtualParameter（`q.a(filters/at)`，@0–128）

`new VirtualParameter(K(), h()/100.0f, u, s, t, w, v)`（7 个量，构造器签名 `(I I F F F F F F)`；`K()` 为 int 类型码，`h()` 为 int 进度，`u/s/t/w/v` 为 `filters/at` 的 float 字段），
随后按 `J()` 的模式值调整：模式 1 时 `u += 360.0f`（常量 `1119092736` = 360.0f 的位模式）；模式 2/3 时做 `±360.0f` 归一化
（常量 `1135869952` = 360.0f；比较/加减见 @60–112）。该对象在 `ai` 路径被转成 `LenBlurParam`（§4）。

### 1.5 `presets/u.c`（EnvEnhance 专用转换器，与 q/r.c 不同）

`u.c(ArrayList)`（@0–150）只认三个 `y()` 值（if-eq 链 @74–96），其余滤镜跳过：

| `y()` | 产物 | progress |
|---|---|---|
| 12304 AMBIANCE | `EnvEnhanceParameter(32806)`（**注意：type 被重标为 DEHAZE 32806，不是 12304**） | `(float)h / 100.0f`（@126–142） |
| 12308 DETAILS | `EnvEnhanceParameter(12308)` | `(float)h / 1.0f`（@102–118） |
| 32806 DEHAZE | `EnvEnhanceParameter(32806)` | `(float)h / 1.0f`（@102–118） |

与 §1.2 的差异是事实记录：`q`/`r.c` 里 12304 保持为 `EnvEnhanceParameter(12304, v/100)`，而 `u.c` 把它写成 32806；两条转换路径的入口不同（`q` 为滤镜预设转换，`u.c` 为 EnvEnhance 专用转换），字节码未说明哪条优先。

---

## 2. 参数对象 → native：`presets/r.a` 与 `presets/y.a` 的 sparse-switch

### 2.1 结构

- `r.a(ArrayList, GalleryOffRender)`（`classes5.dex`，@0–488）：先 `b(list)` 按 `k()` 的顺序排序（§2.3），再
  `AdjustUnionParameter.resetValues()` → `getAdjustParam(list)`，若非 null 则经私有 helper
  `r.a(GalleryOffRender, I, Object)`（@50–62）发 `setEffectProp(AdjustUnion.getType(), AdjustParam)`；
  然后遍历 list 副本，对每个 `ProcessParameter.getType()` 做 sparse-switch（@260，payload @488）。
- `y.a(GalleryOffRender, ArrayList, Bitmap)`（@0–456）结构相同但直接调 `GalleryOffRender.setEffectProp/setAdjustOption`，
  无 SurfaceView fallback；每分支先 `iput-boolean true → y.w`。
- `r` 的两个私有 helper（@50–73）：`a(GalleryOffRender, I, Object)` 与 `a(GalleryOffRender, I, Z, F)` 均先 `w = true`，
  然后 `if (render != null) render.setXxx(...) else GallerySurfaceViewManage.setXxx(...)`。

### 2.2 sparse-switch 全表（`r.a` @260，payload @488：keys `[12291, 12293, 12308, 32789, 32790, 32806, 32816, 34049]`，targets `[83, 83, 65, 57, 57, 38, 22, 4]`；`y.a` @202，payload @456：同一组 key，targets `[93, 93, 73, 63, 63, 42, 24, 4]`，分支体逐项相同）

| 参数类型 key | native 调用 | 参数类与字段赋值（值来源） | 分支地址（r.a / y.a） |
|---|---|---|---|
| 12291 WHITEBALANCE | `setAdjustOption(12291, false, progress)` | 无参数对象；`progress = getProgress()`（float 原样），boolean 恒为 `false`（`r.a` 的 `v1=0`，@2；`y.a` 的 `v1=0`，@120） | r @426–440 / y @388–406 |
| 12293 DARKCORNER | `setAdjustOption(12293, false, progress)` | 同上 | r @426–440 / y @388–406 |
| 12308 DETAILS | `setEffectProp(12308, DetailsParam)` | `DetailsParam.nStructureStrength = (int)getProgress()`（float→int 截断）；`nSharpenStrength = 0`（`v1`，恒 0——4 处构造点一致，见 §2.4） | r @390–424 / y @348–386 |
| 32789 HUE_SATURATION | `setEffectProp(32789, getRenderEngineParam())` | `HsvSaturationParameter.getRenderEngineParam()` → `HueSaturationParam{mHsvParam}`（§7） | r @374–388 / y @328–346 |
| 32790 COLOR_BALANCE | `setEffectProp(32790, getRenderEngineParam())` | `ColorBalanceParameter.getRenderEngineParam()` → `ColorBalanceParam{low/mid/high R/G/B}`（§7） | r @374–388 / y @328–346 |
| 32806 DEHAZE | `setEffectProp(32806, DehazeParam)` | `DehazeParam.dehazeValue = (int)(getProgress() * 0.75f)`（常量 `1061158912` = 0.75f） | r @336–372 / y @286–326 |
| 32816 COLORFADING | `setEffectProp(32816, ColorFadingParam)` | `ColorFadingParam.strengthValue = (int)getProgress()` | r @304–334 / y @250–284 |
| 34049 COLOR_TONE | `setEffectProp(12291, WhiteBalanceParam)`（**native type 被覆写为 12291，不是 key 本身**） | `WhiteBalanceParam.tintValue = (int)getProgress()`；`temperatureValue` 在本分支不写（见 §2.4） | r @268–302 / y @210–248 |

不在 switch 中的类型（12288、12289、12294、12295、12296、12297、12304、32805、-100、12292、32792、33559 等）在循环里无分支，直接落到循环下一项——它们或已被折进 `AdjustParam`（§5），或由 `ai` 路径另行处理（§4），或不经此循环发送。

### 2.3 排序表 `r.k()` / `y.k()`（两者逐项相同，18 项）

`b(ArrayList)` 按 `t` 列表的下标把参数重排进新数组（`r.b` @28–190，`y.b` 同构），顺序即 `k()` 的写入顺序：

`[12289, -100, 12294, 12295, 12296, 12297, 32805, 12288, 12304, 32806, 12293, 12292, 12308, 32789, 32790, 12291, 34049, 32816]`，
并记 `u = size = 18`（`r.k` @418–430）。

### 2.4 循环首尾的 AdjustParam 发送与 `temperatureValue` 恒 0

- **循环前**（`r.a` @166–208，`y.a` @98–150）：`AdjustUnion.getAdjustParam(list)` 非 null 时，
  `setEffectProp(getType() = 12544, AdjustParam)`。
- **循环后**（`r.a` @442–486，`y.a` @408–452）：若 `w == true`，再发一次
  `setEffectProp(12544, AdjustUnion.getDefaultAdjustParam())`，即 `AdjustParam{isBelongToFilter=false, fInsSaturation=1.0f, 其余 8 个 float 全 0}`。
  `w` 在 `r` 里由两个私有 helper 在每次发送时置 true，在 `y` 里由循环前发送与每个 switch 分支置 true。
  因此一次 `r.a/y.a` 调用中，若发过任何 prop，12544 最后还会被发一次默认值。字节码层面只能确定发送顺序与内容，
  其意图（是否为“用完即复位”）本 APK 内无进一步证据，此处不作推断。
- **`WhiteBalanceParam.temperatureValue` 在 classes4+classes5 全 dex 无任何 `iput` 写入点**（扫描 `13-last.txt`）：
  唯一出现它的地方是 `WhiteBalanceParam.transform()` 的复制（@18–22）。也就是说 `r/y` 路径发出的 `WhiteBalanceParam`
  只有 `tintValue` 被赋值，`temperatureValue` 恒为 Java 默认 0。`peview/as`（ProRAW 参数）自有同名字段，与此无关。

### 2.5 锐度引用（不重做）

12308 分支即锐度路径：`DetailsParam{nSharpenStrength=0, nStructureStrength=(int)progress}`，与 `REA-vivo-sharpness-report.md` §1/§3 一致；
同一构造在 `r.a`、`y.a`、`u.a`、`ai.a(EnvEnhanceParameter)` 四处出现，`nSharpenStrength` 四处均为 const 0。

---

## 3. EnvEnhance 分发：`presets/u.a` 与 `presets/ai.a(EnvEnhanceParameter)`（if-eq 链，无 switch）

两处实现同构（`u` 走 `GallerySurfaceViewManage` 屏上路径，`ai` 走 `GalleryOffRender` 离屏路径）：

| `EnvEnhanceParameter.getType()` | 动作 | 分支地址（u.a / ai.a） |
|---|---|---|
| 12304 AMBIANCE | `setAdjustOption(12304, false, getProgress())`（boolean 恒 false，`v2=0`） | u @14→292–310 / ai @14→156–170 |
| 12308 DETAILS | 先取分析图（`getAnalyzerSize` → `processAnalyzeData` → `setAnalyzeData`），再 `setEffectProp(12308, DetailsParam{nSharpenStrength=0, nStructureStrength=(int)getProgress()})` | u @22→108–244 / ai @22→98–154 |
| 32806 DEHAZE | `setEffectProp(32806, DehazeParam{dehazeValue=(int)(getProgress()*0.75f)})` | u @32→66–106 / ai @32→60–96 |
| 其他（默认落空） | `setEffectProp(type, Float.valueOf(getProgress()))`——直接传 `Float` 对象，无参数类 | u @36–62 / ai @36–58 |

说明：`q`/`r.c`/`u.c` 已知的 EnvEnhance 类型只有 12304、12308、32806 三种，默认分支在这些转换器产物上不可达；此处如实记录分支存在，不虚构其他类型。

---

## 4. `presets/ai` 的直接处理器（缩略图/offscreen 路径，无 switch，按 `instanceof` 分发）

`ai.processOnThumbnail`（`a(Context, ArrayList, Bitmap, boolean, boolean, presets/s, int)`，@1736 起）逐项处理参数列表：
先调 `ProcessParameter.setEffectPropOffscreen(GalleryOffRender)`（基类返回 false；唯一重写者是 `DeformParameter`，见 §7）；
返回 false 再按类型分发；其中 `AdjustParameter` 实例 → `GalleryOffRender.setAdjustOption(getType(), false, getProgress())`（@610–640，`v13=0` 即 false）；
若列表首项就是 `AdjustParameter`，则整列委托给 `presets/s.a(ArrayList, GalleryOffRender)`（即 `r.a`/`y.a`，§2）。

各私有处理器 `ai.a(...)` 的参数构造：

### 4.1 `ai.a(Context, GalleryOffRender, LightBlingParameter, boolean)` — 星光（@1345–1380）

`StarlightParam`，`setEffectProp(32823, param)`（@168–174）：

| 字段 | 值来源 |
|---|---|
| `nKiraCount` | `presets/x.a(getKiraCount())`（`x.a(I)I` 的映射本次未解） |
| `nKiraSize` | `getKiraSize()` 原样 |
| `bIsNewLookup` | `getIsNewLookup()` 原样 |
| `glittersBmp` | `getGlittersBmp()` 原样 |
| `bIsUseSrcScale` / `srcScaleBmp` | 仅当第 4 参数为 true 且 `f.L()` 取到未回收 Bitmap 时：`bIsUseSrcScale=1`，`srcScaleBmp=该图`；否则保持默认 0/null（@66–120） |

### 4.2 `ai.a(GalleryOffRender, Bitmap, OptimizeParameter, AutoFixParam, BeautyParam)` — 自动优化（@1391–1472）

`OptimizeParameter.getType()` 是 1–5 的小整数（构造器 `OptimizeParameter(I)` 直接存 `mTypeId`），if-eq 链：

| type | AutoFixParam 写入（基数取自 `presets/s` 的 `o`/`p` 字段） | 随后调用 |
|---|---|---|
| 1 | `saturation = s.o + 4`；`contrast = s.p + 4` | `setAutoAdjustFilter(33536, AutoFixParam)`；`setAdjustOption(32805, false, 0.05f)` |
| 2 | `saturation = s.o + 8`；`contrast = s.p` | `setAutoAdjustFilter(33536, …)`；`setAdjustOption(32805, false, 0.08f)`；`setAdjustOption(12291, false, 0.048f)` |
| 3 | `saturation = s.o + 4`；`contrast = s.p` | `setAutoAdjustFilter(33536, …)`；`setAdjustOption(32805, false, 0.06f)` |
| 4 | （不写 AutoFixParam）先 `getAnalyzerSize` → `processAnalyzeData` → `setAnalyzeData` | `setEffectProp(12310, BeautyParam)`（传入的 `BeautyParam` 对象原样） |
| 5 | `saturation = s.o`；`contrast = s.p` | `setAutoAdjustFilter(33536, AutoFixParam)` |
| 其他 | 无动作，直接返回 | — |

常量解码：`0.05f = 1028443341`，`0.06f = 1031127695`，`0.08f = 1034147594`，`0.048f = 1027906470`；
`setAutoAdjustFilter` 的 type 恒为 `33536`（@62），`setAdjustOption` 的 boolean 恒为 `false`（`v2=0`，@60）。
`AutoFixParam` 的另两个字段 `brightness` / `temperature` 在此方法里不写。

### 4.3 `ai.a(GalleryOffRender, Bitmap, VirtualParameter)` — 镜头模糊（@1472–1526）

`LenBlurParam`，`setEffectProp(24576, param)`（@182–186）：

| 字段 | 值来源 |
|---|---|
| `blurShape` / `blurType` / `progress` / `angle` | `getBlurShape()` / `getBlurType()` / `getProgress()` / `getAngle()` 原样 |
| `innerRadius` | `(float)bitmap.getWidth() * getScaleSize() * 0.2f`（常量 `1045220557` = 0.2f） |
| `outerRadius` | `(float)bitmap.getWidth() * getScaleSize() * 0.3f`（常量 `1050253722` = 0.3f） |
| `centerX` | `(float)bitmap.getWidth() * getPercentCenterX()` |
| `centerY` | `(float)bitmap.getHeight() * getPercentCenterY()` |
| `scaleBitmap` | `tools/i.g(bitmap)` |

### 4.4 `ai.a(GalleryOffRender, StylizeParameter)` — 自定义滤镜（@1526–1535）

`getCustomParam()` 非 null 时 `setEffectProp(36865, engine CustomParam)`（@14–20）；为 null 则直接返回。

### 4.5 `ai.a(GalleryOffRender, LightSunParameter)` — 光效（@1535–1578）

`InLightEffectParam`，`setEffectProp(32851, param)`（@154–160）。12 个字段全部从 getter 原样复制：
`offsetX`、`offsetY`、`scaleXY`、`rotateZ`、`brightness`、`saturation`、`hsv`、`intensity`、`exposureStyle`、`maskCoordType`、`bIsNewMask`、`maskBitmap`。

### 4.6 `ai.a(GalleryOffRender, XYAdjustParameter, Bitmap)` — XY 调节（@1578–1608）

`XYAdjustParam`，`setEffectProp(getType(), param)`（type 即 `XYAdjustParameter.getType()`，构造时为 32792；@94–102）：

| 字段 | 值来源 |
|---|---|
| `portraitStyle` / `fInsAdjustX` / `fInsAdjustY` / `bIsNewMask` | getter 原样 |
| `bIsNewSrc` | 固定常量 `1`（@64–66；注意 `q` 的 32792 分支也调 `setbIsNewSrc(1)`） |
| `maskBitmap` / `srcBitmap` | getter 原样 |

### 4.7 `ai.a(BlurParameter, GalleryOffRender, Bitmap)` — 模糊（@1709–1723）

经 `presets/a.a(ProcessParameter, Bitmap)` 造对象（§4.8），非 null 则 `setEffectProp(BlurParameter.getType(), obj)`（@22–30）。

### 4.8 `presets/a.a(ProcessParameter, Bitmap)` — 模糊参数工厂（`classes5.dex`）

- `type == 24576`（BLUR，if-eq @22→102）：`LenBlurParam{blurShape=0, centerX=0, centerY=0, innerRadius=0, outerRadius=0, angle=0, blurType=0, progress=(float)(int)getProgress()/100.0f, scaleBitmap=tools/i.g(bitmap)}`（`e(I)F` @0–8：`(float)v/100.0f`）。
- packed-switch @26，payload @112（keys `[32852, 32853, 32854]`，targets `[33, 28, 5]`）：
  - `32852 MOTION_BLUR` → @92：`MotionBlurParam{nAngleValue=45（固定常量）, nDistanceValue=(int)getProgress()}`；
  - `32853 MOSAIC` → @82：`MosaicParam{nKernelSize=(int)getProgress()}`；
  - `32854 RADIAL_BLUR` → @36：`RadialBlurParam{nBlurNum=(int)getProgress(), nType}`，其中 `BlurParameter.getRadialType()==1` 时 `nType=0`（`b()` @0–44），否则 `nType=1`（`c()` @0–44）。
  - 其他 type → 返回 null。

### 4.9 `ai.a(Context, FilterEffectParameter, GalleryOffRender, float)` — LUT 滤镜（@1653–1709）

不走 `setEffectProp`，走 `setImageFilter` 系：`lookupId == 779` → `setImageFilterNoLookup(lookupId, bitmap, progress)`；
`lookupId == 781` → 用 `food_tasty` Bitmap；否则用 `FilterEffectParameter.getEnName()` 取 lookup Bitmap；
取不到则返回 false；取到则 `setImageFilter(lookupId, true, lookupBmp, w, h, 0, 0, 0, progress)`（`setImageFilter` 的 9 个参数位置见 @146–190）。

---

## 5. AdjustUnionParameter 与 AdjustParam（9 个 float 的真相）

### 5.1 先纠正报告里的一句话

`REA-vivo-sharpness-report.md` §2 说“色调 9 个 float 在 `AdjustParam`”。按字节码纠正：**`AdjustParam` 的 9 个 float 不是色调，而是
高光 / 阴影 / 氛围 / 色温 / 亮度 / 对比度 / 饱和度 / 自然饱和度 / 曝光**；色调（COLOR_TONE 34049）不在其中，
它是单独的 `WhiteBalanceParam.tintValue`，以 native type 12291 发出（§2.2）。

### 5.2 `AdjustUnionParameter`（`classes5.dex`，`processparameter/AdjustUnionParameter`，父类 `AdjustParameter`）

字段：`mIsBelongToFilter Z`；`mFInsHighlight / mFInsShadow / mFInsAmbiance / mFInsTemperature / mFInsBright / mFInsContrast / mFInsSaturation / mFInsVibrance / mFInsExposure`（全 F）；
另有静态常量字段 `DEFAULT_VALUE`、`SAT_DEFAULT_VALUE`、`TAG`（其具体值本次未从 `<clinit>` 读出；使用处写的是字面量 0 与 1.0f，见下）。

- `<init>`（@0–34）：`mIsBelongToFilter=false`；`mFInsSaturation=1.0f`（`1065353216`）；`mTypeId=12544`；`mProgress=0`；其余 8 个 float 为 Java 默认 0。
- `getType()` 返回 `mTypeId`（12544）；`getProgress()` 返回 `mProgress`。
- `resetValues()`（@0–48）：与 `<init>` 相同的默认值（saturation=1.0f，其余 0，`mIsBelongToFilter=false`）。
- `getDefaultAdjustParam()`（@0–58）：`new AdjustParam{isBelongToFilter=false, fInsSaturation=1.0f, 其余 8 个 float 全 0}`。

### 5.3 `getAdjustParam(ArrayList)`（@0–692）——9 个分量的完整映射

先遍历 list，对每个 `ProcessParameter.getType()` 做 if-eq 预检（相等才跳转）+ 一个 packed-switch；
每个命中分支都是 `mFInsX = getProgress()`（float 原样复制，**无任何缩放/归一化/查表**——缩放已在 §1 的转换器里做完）：

| 参数类型 | 写入字段 | 分支地址 |
|---|---|---|
| -100（色温伪类型） | `mFInsTemperature` | @74→232–244（if-eq） |
| 12304 AMBIANCE | `mFInsAmbiance` | @82→218–230（if-eq） |
| 32805 EXPOSURE | `mFInsExposure` | @92→204–216（if-eq） |
| 12288 HIGHLIGHT | `mFInsHighlight` | @100→190–202（if-eq） |
| 12289 SHADOW | `mFInsShadow` | @108→176–188（if-eq） |
| 12294 BRIGHTNESS | `mFInsBright` | packed-switch @112，payload @692（keys `[12294,12295,12296,12297]`，targets `[25,18,11,4]`）→ @162–174 |
| 12295 CONTRAST | `mFInsContrast` | 同上 → @148–160 |
| 12296 SATURATION | `mFInsSaturation` | 同上 → @134–146 |
| 12297 NATURALSATURATION | `mFInsVibrance` | 同上 → @120–132 |

注意 12297（自然饱和度）进的是 `mFInsVibrance`（鲜艳度），不是 `mFInsSaturation`。

随后（@246–368）做“是否全默认”判定：仅当 `highlight==0 && shadow==0 && ambiance==0 && temperature==0 && bright==0 && contrast==0 && saturation==1.0f && vibrance==0 && exposure==0` 时返回 null；
否则（@372–686）新建 `AdjustParam`，把 9 个 float 与 `mIsBelongToFilter` 原样拷入并返回（另附一条拼接全部 9 个值的日志）。
空 list 时直接返回 null（@0–28）。

### 5.4 `AdjustParam`（`classes4.dex`，`imageprocess_api/data/AdjustParam`，父类 `BaseParam`）

字段（全 public）：`isBelongToFilter Z`；`fInsHighlight / fInsShadow / fInsAmbiance / fInsTemperature / fInsBright / fInsContrast / fInsSaturation / fInsVibrance / fInsExposure`（全 F）。
`transform()`（@0–90）：`new ImageProcessRenderEngine$AdjustParam`，10 个字段逐一原样复制（`iget`→`iput`，无计算），返回引擎对象。
引擎侧 `ImageProcessRenderEngine$AdjustParam` 字段名/类型与之一一相同（§6）。

---

## 6. `imageprocess_api/data/*Param` 全部参数类与 `transform()`

`BaseParam.transform()` 为抽象方法（`02-data-classes.txt` @1366–1373）；每个 `data.*Param` 的 `transform()` 除注明外均为
**新建同名引擎对象、字段逐一原样复制**（`iget`/`iget-object` → `iput`/`iput-object`，无算术、无缩放、无默认值改写）。
`data.*` 与引擎 `$*` 的字段名/类型一一对应，只有一处改名：`ImageHumanParam` → `ImageProcessRenderEngine$GetHumanParam`。

| data.* 类（classes4.dex） | 字段（名:类型） | transform() 目标与方式 |
|---|---|---|
| `AdjustParam` | `isBelongToFilter:Z, fInsHighlight:F, fInsShadow:F, fInsAmbiance:F, fInsTemperature:F, fInsBright:F, fInsContrast:F, fInsSaturation:F, fInsVibrance:F, fInsExposure:F` | `$AdjustParam`，10 字段原样复制 |
| `AnalyzeSizeParam` | `width:I, height:I` | `$AnalyzeSizeParam`，原样复制 |
| `AutoFixParam` | `brightness:I, contrast:I, saturation:I, temperature:I` | `$AutoFixParam`，原样复制 |
| `BeautyParam` | `nFaceBrightnessStrength:I, nSkinSmoothStrength:I, nSkinWhiteStrength:I` | `$BeautyParam`，原样复制 |
| `ColorBalanceParam` | `lowR:I, lowG:I, lowB:I, midR:I, midG:I, midB:I, highR:I, highG:I, highB:I` | `$ColorBalanceParam`，原样复制 |
| `ColorFadingParam` | `strengthValue:I` | `$ColorFadingParam`，原样复制 |
| `CommonParam` | `value:I` | **无 transform**：本类直接继承 `ImageProcessRenderEngine$CommonParam`（`02-data-classes-list.txt`），即本身就是引擎类子类 |
| `CustomFilterParam` | `bIsZooming:I, bIsNewFilter:I, nCustomType:I, pstCustomFilterParamList:[Ldata/CustomFilterParamUnit;` | `$CustomFilterParam`；3 个 int 原样复制，数组逐元素调 `CustomFilterParamUnit.transform()` 后经 `setPstCustomFilterParamList(...)` 写入 |
| `CustomFilterParamUnit` | `nCustomIdx:I, pszVertShaderCode:String, pszFragShaderCode:String, pszMaskName:String, nMaskType:I, bIsNeedOrgTex:I, pstUniformParm:[Ldata/Shader_Uniform;` | `$CustomFilterParamUnit`；标量原样复制，`pstUniformParm` 数组逐元素调 `Shader_Uniform.transform()` |
| `DeformMode` | 仅 6 个 static final int 常量（`DeformMode_GROW/MOVE/REMOVE/SHRINK/SWIRL_CCW/SWIRL_CW`） | 无 transform：直接继承 `ImageProcessRenderEngine$DeformMode` |
| `DehazeParam` | `dehazeValue:I` | `$DehazeParam`，原样复制 |
| `DetailsParam` | `nSharpenStrength:I, nStructureStrength:I` | `$DetailsParam`，原样复制 |
| `FilmPortraitParam` | `rotateZ:I, bIsFlipHorizontal:I, bIsFlipVertical:I, intensity:F, bIsNewLut:I, lutBitmap:Bitmap, noiseMaskBitmap:Bitmap, lightMaskBitmap:Bitmap, frameMaskBitmap:Bitmap` | `$FilmPortraitParam`，原样复制 |
| `HsvParam` | `hue:I, sat:I, val:I, colorBase:I, bIsChanged:I` | `$HsvParam`，原样复制 |
| `HueSaturationParam` | `bIsDrawingMode:Z, drawingHue:I, drawingSat:I, drawingVal:I, mHsvParam:[Ldata/HsvParam;` | `$HueSaturationParam`；标量原样复制，`mHsvParam` 数组逐元素调 `HsvParam.transform()` |
| `ImageHumanParam` | `nCutoutColor:I, nBackgroundColor:I, isUseMask:Z, isNewMask:Z, otherMask:Bitmap` | **`$GetHumanParam`（改名）**，原样复制 |
| `ImgLoopParam` | `bmpLock:Bitmap, lstPathPoint:ArrayList, nSpeed:I, nSaveFPS:I, bSaveMode:Z` | `$ImgLoopParam`，原样复制 |
| `InLightEffectParam` | `offsetX:F, offsetY:F, scaleXY:F, rotateZ:F, brightness:I, saturation:I, hsv:I, intensity:I, exposureStyle:I, maskCoordType:I, bIsNewMask:I, maskBitmap:Bitmap` | `$InLightEffectParam`，原样复制 |
| `LayerMixParam` | `type:I, intensity:I, bIsNewMask:I, maskBmp:Bitmap` | `$LayerMixParam`，原样复制 |
| `LenBlurParam` | `blurShape:I, centerX:F, centerY:F, innerRadius:F, outerRadius:F, angle:F, progress:F, blurType:I, scaleBitmap:Bitmap` | `$LenBlurParam`，原样复制 |
| `LutMaskParam` | `intensity:F, maskStyle:I, rotateZ:I, bIsFlipHorizontal:I, bIsFlipVertical:I, randMode:I, bIsNewLut:I, lutBitmap:Bitmap, maskBitmap:Bitmap`（另有 3 个 static final int：`MASK_STYLE_NONE/LIGHT_EFFECT/NOISE`） | `$LutMaskParam`，原样复制 |
| `MosaicParam` | `nKernelSize:I` | `$MosaicParam`，原样复制 |
| `MotionBlurParam` | `nDistanceValue:I, nAngleValue:I` | `$MotionBlurParam`，原样复制 |
| `RadialBlurParam` | `nBlurNum:I, nType:I` | `$RadialBlurParam`，原样复制 |
| `Shader_Uniform` | `nParmValue:I, szParmName:String` | `$Shader_Uniform`，原样复制 |
| `SoftFocusParam` | `intensity:F, bIsNewLut:I, lutBitmap:Bitmap, maskBitmap:Bitmap` | `$SoftFocusParam`，原样复制 |
| `StarlightParam` | `nKiraCount:I, nKiraSize:I, bIsNewLookup:I, bIsUseSrcScale:I, glittersBmp:Bitmap, srcScaleBmp:Bitmap` | `$StarlightParam`，原样复制 |
| `TextStickerParam` | `rotateZ:I, bIsFlipHorizontal:I, bIsFlipVertical:I, intensity:F, bIsNewLut:I, maskBitmap:Bitmap, angle:I, left:F, top:F, right:F, bottom:F` | `$TextStickerParam`，原样复制 |
| `WarpParam` | `isNeedUpdataMesh:Z, isOffscreen:Z, deform_mode:I, deform_amount:I, deform_area_radius:I, deform_srcPointx:F, deform_srcPointy:F, deform_dstPointx:F, deform_dstPointy:F, deform_meshWidth:I, deform_meshHeight:I, deform_meshData:[F` | `$WarpParam`，原样复制 |
| `WarpParamMeshInfo` | `iMeshDataH:I, iMeshDataW:I, MeshData:[F` | `$WarpParamMeshInfo`，原样复制 |
| `WhiteBalanceParam` | `tintValue:I, temperatureValue:I` | `$WhiteBalanceParam`，原样复制（`temperatureValue` 在 presets 路径恒为 0，见 §2.4） |
| `XYAdjustParam` | `fInsAdjustX:F, fInsAdjustY:F, portraitStyle:I, bIsNewMask:I, bIsNewSrc:I, maskBitmap:Bitmap, srcBitmap:Bitmap` | `$XYAdjustParam`，原样复制 |

另：`DngTags`（3 个 static final int）、`ImageProcessUtils`（工具方法）、`OffScreenDataBase` / `RepairDataBase` / `RepairResultData` / `ImageRepairData`（修复/离屏数据载体，无 `transform()` 到引擎 `$Param`）不在参数发送链上，此处只列名，不展开。

### 6.1 仅引擎侧有、data.* 无对应的 `$Param` 类（`ImageProcessRenderEngine$*`，classes4.dex）

| 引擎类 | 字段 | 已知的 Java 侧入口 |
|---|---|---|
| `ExposureParam` | `exposureStrength:I` | 未在 presets 路径出现（无 data 对应类） |
| `DenoiseParam` | `colorDenoise:F, luminanceDenoise:F` | 未在 presets 路径出现 |
| `TonalContrastParam` | `lowTones:I, midTones:I, highTones:I, protectShadows:I, protectHighlights:I` | `nativeSetTonalContrastFilter(J, I, TonalContrastParam)`（§8） |
| `VibranceParam` | `virbanceStrength:I`（拼写如此） | 未在 presets 路径出现 |
| `WhiteGradationParam` | `nBlackValue:I, nWhiteValue:I` | 未在 presets 路径出现 |
| `ColorToneParam` | `temperatureValue:I, tintValue:I` | 与 data `WhiteBalanceParam` 同字段、不同类；`nativeDngParse` 用的是 `$WhiteBalanceParam`，不是它 |
| `CustomParam` | `assetManager:AssetManager, configFolderPath:String, intensity:F` | `StylizeParameter.mCustomParam`（§4.4，type 36865） |
| `CalBlockGrayValueInParam` / `CalBlockGrayValueOutParam` | 入：`fBlockUpperLeftXRatio:F, fBlockUpperLeftYRatio:F, fBlockLowerRightXRatio:F, fBlockLowerRightYRatio:F, srcBmp:Bitmap`；出：`grayValue:I` | `nativeCalBlockGrayValue(In, Out)` |
| `HealingParam` | `stepHandle:J, stepIndex:I, fAreaCount:F, maskBitmap:Bitmap, dstBitmap:Bitmap, dstPath:String, bReleaseHandle:Z` | `nativeSetHealingOption(J, I, HealingParam)` |
| `GalleryAutoAdjustParam` | `type:I, nMinPixel:I, nMaxPixel:I` | 未在 presets 路径出现 |
| `SimpleMixParam` | `isNewEffectBmp:Z, nStrength:I, effectBmp:Bitmap` | 未在 presets 路径出现 |
| `MatchColorParam` | `isSelectedBmp:I, isNewTargetBmp:I, intensity:F, sourceBmp:Bitmap, targetBmp:Bitmap` | 未在 presets 路径出现（`ImageProcessOffRender.fusion` 附近出现常量 12322，构造未解，见 §9） |
| `OilPaintParam` | `intensity:I` | 未在 presets 路径出现 |
| `XYParam` | `bIsDrawingMode:Z, drawingHue:I, drawingSat:I, drawingVal:I, brightness:I, fInsContrast:F, fInsExposure:F, fInsHighlight:F, fInsShadow:F, fInsTemperature:F, fInsVibrance:F, fInsVignette:F, hsv:I, intensity:I, exposureStyle:I, offsetX:F, offsetY:F, rotateZ:F, saturation:I, scaleXY:F, maskCoordType:I, bIsNewMask:I, bIsNewSrc:I, maskBitmap:Bitmap, mHsvParam:[$HsvParam;` | 未在 presets 路径出现 |
| `HuePsType` / `HueType` / `LayerMixType` / `MaskCoordType` | 仅 static final int 常量（色相/混合模式/遮罩坐标类型枚举值） | 常量定义，无实例字段 |
| `ImageProcessNotify` | （回调接口，无字段） | `setEffectNotify(...)` |

---

## 7. `processparameter/*` 参数对象类（classes5.dex）与 `imageprocess_api/parameter/*`（classes4.dex）

基类：`ProcessParameter`（`mTypeId I`，`mProgress F`；`getRenderEngineParam()` 默认返回 null；`setEffectPropOffscreen()` 默认返回 false；
`setEffectPropTextureOnscreen()` 默认返回 false）。`AdjustParameter`（`mTypeId/mProgress` + `setType/setProgress/getType/getProgress`）**没有重写 `getRenderEngineParam`**，
`EnvEnhanceParameter` 同样没有——所以 §2 里 32789/32790 的通用分支能工作，只因为 `HsvSaturationParameter` 与 `ColorBalanceParameter` 各自重写了它。

| 参数类 | mTypeId 固定值 | 关键字段 / 方法 |
|---|---|---|
| `AdjustParameter` | 构造器传入 | `mTypeId I, mProgress F`；无 `getRenderEngineParam` 重写 |
| `FilterEffectParameter` | 构造器传入（lookupId） | 另有 `mBrightnessParameter` / `mSaturationParameter`（均为 `AdjustParameter`，`<init>(I, String)` 里新建，type 分别取传入的两个 int——见 `08-renderengineparam.txt` @30–66） |
| `NoneParameter` / `StylizeParameter` | 构造器传入 | `StylizeParameter` 另有 `mCustomParam: engine$CustomParam`（§4.4 用） |
| `AdjustUnionParameter` | 12544（`<init>` @20–24） | 见 §5 |
| `EnvEnhanceParameter` | 构造器传入；`<init>()` 时为 0 | 无 `getRenderEngineParam` 重写；`setProgress/getProgress/getType` 直通 |
| `HsvSaturationParameter` | 32789（`<init>` @46–52） | `mHsvParams:[HsvParam;`（10 个），`mColorBaseOrder:ArrayList<Integer>` = `[0, 25, 60, 105, 180, 240, 295, 333, 0, 0]`，`mValueMap:HashMap`；`initHsvParamsArray()`：每个 `HsvParam{bIsChanged=1, hue=0, sat=0, val=0, colorBase=mColorBaseOrder[i]}`；`updateHsvValue(HashMap)`：key 为下标 int，value 为 `{"hue":Int, "sat":Int, "val":Int}`，写入对应 `mHsvParams[i]`（@1443–1502）；`getRenderEngineParam()` → `new HueSaturationParam{mHsvParam = mHsvParams（数组引用原样）}`，其余字段（`bIsDrawingMode` 等）保持默认 |
| `ColorBalanceParameter` | 32790（`<init>` @20–26） | `lowR/lowG/lowB, midR/midG/midB, hightR/hightG/hightB`（注意拼写 `hight*`），`mValueMap:HashMap`；`updateColorValue(HashMap)`：外层 key：`0→low, 1→mid, 2→high`，内层 `{"red","green","blue"}`（@687–224）；`getRenderEngineParam()` → `new ColorBalanceParam{lowR/G/B, midR/G/B, highR=hightR, highG=hightG, highB=hightB}`（@403–425） |
| `XYAdjustParameter` | 构造器/外部传入（32792） | `portraitStyle:I, fInsAdjustX:F, fInsAdjustY:F, bIsNewMask:I, bIsNewSrc:I, maskBitmap:Bitmap, srcBitmap:Bitmap`；无 `getRenderEngineParam`（`ai` 直接拼 `XYAdjustParam`，§4.6） |
| `ImageLoopParameter` | 33559（两个构造器 @54–64 均写死） | `mParameter / mSaveParameter: ImgLoopParam`，`mLstPathPoint:ArrayList`，`mLockMask:Bitmap`，`mDynamicSkyGesture` |
| `VirtualParameter` | 构造器传入 | `mBlurShape:I, mBlurType:I, mProgress:F, mAngle:F, mPercentCenterX:F, mPercentCenterY:F, mScaleSize:F, mScaleShow:F`（构造器 `(I I F F F F F F)`，见 §1.4） |
| `BlurParameter` | 构造器/外部传入 | `mBlurName:String, mRadialType:I` |
| `LightBlingParameter` | （`mTypeId` 未在构造器写死；由调用方定） | `<init>(kiraCount, kiraSize, isNewLookup, glittersBmp)` |
| `LightSunParameter` | 同上 | `<init>(offsetX, offsetY, scaleXY, rotateZ, brightness, saturation, hsv, intensity, exposureStyle, maskCoordType, bIsNewMask, maskBitmap)`；另有 `mInitOffsetX/Y/ScaleXY/RotateZ` 四个初始值字段（构造器里与当前值写相同值） |
| `OptimizeParameter` | 构造器传入（1–5，见 §4.2） | `<init>(I)` 只写 `mTypeId`，`mProgress` 保持默认 0 |
| `DeformParameter` | 构造器传入（36867） | `deform_mode:I, deform_amount:I, deform_area_radius:I, deform_srcPointx/y:F, deform_dstPointx/y:F, deform_meshWidth/Height:I, deform_meshData:[F, isNeedUpdataMesh:Z, isOffscreen:Z`；`createObject()`（@796–878）→ `new WarpParam`，12 个字段原样复制；`setEffectPropOffscreen(GalleryOffRender)`（@1019–1066）：render 为 null 返回 false，否则 `setContinuousMode(true)`，再 `render.setEffectProp(mTypeId, createObject())`，返回 true；`setEffectPropTextureOnscreen` 同构（先 `setRenderSourceByTexture` 再发 WarpParam） |

---

## 8. 引擎：`ImageProcessRenderEngine` native 方法清单与调用链

### 8.1 类与加载

`com.vivo.imageprocess.ImageProcessRenderEngine`（`classes4.dex`，父类 `Object`）：
`<clinit>`（@0–10）只做一件事：`System.loadLibrary("ImageProcess")`。字段：`TAG`（static final String）、`mImageProcessNotify`。
除 `setEffectNotify(ImageProcessNotify)`（纯 Java，@0–4）外，全部功能方法都是 native，**实现不在本 APK 内**（包内无 `lib/*.so`，与锐度报告 §5 一致）。

### 8.2 native 方法全表（51 个）

静态 native（14 个，无 engine handle 参数）：

| 方法 | 描述符 |
|---|---|
| `nativeAnalyzeDominantColor` | `(Bitmap, I)Ljava/util/ArrayList;` |
| `nativeCalBlockGrayValue` | `(CalBlockGrayValueInParam, CalBlockGrayValueOutParam)J` |
| `nativeDngParse` | `(String, WhiteBalanceParam)J` |
| `nativeDngParseForTag` | `(String, [I)[I` |
| `nativeGetAnalyzerSize` | `(I, I, AnalyzeSizeParam)V` |
| `nativeGetAutoFixParam` | `(Bitmap, [I, I)AutoFixParam` |
| `nativeGetAutoRotateAngle` | `(Bitmap, I, Z)F` |
| `nativeGetDngBitsPerSample` | `(String)J` |
| `nativeGetHistogram` | `(Bitmap, [I)V` |
| `nativeGetMeshAnalyzerSize` | `(I, I, AnalyzeSizeParam)V` |
| `nativeGetStarCount` | `(Bitmap)I` |
| `nativeImageDilatedAndBlur` | `(Bitmap, Bitmap, I, I)J` |
| `nativeIsImageFormatSupported` | `(String)I` |
| `nativeProcessAnalyzeData` | `(Bitmap, Bitmap)J` |

实例 native（37 个，首参均为 engine handle `J`；`setAutoAdjustFilter` 虽无 `native` 前缀但同样是 native 方法）：

| 方法 | 描述符 |
|---|---|
| `nativeCreateEngine` | `(Z, String)J` |
| `nativeDecodeImage` | `(J, String, I, I)J` |
| `nativeDestroyEngine` | `(J)V` |
| `nativeEnterTrimMode` / `nativeExitTrimMode` | `(J)J` |
| `nativeGetBitmapFromTexture` | `(J, I, I, I, Z, Bitmap)J` |
| `nativeGetEngineVersionNumber` | `()String` |
| `nativeGetMaxTextureSize` | `(J)I` |
| `nativeNotifySaveImage` | `(J, String, Bitmap, Bitmap, F, F, F, F)J` |
| `nativeNotifySetEffects` | `(J)J` |
| `nativePause` | `(J)V` |
| `nativeRender` | `(J)J` |
| `nativeRenderToTexture` | `(J, I, I, I, I)J` |
| `nativeRenderVideo` | `(J, J)J` |
| `nativeSetAdjustOption` | `(J, I, Z, F)J` |
| `nativeSetAnalyzeData` | `(J, Bitmap)J` |
| `nativeSetAssetManager` | `(AssetManager)J` |
| `nativeSetClearColor` | `(J, F, F, F, F)J` |
| `nativeSetContinuousMode` | `(J, Z)V` |
| `nativeSetCustomEffectProp` | `(J, I, Object)J` |
| `nativeSetDramaOption` | `(J, I, I, I, F)J` |
| `nativeSetEffectProp` | `(J, I, Object)J` |
| `nativeSetGrayMask` | `(J, Bitmap)J` |
| `nativeSetHealingOption` | `(J, I, HealingParam)J` |
| `nativeSetImageFilter` | `(J, I, Z, Bitmap, I, I, Bitmap, I, I, F)J` |
| `nativeSetImageFilterNoLookup` | `(J, I, Bitmap, F)J` |
| `nativeSetImageLocationParams` | `(J, F×16)J` |
| `nativeSetOrgDecodeImageSourceFromOutside` | `(J, Bitmap, I, I)J` |
| `nativeSetRenderSource` | `(J, Bitmap, I, I, I, I)J` |
| `nativeSetRenderSourceByPath` | `(J, String, I)J` |
| `nativeSetRenderSourceByTexture` | `(J, I, I, I, Z, [F, I)J` |
| `nativeSetRenderSourceFromOutside` | `(J, Bitmap, I, I)J` |
| `nativeSetTonalContrastFilter` | `(J, I, TonalContrastParam)J` |
| `nativeSetTrimOption` | `(J, I, F, I)J` |
| `nativeSetZoomMode` | `(J, Z)J` |
| `nativeSurfaceChanged` | `(J, I, I)J` |
| `setAutoAdjustFilter` | `(J, I, AutoFixParam)J` |

### 8.3 Java 侧 `setEffectProp / setAdjustOption / setAutoAdjustFilter / setCustomEffectProp` 的分发链

- **离屏（`GalleryOffRender` 抽象类 → `ImageProcessOffRender` → `ImageProcessOffscreenRender`）**：
  `ImageProcessOffscreenRender.setEffectProp(I, Object)`（@0–32，synchronized）**不做 transform，直接**
  `nativeSetEffectProp(mHandle, type, obj)`；`setAdjustOption` / `setCustomEffectProp` / `setAutoAdjustFilter` 同样直通对应 native 方法。
  `GalleryOffRenderFactory.createGalleryOffRender(I)`（@0–20）：参数 `==1` 时 `new ImageProcessOffRender` 并返回（if-eq 相等跳转到 @10）；
  参数 `!=1` 时返回 null（@6 `const/4 v1, 0`）。`r.a`/`y.a`/`u.a` 内调用时传的都是 1。
- **屏上（`GallerySurfaceViewManage` → `GallerySurfaceView` → `ImageProcessSurfaceView`）**：
  `GallerySurfaceViewManage.setEffectProp(I, Object)`（`05-engine.txt`）：`if (obj instanceof BaseParam) obj = obj.transform()`，
  再调 `GallerySurfaceView.setEffectProp` → `ImageProcessSurfaceView.setEffectProp` → `nativeSetEffectProp`。
  `setAutoAdjustFilter` 同样先 `AutoFixParam.transform()` 再下发；`setAdjustOption` 直接转发（只有 primitives，无需 transform）。
- **`GalleryEffect`（`imageprocess_api/render/GalleryEffect`）**：`setEffectProp` 直通 `ImageProcessEffect.setEffectProp` → `nativeSetEffectProp`；
  `setCustomEffectProp` 在 `type == 36864` 时先 `((CustomFilterParam)obj).transform()` 再下发（@0–34）；
  其余 type 的 `setCustomEffectProp` 不 transform。
- **`GalleryRenderEngine.nativeSetEffectProp(J, I, Object)`**（`12-offrender.txt`）：`type == 33559` 时先
  `((ImgLoopParam)obj).transform()` 再调引擎 `nativeSetEffectProp`；其他 type 直通。
- **`VideoOffscreen` / `ImageProcessEffect`**：与 `ImageProcessOffscreenRender` 相同的直通转发（`09-callsites.txt` @127–212）。

也就是说：**同一份 `data.*Param` 对象在离屏路径上是不经 `transform()` 直接进 native 的，在屏上路径上要先 `transform()` 成引擎 `$Param` 再进 native**——这是 Java 层可见的事实；native 侧如何读取对象字段，本 APK 无法确认，此处不推断。

---

## 9. setEffectProp / setAdjustOption 的 type 全集

### 9.1 经 presets r/y/u/ai 分支逐项核实的类型（本任务核心）

**`setEffectProp`（native prop 类型 → 参数对象 → 来源）：**

| native type | 参数对象 | 来源 |
|---|---|---|
| 12544 | `AdjustParam`（9 float，§5） | `r.a`/`y.a` 循环前（`getAdjustParam` 非 null 时）与循环后（`w==true` 时发默认值） |
| 12308 | `DetailsParam{nSharpenStrength=0, nStructureStrength=(int)progress}` | `r.a`/`y.a`（key 12308）、`u.a`/`ai.a`（EnvEnhance type 12308） |
| 32789 | `HueSaturationParam{mHsvParam}` | `r.a`/`y.a`（key 32789，经 `HsvSaturationParameter.getRenderEngineParam()`） |
| 32790 | `ColorBalanceParam{low/mid/high R/G/B}` | `r.a`/`y.a`（key 32790，经 `ColorBalanceParameter.getRenderEngineParam()`） |
| 32806 | `DehazeParam{dehazeValue=(int)(progress*0.75f)}` | `r.a`/`y.a`（key 32806）、`u.a`/`ai.a`（EnvEnhance type 32806） |
| 32816 | `ColorFadingParam{strengthValue=(int)progress}` | `r.a`/`y.a`（key 32816） |
| 12291 | `WhiteBalanceParam{tintValue=(int)progress, temperatureValue=0}` | `r.a`/`y.a`（key 34049 时覆写为 12291） |
| 12310 | `BeautyParam`（调用方传入的对象原样） | `ai.a(OptimizeParameter)` type==4 |
| 24576 | `LenBlurParam`（§4.3 全部字段） | `ai.a(VirtualParameter)`；另 `presets/ae.a(VirtualParameter)` 亦发 24576（`09-callsites.txt`） |
| 32851 | `InLightEffectParam`（12 字段原样） | `ai.a(LightSunParameter)`；另 `presets/x.a(LightSunParameter)` 亦发 32851 |
| 32792 | `XYAdjustParam`（`bIsNewSrc=1`） | `ai.a(XYAdjustParameter)`，type 取 `getType()` |
| 32823 | `StarlightParam` | `ai.a(LightBlingParameter)`；另 `presets/x.a(LightBlingParameter)` 亦发 32823 |
| 36865 | 引擎 `CustomParam`（`StylizeParameter.getCustomParam()`） | `ai.a(StylizeParameter)`；另 `presets/ad.a(ArrayList)`、`videoeditorsdk/theme/VendorFilterEffect.processFrame` 亦发 36865 |
| 32852 | `MotionBlurParam{nAngleValue=45, nDistanceValue=(int)progress}` | `ai.a(BlurParameter)` → `presets/a.a()` |
| 32853 | `MosaicParam{nKernelSize=(int)progress}` | 同上 |
| 32854 | `RadialBlurParam{nBlurNum=(int)progress, nType∈{0,1}}` | 同上 |
| 33559 | `ImgLoopParam`（经 `transform()`，见 §8.3 `GalleryRenderEngine`） | `presets/t.a(ImageLoopParameter)`（`09-callsites.txt`）；`ImageLoopParameter` 本身 type 恒为 33559 |
| 36867 | `WarpParam`（`DeformParameter.createObject()`） | `DeformParameter.setEffectPropOffscreen / setEffectPropTextureOnscreen`，type 取 `mTypeId` |
| （任意 EnvEnhance type） | `Float.valueOf(progress)`（无参数类） | `u.a`/`ai.a` 的默认分支（已知转换器产物上不可达） |

**`setAdjustOption(type, boolean, float)`（三参皆为 primitives；本任务核实到的调用里 boolean 恒为 `false`）：**

| type | float 值 | 来源 |
|---|---|---|
| 12291 WHITEBALANCE | `getProgress()` 原样 | `r.a`/`y.a`（key 12291）；`ai.a(OptimizeParameter)` type==2 时为固定 `0.048f` |
| 12293 DARKCORNER | `getProgress()` 原样 | `r.a`/`y.a`（key 12293） |
| 12304 AMBIANCE | `getProgress()` 原样 | `u.a`/`ai.a`（EnvEnhance type 12304） |
| 32805 EXPOSURE | 固定 `0.05f / 0.08f / 0.06f` | `ai.a(OptimizeParameter)` type==1/2/3 |
| 12292 SHARPEN | 固定 `0.2f` | `beautymakeup/f`、`beautymigrate/f`、`beautysuit/c` 的 `a(GalleryEffect, …)`（`09-callsites.txt`，美颜路径；非 presets r/y/u/ai） |
| （任意 AdjustParameter type） | `getProgress()` 原样 | `ai.processOnThumbnail` 的逐项分发（§4 首段） |

**其他专用入口（不经 `setEffectProp`）：**

| 入口 | type | 参数 |
|---|---|---|
| `setAutoAdjustFilter` | 33536 | `AutoFixParam`（§4.2；`GallerySurfaceViewManage` 侧先 `transform()`） |
| `setCustomEffectProp` | 36864 | `CustomFilterParam`（`GalleryEffect` 侧先 `transform()`） |
| `nativeSetHealingOption` | （int 参数，调用点未在本任务核实） | `HealingParam` |
| `nativeSetTonalContrastFilter` | （int 参数，调用点未在本任务核实） | `TonalContrastParam` |

### 9.2 全 dex 扫描中出现、但未在本任务分支级核实的类型（只列出来源，不展开）

`09-callsites.txt`（139 处调用点）里除 §9.1 外还出现：

- `32817`（FILTER_TYPE_GETHUMAN）：`ImageProcessOffRender.getResultBitmap / getResultBitmapByRender` 附近出现该常量，参数构造未解；
- `32864`（LIGHT_CAMERA_NOISE）、`32857`（LIGHT_CAMERA_COLOR_SHIFT）、`32865`（LIGHT_CAMERA_FLOAT_NOISE）：美颜 `beautymakeup/f`、`beautymigrate/f`、`beautysuit/c` 的 `setEffectProp` 调用点，参数构造未解；
- `12322`（MATCHCOLOR）：`ImageProcessOffRender.fusion` 附近出现，构造未解；
- `RefocusClassicFilmParameter / RefocusFilterParameter / RefocusSoftParameter / RefocusTextStickerParameter` 各自的 `setEffectPropOffscreen`（`com.android.gallery3d.vivo.refocus.*`）：存在重写，构造未解；
- `photoeditormodule/b.a(ProcessParameter, …)`、`filters/p.a(ArrayList)`、`presets/aa`、`presets/af`：含 `setEffectProp` 调用点，未解；
- 视频/拼贴模块（`videoeditorsdk`、`collagemodule`）的 `setEffectProp/setImageFilter` 调用点未纳入本任务范围。

以上未解项不编造分支；如需补齐，应按本报告同一方法（payload 实算 + 分支体逐条抄录）逐个反编译。

---

## 10. 未能还原 / 待确认（没有的不要编）

1. **native 侧一切未知**：`ImageProcessRenderEngine` 的 51 个 native 方法实现不在 APK 内（无 `.so`）；`nativeSetEffectProp` 对每个 type 的内部处理（包括 12308 的半径/限幅/色调）无法从 Java 层还原。
2. **`WhiteBalanceParam.temperatureValue` 恒为 0**：classes4+classes5 全 dex 无写入点（§2.4）；它是字段默认值，不是“未找到”。
3. **伪类型 `-100`**：无任何 `FilterType` 常量与之对应（api 类的 `COLORTEMPERATURE=156` 是另一个常量）；它只在 `q`/`r.c`/`y.c` 的转换与 `AdjustUnionParameter` 的映射里作为色温的 key 出现。
4. **`tools/l.a(IIFI)I` 的锚点算法未解**：§1.3 的重锚定算术已还原，但锚点本身（`peview/as` 的 `a`/`b` 字段如何映射为 int）未解。
5. **`AdjustUnionParameter.DEFAULT_VALUE` / `SAT_DEFAULT_VALUE` 的静态值未读出**：使用处写的是字面量 0 / 1.0f，静态字段值未单独确认（不影响行为还原）。
6. **`presets/x.a(I)I`**（星光 `nKiraCount` 的映射）未解；`presets/s` 的 `o`/`p` 字段（`ai` 优化路径的 AutoFix 基数）只有混淆名单字母，语义按“分别写入 `AutoFixParam.saturation` / `contrast`”的使用事实记录。
7. **`r.a`/`y.a` 循环后发默认 `AdjustParam` 的意图未定**：发送顺序与内容已按字节码写清（§2.4），为何在发完真实 `AdjustParam` 后又发一次默认值，本 APK 内无证据说明。
8. **§9.2 的类型**只做了调用点定位，未做分支级还原。
9. **assets 预设未分析**（任务明确排除）；`filters/c.A()` 返回的 HashMap 的具体内容（滤镜预设里的 HSL/色彩平衡数值）未展开，只还原了消费侧的 key 结构（§7）。

## 11. 证据索引

- 锐度引用：`REA-vivo-sharpness-report.md` §1/§3（type 12308，`nSharpenStrength=0`）。
- 本目录原始 dump：`01-presets.txt`、`02-data-classes.txt`、`03-processparameter.txt`、`05-engine.txt`、`06-switches.txt`、
  `07-transforms.txt`、`08-renderengineparam.txt`、`09-callsites.txt`、`10-transform-summary.txt`、`11-filtertype.txt`、
  `12-offrender.txt`、`13-last.txt`；生成脚本：`dump2.py`、`analyze.py`、`analyze_switch2.py`、`dump_ft.py`、`dump_offrender.py`、`dump_last2.py`。
- 关键类位置：`presets/*` 与 `processparameter/*` 在 `classes5.dex`；`imageprocess_api/data/*`、
  `imageprocess_api/parameter/*`、`imageprocess/ImageProcessRenderEngine`（含全部 `$Param`）在 `classes4.dex`；
  `FilterType` 两类在 `classes4.dex`。
