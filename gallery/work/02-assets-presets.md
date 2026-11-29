# 02 — vivo 相册 APK：assets / 预设资产调查

- **目标 APK**：`___8.8.2.6_com.vivo.gallery_8080206_11_19yo.apk`（原包 87 MB，`~/workspace/user/files/`，共 8,429 个条目）
- **已解包目录**：`~/workspace/rea-vivo-sharpness/apk/gallery/`；assets 在其 `assets/` 子目录
- **调查日期**：2026-11-29；**范围**：只挖 assets / res / resources.arsc 里的编辑相关资产与预设值，**未做 DEX 反编译**（另有任务负责）。
- **方法**：直接读 JSON / PNG / 二进制文件头；`resources.arsc`（14,702,792 B）按 UTF-8 字节串检索中文词（该文件字符串池为 UTF-8 编码，UTF-16LE 检索为 0 命中）；LUT 用 Pillow 读像素采样；`_encrypt` 文件验 magic 与哈希。没有的明说，不推测数值。

## 0. 关键结论（先读这节）

1. **唯一带调节数值的预设文件就是 `assets/search/photoeditoradjustparams.json`**（version `20200213`，21 个滤镜，每滤镜固定 14 个调节分量）。同目录另有 `photoeditoradjustparams_ex.json`（同 version，94,876 B vs 主文件 94,869 B），20 个滤镜与主文件逐字节等价，**仅 `human1` 不同**（见 §2.5）。
2. **锐化（`FILTER_TYPE_SHARPEN`，type_id 12292）在预设里的取值只有 0 / 2 / 20 / 30 四档**：food1=20、common1=2、indoor2=20、transport1=30、word1=30、electronic1=30，其余 15 个滤镜均为 0。**assets 里没有任何锐化/结构/清晰度的强度曲线表、核表或映射表**（见 §3.5）。
3. **滤镜 LUT 是 PNG 图片，不是 `.cube` 数值表**：全包无 `.cube` / `.3dl` 文件；`collage_editor_filters/` 55 个滤镜的 LUT 是 64×64 RGB PNG（明文版）+ 同名 `_encrypt` 加密版；`effectGeneralConfig.json` 里唯一的数值 uniform 是 `intensity = 1.0`（全部 55 个滤镜相同，无强度曲线）。
4. **`assets/beauty/nti_beauty_lut.dat`（58,956 B）是唯一以 `.dat` 存在的 LUT 形文件**，无文件头、无 ASCII、无明文数值表；大小恰好等于 `3 × 17³ × 4 = 58,956`，但按 float32 解读前 16 个值为非规格化数/垃圾值，**不能从 assets 层面认定其结构**，需 native 侧确认。
5. **`stylize/`（20 个艺术特效）的 `effectGeneralConfig.json` 里确有少量数值 uniform**（intensity / value / iTime / sides / distanceX/Y 等，见 §3.4），但全是叠加特效的几何/强度参数，**与照片调节滑杆（亮度/锐化等）无关**。
6. **res/ 里没有 `res/values/*.xml`**（无解码后的字符串 XML）；调节项中文名只存在于 `resources.arsc` 字符串池中。找到独立字符串的有：亮度、对比度、饱和度、自然饱和度、色温、色调、高光、阴影、曝光、暗角、曲线、白平衡、色相、肤色、褪色、锐度、去雾；**未找到**：黑点、白点、噪点、晕影、结构、锐化、颗粒（见 §4）。其中高光/阴影/曝光/去雾/清晰度在 arsc 里只出现在功能描述句中，未证实对应调节滑杆。
7. **原 APK 里没有任何 `lib/*.so`**（`unzip -l` 检索 `lib/` 命中 0），与此前结论一致：真正的调节/锐化算法不在此包内。

## 1. assets/ 与编辑有关的目录和文件清单

assets/ 全量：1,545 个文件。只列与照片编辑/滤镜/美颜/拼图相关的目录；地图（`cfg/`）、OCR、隐私、音乐、视频等与编辑无关的目录只在总表里出现，不展开。

| 路径 | 类型 | 文件数 | 大小 |
|---|---|---:|---:|
| `FrameEditors/` | 目录 | 20 | 1.48 MB |
| `FrameThumbnails/` | 目录 | 10 | 213.0 KB |
| `HideRes.xml` | 文件 | 1 | 378 B |
| `Icon_bus_station.png` | 文件 | 1 | 1.2 KB |
| `Icon_end.png` | 文件 | 1 | 2.1 KB |
| `Icon_line_node.png` | 文件 | 1 | 651 B |
| `Icon_mark1.png` | 文件 | 1 | 1.0 KB |
| `Icon_mark10.png` | 文件 | 1 | 1.1 KB |
| `Icon_mark2.png` | 文件 | 1 | 1.1 KB |
| `Icon_mark3.png` | 文件 | 1 | 1.1 KB |
| `Icon_mark4.png` | 文件 | 1 | 1.1 KB |
| `Icon_mark5.png` | 文件 | 1 | 1.1 KB |
| `Icon_mark6.png` | 文件 | 1 | 1.2 KB |
| `Icon_mark7.png` | 文件 | 1 | 1.1 KB |
| `Icon_mark8.png` | 文件 | 1 | 1.2 KB |
| `Icon_mark9.png` | 文件 | 1 | 1.1 KB |
| `Icon_road_blue_arrow.png` | 文件 | 1 | 423 B |
| `Icon_road_green_arrow.png` | 文件 | 1 | 449 B |
| `Icon_road_nofocus.png` | 文件 | 1 | 112 B |
| `Icon_road_red_arrow.png` | 文件 | 1 | 441 B |
| `Icon_road_yellow_arrow.png` | 文件 | 1 | 434 B |
| `Icon_start.png` | 文件 | 1 | 1.9 KB |
| `Icon_subway_station.png` | 文件 | 1 | 730 B |
| `Icon_walk_route.png` | 文件 | 1 | 1.4 KB |
| `SDK_Default_Icon_Car.png` | 文件 | 1 | 5.4 KB |
| `SDK_Default_Icon_End.png` | 文件 | 1 | 4.0 KB |
| `SDK_Default_Icon_Passenger.png` | 文件 | 1 | 706 B |
| `SDK_Default_Icon_Start.png` | 文件 | 1 | 3.8 KB |
| `SDK_Default_Route_Texture_Bule_Arrow.png` | 文件 | 1 | 888 B |
| `SDK_Default_Traffic_Texture_Congestion.png` | 文件 | 1 | 927 B |
| `SDK_Default_Traffic_Texture_SevereCongestion.png` | 文件 | 1 | 962 B |
| `SDK_Default_Traffic_Texture_Slow.png` | 文件 | 1 | 865 B |
| `SDK_Default_Traffic_Texture_Smooth.png` | 文件 | 1 | 980 B |
| `VCK.txt` | 文件 | 1 | 68 B |
| `adjustedge/` | 目录 | 7 | 61.6 KB |
| `artfilter/` | 目录 | 1 | 920 B |
| `beauty/` | 目录 | 1 | 57.6 KB |
| `bubble/` | 目录 | 5 | 11.0 KB |
| `cfg/` | 目录 | 20 | 4.03 MB |
| `cloud/` | 目录 | 2 | 1.9 KB |
| `collage/` | 目录 | 223 | 1.64 MB |
| `collage_editor_filters/` | 目录 | 195 | 1.48 MB |
| `com.vivo.gallery/` | 目录 | 207 | 758.5 KB |
| `common/` | 目录 | 3 | 13.5 KB |
| `date.txt` | 文件 | 1 | 697 B |
| `dreamway_bottom_lottie_camera.json` | 文件 | 1 | 7.6 KB |
| `dreamway_bottom_lottie_camera_night.json` | 文件 | 1 | 11.1 KB |
| `dreamway_bottom_lottie_folder.json` | 文件 | 1 | 8.7 KB |
| `dreamway_bottom_lottie_folder_night.json` | 文件 | 1 | 13.0 KB |
| `dreamway_bottom_lottie_recommend.json` | 文件 | 1 | 7.1 KB |
| `dreamway_bottom_lottie_recommend_night.json` | 文件 | 1 | 9.7 KB |
| `dreamway_bottom_lottie_search.json` | 文件 | 1 | 5.7 KB |
| `dreamway_bottom_lottie_search_night.json` | 文件 | 1 | 8.2 KB |
| `dreamway_checkbox_lottie_cancel.json` | 文件 | 1 | 106.8 KB |
| `dreamway_checkbox_lottie_cancel_2_part.json` | 文件 | 1 | 32.7 KB |
| `dreamway_checkbox_lottie_cancel_2_selected.json` | 文件 | 1 | 40.5 KB |
| `dreamway_checkbox_lottie_part_2_cancel.json` | 文件 | 1 | 33.6 KB |
| `dreamway_checkbox_lottie_part_2_selected.json` | 文件 | 1 | 37.9 KB |
| `dreamway_checkbox_lottie_selected.json` | 文件 | 1 | 106.9 KB |
| `dreamway_checkbox_lottie_selected_2_cancel.json` | 文件 | 1 | 41.5 KB |
| `dreamway_checkbox_lottie_selected_2_part.json` | 文件 | 1 | 37.9 KB |
| `editor_filters/` | 目录 | 53 | 10.22 MB |
| `filter_thumbnail/` | 目录 | 15 | 179.9 KB |
| `font.txt` | 文件 | 1 | 14.8 KB |
| `fonts/` | 目录 | 6 | 390.0 KB |
| `icon_scale.9.png` | 文件 | 1 | 193 B |
| `idcard/` | 目录 | 8 | 54.1 KB |
| `idl_license_ocr` | 文件 | 1 | 1.0 KB |
| `image_category_v2.5.json` | 文件 | 1 | 29.4 KB |
| `license/` | 目录 | 3 | 13.6 KB |
| `light_camera_mask/` | 目录 | 1 | 235.5 KB |
| `lightmask/` | 目录 | 7 | 109.4 KB |
| `lineDashTexture.png` | 文件 | 1 | 194 B |
| `livetext_finger_touchdown.json` | 文件 | 1 | 22.7 KB |
| `livetext_finger_touchdown_night_os4.json` | 文件 | 1 | 24.3 KB |
| `livetext_finger_touchdown_os4.json` | 文件 | 1 | 24.6 KB |
| `livetext_finger_touchup.json` | 文件 | 1 | 22.7 KB |
| `livetext_finger_touchup_night_os4.json` | 文件 | 1 | 24.3 KB |
| `livetext_finger_touchup_os4.json` | 文件 | 1 | 24.6 KB |
| `logo_h.png` | 文件 | 1 | 2.6 KB |
| `logo_l.png` | 文件 | 1 | 1.3 KB |
| `main_bottombtn_down.9.png` | 文件 | 1 | 511 B |
| `main_bottombtn_up.9.png` | 文件 | 1 | 576 B |
| `main_icon_zoomin.png` | 文件 | 1 | 161 B |
| `main_icon_zoomin_dis.png` | 文件 | 1 | 169 B |
| `main_icon_zoomout.png` | 文件 | 1 | 142 B |
| `main_icon_zoomout_dis.png` | 文件 | 1 | 142 B |
| `main_topbtn_down.9.png` | 文件 | 1 | 497 B |
| `main_topbtn_up.9.png` | 文件 | 1 | 528 B |
| `makeup/` | 目录 | 159 | 7.89 MB |
| `makeup_migrate/` | 目录 | 6 | 741.2 KB |
| `memory/` | 目录 | 3 | 1.28 MB |
| `model-small-bs16-classes9-20200729.vaim` | 文件 | 1 | 2.20 MB |
| `mosaic/` | 目录 | 2 | 2.12 MB |
| `music_footer_loading.json` | 文件 | 1 | 5.7 KB |
| `music_footer_loading_blue.json` | 文件 | 1 | 5.3 KB |
| `music_item_play_loading.json` | 文件 | 1 | 2.8 KB |
| `music_list_empty_blue_view.json` | 文件 | 1 | 7.0 KB |
| `music_list_empty_blue_view_night.json` | 文件 | 1 | 7.1 KB |
| `music_list_empty_view.json` | 文件 | 1 | 7.2 KB |
| `music_list_empty_view_night.json` | 文件 | 1 | 7.3 KB |
| `music_net_error_blue_view.json` | 文件 | 1 | 6.8 KB |
| `music_net_error_blue_view_night.json` | 文件 | 1 | 6.6 KB |
| `music_net_error_view.json` | 文件 | 1 | 6.5 KB |
| `music_net_error_view_night.json` | 文件 | 1 | 6.5 KB |
| `music_search_empty_blue_view.json` | 文件 | 1 | 6.9 KB |
| `music_search_empty_blue_view_night.json` | 文件 | 1 | 6.9 KB |
| `music_search_empty_view.json` | 文件 | 1 | 7.1 KB |
| `music_search_empty_view_night.json` | 文件 | 1 | 7.1 KB |
| `package_apk.inf` | 文件 | 1 | 2.3 KB |
| `painter/` | 目录 | 32 | 514.5 KB |
| `patternDate.txt` | 文件 | 1 | 2.5 KB |
| `patternPermutation` | 文件 | 1 | 1.9 KB |
| `pds/` | 目录 | 1 | 724 B |
| `pe_slide_gesture_lottie.json` | 文件 | 1 | 11.7 KB |
| `pe_xy_adjust_operation_lottie.json` | 文件 | 1 | 23.7 KB |
| `pe_xy_facedetecting_loading_lottie.json` | 文件 | 1 | 11.6 KB |
| `ppt/` | 目录 | 1 | 28.0 KB |
| `privacy/` | 目录 | 124 | 790.2 KB |
| `privacymosaic/` | 目录 | 2 | 5.38 MB |
| `recovery/` | 目录 | 117 | 4.85 MB |
| `rules.txt` | 文件 | 1 | 40.2 KB |
| `search/` | 目录 | 15 | 1.71 MB |
| `setting/` | 目录 | 14 | 43.8 KB |
| `share_cfg.json` | 文件 | 1 | 691 B |
| `smartcut/` | 目录 | 2 | 3.23 MB |
| `stylize/` | 目录 | 90 | 651.3 KB |
| `suitfilters/` | 目录 | 7 | 1.87 MB |
| `superdoc/` | 目录 | 1 | 8.0 KB |
| `video_bright_lottie.json` | 文件 | 1 | 14.1 KB |
| `video_category_v6.4.json` | 文件 | 1 | 5.3 KB |
| `video_voice_lottie.json` | 文件 | 1 | 5.8 KB |
| `wear_zoom_in.png` | 文件 | 1 | 1.8 KB |
| `wear_zoom_in_pressed.png` | 文件 | 1 | 1.8 KB |
| `wear_zoom_out_pressed.png` | 文件 | 1 | 1.7 KB |
| `wear_zoon_out.png` | 文件 | 1 | 1.7 KB |
| `zeiss_editors/` | 目录 | 57 | 368.5 KB |
| `zeiss_thumbnails/` | 目录 | 24 | 61.1 KB |

