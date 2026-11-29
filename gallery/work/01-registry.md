# vivo 相册编辑器调节项 / 滤镜注册表

- **目标 APK**：`com.vivo.gallery` 8.8.2.6（87 MB）
  原文件：`/home/hatch/workspace/user/files/___8.8.2.6_com.vivo.gallery_8080206_11_19yo.apk`
  解包：`/home/hatch/workspace/rea-vivo-sharpness/apk/gallery/`（`classes.dex` ~ `classes7.dex`）
- **方法**：Androguard（`/home/hatch/workspace/rea-vivo-sharpness/venv/bin/python`）直接读 dex；
  全部滤镜类在 `classes5.dex`，参数基类在 `classes4.dex`，`CommonSeekBar` 在 `classes3.dex`。
  sparse-switch 按原始 payload 字节解码（`ident 0x0200`，key/target 均为 int32，分支地址 = switch 地址 + target×2 字节）。
- **范围**：只枚举 APK 里找到的调节项/滤镜；没有的调节不编造；不分析像素数学（另有任务）。
- **日期**：2026-11-29。证据见 `scratch/`（`filters.json`、`targets.json`、`filters_summary.txt`、`targets_analysis*.txt`、`arsc_names.json`、`class_sources.json`、`enum6.txt`、`enum7.txt`）及工作目录根部的 `q-sharp.txt`、`REA-vivo-sharpness-report.md`。

## 0. 总览数字

| 统计 | 数量 |
|---|---|
| `com.vivo.photoeditormodule.filters.*` 下的类 | 64（含内部类 `$1`~`$11`、`$a`、`$b`、`$9` 等；见 §10） |
| 带 `G()` 调节序号的滤镜类 | 14（`ag,r,i,o,u,ad,ac,x,n,ak,ae,m,al,q`，序号 1~14） |
| 调节 UI 列表项（Adjust 列表） | 15（Auto + 12 项 + Vignette + 条件追加 Enhance/Dehaze） |
| 调节 UI 列表项（Smart 列表） | 15（SmartAdjust + 11 项 + Vignette + 条件追加 Enhance/Dehaze） |
| `presets/q.getRenderParamList` sparse-switch 分支 | 22 个 key |
| `presets/r` / `presets/y` sparse-switch 分支 | 各 8 个 key |
| `assets/search/photoeditoradjustparams.json` 预设滤镜 | 21 个，每款 14 个分量（见 §12） |
| LUT 滤镜组（`filters/b`） | 8 组（见 §11） |

---

## 1. 基类：`filters/c` = `ImageFilter.java`（`classes5.dex`，super `filters/a` = `FilterBase.java`）

字段（混淆名单字母字段名；括号内为本注册表确认的含义）：

| 字段 | 含义 | `<init>` 默认值 |
|---|---|---|
| `a` | max | 100 |
| `b` | min | −100 |
| `c` | （无 getter，第二下限，见 `ap`） | −100 |
| `d` | （无 getter，第二上限，见 `ap`） | 100 |
| `e` | previous value（旧值） | 0 |
| `f` | default | 0 |
| `g` | （`H()` 返回） | 0 |
| `h` | （含义未确定；`<init>` 未写） | 0 |
| `i` | current | 0 |
| `j` | icon-normal drawable id | 0 |
| `k` | icon-selected drawable id | 0 |
| `l` | **typeId** | 0 |
| `m` | name（`f()` 返回） | `"Original"` |
| `n` | key 字符串（`g()` 返回） | null |
| `o` | HashMap（`A()` 返回；色相/色平衡用） | 新 HashMap |
| `p` | （`v()` 返回，preset 相关） | 0 |
| `q` | （`u()` 返回） | 2147483647 |
| `r` | （`u()` 返回的另一值） | 2147483647 |
| `s` | （`ImageShow` 用） | 0（`c.<init>` 未写，见各子类） |
| `t` | （`ImageShow` 用） | 0（`c.<init>` 未写） |
| `u` | （`I()` 返回） | −1 |
| `v` | （字符串，`"ImageFilter"`） | `"ImageFilter"` |
| `w` | filter-type byte（`a()` 返回） | 5 |
| `x` | （`B()` 返回；`C()` = `x==1`） | 1 |

访问器（方法名 → 含义）：`h()`=current `i`；`k()`=max `a`；`s()`=min `b`；`t()`=default `f`；
`y()`=typeId `l`；`G()`=列表序号（基类返回 −1）；`j()`=`0.5*i/(max−min)`（仅 UI 用）。
设置器：`a(I)` 置 current（旧值存 `e`）；`b(I)` 置 max；`c(I)` 置 min；`d(I)` 置 default；
`e(I)` 置 `j`；`f(I)` 置 `k`；`j(I)` 置 `s`。

中间类 `filters/k` = `ImageFilterColor.java`（super `c`）：`<init>` 调 `a(B)=7`，即颜色类调节的 `w`=7。
14 个颜色调节类全部继承 `k`。

---

## 2. 总表：调节 UI 列表里的全部调节项

min/max/default 为** UI 列表内**的值（含 `peview/a`/`peview/at` 的 `ae.c(0)` 改写与各子类 `<init>` 的改写）；
“进 native 的 type”为参数最终到达 `setEffectProp` / `setAdjustOption` / `setAutoAdjustFilter` 时的类型（§5–§7 详述）。

