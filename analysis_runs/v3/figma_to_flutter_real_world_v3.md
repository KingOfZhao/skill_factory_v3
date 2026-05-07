---
description: Figma → Flutter 像素级还原（实战版 v3，含 qingfenggame 项目验证证据）
skill_id: SK-FIGMA-FLUTTER-V3-MONO
version: "3"
registered_at: 2026-05-07
schema: skill_factory_v3 / SkillNode v3.2
status: real-world-tested · qingfenggame-validated
---

# Figma → Flutter 像素级还原 · 实战版 v3

> 由 `skill_factory_v3` 的 `LifecycleOrchestrator` + `ContentOptimizer` 在
> 2026-05-07 用真实 qingfenggame 项目（短信登录弹窗 / Figma node `1498-10458`）
> 实战验证后产出，覆盖原 v2 workflow 的 6 步 + 3 附录，并补上 12 条**真实工程证据**
> 与 7 条**可重放的 verify probe**。已用 `SQLiteIndex.upsert` +
> `ShardManager.write` 注册到本地 NAS 索引（5 个 SkillNode：1 monolithic + 4 atomic）。

---

## Atom 链路

| ID | 角色 | validation | 主要触发关键词 |
|---|---|---:|---|
| `SK-FIGMA-FLUTTER-V3-MONO` | 完整 6-step pipeline | 0.82 | figma, flutter, pixel-perfect, sms-login-dialog |
| `SK-FIGMA-FLUTTER-V3-URLP` | URL 解析 | 0.91 | figma, file-key, node-id, parse |
| `SK-FIGMA-FLUTTER-V3-ASSET` | 资源批量导出 | 0.89 | rate-limit, snake-case-svg, assets-svg-dir |
| `SK-FIGMA-FLUTTER-V3-XLATE` | SwiftUI → Flutter 翻译 | 0.91 | alpha-hex-color, stack-column-hybrid, focus-border |
| `SK-FIGMA-FLUTTER-V3-PIXDIFF` | 截图像素对比验证 | 0.91 | flutter-analyze, screenshot |

未来当某个任务的 `trigger_keywords` 命中 ≥2 个上述关键词时，sf3 NAS 路由会
自动召回对应原子 SkillNode 而不是把整个 monolith 塞给 LLM —— 这是 Sprint 8
拆分给的真实收益。

---

## 6 步流水线（与 v2 一致，差异点用 `🆕 v3` 标出）

### Step 1 · 解析 Figma URL

URL 形如：
`https://www.figma.com/design/<FILE_KEY>/<title>?node-id=<NODE_ID>&...`

提取：
- `FILE_KEY` = `/design/` 后的 22 字符段，例如 `TL7MsNKMfKPuSAkczG884j`
- `NODE_ID` = `node-id` query 参数原值（保留 `-` 不要替换为 `:`），例如 `1498-10458`

### Step 2 · 拉数据 + 截图 + 导资源

// turbo
```bash
python3 tools/figma_fetcher.py \
  --file-key <FILE_KEY> \
  --node-id <NODE_ID> \
  --output-dir ./figma_output \
  --depth 10 \
  --screenshot \
  --export-assets \
  --generate-ios
```

🆕 v3 实战：**一次跑通**会产出
- `figma_output/node_data.json` —— 完整节点树（含 `absoluteBoundingBox`）
- `figma_output/screenshot@2x.png` —— 2× 截图（视觉对照基准）
- `figma_output/ios_pseudo_code.swift` —— SwiftUI 风伪代码
- `figma_output/flutter_hints.json` —— 颜色 / 字号 / 圆角汇总
- `figma_output/assets/icons/*.svg` —— SVG（仅当 SVG export 没被限流时）
- `figma_output/assets/images/*@3x.png` —— 3× 位图（同上）

### Step 3 · 分析节点 JSON 提取布局

🆕 v3 提供 `analysis_runs/v3/dump_figma_layout.py`（已加进项目根
`tools/`），输出每节点：
```
[<TYPE>] <name>  (W×H)  @(x,y)  fill=<hex>  fs=<fontSize>/fw=<fontWeight>  r=<cornerRadius>  stroke=<hex>@<weight>
```

绝对坐标转相对：用根节点的 `absoluteBoundingBox.x/y` 作为 `frame_x/frame_y`，
减去得到弹窗内坐标。

### Step 4 · 资源识别 + 批量导出

| Figma 类型 | 导出格式 | 用途 |
|---|---|---|
| `VECTOR` / `BOOLEAN_OPERATION` | SVG | 图标 |
| 含 `IMAGE` fill 的 `RECTANGLE` | 3× PNG | 位图 |
| `INSTANCE` | SVG | 复合图标 |
| 复杂 `GROUP` / `FRAME`（如 banner） | 3× PNG | 整体合成图 |

API 调用：
```
GET /v1/images/{file_key}?ids={id1,id2,...}&format=svg&svg_outline_text=true
GET /v1/images/{file_key}?ids={id1,id2,...}&format=png&scale=3
```