> 注：上表由 `os.walk` 实测；`editor_filters/` 11 MB、`makeup/` 8.2 MB、`cfg/`（地图）4.1 MB 是最大的三块。`search/` 1.8 MB 中 `keywords.json`（1,471,296 B）占大头，与编辑无关。

### 1.1 `assets/search/` —— 核心预设目录（15 个文件）

| 文件 | 大小 | 格式 | 内容（一句话） |
|---|---|---|---|
| `search/classifysort.json` | 935 B | JSON | 分类排序配置，与编辑无关。 |
| `search/filtertagconfig.json` | 2.1 KB | JSON | 滤镜标签配置（tag1/tag2 层级，见 §2.6）。 |
| `search/keywords.json` | 1.40 MB | JSON | 搜索关键词库（1.4 MB），与编辑无关。 |
| `search/photoeditoradjustparams.json` | 92.6 KB | JSON | **核心：21 个滤镜 × 14 调节分量的预设值（version 20200213），见 §2 全表。** |
| `search/photoeditoradjustparams_ex.json` | 92.7 KB | JSON | 同上文件的变体，仅 human1 不同（见 §2.5），其余 20 个滤镜相同。 |
| `search/photoeditorlabel.json` | 20.4 KB | JSON | 21 个滤镜按场景 tag1（food/scene/human…）分组及 tag2 中文名（水果/海鲜/树/大海…），见 §2.6。 |
| `search/showtagconfig.json` | 2.9 KB | JSON | 展示标签配置。 |
| `search/stopwords.json` | 11.0 KB | JSON | 搜索停用词。 |
| `search/suggestiontags.json` | 15.4 KB | JSON | 搜索建议标签。 |
| `search/synonym_key.json` | 462 B | JSON | 同义词 key。 |
| `search/synonyms.json` | 1.9 KB | JSON | 同义词表。 |
| `search/tag.json` | 36.8 KB | JSON | 图片标签库。 |
| `search/tag_editor.xml` | 14.2 KB | XML | 标签编辑器配置 XML。 |
| `search/tagcode.xml` | 15.8 KB | XML | 标签编码 XML。 |
| `search/times.json` | 4.2 KB | JSON | 时间相关配置。 |

### 1.2 `assets/artfilter/` —— 艺术滤镜特性开关（1 个文件）

- `artfilter/com.vivo.gallery.artfilter.json`（920 B，JSON，BOM 头）：`feature: "artfilter"`，列出 10 个 effect，各只有 `versions: [5.0]`，**无任何数值参数**：
  feast、milk、mystic、flora、moonlight、pencildream、washpainting、goldenfall、classicoil、gray。
  （feast、milk、mystic、flora、moonlight、pencildream、washpainting、goldenfall、classicoil、gray）

### 1.3 `assets/adjustedge/` —— 边缘形状遮罩（7 个 PNG）

| 文件 | 大小 | 尺寸 | 内容 |
|---|---|---|---|
| `adjustedge/circle.png` | 9.6 KB | 312×312 RGBA | circle 形镂空/边缘遮罩（无数值参数） |
| `adjustedge/love.png` | 10.7 KB | 336×308 RGBA | love 形镂空/边缘遮罩（无数值参数） |
| `adjustedge/moon.png` | 10.0 KB | 304×304 RGBA | moon 形镂空/边缘遮罩（无数值参数） |
| `adjustedge/prismatic.png` | 6.7 KB | 332×332 RGBA | prismatic 形镂空/边缘遮罩（无数值参数） |
| `adjustedge/rect.png` | 4.4 KB | 304×304 RGBA | rect 形镂空/边缘遮罩（无数值参数） |
| `adjustedge/star.png` | 10.6 KB | 320×304 RGBA | star 形镂空/边缘遮罩（无数值参数） |
| `adjustedge/tri.png` | 9.6 KB | 332×308 RGBA | tri 形镂空/边缘遮罩（无数值参数） |

### 1.4 `assets/beauty/` —— 美颜 LUT（1 个文件）

- `beauty/nti_beauty_lut.dat`（57.6 KB，二进制，无扩展名含义外的格式标识）：美颜 LUT 数据文件，**无文件头、无 ASCII 字符串、无明文数值表**。结构分析见 §3.3。

### 1.5 `assets/collage_editor_filters/` —— 拼图/编辑滤镜 LUT 包（55 个滤镜，195 个文件，1.9 MB）

每个子目录 = 一个滤镜；每个目录必含 `effectGeneralConfig.json`（见 §3.2），其余为 LUT / shader 文件。55 个滤镜名：

`film_1970`、`film_bwfilter`、`film_clear`、`film_dense_fog`、`film_enthusiastic`、`film_fall`、`film_fashion`、`film_flourishing`、`film_jerusalem`、`film_movie`、`film_warm`、`food_baked`、`food_delicious`、`food_fresh`、`food_freshhoney`、`food_mellow`、`food_refreshing`、`food_scent`、`food_tasty`、`food_yummy`、`human_champagne`、`human_delicate`、`human_fair`、`human_jelly`、`human_makeup`、`human_milk`、`human_natural`、`human_portrait`、`human_rosy`、`human_softgray`、`human_sweet`、`japan_clear`、`japan_cool`、`japan_earlycold`、`japan_elegant`、`japan_grapefruit`、`japan_lightelegant`、`japan_mint`、`japan_quiet`、`japan_refreshing`、`japan_summer`、`night_black_gold`、`night_blue_ice`、`night_cyberpunk`、`night_green_orange`、`style_blackwhite`、`style_blues`、`style_british`、`style_chaplin`、`style_leica`、`style_lomo`、`style_macaroon`、`style_sketch`、`style_time`、`style_vintage`。

按系列分组：film×11（1970、bwfilter、clear、dense_fog、enthusiastic、fall、fashion、flourishing、jerusalem、movie、warm）、food×8（baked、delicious、fresh、freshhoney、mellow、refreshing、scent、tasty、yummy）、human×10（champagne、delicate、fair、jelly、makeup、milk、natural、portrait、rosy、softgray、sweet）、japan×10（clear、cool、earlycold、elegant、grapefruit、lightelegant、mint、quiet、refreshing、summer）、night×4（black_gold、blue_ice、cyberpunk、green_orange）、style×12（blackwhite、blues、british、chaplin、leica、lomo、macaroon、sketch、time、vintage）。

### 1.6 `assets/editor_filters/` —— 滤镜预览图（53 个文件，11 MB）

与 `collage_editor_filters/` 的 55 个滤镜**同名对应，共 53 个，缺 `food_refreshing` 与 `style_sketch`**（逐名比对实测）；其中 47 个为 512×512 预览图，另有 6 个 256×1 / 256×2 / 256×3 的条带状小 PNG（见 §3.2）。完整清单见 §3.2 表。

### 1.7 `assets/suitfilters/` —— 套系滤镜预览图（7 个无扩展名 PNG，1.9 MB）

| 文件 | 大小 | 尺寸 | 内容 |
|---|---|---|---|
| `suitfilters/film` | 286.9 KB | 512×512 RGB | 无扩展名的 PNG 预览图（文件头 `89 50 4E 47`），无数值参数 |
| `suitfilters/girl` | 274.3 KB | 512×512 RGBA | 无扩展名的 PNG 预览图（文件头 `89 50 4E 47`），无数值参数 |
| `suitfilters/groceries` | 207.8 KB | 512×512 RGB | 无扩展名的 PNG 预览图（文件头 `89 50 4E 47`），无数值参数 |
| `suitfilters/ins2` | 278.3 KB | 512×512 RGB | 无扩展名的 PNG 预览图（文件头 `89 50 4E 47`），无数值参数 |
| `suitfilters/nectarine2` | 281.0 KB | 512×512 RGB | 无扩展名的 PNG 预览图（文件头 `89 50 4E 47`），无数值参数 |
| `suitfilters/scheming` | 331.4 KB | 512×512 RGBA | 无扩展名的 PNG 预览图（文件头 `89 50 4E 47`），无数值参数 |
| `suitfilters/texture1` | 255.3 KB | 512×512 RGBA | 无扩展名的 PNG 预览图（文件头 `89 50 4E 47`），无数值参数 |

### 1.8 `assets/filter_thumbnail/` —— 滤镜分类缩略图（15 个 webp）

- `filter_thumbnail/bw.webp`（3.3 KB，288×400 webp）：分类缩略图，无数值参数。
- `filter_thumbnail/cate1.webp`（13.0 KB，288×400 webp）：分类缩略图，无数值参数。
- `filter_thumbnail/cate2.webp`（12.9 KB，288×400 webp）：分类缩略图，无数值参数。
- `filter_thumbnail/film1.webp`（11.8 KB，288×400 webp）：分类缩略图，无数值参数。
- `filter_thumbnail/film2.webp`（12.1 KB，288×400 webp）：分类缩略图，无数值参数。
- `filter_thumbnail/film3.webp`（9.3 KB，288×400 webp）：分类缩略图，无数值参数。
- `filter_thumbnail/japanese1.webp`（9.0 KB，288×400 webp）：分类缩略图，无数值参数。
- `filter_thumbnail/japanese2.webp`（10.5 KB，288×400 webp）：分类缩略图，无数值参数。
- `filter_thumbnail/japanese3.webp`（8.6 KB，288×400 webp）：分类缩略图，无数值参数。
- `filter_thumbnail/night.webp`（3.3 KB，288×400 webp）：分类缩略图，无数值参数。
- `filter_thumbnail/portrait1.webp`（19.6 KB，288×400 webp）：分类缩略图，无数值参数。
- `filter_thumbnail/portrait2.webp`（19.6 KB，288×400 webp）：分类缩略图，无数值参数。
- `filter_thumbnail/portrait3.webp`（19.7 KB，288×400 webp）：分类缩略图，无数值参数。
- `filter_thumbnail/scenery.webp`（23.9 KB，288×400 webp）：分类缩略图，无数值参数。
- `filter_thumbnail/style.webp`（3.3 KB，288×400 webp）：分类缩略图，无数值参数。
15 个：bw、cate1、cate2、film1、film2、film3、japanese1、japanese2、japanese3、night、portrait1、portrait2、portrait3、scenery、style。

### 1.9 `assets/stylize/` —— 艺术叠加特效（20 个目录，90 个文件，900 KB）