| # | 调节名（中文 / 英文 key） | 滤镜类 / 源码 | typeId `l` | G() | min / max / default | 进 native 的 type / 参数 |
|---|---|---|---|---|---|---|
| 1 | 自动 / `auto` | `d` / `ImageFilterAutoAdjust.java` | 33536 | —（基类 −1，未覆盖） | 0 / 100 / 0（`b`=0） | 33536，`presets/ai` 的 `setAutoAdjustFilter(33536, AutoFixParam)`；不是滑块调节（`ImageShow.onNewValue` 对 `y()==33536` 提前返回） |
| 2 | 智能调节 / `auto` | `ag` / `ImageFilterSmartAdjustAuto.java` | −200（哨兵，非 native type） | 1 | 0 / 100 / 80（`b`=0，`f`=80，`i`=0） | 无；`presets/q` switch 无 −200 分支，直接跳过；触发 `ImageSmartAdjust` 自动分析路径 |
| 3 | 曝光 / `exposure` | `r` / `ImageFilterExposure.java` | 32805 | 2 | −100 / 100 / 0 | 12544（`AdjustUnionParameter`，`mFInsExposure`）；`AdjustParameter(32805, param/200)` |
| 4 | 亮度 / `brightness` | `i` / `ImageFilterBrightness.java` | 12294 | 3 | −100 / 100 / 0 | 12544（`mFInsBright`）；`AdjustParameter(12294, (float)param)` |
| 5 | 对比度 / `contrast` | `o` / `ImageFilterContrast.java` | 12295 | 4 | −100 / 100 / 0 | 12544（`mFInsContrast`）；`AdjustParameter(12295, param/100)` |
| 6 | 高光 / `highlights` | `u` / `ImageFilterHighLight.java` | 12288 | 5 | −100 / 100 / 0 | 12544（`mFInsHighlight`）；`AdjustParameter(12288, param/100)` |
| 7 | 阴影 / `shadow` | `ad` / `ImageFilterShadow.java` | 12289 | 6 | −100 / 100 / 0 | 12544（`mFInsShadow`）；`AdjustParameter(12289, param/100)` |
| 8 | 饱和度 / `saturated` | `ac` / `ImageFilterSaturated.java` | 12296 | 7 | −100 / 100 / 0 | 12544（`mFInsSaturation`）；`AdjustParameter(12296, (param+100)/100)` |
| 9 | 自然饱和度 / `nsaturated` | `x` / `ImageFilterNaturalSaturation.java` | 12297 | 8 | −100 / 100 / 0 | 12544（`mFInsVibrance`）；`AdjustParameter(12297, param/200)` |
| 10 | 色温 / `colortemp` | `n` / `ImageFilterColorTemprature.java`（sic） | −100（哨兵） | 9 | −100 / 100 / 0 | −100（`AdjustUnionParameter` 的 `mFInsTemperature`）；`AdjustParameter(-100, (param+100)*0.006−0.56)`，另有自动修正（§5）；双向滑块 |
| 11 | 色调 / `tone` | `ak` / `ImageFilterTone.java` | 34049 | 10 | −100 / 100 / 0 | 12291（白平衡，见 §6 异常）；`AdjustParameter(34049, 复杂自动计算）`；双向滑块 |
| 12 | 锐度 / `sharpen` | `ae` / `ImageFilterSharpen.java` | 12292 | 11 | **0** / 100 / 0（列表内 `ae.c(0)` 改写 min） | **12308**（`DetailsParam.nStructureStrength`，`nSharpenStrength` 恒为 0）；`AdjustParameter(12308, (float)param)` |
| 13 | 褪色 / `colorfading` | `m` / `ImageFilterColorFading.java` | 32816 | 12 | 0 / 100 / 0（`b`=0） | 32816（`ColorFadingParam.strengthValue=(int)progress`）；`AdjustParameter(32816, (float)param)` |
| 14 | 暗角 / `vignette` | `al` / `ImageFilterVignette.java` | 12293 | 13 | 0 / 100 / 0（`b`=0） | 12293（`setAdjustOption(12293, false, progress)`）；`AdjustParameter(12293, 1.0−param/100)` |
| 15 | 增强 / `enh` | `q` / `ImageFilterEnhance.java` | 12304 | 14（类级，两个实例共用） | −100 / 100 / 0（`q.<init>` 只对 12308 置 `c(0)`，12304 不改） | 12304（`setAdjustOption(12304, false, progress)`，`presets/u`）；`EnvEnhanceParameter(12304, param/100)` |
| 16 | 去雾 / `dehaze` | `q` / `ImageFilterEnhance.java` | 32806 | 14（类级，与增强共用） | −100 / 100 / 0 | 32806（`DehazeParam.dehazeValue=(int)(progress×0.75)`）；`EnvEnhanceParameter(32806, param/1.0)` |

补充说明：

- `n`（色温）的 `q` 字段 = `"ColorTemperature"`，`m` = `"Color temperature"`；`i`、`u`、`ak` 只设 `m` 不设 `q`。
- `ag` 的图标 `j`/`k` = `pe_smartadjust_auto_normal` / `pe_smartadjust_auto_selected`；`d` 的 `j` = `pe_svg_editor_adjust_auto_adjust`。
- `q.<init>(I, String)`：typeId 由参数传入；仅当 typeId==12308 时调 `c(0)`（min 置 0）。全 APK 内 `q` 的构造点只传 12304 与 32806（见 §3）；12308 的 `q` 实例不存在。
- 锐度：滑块值 → `presets/q` 分支 768（§5）把 type **改标为 12308**，与“结构”共用同一 native 通道；`nSharpenStrength` 在 `presets/r`、`y`、`u`、`ai` 四处构造点均为 0（`presets/r` 414、`y` 376、`u` 216 行 `iput v2`，`v2`=0；`ai` 同模式）。这是 Java 层能看到的全部事实；native `.so` 不在 APK 内。

---

## 3. 调节 UI 列表类

### 3.1 列表类定位

| 混淆名 | 源码提示 | dex | 说明 |
|---|---|---|---|
| `peview/a` | `AdjustViewData.java`（source idx 2084） | `classes5.dex` | 调节（Adjust）列表数据；`<init>` 置字段 `e`=13 |
| `peview/at` | `SmartAdjustViewData.java`（source idx 11021） | `classes5.dex` | 智能调节（SmartAdjust）列表数据；`<init>` 置字段 `e`=12 |
| `peview/a$1` / `peview/at$1` | 同上 | `classes5.dex` | 列表 `$1` 内部类（`this$0` 字段确认归属）；字面名为 `AdjustViewData` / `SmartAdjustViewData` 的类不存在 |
| `imageshow/ImageShow.java` | `classes5.dex` | 滑块宿主（`onProgressChanged`、`setDefaultSeekBarProgress`、`showTwoWaySeekBar`，见 §4） |
| `imageshow/ImageAdjust.java` | `classes5.dex` | 无自己的 `onProgressChanged`（继承 `ImageShow`）；有 `a(IIII)`、`a(II)`、`select()`、`setGpuRenderManager(presets/ah)` |
| `imageshow/ImageSmartAdjust.java` | `classes5.dex` | `onProgressChanged`：当前滤镜为 `n`（色温）或 `ak`（色调）时先调 `c.a(Z)` 置 `h=true`，再调父类；`showTwoWaySeekBar` 见 §4；`select()` 用 `a(IIII)` 结合 `peview/as` 分析器字段 `a`/`b` 做滑块动画 |

### 3.2 Adjust 列表（`peview/a`）——顺序与名称

`$1` 列表 12 项（按顺序），`a(Z)` 构建器再追加：

| 列表位置 | 类 | 中文名 | 英文 key（`b[]`） | 滑块范围（min/max） |
|---|---|---|---|---|
| 0 | `d` Auto | 自动 | `auto` | 0 / 100 |
| 1 | `r` Exposure | 曝光 | `exposure` | −100 / 100 |
| 2 | `i` Brightness | 亮度 | `brightness` | −100 / 100 |
| 3 | `o` Contrast | 对比度 | `contrast` | −100 / 100 |
| 4 | `u` Highlight | 高光 | `highlights` | −100 / 100 |
| 5 | `ad` Shadow | 阴影 | `shadow` | −100 / 100 |
| 6 | `ac` Saturated | 饱和度 | `saturated` | −100 / 100 |
| 7 | `x` NaturalSaturation | 自然饱和度 | `nsaturated` | −100 / 100 |
| 8 | `n` ColorTemperature | 色温 | `colortemp` | −100 / 100 |
| 9 | `ak` Tone | 色调 | `tone` | −100 / 100 |
| 10 | `ae` Sharpen | 锐度 | `sharpen` | **0** / 100（`ae.c(0)`） |
| 11 | `m` ColorFading | 褪色 | `colorfading` | 0 / 100 |
| 12 | `al` Vignette（`a(Z)` 内追加） | 暗角 | `vignette` | 0 / 100 |
| 13 | `q(12304)` Enhance（条件追加） | 增强 | `enh` | −100 / 100 |
| 14 | `q(32806)` Dehaze（条件追加） | 去雾 | `dehaze` | −100 / 100 |

