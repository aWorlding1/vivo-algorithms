# 04 — vivo 相册 Java 层像素数学筛查

- 对象：`/home/hatch/workspace/rea-vivo-sharpness/apk/gallery/`（vivo 相册 8.8.2.6，classes.dex~classes7.dex，约 38MB；包内无 `lib/*.so`）
- 范围：`com.vivo.photoeditormodule.*`、`com.vivo.imageprocess*`、`com.vivo.gallery.*`（本次扫描命中 2690 个类）；另对 `com/vivo/beauty/*`（美颜 SDK 实现侧）与 GLSL 归属做了边界核查
- 方法：Androguard 全量方法体扫描（像素 API 引用）+ 目标类全量反汇编 + 交叉引用（xref）+ `FilterType` 静态初值提取。扫描脚本与原始命中表在 `all-algorithms/work/scratch/`（`scan1.py`/`hits.txt`、`scan2.py`/`dump2.txt`、`scan3.py`/`filtertypes.txt`、`scan4.py`/`xref2.txt`、`scan6.py`、`scan7.py`/`dump3.txt`、`scan8/9/10.py`/`dump_beauty*.txt`、`scan11.py`）
- 既有结论不再重做：锐度 Java 零像素数学，只传 int 给 native（`filters/ae`，l=12292，`DetailsParam{nSharpenStrength=0 恒定，nStructureStrength=滑块值}`，见 `java-sharp-decompile.txt` 与 `preset-sharp.txt` 中 `presets/y` 的 Details 分支）
- 判定标准：A 类 = Java 字节码里能看到逐像素循环 / 逐像素公式 / 卷积核常量 / 可复现的像素变换；B 类 = Java 只组装 `(type, 参数对象/float)` 交给 `setEffectProp / setAdjustOption / setImageFilter(NoLookup)`，最终由 native/GPU 算像素；几何合成（裁剪/缩放/平移/背景填充）单独列为 A-几何，不算颜色数学

## 结论一句话

相册编辑器全部颜色调节（亮度/对比/曝光/饱和/色温/锐度/去噪/晕影/褪色/美颜磨皮/LUT 滤镜）**在 Java 层都没有像素数学**，全部是 B 类；Java 层真正算像素的只有 3 处**格式转换/Alpha 合成**（BGR、NV21、Alpha 移植）+ 1 处 **RenderScript 系统模糊 intrinsic 调用** + 若干**几何合成**（方形画布、几何裁剪、修复前的 4 字节对齐裁剪）。另有 1 处 RenderScript 卷积管线是**死代码**（从未实例化、核从未设置）。

---

## A 类 — Java 层有像素数学

### A1. RGB → NV21（BT.601，有确切公式）——美颜 VAS 管线输入转换

- 证据地址：`classes3.dex`，`Lcom/vivo/beauty/util/d;`，`a([B [I I I)V`（RGB→NV21 逐像素循环）与 `a(I I Landroid/graphics/Bitmap;)[B`（`getNV21FromBitmap`：`getPixels` + `new byte[w*h*3/2]` 再调前者）；见 `scratch/dump_beauty2.txt:1104-1230`
- 调用链：`filters/e`（ImageFilterBeauty）→ `beauty/util/b` 门面 → `beauty/util/d`（`b$a` 的 VAS 实现）→ `vivo3rdalgoservice`（`ProcessParam`）。转换本身服务于把 Bitmap 交给第三方美颜算法服务，不是滤镜效果
- 伪代码（逐像素，`R=(pix>>16)&0xFF`，`G=(pix>>8)&0xFF`，`B=pix&0xFF`，结果 clamp 到 `[0,255]`）：

```
Y = (( 66*R + 129*G +  25*B + 128) >> 8) + 16
U = ((-38*R -  74*G + 112*B + 128) >> 8) + 128
V = ((112*R -  94*G -  18*B + 128) >> 8) + 128
out[y]   = Y                                   // Y 平面，w*h 字节
out[w*h + 2*k]   = V ; out[w*h + 2*k + 1] = U  // 仅偶数行偶数列采样，VU 交错 = NV21
```

- 可复现性：**完全可复现**，系数 66/129/25、-38/-74/112、112/-94/-18 与 +128 舍入、+16/+128 偏置均为字节码常量（`mul-int/lit8`、`mul-int/lit16`、`add-int/lit16 128`、`shr-int/lit8 8`）

### A2. ARGB → BGR byte[]（逐像素通道重排）——SenseTime 人脸管线输入转换