| 目录 | effectName | 文件 | 数值 uniform（见 §3.4） |
|---|---|---|---|
| `stylize/bw/` | BW | 7 个：border.png_encrypt, effectGeneralConfig.json, frag.sh_encrypt, frag2.sh_encrypt, frag3.sh_encrypt, lut1.png_encrypt, vertex.sh_encrypt | 见 §3.4 |
| `stylize/chromatism/` | RGB | 3 个：effectGeneralConfig.json, frag.sh_encrypt, vertex.sh_encrypt | 见 §3.4 |
| `stylize/disturb/` | 干扰 | 4 个：effectGeneralConfig.json, frag.sh_encrypt, noiseTexture.png_encrypt, vertex.sh_encrypt | 见 §3.4 |
| `stylize/filmone/` | 拍摄中I | 8 个：1.png_encrypt, 2.png_encrypt, 3.png_encrypt, effectGeneralConfig.json, frag.sh_encrypt, frag2.sh_encrypt, lut.png_encrypt, vertex.sh_encrypt | 见 §3.4 |
| `stylize/filmtwo/` | 拍摄中II | 14 个：battery.png_encrypt, border.png_encrypt, border1.png_encrypt, border2.png_encrypt, border3.png_encrypt, border4.png_encrypt, date.png_encrypt, effectGeneralConfig.json, frag.sh_encrypt, frag2.sh_encrypt, lut1.png_encrypt, mf.png_encrypt, time.png_encrypt, vertex.sh_encrypt | 见 §3.4 |
| `stylize/four/` | 4x4 | 3 个：effectGeneralConfig.json, frag.sh_encrypt, vertex.sh_encrypt | 见 §3.4 |
| `stylize/horizontal/` | scan_h | 3 个：effectGeneralConfig.json, frag.sh_encrypt, vertex.sh_encrypt | 见 §3.4 |
| `stylize/kaleidoscope/` | 万花筒 | 4 个：effectGeneralConfig.json, frag.sh_encrypt, frag2.sh_encrypt, vertex.sh_encrypt | 见 §3.4 |
| `stylize/mirror/` | mirror | 3 个：effectGeneralConfig.json, frag.sh_encrypt, vertex.sh_encrypt | 见 §3.4 |
| `stylize/nine/` | 9x9 | 3 个：effectGeneralConfig.json, frag.sh_encrypt, vertex.sh_encrypt | 见 §3.4 |
| `stylize/radial/` | radius_blur | 3 个：effectGeneralConfig.json, frag.sh_encrypt, vertex.sh_encrypt | 见 §3.4 |
| `stylize/soft/` | GLITCH | 4 个：effectGeneralConfig.json, frag.sh_encrypt, noiseTexture.png_encrypt, vertex.sh_encrypt | 见 §3.4 |
| `stylize/softchirp/` | noise | 6 个：effectGeneralConfig.json, frag.sh_encrypt, lut1.png_encrypt, particle2.png_encrypt, particle3.png_encrypt, vertex.sh_encrypt | 见 §3.4 |
| `stylize/softlight/` | light | 6 个：border.png_encrypt, effectGeneralConfig.json, frag.sh_encrypt, light.png_encrypt, lut1.png_encrypt, vertex.sh_encrypt | 见 §3.4 |
| `stylize/three/` | 3x3 | 3 个：effectGeneralConfig.json, frag.sh_encrypt, vertex.sh_encrypt | 见 §3.4 |
| `stylize/tv/` | 旧电视 | 4 个：effectGeneralConfig.json, frag.sh_encrypt, noiseTexture.png_encrypt, vertex.sh_encrypt | 见 §3.4 |
| `stylize/two/` | 2x2 | 3 个：effectGeneralConfig.json, frag.sh_encrypt, vertex.sh_encrypt | 见 §3.4 |
| `stylize/vertical/` | scan_v | 3 个：effectGeneralConfig.json, frag.sh_encrypt, vertex.sh_encrypt | 见 §3.4 |
| `stylize/vortex/` | 旋涡 | 3 个：effectGeneralConfig.json, frag.sh_encrypt, vertex.sh_encrypt | 见 §3.4 |
| `stylize/wave/` | wave | 3 个：effectGeneralConfig.json, frag.sh_encrypt, vertex.sh_encrypt | 见 §3.4 |

### 1.10 `assets/cfg/`、`assets/common/`、`assets/cloud/` —— 与编辑调节无直接数值关系

- `cfg/`（4.1 MB）：地图 SDK 配置（`cfg/a/*.sty`、`*.cfg`、`map.sdkrs` 等）——与照片编辑无关，只列存在性。
- `common/common_config.json`（662 B，version `20210207`）：相册推荐/清理阈值（`scoreValue: 600`、`minThreshold*` 等），与编辑调节无关。
- `common/common_app_name_update_config.json`（879 B，version `20221222`）：应用改名映射（智慧视觉→Jovi扫描、便签→笔记），与编辑无关。
- `common/common_switch_config.json`（12,267 B，version `202308280`）：30 个功能开关（switchCode 100000–100030），与编辑相关的开关名有：`100002 去除阴影`、`100003 一键换妆`、`100004 AI抠图`、`100005 旧照上色`、`100006 夜景人像`、`100009 去摩尔纹`、`100010 美体`、`100011 商汤虚化`、`100019 效果大师`（唯一 `isSwitchAllOpen: true` 的编辑类开关）、`100020 效果建议魔法天空`、`100025 边框-定制`（`isSwitchAllOpen: true`）；**开关只有开/关与机型白名单，无强度数值**。其余为修复/视频编辑/合影/LivePhoto/蔡司水印等。
- `cloud/com.vivo.gallery.cloudcommon.xml`（1,559 B）：云同步分辨率/码率上限（`original_kbps_max: 43000` 等）+ RSA 公钥；`cloud/com.vivo.gallery.cloudcondition.xml`（386 B）：同步温度/电量/进程条件——均与编辑调节无关。
- `com.vivo.gallery/`（1.3 MB）：`*.xml` 配置（cameraextra、classify、copylist、export、grouplist、mediaanalytics、sdklist 等）+ `vivo/cnname.xml`——无调节数值表。

### 1.11 其余编辑周边资产（只列存在性，无调节数值表）

- `makeup/`（8.2 MB，159 个文件）：`M_SenseME_Face_Extra_Advanced_Template_1.14.0.model`（3,604,752 B，SenseME 人脸模型）+ makeup_blush / eye / eyeliner / highlight / lip / brow / eyelash 各系列 `.webp` 贴图与 `.zip`——妆容贴图，无调节数值表。
- `makeup_migrate/`（752 KB）：妆容迁移相关。
- `mosaic/`（2.2 MB，2 个文件）：`pe_mosaic_bling.webp`、`pe_mosaic_love.webp`——马赛克贴图。
- `painter/`（588 KB，32 个文件）：`pe_painter_cupid_*.png`、`love_candy_*.png` 等涂鸦贴图。
- `lightmask/`（132 KB，7 个文件）、`light_camera_mask/`（236 KB，1 个文件）：光效遮罩。
- `zeiss_editors/`（504 KB）+ `zeiss_thumbnails/`（112 KB）：蔡司水印边框（`*.txt` 配置 + `.png/.webp` 图），水印文字/Logo，无调节数值。
- `collage/`（2.3 MB）：拼图模板 `.txt` + `.webp/.png`，无调节数值。
- `setting/`（84 KB）、`memory/`（1.3 MB）、`smartcut/`（3.3 MB）、`recovery/`（5.2 MB）、`privacymosaic/`（5.4 MB）：抠图/修复/隐私马赛克模型与资源——本任务未展开，因其中无明文预设 JSON；如需数值表，需另查模型文件（不在 assets 明文资产之列）。

## 2. `photoeditoradjustparams.json` 全文解析

- 文件：`assets/search/photoeditoradjustparams.json`（92.6 KB，SHA-256 `495e0bc8e56e3fc3f633a49d2da41bd66069a91cde0b605bfe2b3470b4ac250b`）
- `version`：`"20200213"`（字符串，非数字）。
- `filter_array`：21 个滤镜；**每个滤镜的 `filter_value` 固定 14 项，顺序与 type 名在 21 个滤镜中完全一致**（见 §2.1 表头顺序）。
- 每个分量两种形态：12 个标量分量只有 `type_value`（整数）；2 个复合分量（`FILTER_TYPE_HUE_SATURATION`、`FILTER_TYPE_COLOR_BALANCE`）只有 `values[]` 子数组，无 `type_value`。

### 2.1 type_id 对照表（21 个滤镜共用，逐文件实测一致）

| type_name | type_id | 中文对应（按 §4 arsc 字符串 + 常规含义，不推测算法） |
|---|---|---|
| `FILTER_TYPE_EXPOSURE` | 32805 | 曝光 |
| `FILTER_TYPE_NATURALSATURATION` | 12297 | 自然饱和度 |
| `FILTER_TYPE_SATURATION` | 12296 | 饱和度 |
| `FILTER_TYPE_BRIGHTNESS` | 12294 | 亮度 |
| `FILTER_TYPE_CONTRAST` | 12295 | 对比度 |
| `FILTER_TYPE_HIGHLIGHT` | 12288 | 高光 |
| `FILTER_TYPE_COLORTEMPERATURE` | -100 | 色温 |
| `FILTER_TYPE_SHADOW` | 12289 | 阴影 |
| `FILTER_TYPE_DARKCORNER` | 12293 | 暗角 |
| `FILTER_TYPE_COLOR_TONE` | 34049 | 色调 |
| `FILTER_TYPE_COLORFADING` | 32816 | 褪色 |
| `FILTER_TYPE_SHARPEN` | 12292 | 锐化(SHARPEN) |
| `FILTER_TYPE_HUE_SATURATION` | 32789 | 分色相/饱和度（9 色相 × 3 值） |
| `FILTER_TYPE_COLOR_BALANCE` | 32790 | 色彩平衡（低/中/高 × 3 值） |

> 注意：`FILTER_TYPE_COLORTEMPERATURE` 的 type_id 是 **`-100`**，是 14 个 type_id 中唯一的负数/异常值（其余均为 12288–34049 之间的正数）；其含义（是否为占位/哨兵值）需 DEX/native 侧确认，此处只记录实测值。
> 另注意：预设里**没有**黑点/白点、去雾、清晰度/结构、噪点、晕影、颗粒、曲线对应的 type——14 个分量中与之最接近的只有 `FILTER_TYPE_SHARPEN`（锐化）和 `FILTER_TYPE_DARKCORNER`（暗角）。

### 2.2 标量分量全表（21 滤镜 × 12 项，整数值，直接抄自 JSON）

| 滤镜 | 曝光<br>32805 | 自然饱和<br>12297 | 饱和度<br>12296 | 亮度<br>12294 | 对比度<br>12295 | 高光<br>12288 | 色温<br>-100 | 阴影<br>12289 | 暗角<br>12293 | 色调<br>34049 | 褪色<br>32816 | 锐化<br>12292 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| food1 | 10 | 0 | 10 | 0 | 0 | -20 | 2 | 0 | 0 | 0 | 0 | 20 |
| food2 | 0 | 0 | 24 | 30 | 10 | 0 | 6 | 35 | 0 | 10 | 0 | 0 |
| scene1 | 25 | 0 | 10 | 0 | 20 | 0 | 0 | 10 | 0 | 0 | 0 | 0 |
| scene2 | 0 | 0 | 35 | 40 | 0 | 0 | 0 | -18 | 0 | 5 | 0 | 0 |
| scene3 | 0 | 0 | 13 | 15 | -22 | 0 | 6 | -13 | 0 | 0 | 0 | 0 |
| scene4 | 0 | 0 | 10 | 15 | 21 | 0 | 6 | -8 | 0 | 0 | 0 | 0 |
| common1 | 8 | 18 | 0 | 15 | 11 | -19 | 0 | 0 | 0 | 0 | 0 | 2 |
| street1 | 12 | 0 | 0 | 25 | 6 | 0 | 5 | -5 | 0 | 0 | 0 | 0 |
| building1 | 0 | -26 | 10 | 12 | 26 | 17 | -12 | 0 | 0 | 0 | 0 | 0 |
| human1 | 5 | 5 | 5 | 15 | 0 | 0 | -4 | 0 | 0 | 0 | 0 | 0 |
| human2 | 18 | 0 | 0 | 51 | -47 | 20 | 0 | -24 | 0 | 0 | 0 | 0 |
| animal1 | 18 | 0 | 33 | 32 | -22 | 25 | 0 | 38 | 0 | 4 | 0 | 0 |
| pet1 | 18 | 0 | 33 | 32 | -22 | 25 | 0 | 38 | 0 | 4 | 0 | 0 |
| fun1 | 0 | 0 | 20 | 34 | 10 | 0 | -18 | -30 | 0 | 0 | 0 | 0 |
| sport1 | 20 | 0 | -30 | 0 | 18 | 8 | 0 | -10 | 30 | 0 | 0 | 0 |
| indoor1 | 0 | 0 | 0 | 42 | 0 | 0 | 12 | 0 | 0 | 0 | 0 | 0 |
| indoor2 | -5 | 0 | 5 | 10 | 0 | 0 | 0 | 0 | 0 | 6 | 0 | 20 |
| clothes1 | 3 | 20 | 0 | 15 | 11 | -19 | 0 | 0 | 0 | 0 | 0 | 0 |
| transport1 | 3 | 20 | 0 | 15 | 11 | -19 | 0 | 0 | 0 | 0 | 0 | 30 |
| word1 | 3 | 20 | 0 | 15 | 11 | -19 | 0 | 0 | 0 | 0 | 0 | 30 |
| electronic1 | 3 | 18 | 0 | 15 | 11 | -19 | -12 | 0 | 0 | 0 | 0 | 30 |

**逐行要点（只陈述表中事实）：**
- 锐化非零仅 6 个滤镜：food1=20、common1=2、indoor2=20、transport1=30、word1=30、electronic1=30；其余 15 个为 0。最大值 30（transport1/word1/electronic1），最小非零值 2（common1）。
- 曝光最高 scene1=25、sport1=20；最低 indoor2=-5。亮度最高 human2=51；对比度最低 human2=-47、最高 building1=26。饱和度最低 sport1=-30、最高 scene2=35。
- 色温非零：food1=2、food2=6、scene3=6、scene4=6、street1=5、building1=-12、human1=-4、fun1=-18、indoor1=12、electronic1=-12；其余 11 个为 0。
- 暗角（DARKCORNER）21 个滤镜中**仅 sport1=30，其余全部为 0**；褪色（COLORFADING）**21 个滤镜全部为 0**。
- animal1 与 pet1 的 12 个标量值**完全相同**（18/0/33/32/-22/25/0/38/0/4/0/0），且 HUE 与 COLOR_BALANCE 子表也逐项相同（见 §2.3/§2.4）；clothes1、transport1、word1 的标量值高度重合（曝光 3、自然饱和 20、亮度 15、对比度 11、高光 -19），仅锐化不同（clothes1=0、transport1=30、word1=30）；common1 与之接近但曝光为 8、自然饱和为 18、锐化为 2；electronic1 与 clothes1 相比自然饱和为 18、色温为 -12、锐化为 30。

### 2.3 分色相/饱和度全表（`FILTER_TYPE_HUE_SATURATION`，type_id 32789）