构建器 `peview/a.a(Z)` 的行为（按指令顺序）：

1. 新建 `ae`（Sharpen），调 `ae.c(0)`——min 改为 0。
2. 取 `$1` 的 12 项；追加 `al` Vignette；若布尔参数为 0 则移除它（`if-eqz v10` → remove）。
3. 若 NOT（`ab.a()` 或 `util/b.a()`），追加 `filters/q(12304, 名=R$string[13])` 与 `filters/q(32806, 名=R$string[14])`。
4. 循环：按位置 `i` 用 `R$string` 数组 `a[i]` 重命名每一项，用 drawable 数组 `c`/`d` 设图标，置 current = default `t()`，置 `s` = 背景色，置 key `b[i]`。

名称 / key 数组（两类 `<clinit>`，各 15 项，索引 = 列表位置；对 14 个 `G()` 类亦有 G()−1 = 位置−1）：

- 英文 key `b[]`：`auto, exposure, brightness, contrast, highlights, shadow, saturated, nsaturated, colortemp, tone, sharpen, colorfading, vignette, enh, dehaze`
- 中文名（`resources.arsc` 解析，`ARSCParser.get_resolved_strings()['com.vivo.gallery']`；默认英文串为同 key 的 DEFAULT 配置值）：

| key | 中文 | 资源名 | 资源 id |
|---|---|---|---|
| auto | 自动 | `pe_smart_adjust_auto` | 0x7f110c14 |
| exposure | 曝光 | （`pe_…_exposure`） | 0x7f110d33 |
| brightness | 亮度 | | 0x7f1100c8 |
| contrast | 对比度 | | 0x7f11034c |
| highlights | 高光 | | 0x7f11063d |
| shadow | 阴影 | | 0x7f110c33 |
| saturated | 饱和度 | | 0x7f110e97 |
| nsaturated | 自然饱和度 | | 0x7f110c2f |
| colortemp | 色温 | | 0x7f110308 |
| tone | 色调 | | 0x7f110c37 |
| sharpen | 锐度 | | 0x7f110fa9 |
| colorfading | 褪色 | | 0x7f110c22 |
| vignette | 暗角 | | 0x7f11117f |
| enh | 增强 | | 0x7f110aed |
| dehaze | 去雾 | | 0x7f110aee |

（中文名与 id 的完整对应见 `scratch/arsc_names.json`。）

### 3.3 Smart 列表（`peview/at`）——顺序与名称

`$1` 列表 13 项（按顺序）；构建器 `peview/at.a()`：

| 列表位置 | 类 | 中文名 | 英文 key | 滑块范围 |
|---|---|---|---|---|
| 0 | `ag` SmartAdjust | （智能调节） | `auto` | 0 / 100（default 80） |
| 1 | `r` Exposure | 曝光 | `exposure` | −100 / 100 |
| 2 | `i` Brightness | 亮度 | `brightness` | −100 / 100 |
| 3 | `o` Contrast | 对比度 | `contrast` | −100 / 100 |
| 4 | `u` Highlight | 高光 | `highlights` | −100 / 100 |
| 5 | `ad` Shadow | 阴影 | `shadow` | −100 / 100 |
| 6 | `ac` Saturated | 饱和度 | `saturated` | −100 / 100 |
| 7 | `x` NaturalSaturation | 自然饱和度 | `nsaturated` | −100 / 100 |
| 8 | `n` ColorTemperature | 色温 | `colortemp` | −100 / 100 |
| 9 | `ak` Tone | 色调 | `tone` | −100 / 100 |
| 10 | `ae` Sharpen | 锐度 | `sharpen` | **0** / 100（`ae.c(0)`） |
| 11 | `m` ColorFading | 褪色 | `colorfading` | 0 / 100 |
| 12 | `al` Vignette | 暗角 | `vignette` | 0 / 100 |
| 13 | `q(12304)`（条件追加） | （见下述错位） | `enh` | −100 / 100 |
| 14 | `q(32806)`（条件追加） | （见下述错位） | `dehaze` | −100 / 100 |

与 Adjust 构建器的差异：

- 同样调 `ae.c(0)`（Sharpen min 置 0）。
- 条件追加的命名疑似 **错位一位**（按 dex 原样记录，未“纠正”）：`q(12304)` 取名自 `a[12]`（= 暗角 vignette 串），`q(32806)` 取名自 `a[13]`（= 增强 enh 串）；而 Adjust 构建器用的是 `a[13]` / `a[14]`（增强 / 去雾）。
- 无重命名循环；只设 `b[]` key。

### 3.4 其他 `filters/q` 构造点（全 dex xref）

| 构造点 | 传入 typeId |
|---|---|
| `smartoptimize/States/n.c()` | 12304、32806 |
| `recovery/g.a(...)` | 32806 |
| `peview/a.a(Z)`、`peview/at.a()` | 12304、32806（见上） |

**没有任何构造点传入 12291 或 33559**；全 7 个 dex 内也没有向 `filters/c;->l` 的 `iput`（滤镜构造器之外）。因此 `presets/q` switch 的 12291 分支与 33559 分支没有滤镜类载体（见 §14）。

---

## 4. 滑块（SeekBar）机制

- `imageshow/ImageShow.onProgressChanged(SeekBar, I, Z)`：`parameter = tools/l.b(seekProgress, min=s(), max=k(), seekMax=SeekBar.getMax())`，即整数线性映射 `min + (max−min)×seek/seekMax`；随后 `updateFilterParameter(parameter)` → `filters/c.a(I)` 置当前值 `i`（旧值存 `e`）。
  特殊分支：base preset 为 `presets/d` 且 `z()==100001` 时走另一路径 `presets/d.a(type, parameter)`。