- 证据地址：`classes5.dex`，`Lcom/vivo/photoeditormodule/c/d;`，`a(Landroid/graphics/Bitmap;)[B`（日志 tag `STUtils`，方法名 `getBGRFromBitmap`）；见 `scratch/dump2.txt:2055-2228`
- 伪代码：

```
byte[] out = new byte[w * h * 3];
for (y = 0; y < h; y++) {
    bitmap.getPixels(row, 0, y, w, 1);          // 逐行取像素
    for (x = 0; x < w; x++) {
        int p = row[x];
        out[(y*w + x)*3 + 0] = (byte) Color.blue(p);   // B
        out[(y*w + x)*3 + 1] = (byte) Color.green(p);  // G
        out[(y*w + x)*3 + 2] = (byte) Color.red(p);    // R
    }
}
```

- 调用方（`scratch/xref2.txt`，`c/d;->a(Bitmap)[B` 共 8 处）：`photoeditormodule/f/a`（3 处，`STHumanAction`）、`imageshow/a.n()[B`、`beautymakeup/f`、`beautymigrate/f`、`beautysuit/c`、`c/c`——全部是把 BGR 数据喂给 SenseTime native 人脸/人体算法，不是编辑器滤镜
- 可复现性：**完全可复现**，纯通道重排，无任何系数

### A3. 艺术滤镜 Alpha 移植（逐像素位运算）

- 证据地址：`classes5.dex`，`Lcom/vivo/photoeditormodule/peview/h;`，`a(Landroid/graphics/Bitmap; Lcom/example/artfilter/ArtFilterInterface;)Landroid/graphics/Bitmap;`；见 `scratch/dump2.txt:3575-3704`
- 公式（对每个像素 `i`，`orig` 为原图，`flt` 为第三方 `ArtFilterInterface.a(Bitmap)` 的返回值）：

```
out[i] = (orig[i] & 0xFF000000) | (flt[i] & 0x00FFFFFF)
```

即保留原图 Alpha，RGB 取滤镜结果；最后 `BitmapHelper.createBitmap(int[], w, h, ARGB_8888)`。注意：滤镜本身的像素数学在 `com/example/artfilter/ArtFilterInterface` 的实现里，**不在 vivo 作用域内**，Java 侧只有这行 Alpha 合成是可复现的

### A4. RenderScript 系统高斯模糊调用（核在系统 intrinsic 内，不在 Java）

- 证据地址：`classes5.dex`，`Lcom/vivo/photoeditormodule/tools/i;`（PEBitmapUtils），`a(Landroid/content/Context; Landroid/graphics/Bitmap; F Z)Landroid/graphics/Bitmap;`；见 `scratch/dump2.txt:14375-14450`
- 伪代码：

```
if (src == null || src.isRecycled()) return copy(src);   // 兜底分支
Bitmap out = BitmapHelper.createBitmap(src);              // 拷贝
RenderScript rs = RenderScript.create(ctx);
ScriptIntrinsicBlur blur = ScriptIntrinsicBlur.create(rs, Element.U8_4(rs));
Allocation in  = Allocation.createFromBitmap(rs, src);
Allocation outA = Allocation.createFromBitmap(rs, out);
blur.setRadius(radius);   // 半径 = 调用方传入的 float，原样透传，Java 侧无换算
blur.setInput(in); blur.forEach(outA); outA.copyTo(out);
blur.destroy(); rs.destroy(); // SDK>=23 时 releaseAllContexts()
if (recycleSrc && src != out) src.recycle();
return out;
```

- 调用方（全 dex 仅 2 处，`scratch/xref2.txt`）：`photoeditormodule/aicomposition/a.a(ArrayList)` 与 `photoeditormodule/peview/af$4`——**不是**相册编辑器的模糊滤镜（模糊滤镜走 B 类 `BlurParameter` → `setEffectProp(24576)`，见 B4）。Java 侧无卷积核、无权重常量，核函数在 Android 系统 `ScriptIntrinsicBlur` 内
- 可复现性：**半可复现**——只能复现为“调系统 ScriptIntrinsicBlur（半径=radius）”，不能从 Java 还原核

### A5. 几何合成（Java 侧真算，但只算几何，不算颜色）