每滤镜 9 个子项（subtype_id 0–8），每子项 3 个值（subtype_value1/2/3）。**下表为全部 21×9=189 行，无省略**（全 0 的行也列出，以证明“该滤镜该色相无调整”）。

| 滤镜 | 色相 subtype（id） | value1 | value2 | value3 |
|---|---|---:|---:|---:|
| food1 | HUE_TYPE_RED（0） | -6 | 0 | -10 |
| food1 | HUE_TYPE_ORANGE（1） | 0 | 0 | 0 |
| food1 | HUE_TYPE_YELLOW（2） | 0 | 0 | 0 |
| food1 | HUE_TYPE_GREEN（3） | -38 | 0 | 0 |
| food1 | HUE_TYPE_CYAN（4） | 0 | 0 | 0 |
| food1 | HUE_TYPE_BLUE（5） | 0 | 0 | 0 |
| food1 | HUE_TYPE_PURPLE（6） | 0 | 0 | 0 |
| food1 | HUE_TYPE_PINK（7） | 0 | 0 | 0 |
| food1 | HUE_TYPE_ALL（8） | 0 | 0 | 0 |
| food2 | HUE_TYPE_RED（0） | 0 | 0 | 0 |
| food2 | HUE_TYPE_ORANGE（1） | -10 | -28 | 0 |
| food2 | HUE_TYPE_YELLOW（2） | 0 | -30 | 0 |
| food2 | HUE_TYPE_GREEN（3） | -96 | 0 | 0 |
| food2 | HUE_TYPE_CYAN（4） | 0 | 0 | 0 |
| food2 | HUE_TYPE_BLUE（5） | 0 | 0 | 0 |
| food2 | HUE_TYPE_PURPLE（6） | 0 | 0 | 0 |
| food2 | HUE_TYPE_PINK（7） | 0 | 0 | 0 |
| food2 | HUE_TYPE_ALL（8） | 0 | 0 | 0 |
| scene1 | HUE_TYPE_RED（0） | 0 | -15 | 0 |
| scene1 | HUE_TYPE_ORANGE（1） | 0 | -36 | 10 |
| scene1 | HUE_TYPE_YELLOW（2） | 0 | 0 | 0 |
| scene1 | HUE_TYPE_GREEN（3） | 15 | 0 | 10 |
| scene1 | HUE_TYPE_CYAN（4） | 0 | 0 | 0 |
| scene1 | HUE_TYPE_BLUE（5） | -11 | 10 | 0 |
| scene1 | HUE_TYPE_PURPLE（6） | 0 | 0 | 0 |
| scene1 | HUE_TYPE_PINK（7） | 0 | 0 | 0 |
| scene1 | HUE_TYPE_ALL（8） | 0 | 0 | 0 |
| scene2 | HUE_TYPE_RED（0） | 0 | 0 | 0 |
| scene2 | HUE_TYPE_ORANGE（1） | 0 | 0 | 0 |
| scene2 | HUE_TYPE_YELLOW（2） | 0 | 0 | 20 |
| scene2 | HUE_TYPE_GREEN（3） | 0 | 0 | 0 |
| scene2 | HUE_TYPE_CYAN（4） | 0 | 0 | 0 |
| scene2 | HUE_TYPE_BLUE（5） | -15 | 10 | 0 |
| scene2 | HUE_TYPE_PURPLE（6） | 0 | 0 | 0 |
| scene2 | HUE_TYPE_PINK（7） | 0 | 0 | 0 |
| scene2 | HUE_TYPE_ALL（8） | 0 | 0 | 0 |
| scene3 | HUE_TYPE_RED（0） | -18 | -15 | 0 |
| scene3 | HUE_TYPE_ORANGE（1） | 0 | -14 | 0 |
| scene3 | HUE_TYPE_YELLOW（2） | 0 | 0 | 0 |
| scene3 | HUE_TYPE_GREEN（3） | 46 | -40 | 0 |
| scene3 | HUE_TYPE_CYAN（4） | 0 | 0 | 0 |
| scene3 | HUE_TYPE_BLUE（5） | 0 | 0 | 0 |
| scene3 | HUE_TYPE_PURPLE（6） | 0 | 0 | 0 |
| scene3 | HUE_TYPE_PINK（7） | 17 | 8 | 0 |
| scene3 | HUE_TYPE_ALL（8） | 0 | 0 | 0 |
| scene4 | HUE_TYPE_RED（0） | -8 | -21 | 0 |
| scene4 | HUE_TYPE_ORANGE（1） | -9 | -14 | 0 |
| scene4 | HUE_TYPE_YELLOW（2） | 4 | 10 | 0 |
| scene4 | HUE_TYPE_GREEN（3） | -33 | 0 | 0 |
| scene4 | HUE_TYPE_CYAN（4） | 0 | 0 | 0 |
| scene4 | HUE_TYPE_BLUE（5） | -30 | 0 | 0 |
| scene4 | HUE_TYPE_PURPLE（6） | 0 | 0 | 0 |
| scene4 | HUE_TYPE_PINK（7） | 17 | 8 | 0 |
| scene4 | HUE_TYPE_ALL（8） | 0 | 0 | 0 |
| common1 | HUE_TYPE_RED（0） | 0 | 0 | 0 |
| common1 | HUE_TYPE_ORANGE（1） | 0 | 0 | 0 |
| common1 | HUE_TYPE_YELLOW（2） | 0 | 0 | 0 |
| common1 | HUE_TYPE_GREEN（3） | 0 | 0 | 0 |
| common1 | HUE_TYPE_CYAN（4） | 0 | 0 | 0 |
| common1 | HUE_TYPE_BLUE（5） | 0 | 0 | 0 |
| common1 | HUE_TYPE_PURPLE（6） | 0 | 0 | 0 |
| common1 | HUE_TYPE_PINK（7） | 0 | 0 | 0 |
| common1 | HUE_TYPE_ALL（8） | 0 | 0 | 0 |
| street1 | HUE_TYPE_RED（0） | 28 | 46 | 0 |
| street1 | HUE_TYPE_ORANGE（1） | -2 | 8 | 30 |
| street1 | HUE_TYPE_YELLOW（2） | 0 | 0 | 0 |
| street1 | HUE_TYPE_GREEN（3） | 12 | 12 | -22 |
| street1 | HUE_TYPE_CYAN（4） | 0 | 0 | 0 |
| street1 | HUE_TYPE_BLUE（5） | 0 | -14 | 0 |
| street1 | HUE_TYPE_PURPLE（6） | 0 | 0 | 0 |
| street1 | HUE_TYPE_PINK（7） | 0 | 0 | 0 |
| street1 | HUE_TYPE_ALL（8） | 0 | 0 | 0 |
| building1 | HUE_TYPE_RED（0） | 0 | 34 | 0 |
| building1 | HUE_TYPE_ORANGE（1） | 0 | 80 | 0 |
| building1 | HUE_TYPE_YELLOW（2） | 0 | 70 | 0 |
| building1 | HUE_TYPE_GREEN（3） | -20 | -36 | -2 |
| building1 | HUE_TYPE_CYAN（4） | 0 | 0 | 0 |
| building1 | HUE_TYPE_BLUE（5） | 0 | 4 | 4 |
| building1 | HUE_TYPE_PURPLE（6） | 0 | 0 | 0 |
| building1 | HUE_TYPE_PINK（7） | 0 | 0 | 0 |
| building1 | HUE_TYPE_ALL（8） | 0 | 0 | 0 |
| human1 | HUE_TYPE_RED（0） | -8 | -9 | 0 |
| human1 | HUE_TYPE_ORANGE（1） | 0 | 0 | 0 |
| human1 | HUE_TYPE_YELLOW（2） | -28 | -20 | 0 |
| human1 | HUE_TYPE_GREEN（3） | 0 | 0 | 0 |
| human1 | HUE_TYPE_CYAN（4） | 0 | 0 | 0 |
| human1 | HUE_TYPE_BLUE（5） | 0 | 0 | 0 |
| human1 | HUE_TYPE_PURPLE（6） | 0 | 0 | 0 |
| human1 | HUE_TYPE_PINK（7） | 0 | 28 | 0 |
| human1 | HUE_TYPE_ALL（8） | 0 | 0 | 0 |
| human2 | HUE_TYPE_RED（0） | 0 | 34 | 0 |
| human2 | HUE_TYPE_ORANGE（1） | 0 | 0 | 0 |
| human2 | HUE_TYPE_YELLOW（2） | 0 | 0 | 0 |
| human2 | HUE_TYPE_GREEN（3） | 0 | 0 | 0 |
| human2 | HUE_TYPE_CYAN（4） | 0 | 0 | 0 |
| human2 | HUE_TYPE_BLUE（5） | 0 | 0 | 0 |
| human2 | HUE_TYPE_PURPLE（6） | 0 | 0 | 0 |
| human2 | HUE_TYPE_PINK（7） | 0 | 0 | 0 |
| human2 | HUE_TYPE_ALL（8） | 0 | 0 | 0 |
| animal1 | HUE_TYPE_RED（0） | -2 | 0 | 8 |
| animal1 | HUE_TYPE_ORANGE（1） | 23 | -9 | -15 |
| animal1 | HUE_TYPE_YELLOW（2） | -34 | 4 | 2 |
| animal1 | HUE_TYPE_GREEN（3） | 0 | 0 | 0 |
| animal1 | HUE_TYPE_CYAN（4） | 0 | 0 | 0 |
| animal1 | HUE_TYPE_BLUE（5） | 0 | 0 | 0 |
| animal1 | HUE_TYPE_PURPLE（6） | 0 | 0 | 0 |
| animal1 | HUE_TYPE_PINK（7） | 0 | 0 | 0 |
| animal1 | HUE_TYPE_ALL（8） | 0 | 0 | 0 |
| pet1 | HUE_TYPE_RED（0） | -2 | 0 | 8 |
| pet1 | HUE_TYPE_ORANGE（1） | 23 | -9 | -15 |
| pet1 | HUE_TYPE_YELLOW（2） | -34 | 4 | 2 |
| pet1 | HUE_TYPE_GREEN（3） | 0 | 0 | 0 |
| pet1 | HUE_TYPE_CYAN（4） | 0 | 0 | 0 |
| pet1 | HUE_TYPE_BLUE（5） | 0 | 0 | 0 |
| pet1 | HUE_TYPE_PURPLE（6） | 0 | 0 | 0 |
| pet1 | HUE_TYPE_PINK（7） | 0 | 0 | 0 |
| pet1 | HUE_TYPE_ALL（8） | 0 | 0 | 0 |
| fun1 | HUE_TYPE_RED（0） | -2 | 0 | 8 |
| fun1 | HUE_TYPE_ORANGE（1） | 23 | -9 | -15 |
| fun1 | HUE_TYPE_YELLOW（2） | -34 | 4 | 2 |
| fun1 | HUE_TYPE_GREEN（3） | 0 | 0 | 0 |
| fun1 | HUE_TYPE_CYAN（4） | 0 | 0 | 0 |
| fun1 | HUE_TYPE_BLUE（5） | 0 | 0 | 0 |
| fun1 | HUE_TYPE_PURPLE（6） | 0 | 0 | 0 |
| fun1 | HUE_TYPE_PINK（7） | 0 | 0 | 0 |
| fun1 | HUE_TYPE_ALL（8） | 0 | 0 | 0 |
| sport1 | HUE_TYPE_RED（0） | 6 | 18 | 0 |
| sport1 | HUE_TYPE_ORANGE（1） | 0 | 28 | 0 |
| sport1 | HUE_TYPE_YELLOW（2） | 2 | 34 | 0 |
| sport1 | HUE_TYPE_GREEN（3） | 0 | 34 | 0 |
| sport1 | HUE_TYPE_CYAN（4） | 0 | 34 | 0 |
| sport1 | HUE_TYPE_BLUE（5） | 0 | 0 | 0 |
| sport1 | HUE_TYPE_PURPLE（6） | 0 | 0 | 0 |
| sport1 | HUE_TYPE_PINK（7） | 0 | 0 | 0 |
| sport1 | HUE_TYPE_ALL（8） | 0 | 0 | 0 |
| indoor1 | HUE_TYPE_RED（0） | 22 | 32 | 0 |
| indoor1 | HUE_TYPE_ORANGE（1） | 0 | 20 | 0 |
| indoor1 | HUE_TYPE_YELLOW（2） | 2 | 12 | 12 |
| indoor1 | HUE_TYPE_GREEN（3） | 0 | 0 | 0 |
| indoor1 | HUE_TYPE_CYAN（4） | 0 | 0 | 0 |
| indoor1 | HUE_TYPE_BLUE（5） | 0 | 0 | 0 |
| indoor1 | HUE_TYPE_PURPLE（6） | 0 | 0 | 0 |
| indoor1 | HUE_TYPE_PINK（7） | 0 | 0 | 0 |
| indoor1 | HUE_TYPE_ALL（8） | 0 | 0 | 0 |
| indoor2 | HUE_TYPE_RED（0） | 14 | 6 | 0 |
| indoor2 | HUE_TYPE_ORANGE（1） | 8 | 0 | 0 |
| indoor2 | HUE_TYPE_YELLOW（2） | -20 | 0 | 12 |
| indoor2 | HUE_TYPE_GREEN（3） | 48 | 42 | -16 |
| indoor2 | HUE_TYPE_CYAN（4） | 0 | 0 | 0 |
| indoor2 | HUE_TYPE_BLUE（5） | 0 | 0 | 0 |
| indoor2 | HUE_TYPE_PURPLE（6） | 0 | 0 | 0 |
| indoor2 | HUE_TYPE_PINK（7） | 0 | 0 | 0 |
| indoor2 | HUE_TYPE_ALL（8） | 0 | 0 | 0 |
| clothes1 | HUE_TYPE_RED（0） | 0 | 0 | 0 |
| clothes1 | HUE_TYPE_ORANGE（1） | 0 | 0 | 0 |
| clothes1 | HUE_TYPE_YELLOW（2） | 0 | 0 | 0 |
| clothes1 | HUE_TYPE_GREEN（3） | 0 | 0 | 0 |
| clothes1 | HUE_TYPE_CYAN（4） | 0 | 0 | 0 |
| clothes1 | HUE_TYPE_BLUE（5） | 0 | 0 | 0 |
| clothes1 | HUE_TYPE_PURPLE（6） | 0 | 0 | 0 |
| clothes1 | HUE_TYPE_PINK（7） | 0 | 0 | 0 |
| clothes1 | HUE_TYPE_ALL（8） | 0 | 0 | 0 |
| transport1 | HUE_TYPE_RED（0） | 0 | 0 | 0 |
| transport1 | HUE_TYPE_ORANGE（1） | 0 | 0 | 0 |
| transport1 | HUE_TYPE_YELLOW（2） | 0 | 0 | 0 |
| transport1 | HUE_TYPE_GREEN（3） | 0 | 0 | 0 |
| transport1 | HUE_TYPE_CYAN（4） | 0 | 0 | 0 |
| transport1 | HUE_TYPE_BLUE（5） | 0 | 0 | 0 |
| transport1 | HUE_TYPE_PURPLE（6） | 0 | 0 | 0 |
| transport1 | HUE_TYPE_PINK（7） | 0 | 0 | 0 |
| transport1 | HUE_TYPE_ALL（8） | 0 | 0 | 0 |
| word1 | HUE_TYPE_RED（0） | 0 | 0 | 0 |
| word1 | HUE_TYPE_ORANGE（1） | 0 | 0 | 0 |
| word1 | HUE_TYPE_YELLOW（2） | 0 | 0 | 0 |
| word1 | HUE_TYPE_GREEN（3） | 0 | 0 | 0 |
| word1 | HUE_TYPE_CYAN（4） | 0 | 0 | 0 |
| word1 | HUE_TYPE_BLUE（5） | 0 | 0 | 0 |
| word1 | HUE_TYPE_PURPLE（6） | 0 | 0 | 0 |
| word1 | HUE_TYPE_PINK（7） | 0 | 0 | 0 |
| word1 | HUE_TYPE_ALL（8） | 0 | 0 | 0 |
| electronic1 | HUE_TYPE_RED（0） | 0 | 0 | 0 |
| electronic1 | HUE_TYPE_ORANGE（1） | 0 | 0 | 0 |
| electronic1 | HUE_TYPE_YELLOW（2） | 0 | 0 | 0 |
| electronic1 | HUE_TYPE_GREEN（3） | 0 | 0 | 0 |
| electronic1 | HUE_TYPE_CYAN（4） | 0 | 0 | 0 |
| electronic1 | HUE_TYPE_BLUE（5） | 0 | 0 | 0 |
| electronic1 | HUE_TYPE_PURPLE（6） | 0 | 0 | 0 |
| electronic1 | HUE_TYPE_PINK（7） | 0 | 0 | 0 |
| electronic1 | HUE_TYPE_ALL（8） | 0 | 0 | 0 |