- `ImageShow.setDefaultSeekBarProgress(Z)`：`CommonSeekBar.setMaxP(k())`、`setMinP(s())`（SeekBar 范围按参数单位设定）；滑块位置 = `tools/l.a(default=t(), min, max, getMax())`；再按 `y()` 设 `CommonSeekBar` 显示模式：`−100`→`a(1)`，`12311`→`a(4)`，`34049`→`a(2)`，其余→无参 `a()`。
- `ImageShow.showTwoWaySeekBar(c)`：返回 `d()<0`，即 **min<0 的调节用双向滑块**。`ImageSmartAdjust.showTwoWaySeekBar` 覆盖为：`y()==−100`（色温）或 `y()==34049`（色调）或父类结果。−100 哨兵的作用正在于此。
- `CommonSeekBar`（`classes3.dex`，`com.vivo.commonlibrary.seekbar.colourfulseekbar.CommonSeekBar`，super `RelativeLayout`）：`setMaxP` / `setMinP` 只把值存入字段 `q` / `r`；`getMax()` 返回内部 `b.e`（由 `setMax(I)` 设定）；`getProgress` / `setProgress` 在 `TwoWaySeekBar` 启用时委托，否则用字段 `p`。
- **未解决**：`SeekBar.getMax()` 的步数值（滑块 100 对应 native int 100 还是 50 的问题）由布局/初始化设定，dex 常量中未找到（见 §14）。

---

## 5. `presets/q` = `GPUParameterCreater.java`：`getRenderParamList` sparse-switch 全表

方法 `a(ArrayList, f, Z)`（`classes5.dex`）。switch 指令在地址 200，payload 在 1076；原始 payload 解得 22 个 key；无匹配时 fallthrough 至 206 `goto`，跳过该项继续循环。
常量：`v13`=200.0f，`v14`=1.0f，`v15`=100.0f；12297/32805 分支用 double 除 200.0。
辅助方法：`a(as, F)`→`FilterEffectParameter`；`a(I, F)`→`EnvEnhanceParameter`；`b(I, F)`→`AdjustParameter`；`a(c)`→`ImageLoopParameter`；`a(at)`→`VirtualParameter`。

| filter typeId（`y()`） | 分支地址 | 生成的参数（公式按原始指令） |
|---|---|---|
| −100（色温 `n`） | 900 | `AdjustParameter(-100, computed)`；基础式 `(param+100)*1.2/200.0−0.56 = (param+100)*0.006−0.56`，随后按 `peview/as.b` 与 `tools/l.a(…)` 做自动修正（924 行起的分支；完整过程见 `q-sharp.txt` 900 行后） |
| 12288 Highlight | 874 | `AdjustParameter(12288, param/100)` |
| 12289 Shadow | 848 | `AdjustParameter(12289, param/100)` |
| 12291（无滤镜类载体） | 792 | `AdjustParameter(12291, ((param+100)*6000/200.0+2000.0−5000.0)*0.0002)`，即 `(param+100)*0.006−0.6`（−0.6 ~ 0.6，白平衡温度量） |
| 12292 Sharpen | 768 | `AdjustParameter(12308, (float)param)`——**改标为 12308**，与结构共用 |
| 12293 Vignette | 740 | `AdjustParameter(12293, 1.0−param/100)` |
| 12294 Brightness | 716 | `AdjustParameter(12294, (float)param)` |
| 12295 Contrast | 690 | `AdjustParameter(12295, param/100)` |
| 12296 Saturated | 654 | `AdjustParameter(12296, (param+100)*2.0/200.0)`，即 `(param+100)/100` |
| 12297 NaturalSaturation | 626 | `AdjustParameter(12297, param/200.0)`（double 除） |
| 12304 Enhance | 600 | `EnvEnhanceParameter(12304, param/100)`（经 `q.a(I,F)`） |
| 12306 Virtual | 578 | `VirtualParameter`（经 `q.a(at)`，强转为 `filters/at`） |
| 12308 Structure | 556 | `EnvEnhanceParameter(12308, param/1.0)`（经 `q.a(I,F)`，type 直通 `v6`） |
| 32789 HueSaturation | 522 | `HsvSaturationParameter`（新建，`updateHsvValue(A() HashMap)`） |
| 32790 ColorBalance | 488 | `ColorBalanceParameter`（新建，`updateColorValue(A() HashMap)`） |
| 32792 XYAdjust | 458 | `XYAdjustParameter`（`an.L()` 取出，`setbIsNewSrc(1)`） |
| 32805 Exposure | 428 | `AdjustParameter(32805, param/200.0)`（double 除） |
| 32806 Dehaze | 556 | `EnvEnhanceParameter(32806, param/1.0)`——与 12308 共用同一代码块，type 直通 |
| 32816 ColorFading | 402 | `AdjustParameter(32816, (float)param)` |
| 33559 DynamicSky | 384 | `ImageLoopParameter`（经 `q.a(c)`，强转为 `dynamicsky/a`） |
| 34049 Tone | 262 | `AdjustParameter(34049, computed)`——复杂自动计算，用 `peview/as.a`/`b` 与 `tools/l.a(…)` |
| 36863 LUT（`as`） | 208 → 232 | 先 nil 检查（`c()`），再 `FilterEffectParameter`（Lookup id，progress = param/100×1.0） |

注：−100 分支与 34049 分支的“computed”依赖运行时分析器状态，不是纯滑块函数；12291 分支的公式是纯滑块函数，但其 typeId 没有滤镜类载体。

---

## 6. `presets/r` / `presets/y`：渲染侧 sparse-switch 全表

- `presets/r` = `GPUProcessAdjust.java`（onscreen），switch 在地址 260；`presets/y` = `GPUProcessOffAdjust.java`（offscreen），switch 在地址 202。
  两者 key 相同：`[12291, 12293, 12308, 32789, 32790, 32806, 32816, 34049]`（原始 payload 已核对）。
  `r` 的 target（代码单位）：`[83, 83, 65, 57, 57, 38, 22, 4]`；`y` 的 target：`[93, 93, 73, 63, 63, 42, 24, 4]`。
- 两者进入循环前都先调 `AdjustUnionParameter.getAdjustParam(list)`，非空则 `setEffectProp(12544, AdjustParam)`，并置 `w=true`；
  每个特殊分支开始时亦置 `w=true`；循环结束后若 `w` 为真，再 `setEffectProp(12544, getDefaultAdjustParam())`，然后清空列表返回。
  （以上为指令解码的原样流程；其运行时意图未验证——见 §14。）
- `w` 的置位方式两类不同：`y` 各分支首条即 `iput-boolean v0`（`v0`=1）置 `w=true`；
  `r` 各分支不直接置位，而是经包装方法 `a(render, I, Object)` / `a(render, I, Z, F)` 发送，
  两个包装方法的首条均为 `const/4 v0, 1; iput-boolean v0 → w`。净效果相同：`w` 为真当且仅当 union 参数已发送或任一特殊分支已执行。
- `setAdjustOption` 的布尔参数：**纠正**——旧摘要称 `setAdjustOption(type, true, progress)`；
  本次按原始指令核对：`y` 中 `v1` 在地址 120 处 `const/4 0`，至 400 处调用点未再赋值，故实际为 `setAdjustOption(type, false, progress)`；`r` 的 426 处同构（`a(render, I, Z, F)` 包装）。以下按核对后的值记录。