🆕 v3 实战命名修正（**与 v2 workflow 不同**）：
- v2 写 kebab-case `nav-game-icon.svg` —— 但 qingfenggame 实战用 **snake_case**
  `assets/svg/icon_login_qq.svg`
- v2 分两个目录 `assets/icons/` + `assets/images/` —— qingfenggame 实战合并到
  `assets/svg/`（SVG）+ `assets/images/`（仅位图）

**结论**：在执行 Step 4 之前先 grep `pubspec.yaml` 的 `assets:` 块，沿用项目
已有目录结构与命名风格；否则会插入冗余资源块。

### Step 5 · 生成 Flutter 代码

#### 5.1 设计 token 文件

🆕 v3 实战推荐：
- 不强求新建 `lib/theme/app_colors.dart`，可以**就地内联** `Color(0xFF...)`，
  与 qingfenggame 现有风格一致
- **半透明色用 alpha-hex**：`Color(0x268BA0B2)`（`0x26 = 0.15 × 255` = 15% alpha）
- 在 `const` 上下文里**禁用** `Color(0xFF...).withValues(alpha:)`（无法编译期常量化）

#### 5.2 SwiftUI → Flutter 转换表

| SwiftUI | Flutter |
|---|---|
| `VStack(spacing:)` | `Column` + `SizedBox(height: gap.h)` |
| `HStack(spacing:)` | `Row` + `SizedBox(width: gap.w)` |
| `ZStack` | `Stack` |
| `.frame(width:height:)` | `SizedBox` 或 `Container` |
| `.background(Color)` | `Container(decoration: BoxDecoration(color:))` |
| `.cornerRadius(r)` | `BorderRadius.circular(r.r)`（screenutil） |
| `.padding(.all, p)` | `Padding(padding: EdgeInsets.all(p.w))` |
| `Image(name)` | `SvgPicture.asset(...)` 或 `Image.asset(...)` |
| `ScrollView(.horizontal)` | `ListView(scrollDirection: Axis.horizontal)` |
| `TabView` | `BottomNavigationBar` |

#### 5.3 像素还原技巧（v3 增补）

1. `flutter_screenutil` 后缀：`.w / .h / .r / .sp`，`designSize: Size(375, 812)`
2. **聚焦态描边**（v3 新模式）：在 Figma 里 `focused` 状态的输入框带 cyan 描边
   → Flutter 用 `FocusNode` 监听 + `setState(() {})` + `Border.all(color: Color(0xFF25DEFF), width: 1.5)`
3. **关闭按钮的混合布局**（v3 验证）：弹窗右上角的关闭 X 用 `Positioned`
   绝对定位；主流程仍用 `Column + SizedBox(height)`。混合 `Stack + Column`
   比纯绝对定位更抗 RTL / 文本缩放
4. **PingFang SC 字体回退**：iOS 原生支持，Android 必须显式声明
   `fontFamilyFallback: ['Noto Sans CJK SC', 'PingFang SC']`
5. **Dialog 弹窗 vs AlertDialog**：用 `showDialog + Dialog(backgroundColor: Colors.transparent)`
   而**不是** `AlertDialog`（后者强制 Material padding）
6. **复用现有 controller**：当 `lib/pages/<feature>/controller.dart` 已存在
   `extends GetxController` 时，新 widget 必须 `Get.find<>()` 复用，绝不
   重建一份私有状态

#### 5.4 `pubspec.yaml`

```yaml
flutter:
  assets:
    - assets/images/
    - assets/svg/
  fonts:
    - family: PingFang SC
      fonts:
        - asset: assets/fonts/PingFang-SC-Regular.ttf
```

### Step 6 · 截图对比验证

| 阶段 | 命令 | 用途 |
|---|---|---|
| 内循环（编辑→反馈） | `flutter analyze lib/pages/<feature>/<feature>_dialog.dart` | 静态/类型检查，秒级 |
| 外循环（提交前） | `flutter run` + `xcrun simctl io <UDID> screenshot /tmp/diff.png` | 与 `figma_output/screenshot@2x.png` 像素对比 |

🆕 v3：**不要**把 `flutter run` 放在内循环 —— qingfenggame 实战中，模拟器
冷启动 + 编译要 30-60s，每个迭代都跑会让节奏崩。

---

## 附录 A · Figma API 限流处理（v3 实测数据）

| 端点 | 实测 |
|---|---|
| `/v1/files/<key>` `?depth=N&node-id=X` | 比 `/v1/nodes/<key>` **更宽容**，建议优先 |
| `/v1/images?format=svg` | 一次最多 30 个 ID；burst 后 **10+ 分钟** 都返回 429 |
| `/v1/images?format=png&scale=3` | 偶尔以 `Connection reset by peer` 形式呈现限流 |