**非零子项汇总（便于速查；全表在上）：**
- food1： HUE_TYPE_RED=(-6,0,-10)；HUE_TYPE_GREEN=(-38,0,0)。
- food2： HUE_TYPE_ORANGE=(-10,-28,0)；HUE_TYPE_YELLOW=(0,-30,0)；HUE_TYPE_GREEN=(-96,0,0)。
- scene1： HUE_TYPE_RED=(0,-15,0)；HUE_TYPE_ORANGE=(0,-36,10)；HUE_TYPE_GREEN=(15,0,10)；HUE_TYPE_BLUE=(-11,10,0)。
- scene2： HUE_TYPE_YELLOW=(0,0,20)；HUE_TYPE_BLUE=(-15,10,0)。
- scene3： HUE_TYPE_RED=(-18,-15,0)；HUE_TYPE_ORANGE=(0,-14,0)；HUE_TYPE_GREEN=(46,-40,0)；HUE_TYPE_PINK=(17,8,0)。
- scene4： HUE_TYPE_RED=(-8,-21,0)；HUE_TYPE_ORANGE=(-9,-14,0)；HUE_TYPE_YELLOW=(4,10,0)；HUE_TYPE_GREEN=(-33,0,0)；HUE_TYPE_BLUE=(-30,0,0)；HUE_TYPE_PINK=(17,8,0)。
- common1：全部 9 个色相均为 (0,0,0)。
- street1： HUE_TYPE_RED=(28,46,0)；HUE_TYPE_ORANGE=(-2,8,30)；HUE_TYPE_GREEN=(12,12,-22)；HUE_TYPE_BLUE=(0,-14,0)。
- building1： HUE_TYPE_RED=(0,34,0)；HUE_TYPE_ORANGE=(0,80,0)；HUE_TYPE_YELLOW=(0,70,0)；HUE_TYPE_GREEN=(-20,-36,-2)；HUE_TYPE_BLUE=(0,4,4)。
- human1： HUE_TYPE_RED=(-8,-9,0)；HUE_TYPE_YELLOW=(-28,-20,0)；HUE_TYPE_PINK=(0,28,0)。
- human2： HUE_TYPE_RED=(0,34,0)。
- animal1： HUE_TYPE_RED=(-2,0,8)；HUE_TYPE_ORANGE=(23,-9,-15)；HUE_TYPE_YELLOW=(-34,4,2)。
- pet1： HUE_TYPE_RED=(-2,0,8)；HUE_TYPE_ORANGE=(23,-9,-15)；HUE_TYPE_YELLOW=(-34,4,2)。
- fun1： HUE_TYPE_RED=(-2,0,8)；HUE_TYPE_ORANGE=(23,-9,-15)；HUE_TYPE_YELLOW=(-34,4,2)。
- sport1： HUE_TYPE_RED=(6,18,0)；HUE_TYPE_ORANGE=(0,28,0)；HUE_TYPE_YELLOW=(2,34,0)；HUE_TYPE_GREEN=(0,34,0)；HUE_TYPE_CYAN=(0,34,0)。
- indoor1： HUE_TYPE_RED=(22,32,0)；HUE_TYPE_ORANGE=(0,20,0)；HUE_TYPE_YELLOW=(2,12,12)。
- indoor2： HUE_TYPE_RED=(14,6,0)；HUE_TYPE_ORANGE=(8,0,0)；HUE_TYPE_YELLOW=(-20,0,12)；HUE_TYPE_GREEN=(48,42,-16)。
- clothes1：全部 9 个色相均为 (0,0,0)。
- transport1：全部 9 个色相均为 (0,0,0)。
- word1：全部 9 个色相均为 (0,0,0)。
- electronic1：全部 9 个色相均为 (0,0,0)。
极值：单值最大绝对值出现在 food2 绿色 value1=-96、building1 橙色 value2=80、building1 黄色 value2=70。

### 2.4 色彩平衡全表（`FILTER_TYPE_COLOR_BALANCE`，type_id 32790）

每滤镜 3 个子项：`low`（0）、`mid`（1）、`hight`（2，原文拼写如此，非 high）。**全部 21×3=63 行，无省略。**

| 滤镜 | 档位 subtype（id） | value1 | value2 | value3 |
|---|---|---:|---:|---:|
| food1 | low（0） | 0 | 0 | 0 |
| food1 | mid（1） | 0 | 0 | 0 |
| food1 | hight（2） | 0 | 0 | 0 |
| food2 | low（0） | 0 | 12 | 0 |
| food2 | mid（1） | 0 | 8 | 0 |
| food2 | hight（2） | 0 | 0 | 0 |
| scene1 | low（0） | 0 | 0 | 0 |
| scene1 | mid（1） | 0 | 0 | 0 |
| scene1 | hight（2） | 0 | 0 | 0 |
| scene2 | low（0） | 0 | 0 | 0 |
| scene2 | mid（1） | 0 | 0 | 0 |
| scene2 | hight（2） | 0 | 0 | 0 |
| scene3 | low（0） | 0 | 0 | 0 |
| scene3 | mid（1） | 0 | 0 | 0 |
| scene3 | hight（2） | 0 | 0 | 0 |
| scene4 | low（0） | 0 | 0 | 0 |
| scene4 | mid（1） | 0 | 0 | 0 |
| scene4 | hight（2） | 0 | 0 | 0 |
| common1 | low（0） | 0 | 0 | 0 |
| common1 | mid（1） | 0 | 0 | 0 |
| common1 | hight（2） | 0 | 0 | 0 |
| street1 | low（0） | 0 | 0 | 0 |
| street1 | mid（1） | 0 | 0 | 0 |
| street1 | hight（2） | 0 | 0 | 0 |
| building1 | low（0） | -8 | 0 | 0 |
| building1 | mid（1） | 0 | 0 | 0 |
| building1 | hight（2） | 0 | 0 | 0 |
| human1 | low（0） | -8 | 0 | 0 |
| human1 | mid（1） | 0 | 0 | 0 |
| human1 | hight（2） | 0 | 0 | 0 |
| human2 | low（0） | -8 | 0 | 0 |
| human2 | mid（1） | 0 | 0 | 0 |
| human2 | hight（2） | 0 | 0 | 0 |
| animal1 | low（0） | -19 | 0 | -16 |
| animal1 | mid（1） | 0 | 0 | 0 |
| animal1 | hight（2） | 0 | 0 | 0 |
| pet1 | low（0） | -19 | 0 | -16 |
| pet1 | mid（1） | 0 | 0 | 0 |
| pet1 | hight（2） | 0 | 0 | 0 |
| fun1 | low（0） | 0 | 0 | 0 |
| fun1 | mid（1） | 0 | 0 | 0 |
| fun1 | hight（2） | -10 | 0 | 0 |
| sport1 | low（0） | 0 | 0 | 0 |
| sport1 | mid（1） | 0 | 0 | 0 |
| sport1 | hight（2） | 0 | 0 | 0 |
| indoor1 | low（0） | 0 | 0 | 0 |
| indoor1 | mid（1） | 0 | 0 | 0 |
| indoor1 | hight（2） | 0 | 0 | 0 |
| indoor2 | low（0） | 0 | 0 | 0 |
| indoor2 | mid（1） | 0 | 0 | 0 |
| indoor2 | hight（2） | 0 | 0 | 0 |
| clothes1 | low（0） | 0 | 0 | 0 |
| clothes1 | mid（1） | 0 | 0 | 0 |
| clothes1 | hight（2） | 0 | 0 | 0 |
| transport1 | low（0） | 0 | 0 | 0 |
| transport1 | mid（1） | 0 | 0 | 0 |
| transport1 | hight（2） | 0 | 0 | 0 |
| word1 | low（0） | 0 | 0 | 0 |
| word1 | mid（1） | 0 | 0 | 0 |
| word1 | hight（2） | 0 | 0 | 0 |
| electronic1 | low（0） | 0 | 0 | 0 |
| electronic1 | mid（1） | 0 | 0 | 0 |
| electronic1 | hight（2） | 0 | 0 | 0 |

**非零子项汇总：**仅 6 个滤镜有非零值——food2：low=(0,12,0)、mid=(0,8,0)；building1：low=(-8,0,0)；human1：low=(-8,0,0)；human2：low=(-8,0,0)；animal1：low=(-19,0,-16)；pet1：low=(-19,0,-16)；fun1：hight=(-10,0,0)。其余 14 个滤镜（food1、scene1–4、common1、street1、sport1、indoor1、indoor2、clothes1、transport1、word1、electronic1）三档全部为 (0,0,0)。

### 2.5 `_ex` 变体文件差异（`photoeditoradjustparams_ex.json`）

- 文件：`assets/search/photoeditoradjustparams_ex.json`（92.7 KB，SHA-256 `c5cd928e2c199e3181fd1b318ebac1f71ba4d98b483417de116d1f028be4a488`），version 同为 `"20200213"`，滤镜名与顺序与主文件一致。
- 逐滤镜逐分量比对：**20 个滤镜完全相同，仅 `human1` 不同**（相差 7 B 文件大小即源于此）。

`human1` 主文件 vs `_ex` 对照（只列不同项，相同项略）：

| 分量 | 主文件 | `_ex` |
|---|---:|---:|
| FILTER_TYPE_EXPOSURE | 5 | 6 |
| FILTER_TYPE_NATURALSATURATION | 5 | 0 |
| FILTER_TYPE_SATURATION | 5 | 8 |
| FILTER_TYPE_CONTRAST | 0 | 10 |
| FILTER_TYPE_HIGHLIGHT | 0 | -14 |
| FILTER_TYPE_HUE_SATURATION / HUE_TYPE_RED | (-8,-9,0) | (10,0,-2) |
| FILTER_TYPE_HUE_SATURATION / HUE_TYPE_ORANGE | (0,0,0) | (0,-10,11) |
| FILTER_TYPE_HUE_SATURATION / HUE_TYPE_YELLOW | (-28,-20,0) | (-34,-26,13) |