### 6.1 `presets/y`（offscreen；分支地址已逐条核对原始指令）

| key（`getType()`） | 分支地址 | 行为 |
|---|---|---|
| 12291 | 388 | `setAdjustOption(type, false, progress)` |
| 12293 | 388 | `setAdjustOption(type, false, progress)`（与 12291 共用块） |
| 12308 | 348 | `DetailsParam{nStructureStrength=(int)progress, nSharpenStrength=0}` → `setEffectProp(12308, …)` |
| 32789 | 328 | `getRenderEngineParam()` → `setEffectProp(type, …)` |
| 32790 | 328 | 同上 |
| 32806 | 286 | `DehazeParam{dehazeValue=(int)(progress×0.75)}` → `setEffectProp(32806, …)`（0.75 = float bits 1061158912） |
| 32816 | 250 | `ColorFadingParam{strengthValue=(int)progress}` → `setEffectProp(32816, …)` |
| 34049 | 210 | `WhiteBalanceParam{tintValue=(int)progress}` → `setEffectProp(12291, …)`——**见下述异常** |

### 6.2 `presets/r`（onscreen；分支地址）

| key | 分支地址 | 行为 |
|---|---|---|
| 12291 | 426 | `setAdjustOption(type, false, progress)` |
| 12293 | 426 | 同上 |
| 12308 | 390 | `DetailsParam{nStructureStrength=(int)progress, nSharpenStrength=0}` → `setEffectProp(12308, …)` |
| 32789 | 374 | `getRenderEngineParam()` → `setEffectProp(type, …)` |
| 32790 | 374 | 同上 |
| 32806 | 336 | `DehazeParam{dehazeValue=(int)(progress×0.75)}` → `setEffectProp(32806, …)` |
| 32816 | 304 | `ColorFadingParam{strengthValue=(int)progress}` → `setEffectProp(32816, …)` |
| 34049 | 268 | `WhiteBalanceParam{tintValue=(int)progress}` → `setEffectProp(12291, …)`——**见下述异常** |

### 6.3 ⚠ 异常（按字节解码，不作“纠正”）

白平衡块（`WhiteBalanceParam`，`setEffectProp` 硬编码 12291）是 key **34049（Tone）**的分支目标，
而 key **12291** 落在 `setAdjustOption` 块。`r` 与 `y` 一致，原始 payload 也一致，故如实记录；
运行时行为未验证。可能的影响：Tone 滑块的 progress 以 `tintValue` 形式发往 native 12291（白平衡），
而 12291 类型参数（`presets/q` 792 分支的产物，无滤镜类载体）走 `setAdjustOption`。

---

## 7. `presets/s` / `w` / `u` / `ab` 的分工

- `presets/s` = `GPUProcessBase`：`c(ArrayList)` 为 **`public abstract`**——转换按子类分工；
  `d(ArrayList)` 释放并深拷贝 `f` 列表（`ProcessParameter.clone()`）。
- `presets/q`（§5）：调节类转换（Adjust/EnvEnhance/…全量 22 分支）。
- `presets/w` = `GPUProcessFilter`：**只转 LUT**。`c(ArrayList)` 遍历滤镜，只取 `y()==36863` 的 `as` 实例（nil 的记日志跳过），
  `FilterEffectParameter(progress = h()/100.0f)`；其余一律跳过。
- `presets/ab`：与 `w` 同构的离屏版 LUT 转换（nil 的静默跳过，不记日志）。
- `presets/u` = `GPUProcessEnvEnhance`：**只转环境增强类**。`c(ArrayList)` 只取 `y()` 为 12304 / 12308 / 32806 的项：
  12304 → `EnvEnhanceParameter(12304, h()/100.0f)`；12308 / 32806 → `EnvEnhanceParameter(type, h()/1.0f)`。
  其渲染方法 `a(EnvEnhanceParameter)`（原始指令逐条核对）：
  - type==12304 → `setAdjustOption(12304, false, progress)`（地址 292）
  - type==12308 → 先做分析数据准备（`processAnalyzeData` → `setAnalyzeData`），再
    `DetailsParam{nSharpenStrength=0, nStructureStrength=(int)progress}` → `setEffectProp(12308, …)`（地址 108 起，238 处调用）
  - type==32806 → `DehazeParam{dehazeValue=(int)(progress×0.75)}` → `setEffectProp(32806, …)`（地址 66 起，100 处调用）
  - 其他 type → `setEffectProp(type, Float.valueOf(progress))`（地址 36 起，56 处调用）
  （纠正旧摘要的模糊表述：`u` 并非一律 `setEffectProp(32806, …)`；32806 只出现在 32806 分支的比较常量与该分支的调用中。）

---

## 8. 参数类 type 常量表

### 8.1 基类（`classes4.dex`，`com.vivo.imageprocess_api.parameter`）

| 类 | `<init>` 行为 | 说明 |
|---|---|---|
| `ProcessParameter` | 基类 | 持 `mTypeId` / `mProgress`，`getType()` / `setType()` / `getProgress()` / `setProgress()` |
| `AdjustParameter` | super `ProcessParameter` | 同上结构；`presets/q.b(I,F)` 的产物 |
| `FilterEffectParameter` | — | Lookup id + progress；`presets/q.a(as,F)` 的产物 |
| `StylizeParameter` | — | 风格化参数；`presets/ai` 以 `setEffectProp(36865, …)` 发送 |
| `NoneParameter` | type 0，progress 0 | 空参数 |

### 8.2 `photoeditormodule/processparameter/*`（`classes5.dex`）

| 类 | `<init>` 的 `mTypeId` | 备注 |
|---|---|---|
| `AdjustUnionParameter` | **12544**（0x3100）；`mFInsSaturation`=1.0f，`mProgress`=0，`mIsBelongToFilter`=false | 见 §9 |
| `EnvEnhanceParameter` | `()`=0；`(I)`=参数 | super `AdjustParameter` |
| `ColorBalanceParameter` | **32790** | 持 `mValueMap` HashMap |
| `HsvSaturationParameter` | **32789** | 10 个 `HsvParam`，持 `mValueMap` 与 `mColorBaseOrder` |
| `XYAdjustParameter` | **32792** | super `ProcessParameter` |
| `VirtualParameter` | **`<init>` 内不写 `mTypeId`** | `(I I F F F F F F)`；`presets/ai` 以硬编码 24576 发送（`LenBlurParam`） |
| `ImageLoopParameter` | **33559**（两个构造器皆然） | 动态天空 |
| `BlurParameter` | **`<init>()` 内不写 `mTypeId`** | 由创建处补 `setType(I)`：`r/a.a(h)`、`presets/aa.a(h)` |
| `DeformParameter` | `()`=0；`(I)`=参数 | `setEffectPropOffscreen` 用 `getType()` |
| `OptimizeParameter` | `(I)`=参数 | 一键优化 |
| `LightBlingParameter` | **`<init>` 内不写 `mTypeId`** | `(I I I Bitmap)`；`presets/ai` 以硬编码 32823 发送（`StarlightParam`） |
| `LightSunParameter` | **`<init>` 内不写 `mTypeId`** | `(F F F F I I I I I I I Bitmap)`；`presets/ai` 以硬编码 32851 发送（`InLightEffectParam`） |