| 类 / 方法 | 几何数学（伪代码） | 证据 |
|---|---|---|
| `filters/ah` = ImageFilterSquare，`a(Bitmap,F,Z)` | `scale = max(H/x, W/w)`；`C = (int)(w*scale)`，`D = (int)(x*scale)`；若 `max(C,D)>2048` 则 `scale2 = min(1, 2048/max(C,D))`，`C,D *= scale2`；`createBitmap(C, D, ARGB_8888)`；`Canvas.drawColor(背景色)` + `Canvas.drawBitmap(src, Matrix, Paint)`（`v = 旋转/缩放矩阵`，`getIsNeedDrawGaussBlurBg()` 时走高斯模糊背景分支——模糊本身仍交给 GPU/native）；`w/x` 来自 `ImageSquare.getApplyWidthScale/HeightScale` | `scratch/dump2.txt:1155-1643`（`ah` 全类）；`preset-sharp.txt:1946`、`3416-3434`、`3502-3537` 另有同类 `drawBitmap` 调用点 |
| `filters/t` = ImageFilterGeometry，`a(Bitmap,F,Z)` | 取 `GeometryMetadata.a(Bitmap)` 得裁剪 `RectF`→`Rect`（宽/高为 0 时退回整图）；`createBitmap(宽, 高, Config)`；`Matrix = GeometryMetadata.a(原宽, 原高, [W/2, H/2])`；`Canvas.drawBitmap(src, Matrix, Paint{antiAlias, filterBitmap, dither})` | `scratch/dump3.txt:3-115` |
| `filters/ab` = ImageFilterRepair（修复/去污），`a(Bitmap,F,Z)` | 仅 Java 侧预处理：若宽或高 `%4 != 0`，裁剪为 `w'=(w>>2)<<2`，`h'=(h>>2)<<2`（`createBitmap(src,0,0,w',h',null,false)`）；每处修复区域：mask `byte[]` → `tools/i.a(byte[],w,h,ALPHA_8)` 得 mask Bitmap → `repairByMask(ImageRepairData{origin, mask, index, handle})`；修复像素本身在 `GalleryOffRender.repairByMask`（native/GPU） | `scratch/dump3.txt:116-326`；`ImageRepairData`/`RepairResultData` 见 `classes4.dex` `imageprocess_api/data/*` |
| `filters/ap` = LightGPUFilter（`l=32851` 光效），`a(Bitmap,F,Z)` | 仅做尺寸归一：若宽或高 `> f.c`，`tools/i.a(Bitmap, f.c, true)` 等比缩小；`copy(ARGB_8888)`；光效本身走 GPU（`VirtualParameter`，见 B4） | `scratch/dump2.txt:1643-2055`（`ap` 全类）；`scratch/dump3.txt:1803-1863` |

### A6. 单点采样（getPixel，仅用于取色/命中判定，不算滤镜数学）

- `imageshow/d` 与 `imageshow/g` 的 `a(F F Z)`、`a(...)`（`getPixel` 各 3/2 处）、`imageshow/ImageShow.getBitmapPixel(Bitmap,I,I,F,F,F,F,F)`、`aibeauty/f/a.containPoint(F,F)`、`recovery/b.containPoint(F,F)`：均只读**单个**像素（取色/遮罩 Alpha 判定/触点命中），无逐像素循环。列出仅为说明 `getPixel` 命中已逐一核查，无一是滤镜数学
- `getPixels` 全作用域仅 3 处：A2（`c/d`）1 处 + A3（`peview/h`）2 处；`setPixels` **0 处**；`copyPixelsToBuffer/FromBuffer` 仅 8 处，全部是 `tools/i` 的 Bitmap↔byte[] 编解码与 `imageprocess/Utils.dumpFboToBitmap`（FBO 读回）、`aibeauty/h` 的 AI 换背景数据搬运，无像素公式

### A 类小结（可复现清单）

- 颜色数学：**无**。A1/A2/A3 都是格式/通道/Alpha 层面的搬运，没有任何亮度/对比/饱和/色调/锐化/模糊的逐像素公式
- 唯一带系数的像素公式：A1 的 BT.601 RGB→NV21（66/129/25、-38/-74/112、112/-94/-18，+128 舍入，+16/+128 偏置，clamp 0~255）
- 唯一系统级像素算子：A4 的 `ScriptIntrinsicBlur`（半径透传）

---

## B 类 — Java 层只传参（像素在 native/GPU）