即 `_ex` 的 human1：曝光 5→6、自然饱和 5→0、饱和度 5→8、对比度 0→10、高光 0→-14；色相红 (-8,-9,0)→(10,0,-2)、橙 (0,0,0)→(0,-10,11)、黄 (-28,-20,0)→(-34,-26,13)。其余分量（亮度 15、色温 -4、阴影 0、暗角 0、色调 0、褪色 0、锐化 0、色彩平衡）两文件相同。

### 2.6 滤镜分组（`photoeditorlabel.json`，version `20230607`）

21 个滤镜按 tag1 分组（tag1_id 括号内），tag2 为触发该滤镜的中文场景词（每组只列 tag2 名，id 见原文件）：

- food（100012）→ `food1`：水果、海鲜、西餐、菜品、酒、寿司、米饭、面包、蔬菜、主食、烘焙与甜品、酒水饮料、中式菜品、西式菜品、其他美食。
- food（100012）→ `food2`：甜品、蛋糕、饮品。
- scene（100094）→ `scene1`：树、树叶、灌木、草、绿植、盆栽、多肉、草原、公园、农田、农作物。
- scene（100094）→ `scene2`：大海、沙滩、天空、山、湖泊河流、瀑布、冰川、雪、路、自然风光。
- scene（100094）→ `scene3`：花、花瓶、日出日落、沙漠、戈壁、村。
- scene（100094）→ `scene4`：酒吧、夜、烟花、花灯、货币、瓶罐、节日物品。
- human（100091）→ `human1`：其他人物、合照、自拍、人群、戴墨镜、按数量、按年龄。
- human（100091）→ `human2`：孩子、婴儿。
- building（100095）→ `building1`：大厦、房屋、雕像、路标、桥、停车场、机场、火车站、广场、寺庙、教堂、地标。
- street（100048）→ `street1`：街道、巷、游乐场、商场。
- animal（100090）→ `animal1`：鸟、鱼、昆虫、贝、野生动物、家畜、其他哺乳动物、爬行动物、其他海洋生物。
- pet（100006）→ `pet1`：猫、狗、兔。
- sport（100089）→ `sport1`：场地运动、田径运动、滑板运动、健身运动、球拍运动、桌上运动、水上运动、场地运动、运动。
- indoor（100096）→ `indoor1`：咖啡厅、餐厅、图书馆、门、窗、客厅、会议室、厨房、沙发、桌子、灯、椅子、卧室、书架、家电、家用电器、卫生器具、个人护理、室内家具。
- indoor（100096）→ `indoor2`：玩具、化妆品、眼镜、饰品。
- fun（100105）→ `fun1`：演出、聚会、婚礼、生日。
- transport（100097）→ `transport1`：汽车、地铁、飞机、火车、船、自行车、大巴、公路类交通、水域类交通、航空类交通、轨道类交通。
- electronic（100140）→ `electronic1`：手表、手机、游戏机、键盘、单反、笔记本、耳机、照相机、无人机。
- clothes（100103）→ `clothes1`：包、箱子、衣服、鞋子、帽子、袜子、手套、箱包。
- word（100098）→ `word1`：文稿、书、二维码、单据、证件、名片、银行卡、画、卡证、票券单据、地图、板书、菜单、行程卡、绘画作品、漫画卡通。

另：`search/filtertagconfig.json`（version `20230516`）是另一套 tag1/tag2 层级（文档/风景/植物/食物/花），与 `photoeditorlabel.json` 的分组不完全一致；它不含调节数值，仅作标签配置记录。

## 3. LUT / 数值表 / 美颜参数核查

### 3.1 结论总表

| 检查项 | 结果 |
|---|---|
| `.cube` / `.3dl` 查找表 | **全包无**。原 APK `unzip -l` 检索 `*.cube` 命中 0；解包目录 `find -name '*.cube'` 命中 0。 |
| LUT 形态 | **PNG 图片**（64×64 RGB，见 §3.2），不是数值文本表；另有同名 `_encrypt` 加密版（见 §3.2）。 |
| 滤镜强度曲线 | **无**。55 个 `effectGeneralConfig.json` 的 `intensity` 全部为 `1.0`（`isAdjustEnabled: true`），无分段/曲线/多档值。 |
| 去雾 / 清晰度 / 结构数值表 | **无**。assets 文本检索 `sharpen|structure|12292|dehaze|clarity` 仅命中两个预设 JSON 本身（即 §2 的锐化 type_value）；无独立曲线/核表文件。 |
| 美颜参数文件 | 仅 `beauty/nti_beauty_lut.dat`（见 §3.3），无明文参数 JSON/XML；美颜滑杆数值不在 assets 中。 |
| 黑点 / 白点 / 噪点 / 晕影数值表 | **无**（arsc 中也无对应字符串，见 §4）。 |

### 3.2 `collage_editor_filters/` 55 个滤镜的 LUT 与配置（逐个）

共同点（55 个全部适用）：`effectGeneralConfig.json`：`version: 1.1`、`engineType: 0`、`effectId: 1`、`effectName: "lutFilter"`、1 个 step（`name: "lut"`）、fUniforms 必含 `inputImageTexture`（type 100）、`lutTexture`（type 1，指向 `lut.png_encrypt`）和 `intensity`（type 3，`data: [1.0]`，`isAdjustEnabled: true`）。**即 55 个滤镜的强度 uniform 全部相同，无差别数值。**
两类实现：A 类（40 个）内置 shader（`vertShaderInnerType: 1`、`fragShaderInnerType: 5`，`vertexShader`/`fragmentShader` 为空串），只配一个明文 `lut.png`；B 类（15 个）外置 shader 文件（`vertex.sh_encrypt` + `frag.sh_encrypt`，均为 387 B 的 vertex 与 793–9,083 B 的 frag），LUT 只有 `_encrypt` 版或多 LUT。
明文 `lut.png` 与同名 `lut.png_encrypt`：40 对逐对比对，**0 对字节相同**（SHA-256 均不同，文件大小相同）；`_encrypt` 文件头 4 字节不是 PNG magic（`89 50 4E 47`），Pillow 无法打开——**为加密/混淆后的 LUT 副本**，明文版才是可直接采样的 LUT。`_encrypt` 文件共 100 个（含 shader 与多 LUT），首 4 字节最常见为 `bb 63 7a 72`（68 个文件）。

明文 LUT 一律 64×64 RGB。采样证据（Pillow 实测，`(x,y)` 像素 RGB）：

- `film_1970/lut.png`（64×64 RGB）：(0,0)=(0, 19, 7)、(32,0)=(5, 23, 21)、(63,0)=(204, 31, 36)、(0,32)=(11, 17, 92)、(32,32)=(14, 17, 132)、(63,32)=(211, 27, 165)、(0,63)=(60, 224, 212)、(32,63)=(51, 236, 230)、(63,63)=(255, 249, 250)。
- `film_warm/lut.png`（64×64 RGB）：(0,0)=(0, 6, 27)、(32,0)=(0, 7, 41)、(63,0)=(254, 0, 0)、(0,32)=(0, 18, 140)、(32,32)=(63, 29, 173)、(63,32)=(255, 105, 169)、(0,63)=(187, 247, 233)、(32,63)=(186, 245, 239)、(63,63)=(248, 249, 247)。
- `style_leica/lut.png`（64×64 RGB）：(0,0)=(0, 0, 0)、(32,0)=(0, 0, 84)、(63,0)=(254, 0, 88)、(0,32)=(0, 0, 198)、(32,32)=(0, 15, 221)、(63,32)=(255, 9, 239)、(0,63)=(93, 255, 224)、(32,63)=(134, 254, 253)、(63,63)=(255, 255, 255)。
（注：(63,63) 接近白 (255,249,250)/(248,249,247)/(255,255,255)，(0,0) 接近黑但带色偏——符合 3D LUT 拼图（8×8 块 × 8×8 像素）的常规排布；具体分块语义需 shader/引擎确认，不在此推测。）

逐滤镜文件清单（大小为字节数；`lut.png` 为明文 64×64 LUT，`BW.png` 同为 64×64）：

| 滤镜 | 类 | 文件（大小 B） |
|---|---|---|
| film_1970 | A 内置shader | effectGeneralConfig.json(724), lut.png(7896), lut.png_encrypt(7896) |
| film_bwfilter | A 内置shader | BW.png(4795), BW.png_encrypt(4795), effectGeneralConfig.json(723) |
| film_clear | B 外置shader | effectGeneralConfig.json(692), frag.sh_encrypt(9083), lut.png_encrypt(236), vertex.sh_encrypt(387) |
| film_dense_fog | A 内置shader | effectGeneralConfig.json(724), lut.png(7126), lut.png_encrypt(7126) |
| film_enthusiastic | A 内置shader | effectGeneralConfig.json(724), lut.png(7889), lut.png_encrypt(7889) |
| film_fall | A 内置shader | effectGeneralConfig.json(724), lut.png(7793), lut.png_encrypt(7793) |
| film_fashion | A 内置shader | effectGeneralConfig.json(724), lut.png(5488), lut.png_encrypt(5488) |
| film_flourishing | B 外置shader | effectGeneralConfig.json(824), frag.sh_encrypt(3238), lut.png_encrypt(135), lut1.png_encrypt(260), vertex.sh_encrypt(387) |
| film_jerusalem | A 内置shader | effectGeneralConfig.json(724), lut.png(8189), lut.png_encrypt(8189) |
| film_movie | A 内置shader | effectGeneralConfig.json(724), lut.png(7303), lut.png_encrypt(7303) |
| film_warm | A 内置shader | effectGeneralConfig.json(724), lut.png(7954), lut.png_encrypt(7954) |
| food_baked | B 外置shader | effectGeneralConfig.json(983), frag.sh_encrypt(4136), lut.png_encrypt(109303), lut1.png_encrypt(6953), lut2.png_encrypt(254), lut3.png_encrypt(25397), lut4.png_encrypt(278), vertex.sh_encrypt(387) |
| food_delicious | A 内置shader | effectGeneralConfig.json(724), lut.png(7725), lut.png_encrypt(7725) |
| food_fresh | A 内置shader | effectGeneralConfig.json(724), lut.png(8672), lut.png_encrypt(8672) |
| food_freshhoney | A 内置shader | effectGeneralConfig.json(724), lut.png(6989), lut.png_encrypt(6989) |
| food_mellow | A 内置shader | effectGeneralConfig.json(724), lut.png(7193), lut.png_encrypt(7193) |
| food_refreshing | B 外置shader | effectGeneralConfig.json(956), frag.sh_encrypt(1349), lut.jpg_encrypt(207097), lut1.png_encrypt(5881), lut2.png_encrypt(336), vertex.sh_encrypt(387) |
| food_scent | A 内置shader | effectGeneralConfig.json(724), lut.png(7016), lut.png_encrypt(7016) |
| food_tasty | B 外置shader | effectGeneralConfig.json(956), frag.sh_encrypt(1349), lut.jpg_encrypt(207097), lut1.png_encrypt(5881), lut2.png_encrypt(374), vertex.sh_encrypt(387) |
| food_yummy | A 内置shader | effectGeneralConfig.json(724), lut.png(8097), lut.png_encrypt(8097) |
| human_champagne | A 内置shader | effectGeneralConfig.json(724), lut.png(7753), lut.png_encrypt(7753) |
| human_delicate | A 内置shader | effectGeneralConfig.json(724), lut.png(6173), lut.png_encrypt(6173) |
| human_fair | B 外置shader | effectGeneralConfig.json(692), frag.sh_encrypt(2540), lut.png_encrypt(193), vertex.sh_encrypt(387) |
| human_jelly | A 内置shader | effectGeneralConfig.json(724), lut.png(8063), lut.png_encrypt(8063) |
| human_makeup | A 内置shader | effectGeneralConfig.json(724), lut.png(6829), lut.png_encrypt(6829) |
| human_milk | A 内置shader | effectGeneralConfig.json(724), lut.png(6326), lut.png_encrypt(6326) |
| human_natural | A 内置shader | effectGeneralConfig.json(724), lut.png(6036), lut.png_encrypt(6036) |
| human_portrait | B 外置shader | effectGeneralConfig.json(956), frag.sh_encrypt(2485), lut.png_encrypt(193), lut1.png_encrypt(5881), lut2.png_encrypt(198), vertex.sh_encrypt(387) |
| human_rosy | A 内置shader | effectGeneralConfig.json(724), lut.png(6971), lut.png_encrypt(6971) |
| human_softgray | B 外置shader | effectGeneralConfig.json(692), frag.sh_encrypt(1220), lut.png_encrypt(225), vertex.sh_encrypt(387) |
| human_sweet | A 内置shader | effectGeneralConfig.json(724), lut.png(7992), lut.png_encrypt(7992) |
| japan_clear | A 内置shader | effectGeneralConfig.json(724), lut.png(6978), lut.png_encrypt(6978) |
| japan_cool | A 内置shader | effectGeneralConfig.json(724), lut.png(7685), lut.png_encrypt(7685) |
| japan_earlycold | A 内置shader | effectGeneralConfig.json(724), lut.png(7363), lut.png_encrypt(7363) |
| japan_elegant | B 外置shader | effectGeneralConfig.json(824), frag.sh_encrypt(2141), lut.png_encrypt(7524), lut1.png_encrypt(186), vertex.sh_encrypt(387) |
| japan_grapefruit | A 内置shader | effectGeneralConfig.json(724), lut.png(7775), lut.png_encrypt(7775) |
| japan_lightelegant | B 外置shader | effectGeneralConfig.json(824), frag.sh_encrypt(3144), lut.png_encrypt(7146), lut1.png_encrypt(67817), vertex.sh_encrypt(387) |
| japan_mint | A 内置shader | effectGeneralConfig.json(724), lut.png(7923), lut.png_encrypt(7923) |
| japan_quiet | A 内置shader | effectGeneralConfig.json(724), lut.png(7364), lut.png_encrypt(7364) |
| japan_refreshing | B 外置shader | effectGeneralConfig.json(692), frag.sh_encrypt(2311), lut.png_encrypt(63668), vertex.sh_encrypt(387) |
| japan_summer | A 内置shader | effectGeneralConfig.json(724), lut.png(7688), lut.png_encrypt(7688) |
| night_black_gold | A 内置shader | effectGeneralConfig.json(724), lut.png(7241), lut.png_encrypt(7241) |
| night_blue_ice | A 内置shader | effectGeneralConfig.json(724), lut.png(7402), lut.png_encrypt(7402) |
| night_cyberpunk | A 内置shader | effectGeneralConfig.json(724), lut.png(7255), lut.png_encrypt(7255) |
| night_green_orange | A 内置shader | effectGeneralConfig.json(724), lut.png(8134), lut.png_encrypt(8134) |
| style_blackwhite | A 内置shader | effectGeneralConfig.json(724), lut.png(5389), lut.png_encrypt(5389) |
| style_blues | B 外置shader | effectGeneralConfig.json(692), frag.sh_encrypt(793), lut.png_encrypt(351), vertex.sh_encrypt(387) |
| style_british | A 内置shader | effectGeneralConfig.json(724), lut.png(8095), lut.png_encrypt(8095) |
| style_chaplin | A 内置shader | effectGeneralConfig.json(724), lut.png(6222), lut.png_encrypt(6222) |
| style_leica | A 内置shader | effectGeneralConfig.json(724), lut.png(7376), lut.png_encrypt(7376) |
| style_lomo | B 外置shader | effectGeneralConfig.json(956), frag.sh_encrypt(2331), lut.png_encrypt(145223), lut1.png_encrypt(226), lut2.png_encrypt(116), vertex.sh_encrypt(387) |
| style_macaroon | A 内置shader | effectGeneralConfig.json(724), lut.png(8011), lut.png_encrypt(8011) |
| style_sketch | B 外置shader | effectGeneralConfig.json(689), frag.sh_encrypt(5360), vertex.sh_encrypt(387) |
| style_time | B 外置shader | effectGeneralConfig.json(824), frag.sh_encrypt(1184), lut.png_encrypt(378), lut1.png_encrypt(5897), vertex.sh_encrypt(387) |
| style_vintage | A 内置shader | effectGeneralConfig.json(724), lut.png(7727), lut.png_encrypt(7727) |