### 8.3 native 数据结构（`com.vivo.imageprocess_api.data`，`classes4.dex`）

| 结构 | 字段 | 出现位置 |
|---|---|---|
| `DetailsParam` | 仅 `nSharpenStrength`、`nStructureStrength` | `presets/r` 390、`y` 348、`u` 206 |
| `WhiteBalanceParam` | `tintValue` | `presets/r` 268、`y` 210（`setEffectProp(12291, …)`） |
| `ColorFadingParam` | `strengthValue` | `presets/r` 304、`y` 250 |
| `DehazeParam` | `dehazeValue` | `presets/r` 336、`y` 286、`u` 66 |
| `AdjustParam` | `fInsHighlight, fInsShadow, fInsAmbiance, fInsTemperature, fInsBright, fInsContrast, fInsSaturation, fInsVibrance, fInsExposure, isBelongToFilter` | `AdjustUnionParameter`（§9） |

### 8.4 `FilterType` 类——没有常量表

`com.vivo.imageprocess.FilterType` 与 `com.vivo.imageprocess_api.filter.FilterType`（`classes4.dex`）：
每个类只有 `<init>`，**无静态字段、无 `<clinit>`**。typeId 只以行内常量出现在滤镜构造器与 JSON 预设文件（§12）中，
没有集中定义的常量表。

---

## 9. `AdjustUnionParameter` 字段映射（`AdjustUnionParameter.java`，`classes5.dex`）

`getAdjustParam(ArrayList)` 把参数类型折叠进 `AdjustParam` 各字段，再以 type **12544** 一次发往 native。
显式 if：−100 → `mFInsTemperature`；12304 → `mFInsAmbiance`；32805 → `mFInsExposure`；
12288 → `mFInsHighlight`；12289 → `mFInsShadow`。
packed-switch（switch 在 112，keys `[12294, 12295, 12296, 12297]`，targets `[25, 18, 11, 4]`）：
12294 → `mFInsBright`（162）；12295 → `mFInsContrast`（148）；12296 → `mFInsSaturation`（134）；12297 → `mFInsVibrance`（120）。

| 参数 type | `AdjustParam` 字段 | 默认值（`getDefaultAdjustParam()`） |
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

`resetValues()` 将各字段清零。注意：12293（暗角）、12292/12308（锐度/结构）、32816（褪色）、34049（色调）、32789/32790/32792
**不在** `getAdjustParam` 的映射中，走 §6 的独立分支。

---

## 10. 附录 A：`filters/*` 全部 64 个类

`l` 栏为 `<init>` 内对 `filters/c;->l` 的赋值（“—”表示未赋值，继承基类 0；“参数”表示由构造器参数传入）。
`G()` 栏只列出覆盖了基类 `G()`（返回 −1）的类。源码名取自 dex 的 source-file 记录（见 `scratch/class_sources.json`）。