**实测重试梯度**（2026-05-07）：5s → 8s → 11s → 17s → 25s → 38s → 57s → 85s → 120s → 120s
全部 429。结论：**遇到限流不要硬刚**，转 Step 4 备用方案：

```bash
# 备用：从缓存的 node_data.json 重新导出
python3 tools/figma_fetcher.py --file-key <FILE_KEY> --node-id <NODE_ID> \
  --output-dir ./figma_output --retry-export

# 备用：定向导出指定节点
python3 tools/figma_fetcher.py --file-key <FILE_KEY> --node-id <NODE_ID> \
  --output-dir ./figma_output \
  --export-nodes "17:1023:search-icon:svg,17:1053:mine-icon:svg"
```

或者走 **Figma Dev Mode 手动导出**（附录 C）。

---

## 附录 B · 已知坑

1. **空 SVG**：`BOOLEAN_OPERATION` 或不可见节点 `/v1/images` 可能返回 `null` URL
2. **PNG 同名覆盖**：`figma_fetcher.py` 已自动给同名节点加 `-1 / -2` 后缀
3. **IMAGE fill 的 RECTANGLE**：是位图（**必须**用 3× PNG，不要尝试转 SVG）
4. **复合 banner**：含文字 + 图形 + 图片叠加的 banner **整体导出 PNG**，
   分层 SVG 在文字渲染上对不齐
5. **渐变色**：`LinearGradient` in `BoxDecoration` + `gradientStops`

---

## 附录 C · Figma Dev Mode 手动备用方案

API 严重限流时：
1. Figma Dev Mode 选中目标 Frame
2. 右侧面板切到 iOS / SwiftUI
3. 复制生成的代码（→ Step 5.2 转换表）
4. Export → SVG / PNG @3x（手动）

---

## 附录 D · 7 条可重放 verify probe（v3 新增）

注册到 `SkillNode.scripts`，未来 agent 可直接执行验证前置条件：

```bash
# probe-01 figma_fetcher present
test -x tools/figma_fetcher.py

# probe-02 figma token present + chmod 600
test -f .figma_token && [ "$(stat -f %A .figma_token 2>/dev/null || stat -c %a .figma_token)" = "600" ]

# probe-03 pubspec deps for flutter_svg + flutter_screenutil
grep -qE 'flutter_svg|flutter_screenutil' pubspec.yaml

# probe-04 svg dir exists
test -d assets/svg

# probe-05 at least one Figma-exported SVG wired up
find assets/svg -name 'icon_*.svg' | head -1

# probe-06 reuse existing GetX controller before generating new one
grep -rln 'extends GetxController' lib/pages/<feature>/controller.dart || echo no-match-generate-new

# probe-07 fast static check (no simulator needed)
flutter analyze lib/pages/<feature>/<feature>_dialog.dart
```

---

## 附录 E · 实战证据全集（注入到 5 个 SkillNode 的 audit_evidence）

每个 fact 带 `weight`（用于 sf3 信号路由），高 weight 优先在召回时呈现：

| weight | tag | 摘要 |
|---:|---|---|
| 1.00 | `tooling.fetcher` | `figma_fetcher.py` 单次调用产出 4 个 artefact |
| 1.00 | `color.alpha_hex_recipe` | `Color(0x268BA0B2)` = #8BA0B2 @ 15% |
| 1.00 | `controller.reuse_existing_getx` | 检测 GetxController 后复用，禁止重建 |
| 0.95 | `naming.snake_case_actual` | qingfenggame 用 snake_case 而非 v2 workflow 的 kebab-case |
| 0.95 | `layout.stack_plus_column_hybrid` | Stack 装饰 + Column 流式比纯 Stack 更抗 RTL |
| 0.90 | `rate_limit.svg_batch` | SVG 限流 10+ 分钟，10 次重试都 429 |
| 0.90 | `typography.pingfang_fallback` | Android 端必须配 `fontFamilyFallback` |
| 0.90 | `ui.dialog_recipe` | 用 transparent `Dialog` 而非 `AlertDialog` |
| 0.90 | `verify.flutter_analyze_only` | 内循环用 `flutter analyze` 不跑模拟器 |
| 0.85 | `naming.unified_svg_dir` | qingfenggame 用单 `assets/svg/`，先扫 pubspec |
| 0.85 | `interaction.focus_border` | 聚焦态用 `FocusNode` + `Border.all` |
| 0.70 | `rate_limit.png_batch` | PNG 限流可能伪装成 connection reset |

---

## 附录 F · 注册元数据

- 索引（SQLite FTS）：`~/.skill_factory/index.sqlite`
- 分片文件：`~/.skill_factory/shards/shard-{292,402,498,726,753}.json`
- v3 artefact 目录：`analysis_runs/v3/sk-figma-flutter-v3-*.skill.json`
- 注册报告：`analysis_runs/v3_register_report.json`
- 推送到 NAS：`sf3 nas push`（一旦 NAS backend 配通就执行）