总线：`filters/k.a(Bitmap,F,Z)`（ImageFilterColor）→ 取 `presets/c.n()` 的滤镜列表 → `presets/s.c()/d()` 生成 `ProcessParameter` 列表 → `presets/ai`（GPU 分发器）或 `presets/r/y/w/ab`（`presets/s` 子类）→ `GalleryOffRender / GallerySurfaceViewManage.setEffectProp(int, Object) / setAdjustOption(int, boolean, float) / setImageFilter(NoLookup)(…)` → `ImageProcessRenderEngine.nativeSetEffectProp / nativeSetAdjustOption / nativeSetImageFilter(NoLookup)`（`classes4.dex`，`java-sharp-decompile.txt:1379-1439`，`xref-sharp.txt`）。`type` 号以 `com.vivo.imageprocess.FilterType` 为准（静态初值已全部提取，见 `scratch/filtertypes.txt` 与 03 号任务的 `11-filtertype.txt`）；参数类字段全表见 03 号任务表 `all-algorithms/work/03-processparameter.txt`（另有既有 `param-types.txt`），此处只给 type 号 + 参数类 + 滑块映射，不重复抄字段。

### B1. filters/k 全部颜色子类——无一重写像素逻辑

`filters/k` 的 `a(Bitmap,F,Z)`（`java-sharp-decompile.txt:46-101`）只做路由：取 `ImageShow.getBasePreset()` → `presets/s.c(list)` → `d(list)` → `s.a(bitmap)`，方法体内无任何像素调用；`l()/m()/n()/p()/q()` 皆为空/常量。全部 17 个 `k` 子类**都不重写** `a(Bitmap,F,Z)`（`scratch/scan6.py` 输出），只在构造器里定 `l`（type 号）与 `G()`（分组序号）：

| 子类 | type（`l`） | 对应 FilterType | G() |
|---|---|---|---|
| `ac` | 12296 | SATURATION | — |
| `ad` | 12289 | SHADOW | — |
| `ae` | 12292 | SHARPEN（锐度，已知结论） | 11 |
| `ag` | （范围 -200~80，未定 `l` 常量，见构造器） | （色温类，待核对） | — |
| `ak` | （未定 `l` 常量） | — | 10 |
| `al` | 12293 | DARKCORNER（晕影） | 13 |
| `i` | 12294 | BRIGHTNESS | — |
| `m` | （未定 `l` 常量） | — | 12 |
| `n` | （初值 -100） | — | 9 |
| `o` | 12295 | CONTRAST | — |
| `q` | 12308 | DETAILS（细节组，锐度/结构共用） | 14 |
| `u` | 12288 | HIGHLIGHT | — |
| `x` | 12297 | NATURALSATURATION | 8 |
| `d / l / r / v` | （构造器无 `l` 常量） | — | — |

基类 `filters/c.a(Bitmap,F,Z)` 本身是 `return 输入` 的空实现（`java-sharp-decompile.txt:232-234`）。`ag/ak/m/n/d/l/r/v` 的 `l` 未在构造器以常量写出，不影响结论：它们同样继承 `k.a()` 的纯路由。

### B2. LUT 滤镜 filters/as——只传 Lookup id + 强度

- `classes5.dex`，`filters/as`（PhotoFilterFx，父类 `filters/c`），`a(Bitmap,F,Z)`（`as-sharp.txt:49-136`）
- Vivo LUT 分支（`t==true` 且 `Lookup != null`）：`progress = h()/100.0f`；`new FilterEffectParameter(Lookup.getId(), Lookup.getEnName())`，`setProgress(progress)`；`ArrayList` 装入后调 `presets/ai.a(Context, list, bitmap, Z, Z)` → `GalleryOffRender.setImageFilterNoLookup(lookupId, bitmap, progress)` 或 `setImageFilter(...)`（`as-sharp.txt:540-760` 中 `presets/w`、`presets/ab` 同款调用）。LUT 像素查找发生在 native/GPU，Java 侧无查表循环、无插值公式
- 非 Vivo 分支（`t==false`）：`new photofilter/a{a=9999, b=i/100.0f}` → `photofilter/b.a(Bitmap, photofilter/a)` → `photofilter/FilterPhotoJNI.ProcessImage(Bitmap, photofilter/a)`（JNI，native；`scratch/dump2.txt:4864-4903`；`photofilter/b` 全 dex 仅被 `as` 引用，`scratch/xref2.txt`）
- `Lookup` 本身是纯数据类（`imageprocess_api/filter/Lookup`，`classes4.dex`）：字段只有 `id / isChecked / mEnName / mLookupPath / nameId / preview(Bitmap)`，全部方法皆 getter/setter（`scratch/dump2.txt:21308-21392`）；`filters/b` 是 LUT 注册表（静态 `LinkedHashMap`/`List`，`a(Context,String)` 解码 LUT 预览图、`a(String)` 查 `Lookup`），无像素数学（`scratch/dump2.txt:156-1155`）

### B3. presets/s 预设管线与 presets/q / presets/ai——只做参数组装与分发