| 类 | 源码 | super | `l` | G() | 名称 / 备注 |
|---|---|---|---|---|---|
| `a` | `FilterBase.java` | Object | — | — | 滤镜基类（非 `ImageFilter`） |
| `b` | `FilterConfig.java` | Object | — | — | LUT 配置；见 §11 |
| `b$1` | `FilterConfig.java` | Object | — | — | `FilterConfig$1` 内部类 |
| `c` | `ImageFilter.java` | `a` | 0 | −1 | 基类；见 §1 |
| `d` | `ImageFilterAutoAdjust.java` | `k` | 33536 | — | `m`="Auto"，`j`=`pe_svg_editor_adjust_auto_adjust`，`b`=0；`z()`=33536 |
| `e` | `ImageFilterBeauty.java` | `c` | — | — | 美颜；`a(B)`=10；`J()` 按 `m(s)` 返回 60 或 0；`K()`=`t`，`L()`=`r`；`f`（默认）=`J()`，`r`=`J()`；`M()` 未在导出中取到指令（private） |
| `f` | `ImageFilterBeautyAuto.java` | `e` | — | — | `s`="ImageFilterBeautyAuto" |
| `g` | `ImageFilterBeautyFaceColor.java` | `e` | 12311 | — | 美颜肤色 |
| `h` | `ImageFilterBlur.java` | `c` | — | — | `a(B)`=14；`b`=0；`r!=-1` 时 `f`=`i`=30；`J()`=`s`（模糊类型，第二构造器传入）；`BlurParameter` 由 `r/a.a(h)` 与 `presets/aa.a(h)` 创建并 `setType` |
| `i` | `ImageFilterBrightness.java` | `k` | 12294 | 3 | 亮度；只设 `m` |
| `j` | `ImageFilterCameraWm.java` | `c` | — | — | `m`="CameraWatermark" |
| `k` | `ImageFilterColor.java` | `c` | — | — | `a(B)`=7 |
| `l` | `ImageFilterColorBalance.java` | `k` | 32790 | — | `n`="colorbalance" |
| `m` | `ImageFilterColorFading.java` | `k` | 32816 | 12 | 褪色；`b`=0 |
| `n` | `ImageFilterColorTemprature.java` | `k` | −100 | 9 | 色温；`q`="ColorTemperature"，`m`="Color temperature" |
| `o` | `ImageFilterContrast.java` | `k` | 12295 | 4 | 对比度 |
| `p` | `ImageFilterDeform.java` | `e` | — | — | `s`="ImageFilterDeform" |
| `p$1` | `ImageFilterDeform.java` | Handler | — | — | 内部 Handler |
| `q` | `ImageFilterEnhance.java` | `k` | 参数 | 14 | `<init>(I, String)`；typeId==12308 时 `c(0)` |
| `r` | `ImageFilterExposure.java` | `k` | 32805 | 2 | 曝光 |
| `s` | `ImageFilterFrame.java` | `c` | — | — | 相框 |
| `t` | `ImageFilterGeometry.java` | `c` | — | — | `m`="Geometry" |
| `u` | `ImageFilterHighLight.java` | `k` | 12288 | 5 | 高光；只设 `m` |
| `v` | `ImageFilterHueSaturation.java` | `k` | 32789 | — | `n`="hue" |
| `w` | `ImageFilterMigrate.java` | `c` | — | — | 迁移 |
| `x` | `ImageFilterNaturalSaturation.java` | `k` | 12297 | 8 | 自然饱和度 |
| `y` | `ImageFilterPainter.java` | `c` | — | — | 画笔；`a`/`b`/`f` 为 dp 换算值（见 `af`） |
| `z` | `ImageFilterPortrait.java` | `c` | — | — | 人像；`a(B)`=8；`J()Z` = isSmallFace |
| `aa` | `ImageFilterRS.java` | `k` | — | — | **dex 中无 `<init>` 方法项**；RenderScript `ScriptIntrinsicConvolve3x3`；`J()V` 为空实现 |
| `ab` | `ImageFilterRepair.java` | `c` | — | — | 修复 |
| `ac` | `ImageFilterSaturated.java` | `k` | 12296 | 7 | 饱和度 |
| `ad` | `ImageFilterShadow.java` | `k` | 12289 | 6 | 阴影 |
| `ae` | `ImageFilterSharpen.java` | `k` | 12292 | 11 | 锐度 |
| `af` | `ImageFilterSketch.java` | `c` | — | — | 素描；`a`/`b`/`f` = `photofilter/e.a(Resources, F)`，即 `TypedValue.applyDimension(COMPLEX_UNIT_DIP, …)`：50 / 3.33 / 26.65 dp（密度 3.0 时合 150 / 10 / 80 px） |
| `ag` | `ImageFilterSmartAdjustAuto.java` | `k` | −200 | 1 | 智能调节；`f`=80，`b`=0，`i`=0 |
| `ah` | `ImageFilterSquare.java` | `c` | — | — | `q`="ImageFilterSquare" |
| `ai` | `ImageFilterSticker.java` | `c` | — | — | 贴纸 |
| `aj` | `ImageFilterStylize.java` | `c` | — | — | `<init>(B, String, I)` |
| `ak` | `ImageFilterTone.java` | `k` | 34049 | 10 | 色调；只设 `m` |
| `al` | `ImageFilterVignette.java` | `k` | 12293 | 13 | 暗角；`b`=0 |
| `am` | `ImageFilterWord.java` | `c` | — | — | 文字 |
| `an` | `ImageFilterXYAdjust.java` | `c` | 32792 | — | `<init>(String)`；`v`=`w`=0 |
| `an$a` / `an$b` | `ImageFilterXYAdjust.java` | Object | — | — | 内部类 |
| `ao` | `ImageFilterZeiss.java` | `c` | — | — | 蔡司相框 |
| `ap` | `LightGPUFilter.java` | `c` | 32851 | — | 光效 GPU 滤镜；多构造器；`a`=100，`b`=0；`c`/`d` 为 50 或 100（依 `N()` 分支）；`f`/`i` 为 50 或 100 |
| `ap$a` | `LightGPUFilter.java` | Object | — | — | 内部类 |
| `aq` | `LightMaskBitmap.java` | Object | — | — | 光斑遮罩位图 |
| `aq$a` | `LightMaskBitmap.java` | Object | — | — | 内部类 |
| `ar` | `OptimizeFilter.java` | `c` | — | — | **dex 中无 `<init>` 方法项**；`J()`=`q`；`a(Bitmap, F, Z)` 只做缩放/复制 |
| `as` | `PhotoFilterFx.java` | `c` | 参数（36863） | — | LUT 滤镜；`<init>(Z, Lookup)`；`s`=9999，`f`=80；名称取自 `Lookup.getNameId()` |
| `at` | `VirtualFilter.java` | `c` | 12306 | — | `<init>(I)`；自有 float 字段 `s`=`t`=0.5f，`u`=0，`v`=`w`=1.0f，`q`=`r`=0；`y`=参数；`a(B)`=11 |
| `FilterConfig$1`~`$11` | `FilterConfig.java` | 见 §11 | — | — | LUT 组集合（`$1`~`$8` 为 `LinkedHashMap`，`$9` 为缩略图路径 `ArrayList`，`$10` 为各组尺寸，`$11` 为计数列表） |
| `LightMaskBitmap$1` | `LightMaskBitmap.java` | HashMap | — | — | 光斑映射：blinds 1、windowlight 2、starryglow 3、sparkle 4、lightleak 5 |

包外补充：`dynamicsky/a` = `DynamicSkyGesture.java`（super `filters/c`），`<init>(String)`，`l`=33559，`a(B)`=15——typeId 33559 的唯一载体类。

---

## 11. 附录 B：LUT 滤镜组（`filters/b` = `FilterConfig.java`）

访问器 → 字段 → 内部类 → 内容（名称 → id；255 为组内默认值，769~787 为特定 Lookup id；数值按 dex 原样记录，不解释 255 的含义）：

| 访问器 | 字段 | 内部类 | 内容 |
|---|---|---|---|
| `e()` | `t` | `$4` 人像 | human_fair 772，human_delicate 770，human_champagne 255，human_rosy 255，human_makeup 255，human_sweet 255，human_natural 255，human_jelly 255，human_milk 255，human_portrait 769 |
| `f()` | `r` | `$2` | japan_quiet 255，film_clear 775，film_flourishing 776，film_fall 255 |
| `g()` | `x` | `$8` 美食 | food_fresh 255，food_delicious 255，food_freshhoney 255，food_yummy 255，food_refreshing 781，food_tasty 783，food_scent 255，food_baked 782，food_mellow 255 |
| `h()` | `q` | `$1` 夜景 | night_blue_ice 255，night_cyberpunk 255，night_green_orange 255，night_black_gold 255 |
| `i()` | `u` | `$5` 日系 | japan_refreshing 773，japan_cool 255，japan_clear 255，japan_grapefruit 255，japan_mint 255，japan_summer 255，japan_elegant 784，japan_lightelegant 785，japan_earlycold 255 |
| `j()` | `v` | `$6` 胶片 | film_enthusiastic 786，film_warm 255，film_movie 787，film_1970 255，film_dense_fog 255，film_fashion 774，film_jerusalem 255 |
| `k()` | `w` | `$7` 风格 | style_blues 780，style_leica 255，style_macaroon 255，style_british 255，style_time 778，style_vintage 255，style_lomo 777，style_sketch 779 |
| `l()` | `s` | `$3` 黑白/风格 | human_softgray 255，film_bwfilter 255，style_chaplin 255，style_blackwhite 255 |

`b.<clinit>` 分类数组：8 项（human、classify_scene、food、night、japan、film_studio、style、style_black_white）及一个 5 项子集。
`$9` = 16 条缩略图路径（`filter_thumbnail/…webp`）；`$10` = `b.e()`…`b.l()` 各组尺寸；`$11` = 计数列表（首值 3、3、4…；完整值见 `scratch/filters_summary.txt`）。

---

## 12. 附录 C：JSON 预设文件 `assets/search/photoeditoradjustparams.json`

- version `20200213`；`filter_array` 共 **21** 款：food1、food2、scene1、scene2、scene3、scene4、common1、street1、building1、human1、human2、animal1、pet1、fun1、sport1、indoor1、indoor2、clothes1、transport1、word1、electronic1。
- 每款含 14 个分量（`{"type_name": "FILTER_TYPE_…", "type_id": N, "type_value": V}`），14 种 type 在 21 款中各出现 21 次：