多 LUT 的滤镜（除主 LUT 外另有 lut1–lut4）：film_flourishing（lut + lut1）、food_baked（lut + lut1–lut4，其中 lut 109,303 B）、food_refreshing / food_tasty（lut.jpg 207,097 B + lut1/lut2）、human_portrait（lut + lut1/lut2）、japan_elegant / japan_lightelegant（lut + lut1，其中 lightelegant 的 lut1 为 67,817 B）、japan_refreshing（lut 63,668 B）、style_lomo（lut 145,223 B + lut1/lut2）、style_time（lut + lut1）。其中 `food_refreshing` 与 `food_tasty` 的 `lut.jpg_encrypt`（207,097 B）与 `lut1/lut1.png_encrypt`（5,881 B）大小完全相同——两滤镜共享同一套加密 LUT 文件内容（未验哈希，此处只记大小相同）。

`editor_filters/` 53 个预览图实测（与上表滤镜同名）：

| 文件 | 大小 | 尺寸 | 备注 |
|---|---|---|---|
| `editor_filters/film_1970.png` | 275.1 KB | 512×512 RGB | 512×512 滤镜效果预览图 |
| `editor_filters/film_bwfilter.png` | 74.3 KB | 512×512 RGB | 512×512 滤镜效果预览图 |
| `editor_filters/film_clear.png` | 135 B | 256×1 RGB | 条带状小图（疑似 1D LUT/渐变条，非预览图） |
| `editor_filters/film_dense_fog.png` | 271.1 KB | 512×512 RGB | 512×512 滤镜效果预览图 |
| `editor_filters/film_enthusiastic.png` | 294.6 KB | 512×512 RGB | 512×512 滤镜效果预览图 |
| `editor_filters/film_fall.png` | 246.5 KB | 512×512 RGB | 512×512 滤镜效果预览图 |
| `editor_filters/film_fashion.png` | 232 B | 256×1 RGB | 条带状小图（疑似 1D LUT/渐变条，非预览图） |
| `editor_filters/film_flourishing.png` | 236 B | 256×1 RGB | 条带状小图（疑似 1D LUT/渐变条，非预览图） |
| `editor_filters/film_jerusalem.png` | 279.8 KB | 512×512 RGB | 512×512 滤镜效果预览图 |
| `editor_filters/film_movie.png` | 297.3 KB | 512×512 RGB | 512×512 滤镜效果预览图 |
| `editor_filters/film_warm.png` | 278.7 KB | 512×512 RGB | 512×512 滤镜效果预览图 |
| `editor_filters/food_baked.webp` | 4.1 KB | 512×512 RGB | 512×512 滤镜效果预览图 |
| `editor_filters/food_delicious.png` | 268.3 KB | 512×512 RGB | 512×512 滤镜效果预览图 |
| `editor_filters/food_fresh.png` | 289.0 KB | 512×512 RGB | 512×512 滤镜效果预览图 |
| `editor_filters/food_freshhoney.png` | 254.5 KB | 512×512 RGB | 512×512 滤镜效果预览图 |
| `editor_filters/food_mellow.png` | 189.0 KB | 512×512 RGB | 512×512 滤镜效果预览图 |
| `editor_filters/food_scent.png` | 249.1 KB | 512×512 RGB | 512×512 滤镜效果预览图 |
| `editor_filters/food_tasty.webp` | 163.8 KB | 1024×1024 RGB | 预览图 |
| `editor_filters/food_yummy.png` | 274.7 KB | 512×512 RGB | 512×512 滤镜效果预览图 |
| `editor_filters/human_champagne.png` | 263.9 KB | 512×512 RGB | 512×512 滤镜效果预览图 |
| `editor_filters/human_delicate.png` | 234.0 KB | 512×512 RGB | 512×512 滤镜效果预览图 |
| `editor_filters/human_fair.png` | 193 B | 256×1 RGB | 条带状小图（疑似 1D LUT/渐变条，非预览图） |
| `editor_filters/human_jelly.png` | 217.5 KB | 512×512 RGB | 512×512 滤镜效果预览图 |
| `editor_filters/human_makeup.png` | 252.3 KB | 512×512 RGB | 512×512 滤镜效果预览图 |
| `editor_filters/human_milk.png` | 168.0 KB | 512×512 RGB | 512×512 滤镜效果预览图 |
| `editor_filters/human_natural.png` | 232.9 KB | 512×512 RGB | 512×512 滤镜效果预览图 |
| `editor_filters/human_portrait.webp` | 101.7 KB | 1024×1024 RGB | 预览图 |
| `editor_filters/human_rosy.png` | 253.3 KB | 512×512 RGB | 512×512 滤镜效果预览图 |
| `editor_filters/human_softgray.png` | 167.1 KB | 512×512 RGB | 512×512 滤镜效果预览图 |
| `editor_filters/human_sweet.png` | 283.2 KB | 512×512 RGB | 512×512 滤镜效果预览图 |
| `editor_filters/japan_clear.png` | 268.4 KB | 512×512 RGB | 512×512 滤镜效果预览图 |
| `editor_filters/japan_cool.png` | 268.4 KB | 512×512 RGB | 512×512 滤镜效果预览图 |
| `editor_filters/japan_earlycold.png` | 269.8 KB | 512×512 RGB | 512×512 滤镜效果预览图 |
| `editor_filters/japan_elegant.png` | 272.5 KB | 512×512 RGB | 512×512 滤镜效果预览图 |
| `editor_filters/japan_grapefruit.png` | 284.7 KB | 512×512 RGB | 512×512 滤镜效果预览图 |
| `editor_filters/japan_lightelegant.png` | 255.3 KB | 512×512 RGB | 512×512 滤镜效果预览图 |
| `editor_filters/japan_mint.png` | 256.7 KB | 512×512 RGB | 512×512 滤镜效果预览图 |
| `editor_filters/japan_quiet.png` | 263.5 KB | 512×512 RGB | 512×512 滤镜效果预览图 |
| `editor_filters/japan_refreshing.webp` | 14.0 KB | 1080×1440 RGBA | 预览图 |
| `editor_filters/japan_summer.png` | 282.5 KB | 512×512 RGB | 512×512 滤镜效果预览图 |
| `editor_filters/night_black_gold.png` | 200.0 KB | 512×512 RGB | 512×512 滤镜效果预览图 |
| `editor_filters/night_blue_ice.png` | 188.7 KB | 512×512 RGB | 512×512 滤镜效果预览图 |
| `editor_filters/night_cyberpunk.png` | 207.0 KB | 512×512 RGB | 512×512 滤镜效果预览图 |
| `editor_filters/night_green_orange.png` | 229.7 KB | 512×512 RGB | 512×512 滤镜效果预览图 |
| `editor_filters/style_blackwhite.png` | 110.5 KB | 512×512 RGB | 512×512 滤镜效果预览图 |
| `editor_filters/style_blues.png` | 351 B | 256×2 RGBA | 条带状小图（疑似 1D LUT/渐变条，非预览图） |
| `editor_filters/style_british.png` | 274.0 KB | 512×512 RGB | 512×512 滤镜效果预览图 |
| `editor_filters/style_chaplin.png` | 96.9 KB | 512×512 RGB | 512×512 滤镜效果预览图 |
| `editor_filters/style_leica.png` | 275.9 KB | 512×512 RGB | 512×512 滤镜效果预览图 |
| `editor_filters/style_lomo.webp` | 24.3 KB | 510×680 RGBA | 预览图 |
| `editor_filters/style_macaroon.png` | 272.7 KB | 512×512 RGB | 512×512 滤镜效果预览图 |
| `editor_filters/style_time.png` | 378 B | 256×3 RGB | 条带状小图（疑似 1D LUT/渐变条，非预览图） |
| `editor_filters/style_vintage.png` | 259.4 KB | 512×512 RGB | 512×512 滤镜效果预览图 |
条带状小图共 6 个：film_clear.png、film_fashion.png、film_flourishing.png、human_fair.png（均为 256×1）、style_blues.png（256×2 RGBA）、style_time.png（256×3）；512×512 的共 43 个（42 PNG + food_baked.webp）；其余 4 个 webp 尺寸各异：food_tasty.webp 与 human_portrait.webp（1024×1024）、japan_refreshing.webp（1080×1440 RGBA）、style_lomo.webp（510×680 RGBA）。

### 3.3 `beauty/nti_beauty_lut.dat` 结构核查

- 大小：58,956 B。算术事实：`58,956 = 3 × 17³ × 4 = 3 × 4,913 × 4`，恰好等于一个 17×17×17 三维表 × 3 通道 × 4 字节——**仅为数值巧合的候选解释，未经证实**。
- 无文件头、无 ASCII 字符串（可打印长串检索无有效文本）；前 64 字节 hex：`00000000 00100000 20000030 00004000 00500060 00007000 00800090 0000a000 00b00000 c00000d0 0000e000 00f00000 ff001000 00101000 10200010 3000`——呈现每 4 字节递增 0x10 的步进模式。
- 按小端 float32 解读前 16 个值：0.0、5.74e-42、4.66e-10、5.88e-39……多为非规格化数/垃圾值，**不是可读的浮点数值表**；按 uint16 解读前 20 个：0, 0, 4096, 0, 32, 12288, 0, 64, 20480, 0, 96, 28672, 0, 128, 36864, 0, 160, 45056, 0, 192——同样无明文表语义。
- **结论：该文件无可在 assets 层面抄录的数值表；其真实结构（是否为 17³ LUT、字节序/通道排布、是否加密）必须由 native/DEX 侧确认。**美颜滑杆的默认值/范围/步进在 assets 中不存在。

### 3.4 `stylize/` 数值 uniform 全表（唯一带数值的 shader 配置）

20 个特效的 `effectGeneralConfig.json` 中除纹理引用外的全部数值 uniform（`isAdjustEnabled` 括号内，未标注者原文件无此字段；纹理类 uniform 只列名字不展开）：