- `presets/s`（GPUProcessBase，`as-sharp.txt:781-957`）：`a(Bitmap)` → `a(Bitmap, f:ArrayList<ProcessParameter>)` 在基类是 `return null`，由子类实现；`a(16 个 float, boolean)` 只是把 16 个 float 原样存入字段 `s~H`（前 4 个还 `float→int→float` 截断）；`f(ArrayList)` 调 `a(ArrayList)`（抽象）或 `g()`；无像素调用
- `presets/r`（`preset-sharp.txt:3-175`）：`a(ArrayList, GalleryOffRender)` 逐项 `getType()` 后 `sparse-switch`，每项只 `setEffectProp(type, Param)` / `setAdjustOption(type, Z, F)`；另有 `AdjustUnionParameter.getAdjustParam(list)` → `AdjustParam`（9 个 float：`fInsBright/Contrast/Exposure/Highlight/Shadow/Saturation/Ambiance/Temperature/Vibrance`，`scratch/scan5.py` 输出）→ `setEffectProp(12544, AdjustParam)`
- `presets/q` = `GPUParameterCreater.getRenderParamList(ArrayList, f, Z)`（`as-sharp.txt:249-540`）：把 `filters/c` 列表翻译成 `ProcessParameter` 列表，switch key（hex）即 FilterType：`-64`（白平衡哨兵）、`3000~3014`（12288~12308 调节组）、`8015`（32821 去噪）、`8016`、`8018`、`8025`（32805 曝光）、`8026`（32806 去雾）、`8030`（32816 褪色）、`8317`（33559 动图）、`8501`（34049 色调）、`8fff`（36863）。滑块→native float 的映射公式（字节码常量已解码，`const/high16` 换算见正文）：

| 调节 | type | Java 侧映射公式（`v` = 滑块 int，范围 -100~100） |
|---|---|---|
| 亮度 | 12294 | `progress = (float) v` |
| 对比 | 12295 | `v / 100.0f` |
| 饱和 | 12296 | `(v + 100) * 2 / 200 = (v+100)/100`，值域 [0, 2] |
| 自然饱和 | 12297 | `(double) v / 200` |
| 阴影 / 高光 | 12289 / 12288 | `v / 100.0f` |
| 晕影 | 12293 | `1.0f - v / 100.0f` |
| 细节 | 12308 | `(float) v`（与锐度同一通道；`presets/y` 的 Details 分支另证：`DetailsParam.nStructureStrength = (int) progress`，`nSharpenStrength = 0` 恒定） |
| 白平衡 | 12291 | `(v + 100) * 1.2f / 200 - 0.6f = (v+100)*0.006 - 0.6`，值域 [-0.6, 0.6]（两处分支算式不同、结果相同；另一分支 `(v+100)*6000/200 + 2000 - 5000) * 0.0002`） |
| 曝光 | 32805 | `(double) v / 200` |
| 褪色 | 32816 | `(float) v`（`AdjustParameter`） |
| 氛围 | 12304 | `v / 100.0f`（`EnvEnhanceParameter`） |
| 色调 | 34049 | 经 `tools/l.a(200, s(), min(as.a,150), y())` 曲线查值（滑块映射辅助函数，非像素数学） |
| 滤镜 LUT | Lookup id | `progress = h()/100.0f`（见 B2） |

- `presets/ai`（`preset-sharp.txt:308-1378`、`scratch/dump2.txt:9518-10600`）：纯分发器，全部 10 余个 `a(...)` 私有方法都以 `setEffectProp / setAdjustOption / setImageFilter(NoLookup) / setAutoAdjustFilter` 结尾，无像素调用。另有 `presets/w`、`presets/ab`（`as-sharp.txt:540-781`）同款：`FilterEffectParameter` → `setImageFilterNoLookup`

### B4. 美颜 / 磨皮 / 去噪 / 晕影 / 褪色——逐项结论