| type_name | type_id |
|---|---|
| `FILTER_TYPE_COLORTEMPERATURE` | −100 |
| `FILTER_TYPE_HIGHLIGHT` | 12288 |
| `FILTER_TYPE_SHADOW` | 12289 |
| `FILTER_TYPE_SHARPEN` | 12292 |
| `FILTER_TYPE_DARKCORNER` | 12293 |
| `FILTER_TYPE_BRIGHTNESS` | 12294 |
| `FILTER_TYPE_CONTRAST` | 12295 |
| `FILTER_TYPE_SATURATION` | 12296 |
| `FILTER_TYPE_NATURALSATURATION` | 12297 |
| `FILTER_TYPE_HUE_SATURATION` | 32789 |
| `FILTER_TYPE_COLOR_BALANCE` | 32790 |
| `FILTER_TYPE_EXPOSURE` | 32805 |
| `FILTER_TYPE_COLORFADING` | 32816 |
| `FILTER_TYPE_COLOR_TONE` | 34049 |

- 锐度分量（12292）分布：0 ×15；20 ×2（food1、indoor2）；30 ×3（transport1、word1、electronic1）；2 ×1（common1）。
- 例 food1：exposure 32805:10，natural saturation 12297:0，saturation 12296:10，brightness 12294:0，contrast 12295:0，highlight 12288:−20，color temperature −100:2，…（完整文件见 APK 内 assets）。

---

## 13. 附录 D：`presets/ai`（`ThumbnailManager.java`）硬编码的 native type

缩略图路径不经过 `presets/q` 的 type 直通，多处 native type 写死在调用点（`targets_analysis3.txt`）：

| 调用点 | native type | 参数 |
|---|---|---|
| `a(Context, GalleryOffRender, LightBlingParameter, Z)` @174 | 32823 | `StarlightParam` |
| `a(GalleryOffRender, Bitmap, OptimizeParameter, AutoFixParam, BeautyParam)` | 33536（`setAutoAdjustFilter`）、12310（`BeautyParam`） | 另 `setAdjustOption(32805, 0, 0.06)`、`setAdjustOption(32805, 0, 0.08)`、`setAdjustOption(12291, 0, 0.048)`、`setAdjustOption(32805, 0, 0.05)`（float 常量 bits：1031127695、1034147594、1027906470、1028443341） |
| `a(GalleryOffRender, Bitmap, VirtualParameter)` @186 | 24576 | `LenBlurParam` |
| `a(GalleryOffRender, StylizeParameter)` @20 | 36865 | `CustomParam` |
| `a(GalleryOffRender, LightSunParameter)` @160 | 32851 | `InLightEffectParam` |
| `a(GalleryOffRender, XYAdjustParameter, Bitmap)` @102 | `getType()`（32792） | `XYAdjustParam` |
| `a(EnvEnhanceParameter, GalleryOffRender, Bitmap)` | `getType()` / 32806 | `EnvEnhanceParameter`（12304 / 12308 / 32806 分支） |
| `a(GalleryOffRender, Bitmap, BlurParameter)` @30 | `getType()` | `BlurParameter`（type 由创建处 `setType` 补，见 §8.2） |

---

## 14. 未找到 / 未解决 / 异常清单

1. **SeekBar 步数未找到**：`CommonSeekBar.getMax()` 的步数值（滑块 100 对应 native int 100 还是 50）由布局/初始化设定，dex 常量中未找到；`setMaxP`/`setMinP` 只存字段，不决定步数。
2. **12291 与 33559 无滤镜类载体**：全 dex 无 `q(12291)` / `q(33559)` 构造，也无滤镜构造器外的 `filters/c;->l` 写入。12291 只出现在 `presets/q` switch（792 分支）与 `presets/r`/`y` 的白平衡块（硬编码）及 `ai` 的 `setAdjustOption(12291, …)`；33559 只出现在 `presets/q` switch（384 分支）、`ImageLoopParameter.<init>` 与 `dynamicsky/a`（`l`=33559）。
3. **`aa`（ImageFilterRS）与 `ar`（OptimizeFilter）dex 中无 `<init>` 方法项**：按 dex 原样记录，不推测原因。
4. **`FilterType` 类无常量表**（见 §8.4）。
5. **Smart 列表命名疑似错位一位**（§3.3）：`q(12304)` 取 `a[12]`（暗角串）、`q(32806)` 取 `a[13]`（增强串）；Adjust 列表用 `a[13]`/`a[14]`。按 dex 原样记录。
6. **`r`/`y` 的 12291↔34049 路由异常**（§6.3）：白平衡块（硬编码 12291）是 34049（Tone）的分支目标；12291 走 `setAdjustOption`。`r` 与 `y` 及原始 payload 一致，运行时行为未验证。
7. **`setAdjustOption` 布尔参数纠正**（§6）：旧摘要称 `true`；本次按原始指令核对为 `false`（`y` 的 `v1` 在 120 处 `const/4 0`，至 400 调用点未再赋值；`r` 同构）。
8. **`presets/u` 纠正**（§7）：旧摘要称“`EnvEnhanceParameter` → `setEffectProp(32806, …)` / `setAdjustOption(32806, …)`”；本次逐条核对原始指令：12304 → `setAdjustOption(12304, false, progress)`；12308 → `DetailsParam` → `setEffectProp(12308, …)`；32806 → `DehazeParam` → `setEffectProp(32806, …)`；其他 → `setEffectProp(type, Float)`。
9. **`r`/`y` 尾部流程未验证意图**（§6）：循环结束后若 `w` 为真，`setEffectProp(12544, getDefaultAdjustParam())`（饱和度 1.0、其余 0.0）——指令如此，意图未验证。
10. **`VirtualParameter` / `BlurParameter` / `LightBlingParameter` / `LightSunParameter` 的 `mTypeId` 不在 `<init>` 内赋值**（§8.2）；前两者分别由 `presets/ai` 的硬编码 type 与创建处的 `setType(I)` 补足。
11. **`e`（ImageFilterBeauty）的 `M()` 未在导出中取到指令**（private 方法）；`J()`=60/0 的判定依赖 `m(s)`，其体未展开。
12. **−100（色温）与 34049（色调）分支的 `computed` 值依赖运行时分析器状态**（`peview/as.a`/`b`、`tools/l.a`），不是纯滑块函数；本表只记录公式骨架与调用点。
13. **LUT 组 id 255 的含义未确定**：按 dex 原样记录数值，不解释。
14. 本注册表只覆盖 Java/dex 层；**native `.so` 不在 APK 内**（无 `lib/*.so`），所有“进 native”的 type 均为 Java 层 `setEffectProp` / `setAdjustOption` / `setAutoAdjustFilter` 的调用参数，不是 native 内部行为。