| 特效 | effectName | 数值 uniform |
|---|---|---|
| bw | BW | lut1.intensity=[1.0]; lut2.value=[0.5]; lut2.iTime=[1.0]; lut3.intensity=[1.0]; lut4.intensity=[1.0] |
| chromatism | RGB | lut.intensity=[1.0] adjust=False |
| disturb | 干扰 | lut.iTime=[2.0]; lut.value=[1.5] adjust=False |
| filmone | 拍摄中I | lut0.intensity=[1.0]; lut1.intensity=[1.0]; lut2.distanceX=[64.0]; lut2.distanceY=[64.0]; lut2.distanceX_H=[83.786]; lut2.distanceY_H=[80.786]; lut2.imageWidth=[1293.0]; lut2.imageHeight=[172.0]; lut3.distanceX=[571.0]; lut3.distanceY=[811.0]; lut3.distanceX_H=[770.0]; lut3.distanceY_H=[506.2]; lut3.imageWidth=[279.0]; lut3.imageHeight=[279.0]; lut4.distanceX=[64.0]; lut4.distanceY=[1665.0]; lut4.distanceX_H=[83.786]; lut4.distanceY_H=[1124.59]; lut4.imageWidth=[1293.0]; lut4.imageHeight=[172.0] |
| filmtwo | 拍摄中II | lut1.intensity=[1.0]; lut2.intensity=[1.0]; lut3.distanceX=[168.0]; lut3.distanceY=[168.0]; lut3.distanceX_H=[200.0]; lut3.distanceY_H=[126.0]; lut3.imageWidth=[120.0]; lut3.imageHeight=[120.0]; lut4.distanceX=[1152.0]; lut4.distanceY=[168.0]; lut4.distanceX_H=[1600.0]; lut4.distanceY_H=[126.0]; lut4.imageWidth=[120.0]; lut4.imageHeight=[120.0]; lut5.distanceX=[168.0]; lut5.distanceY=[1592.0]; lut5.distanceX_H=[200.0]; lut5.distanceY_H=[1176.0]; lut5.imageWidth=[120.0]; lut5.imageHeight=[120.0]; lut6.distanceX=[1152.0]; lut6.distanceY=[1592.0]; lut6.distanceX_H=[1600.0]; lut6.distanceY_H=[1176.0]; lut6.imageWidth=[120.0]; lut6.imageHeight=[120.0]; lut7.distanceX=[208.0]; lut7.distanceY=[201.0]; lut7.distanceX_H=[240.0]; lut7.distanceY_H=[146.0]; lut7.imageWidth=[244.0]; lut7.imageHeight=[96.0]; lut8.distanceX=[108.0]; lut8.distanceY=[1804.0]; lut8.distanceX_H=[160.0]; lut8.distanceY_H=[1335.0]; lut8.imageWidth=[128.0]; lut8.imageHeight=[84.0]; lut9.distanceX=[252.0]; lut9.distanceY=[1808.0]; lut9.distanceX_H=[295.0]; lut9.distanceY_H=[1338.0]; lut9.imageWidth=[128.0]; lut9.imageHeight=[84.0]; lut10.distanceX=[952.0]; lut10.distanceY=[1780.0]; lut10.distanceX_H=[1400.0]; lut10.distanceY_H=[1330.0]; lut10.imageWidth=[320.0]; lut10.imageHeight=[84.0] |
| four | 4x4 | lut.intensity=[0.2] adjust=False |
| horizontal | scan_h | lut.intensity=[0.5] adjust=False |
| kaleidoscope | 万花筒 | lut2.sides=[3.0] adjust=True |
| mirror | mirror | lut.side=[2] adjust=False |
| nine | 9x9 | lut.intensity=[0.45] adjust=False |
| radial | radius_blur | lut.value=[1.2]; lut.factor=[1.5]; lut.count=[15.0]; lut.rotateAlpha=[0.7]; lut.is_flip_v=[0.0] |
| soft | GLITCH | lut.time=[0.8]; lut.value=[1.0] adjust=False |
| softchirp | noise | lut1.intensity=[1.0]; lut3.intensity=[1.0]; lut4.intensity=[1.0] |
| softlight | light | lut1.intensity=[1.0] |
| three | 3x3 | lut.intensity=[0.15] adjust=False |
| tv | 旧电视 | lut.iTime=[1.0]; lut.value=[1.0] adjust=False |
| two | 2x2 | lut.intensity=[0.1] adjust=False |
| vertical | scan_v | lut.intensity=[0.5] adjust=False |
| vortex | 旋涡 | lut.centerX=[0.5]; lut.centerY=[0.5]; lut.radius=[0.5]; lut.angle=[0.5] adjust=False |
| wave | wave | lut.iTime=[0.6]; lut.effectValue=[0.8] adjust=False |

其中 `filmone` / `filmtwo` 的 distanceX/Y、distanceX_H/Y_H、imageWidth/Height 是贴图在画面上的**摆放坐标**（如 filmone lut2：distanceX=64.0、distanceY=64.0、imageWidth=1293.0、imageHeight=172.0），不是调节曲线；`radial`（value=1.2、factor=1.5、count=15.0、rotateAlpha=0.7）、`vortex`（centerX/Y=0.5、radius=0.5、angle=0.5）、`kaleidoscope`（sides=3.0）等是几何特效参数。**没有任何一项对应亮度/对比度/锐化/去雾滑杆。**

### 3.5 未找到的数值表（明说）

- 锐化核 / 锐化强度映射表：无。
- 结构（structure）参数表：无；assets 全文检索 `structure` 仅命中无关内容（见 §4，arsc 中 0 命中）。
- 清晰度（clarity）/ 去雾（dehaze）曲线或强度表：无；`FILTER_TYPE_*` 中无对应 type。
- 黑点 / 白点 / 色阶 / 曲线控制点表：无。
- 噪点 / 颗粒强度表：无。
- 滤镜强度随滑杆变化的曲线：无；`intensity` 恒为 1.0。
- 美颜各子项（磨皮/美白/瘦脸等）默认值/范围表：无。

## 4. res/ 与 resources.arsc 里的调节项中文名

- `res/` 下**没有 `values/` 目录**（无 `strings.xml` 等解码后文本）；`res/layout/*.xml`（如 `pe_layout_filtershow_resolution_layout.xml`、`gallery_adjust_layout.xml`、`collage_type_adjustment_layout.xml`）均为**二进制 AXML**（文件头 `03 00 08 00`），本任务未解析 AXML——布局中 label 与滑杆的绑定关系需 DEX 侧确认。
- `resources.arsc`（14,702,792 B）字符串池为 UTF-8 编码；下表计数为**该中文词在整个 arsc 文件中的 UTF-8 字节出现次数**（含简/繁/多语言重复，非去重后的字符串资源条数；同一词条在简体与繁体 locale 中各出现一次即计 2 次）。上下文引文来自相邻字符串的实测片段。

### 4.1 找到的

| 中文名 | arsc 出现次数 | 上下文证据（实测片段） | 备注 |
|---|---:|---|---|
| 亮度 | 8 | 独立词条 `亮度`、`亮度调节`（另有繁体 `亮度調整`）；描述句 `提高亮度，缤纷色彩`、`增强：对图片进行提升亮度处理` | 有独立调节项字符串 |
| 对比度 | 2 | 独立词条 `对比度`；描述句 `优化色彩，增强对比度` | 有独立调节项字符串 |
| 饱和度 | 2 | 独立词条 `饱和度` | 有独立调节项字符串 |
| 自然饱和度 | 1 | 独立词条 `自然饱和度`（与 §2 的 `FILTER_TYPE_NATURALSATURATION` 对应） | 有独立调节项字符串 |
| 色温 | 2 | 独立词条 `色温` | 有独立调节项字符串 |
| 色调 | 5 | 独立词条 `色调`；描述句 `亮暖色调，轻柔温馨`、`沉稳色调，凸显力量感` | 有独立调节项字符串 |
| 高光 | 2 | 独立词条 `高光` | 仅词条本身，未见滑杆上下文；另有无关 `儿童高光记录` | 有词条，未证实滑杆绑定 |
| 阴影 | 6 | 独立词条 `阴影`；功能描述 `去除阴影：对图片阴影区域做自动检测并去除`、`AI智能识别阴影区域，一键去除多余影子` | 词条存在，但上下文是“去除阴影”功能，非 §2 的 SHADOW 滑杆 |
| 曝光 | 6 | 独立词条 `曝光`；另有 `曝光时间`、`曝光过度，无法增加光线效果`（光效功能，非调节滑杆） | 有词条；`曝光过度…` 属于光效限制提示 |
| 暗角 | 1 | 独立词条 `暗角`（与 §2 的 `FILTER_TYPE_DARKCORNER` 对应） | 有独立调节项字符串 |
| 色相 | 1 | 独立词条 `色相`（繁体/日文 locale 另有 `色相`） | 有词条 |
| 白平衡 | 1 | 独立词条 `白平衡` | 有词条；§2 预设中无对应 type |
| 肤色 | 1 | 独立词条 `肤色` | 有词条；§2 预设中无对应 type |
| 褪色 | 1 | 独立词条 `褪色`（与 §2 的 `FILTER_TYPE_COLORFADING` 对应） | 有词条；但 §2 中 21 个滤镜的褪色值全部为 0 |
| 锐度 | 1 | 独立词条 `锐度`（字母序邻接 `锁屏壁纸`、`键盘`、`镜像`） | 仅词条本身，无滑杆上下文；§2 预设用的是 `SHARPEN` 而非“锐度” |
| 去雾 | 2 | `去雾`、`去雾修复已完成`（功能名 + 完成提示） | 仅作为 AI 修复功能名出现，**未见调节滑杆**；§2 预设中无对应 type |
| 清晰度 | 3 | 只出现在描述句中：`超清图像：提升图片画质清晰度及解像度并增加色彩增强的效果`、`图片最佳化：提升图片清晰度及解析度，并强化色彩` | **无独立 `清晰度` 词条**，仅为超清功能的描述语；§2 预设中无对应 type |
| 曲线 | 2 | 独立词条 `曲线` | 有词条；§2 预设中无对应 type，未见控制点表 |
| 滤镜 | 13 | 多处（滤镜名/分类相关） | 仅计数，不展开 |
| 调节 | 35 | 多处（如 `亮度调节`、`色彩强度调节`） | 仅计数 |

### 4.2 没找到的（arsc 全文 UTF-8 检索 0 命中）

| 中文名 | 出现次数 | 说明 |
|---|---:|---|
| 黑点 | 0 | 无该字符串；§2 预设中也无对应 type |
| 白点 | 0 | 同上 |
| 噪点 | 0 | 同上 |
| 晕影 | 0 | 同上（与“暗角”为不同词，暗角找到了，晕影没有） |
| 结构 | 0 | 同上；与此前 DEX 结论（滑杆值进 `nStructureStrength`）对照：**“结构”一词不在资源字符串中**，其 UI 名可能另有表述或根本无独立滑杆 |
| 锐化 | 0 | 同上；§2 预设 type 名是 `SHARPEN`，但中文“锐化”在 arsc 中 0 命中——UI 上可能显示为“锐度”（1 命中，见 §4.1）或另有名称 |
| 颗粒 | 0 | 同上 |

### 4.3 方法与局限

- 检索对象是 `resources.arsc` 原始字节（UTF-8 编码词条）；`strings -e l`（UTF-16LE）返回 0 行，属编码误判，已改用字节检索复核。
- 计数含多 locale 重复（如简体 `亮度调节` 与繁体 `亮度調整` 各计 1 次），**不是去重后的资源条数**；如需精确的 string 资源 ID 与 locale 映射，需 aapt2/apktool 解析 arsc（本任务未做）。
- res/layout 的 AXML 未解析：词条存在 ≠ 该词条绑定了某个调节滑杆；绑定关系归 DEX 任务。

## 5. 缺口与移交（给 DEX / native 任务）

1. **锐化算法不在 assets 中**：预设只给出 `FILTER_TYPE_SHARPEN` 的 6 个非零整数（20/2/20/30/30/30），无核、无曲线、无映射表；`structure` 一词在 assets/arsc 中 0 命中——滑杆值如何映射为 native 强度（此前 DEX 侧称 slider 进 `nStructureStrength`、`nSharpenStrength` 恒为 0），需 native `.so`（不在本包内，见 §0 第 7 条）确认。
2. **`_encrypt` 文件的解密**：100 个 `_encrypt` 文件（LUT、shader、贴图）均非明文；明文 `lut.png` 只有 40 个滤镜有，另 15 个滤镜的 LUT 只有加密版。解密方法不在 assets 中。
3. **`nti_beauty_lut.dat` 的结构**：大小与 `3×17³×4` 吻合但未证实；需 native 读取代码确认。
4. **`FILTER_TYPE_COLORTEMPERATURE` type_id=-100**：异常值，需 DEX 侧确认是否为哨兵/占位。
5. **HUE 色相的 value1/2/3 语义**：JSON 只给三元组，未注明哪一元是色相偏移/饱和度/明度；`COLOR_BALANCE` 的 low/mid/hight 三元组同理——需引擎代码确认。
6. **arsc 字符串到滑杆的绑定**：`res/layout` 为二进制 AXML，本任务未解析；`亮度/对比度/...` 等词条与 §2 type_id 的对应关系是按名称推断，未经布局/代码证实。

## 附录：关键文件哈希

| 文件 | 大小 | SHA-256 |
|---|---|---|
| `assets/search/photoeditoradjustparams.json` | 92.6 KB | `495e0bc8e56e3fc3f633a49d2da41bd66069a91cde0b605bfe2b3470b4ac250b` |
| `assets/search/photoeditoradjustparams_ex.json` | 92.7 KB | `c5cd928e2c199e3181fd1b318ebac1f71ba4d98b483417de116d1f028be4a488` |
| `assets/search/photoeditorlabel.json` | 20.4 KB | `21878f54c2e07455ec796abb81e590a5025ccfa6785e22c947362e34193a6957` |
| `assets/artfilter/com.vivo.gallery.artfilter.json` | 920 B | `ee0dfc27b231019c1324c1eeda3ad80934cbf84bf6ef696591c63536c45806a6` |
| `assets/beauty/nti_beauty_lut.dat` | 57.6 KB | `f00cdf83d6d43ec040d1c32fe2c8de58f776aedd983ae43b488d64cb539a0007` |

---
调查员注：本文件全部数值均由脚本直接读取 JSON/PNG/二进制生成（`photoeditoradjustparams.json` 21 滤镜 × 14 分量、HUE 189 行、COLOR_BALANCE 63 行无省略）；除 §4 词条与 type 的中文对应为按名推断外，未引入推测数值。