| 调节 | type 号 | Java 侧证据 | 结论 |
|---|---|---|---|
| 美颜（磨皮/美白/亮肤） | 12310 BEAUTY | `BeautyParam{nFaceBrightnessStrength, nSkinSmoothStrength, nSkinWhiteStrength}`（3 个 int，`scratch/scan5.py`）；`presets/ai.a(..., BeautyParam)` 内 `setEffectProp(12310, BeautyParam)`（`preset-sharp.txt` 的 `ai` 节，`const/16 12310`） | B：只传 3 个 int，磨皮数学在 native/GPU |
| 美颜（旧 ImageFilterBeauty 路径） | —（不走 FilterType） | `filters/e`（ImageFilterBeauty）的 `a(Bitmap,F,Z)` 是 stub，只打日志 `"apply, dont use"` 返回原图；真入口 `a(Bitmap, Z, I, int[][] faceRects)` 调 `beauty/util/b.a(...)`（门面，转发给接口 `b$a`）；`b$a` 实现为 `beauty/util/c` 与 `beauty/util/d`（`classes3.dex`，`scratch/scan9.py`）：`c` 调 `BeautyJNI.nativeHangzhouBeautyProcessMultiParam2 / nativeHangzhouBeautyGetOutline`（native，`scratch/dump_beauty2.txt:58-261`）；`d` 为 VAS（`vivo3rdalgoservice`）实现，其 Java 像素代码只有 A1 的 NV21 转换，其余调服务 | B（效果在 native/服务侧）；A1 的 NV21 转换是该路径唯一的 Java 像素数学 |
| 去噪 | 32821 DENOISE（`FilterType`，`scratch/filtertypes.txt`） | `presets/q` 与 `presets/y` 的 switch key 表中均有 `0x8015`；`imageprocess_api/data/*` 中**无** `DenoiseParam` 类（字符串表核查，`classes4.dex` 的 `*Param` 全表）；`presets/y` 的 `sparse-switch`（key `3003 3005 3014 8015 8016 8026 8030 8501`）中去噪走通用 `getRenderEngineParam()` / `setAdjustOption` 分支（sparse-switch 目标偏移未逐一核对到分支体，此处只断言“无专属参数类、无专属像素分支”） | B：只有 type 号，无 Java 像素数学；与 A4 的 RS 模糊无关（A4 的调用方只有 AI 构图与预览） |
| 晕影（暗角） | 12293 DARKCORNER | `filters/al`（`l=12293`，`G()=13`）；`presets/q` 映射 `1 - v/100`（B3 表）；`presets/y` switch key `0x3005` | B：只传 float |
| 褪色 | 32816 COLORFADING | `ColorFadingParam{strengthValue I}`（`scratch/scan5.py`）；`presets/y` 分支：`strengthValue = (int) progress` → `setEffectProp(32816, param)`（`preset-sharp.txt:250-284`，`setEffectProp` 的 type 取 switch key 本身） | B：只传 int |
| 去雾（附带核查） | 32806 DEHAZE | `DehazeParam{dehazeValue I}`；`presets/y` 分支：`dehazeValue = (int)(progress * 0.75f)`（`const 1061158912 = 0.75f`）→ `setEffectProp(32806, param)`（`preset-sharp.txt:286-326`） | B：只传 int |
| 白平衡（附带核查） | 12291 WHITEBALANCE | `WhiteBalanceParam{temperatureValue, tintValue}`；`presets/y` 分支：`tintValue = (int) progress` → `setEffectProp(12291, param)`（`preset-sharp.txt:210-248`） | B：只传 int |
| 修复/去污（附带核查） | 33537 HEALING | `filters/ab` 的 Java 部分只有 A5 的对齐裁剪与 mask 制备；像素修复在 `GalleryOffRender.repairByMask(ImageRepairData)`（`scratch/dump3.txt:145-207`） | B（效果侧）；A5（预处理侧） |
| 曲线/直方图 | — | `ImageProcessRenderEngine.nativeGetHistogram(Bitmap, int[])` 为 `public static native` 声明（`java-sharp-decompile.txt:1319`）；Java 侧无直方图循环；`strings` 中 `histogram` 命中皆为详情页直方图 View 的资源名 | B（native）：直方图计算不在 Java |

### B5. filters/aa（ImageFilterRS）——RenderScript 卷积是死代码

- `classes5.dex`，`filters/aa`（ImageFilterRS，父类 `filters/k`）：字段有 `ScriptIntrinsicConvolve3x3 t`、`Allocation r/s`、`RenderScript u`；`a(Bitmap,F,Z)` 的流程是 `a(Bitmap)` 建 Allocation → `a(Resources,F,Z)`（**空方法，`return-void`**）→ `J()`（空方法）→ `a(Bitmap,Z)` 把 `Allocation s` 写回 Bitmap（`scratch/dump2.txt:3-155`）
- 三条死代码证据（全 dex 核查）：① **无任何类继承 `aa`**（`scratch/classes.txt`，`super=…/filters/aa` 仅其自身）；② 全 dex **无 `new-instance filters/aa`**（`scratch/xref2.txt` 的 31 处引用全是 `aa` 内部字段/方法自引用 + `photoeditormodule/m.a(Activity)` 注册 `WeakReference`）；③ `ScriptIntrinsicConvolve3x3` 全 dex 仅 1 处引用——`aa.L()` 里的 `destroy()`，**`setCoefficients` 0 次**，`t` 从未被 `create`/赋值
- 结论：RS 3×3 卷积管线只有骨架，无核、无实例化、无调用。**不计入 A 类**；若后续在别的 dex/版本找到子类或 `setCoefficients` 调用，需重判

### B6. 其他只传参 / 只路由（已核查，不展开）

- `filters/an`（ImageFilterXYAdjust，`l=32792`）与 `filters/at`（Virtual/光效，`l=12306`）：`a(Bitmap,F,Z)` 分别走 `presets/s` 路由与“仅缩小+转 ARGB_8888”（`scratch/dump3.txt:989-1129`）；光效参数是 `VirtualParameter`（`presets/q.a(at)` 内含角度归一化 `±360°` 换算，纯参数数学）→ `setEffectProp`
- `filters/ai`（Sticker）、`am`（Word）：只转发给 `word/j`、`word/r` 的 `a(Bitmap,Z,Z)`（贴纸/文字合成，Canvas 绘制）；`filters/s`（Frame）转发给 `FrameModuleManager.apply/drawCanvas`；`filters/y`（Painter）转发给 `imageshow/e`
- `filters/af/y`（`1112014848 = 50.0f` 常量）、`filters/z`（`8`）、`filters/e`（`10`）等构造器常量皆为范围/默认值设定，非像素公式
- `beautymakeup/c` 的 GLSL：顶点 shader 为标准 `uMVPMatrix * position`，片元 shader 只有 `gl_FragColor = texture2D(inputImageTexture, textureCoordinate)`（直通，无颜色数学；`scratch/dump2.txt:11815-11935`）；`beautymakeup/g` 只有 `glCreateShader/glShaderSource/glCompileShader` 加载器（`dump2.txt:14030-14137`）；`beautymakeup/c` 构造器里的两个 `float[]` 常量是四边形顶点/UV 坐标（`fill-array-data` 解码：`[-1,-1, 1,-1, -1,1, 1,1]` 与 `[0,0, 1,0, 0,1, 1,1]`），不是卷积核/颜色矩阵
- `h/b`（GLImageDisplay）：EGL 显示线程，`textureToBitmap` 经 `glReadPixels` + `copyPixelsFromBuffer` 读回，属显示管线，非滤镜
- `imageprocess/Utils.dumpFboToBitmap`：`createBitmap` + `copyPixelsFromBuffer`（FBO 读回），无公式；`scaleBitmap` 只是 `createBitmap(Bitmap,…,Matrix)` 缩放
- `PorterDuffColorFilter`（54 处）与 `setColorFilter`（19 处）：全部在 `word/*`（文字/贴纸着色）与图标着色，不在照片滤镜路径；`ColorMatrix` / `ColorMatrixColorFilter` 在 2690 个 vivo 作用域类的方法体扫描中**零调用**（全 dex 字符串表仅 `classes.dex` 有类型名各 1 次，未见 photoeditor 调用）；`GPUImage` **零命中**；`setPixels` **零命中**；`float[]` 矩阵常量：除上述顶点/UV 外无任何颜色/卷积矩阵（`fill-array-data` 仅见于 `beautymakeup/c` 的两组坐标数组）

### B7. 范围外说明（GLSL 真有像素数学，但不在相册编辑器）

- `classes6.dex` 的 GLSL（`lutMapping` LUT 映射、`blendMultiply/Overlay/SoftLight/Screen/ColorDodge` 等混合模式、YUV→RGB 矩阵 `mat3(1.0,1.0,1.0, 0.0,-0.344,1.770, 1.403,-0.714,0.0)`、Dolby Vision/HDR tone mapping）归属类为 `com.vivo.videoeditorsdk.render.*`（`BlendRender`、`BlurEffect$BlurRenderProgram`、`GLSLCodeBuilder`、`YUVRender`、`HDRVideoRender` 等，`scratch/scan11.py` 输出）；`classes.dex` 的 `uTextureSampler0-15` 多纹理 shader 归属 `com/android/gallery3d/c/k`；`classes7.dex` 的归属 `com.vivo.vivovideoplay.VideoSurfaceView`。三者皆为**视频编辑/播放 SDK 与 gallery3d 基类**，不在本次 `photoeditormodule / imageprocess / gallery` 任务范围内，**不计入**本报告的 A/B 清单；若后续任务扩到视频管线，这些 GLSL 是首要复现对象

---

## 附：FilterType type 号表（实测静态初值，`com.vivo.imageprocess.FilterType`，classes4.dex）

完整表见 `scratch/filtertypes.txt`；与本报告相关的：

| 常量 | 值（十进制 / 十六进制） |
|---|---|
| FILTER_TYPE_HIGHLIGHT | 12288 / 0x3000 |
| FILTER_TYPE_SHADOW | 12289 / 0x3001 |
| FILTER_TYPE_CURVE | 12290 / 0x3002 |
| FILTER_TYPE_WHITEBALANCE | 12291 / 0x3003 |
| FILTER_TYPE_SHARPEN | 12292 / 0x3004 |
| FILTER_TYPE_DARKCORNER | 12293 / 0x3005 |
| FILTER_TYPE_BRIGHTNESS | 12294 / 0x3006 |
| FILTER_TYPE_CONTRAST | 12295 / 0x3007 |
| FILTER_TYPE_SATURATION | 12296 / 0x3008 |
| FILTER_TYPE_NATURALSATURATION | 12297 / 0x3009 |
| FILTER_TYPE_AMBIANCE | 12304 / 0x3010 |
| FILTER_TYPE_TONALCONTRAST | 12305 / 0x3011 |
| FILTER_TYPE_DETAILS | 12308 / 0x3014 |
| FILTER_TYPE_BEAUTY | 12310 / 0x3016 |
| FILTER_TYPE_ADJUST | 12544 / 0x3100 |
| FILTER_TYPE_ADJUSTUNION | 12544 / 0x3100（api 侧同名） |
| FILTER_TYPE_BLUR | 24576 / 0x6000 |
| FILTER_TYPE_EXPOSURE | 32805 / 0x8025 |
| FILTER_TYPE_DEHAZE | 32806 / 0x8026 |
| FILTER_TYPE_DENOISE | 32821 / 0x8015 |
| FILTER_TYPE_COLORFADING | 32816 / 0x8030 |
| FILTER_TYPE_STARLIGHT | 32823 / 0x8017 |
| FILTER_TYPE_COLOR_BALANCE | 32790 / 0x8006 |
| FILTER_TYPE_HUE_SATURATION | 32789 / 0x8005 |
| FILTER_TYPE_COLOR_TONE | 34049 / 0x8501 |
| FILTER_TYPE_X_Y_ADJUST | 32792 / 0x8018 |
| FILTER_TYPE_IN_LIGHTEFFECT | 32851 / 0x8033 |
| FILTER_TYPE_HEALING | 33537 / 0x8301 |
| FILTER_TYPE_LOOKUP | 12287 / 0x2FFF（`imageprocess/FilterType`；api 侧 `FILTER_TYPE_LOOKUP`=255，两枚举定义不同） |

注意：`imageprocess/FilterType` 与 `imageprocess_api/filter/FilterType` 是两套并存枚举，个别常量值不同（如 LOOKUP 12287 vs 255、GALLERY_GREENS 776 vs 775）；native `setEffectProp` 的 type 以 `imageprocess/FilterType` 的值为准（与 `filters/*` 构造器里的 `l` 常量一致，如 `ae: 12292`）。

## 未核查 / 待 03 号表

- `presets/y` 的 `sparse-switch`（key `3003 3005 3014 8015 8016 8026 8030 8501`）中，`0x8015`（去噪）与 `0x8016` 各自落入哪个分支体未逐一核对目标偏移——只确认无专属参数类、无像素分支；不影响 B 类定性
- `filters/ag/ak/m/n/d/l/r/v` 的 `l`（type 号）未在构造器以常量写出，未逐一追踪其赋值点；它们同样继承 `k.a()` 纯路由，定性不受影响
- `word/j`、`word/r`（贴纸/文字）、`frame/FrameModuleManager`、`imageshow/e`（Painter）内部的 Canvas 绘制细节未展开——它们是覆盖层合成，不属于颜色调节数学
- `beauty/util/d` 的 VAS 实现中除 NV21 转换外的 `a(Bitmap,[[I,[[I,Z)` 与 `a(Bitmap)ProcessParam` 只确认了入口与服务调用，未逐行解码参数打包
- 参数类字段全表：引用 03 号任务表 `all-algorithms/work/03-processparameter.txt`（既有 `param-types.txt` 为 `ProcessParameter` 子类的方法体表；`BeautyParam/DetailsParam/AdjustParam/WhiteBalanceParam/ColorFadingParam/DehazeParam/SoftFocusParam/LenBlurParam` 字段已用 `scratch/scan5.py` 核对）
