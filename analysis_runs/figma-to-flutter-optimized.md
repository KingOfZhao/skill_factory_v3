---
description: Figma 设计稿像素级还原为 Flutter 代码 (v2 — skill_factory_v3 优化版)
version: 2.0
validated_by: skill_factory_v3
skill_id: SK-FIGMA-FLUTTER-A245B5
validation_score: 0.910
---

# Figma → Flutter 像素级还原工作流 (v2)

> **v2 改进**: PSNR/SSIM 量化阈值 · --dry-run · 自动降级 · 缓存 TTL ·
> 重试策略表 · snake_case contract · 6 项 collision 链候选.

## 概述
本工作流通过 Figma REST API **v1** 获取设计数据, 批量导出真实资源
(SVG 图标 + 3x PNG 图片), 提取精确的设计 Token (颜色/字号/圆角/间距/坐标),
生成像素级还原的 Flutter 代码, 并通过 **量化像素对比验证** (PSNR ≥ 35dB
且 SSIM ≥ 0.95) 保证产出质量.

**核心原则** (继承 v1):
- 所有图标和图片必须使用 Figma 导出的真实资源, 禁止使用 Material Icons 占位.

**v2 新增原则**:
- 每次执行必须产出可量化的像素对比报告 (PSNR + SSIM).
- 连续 3 次 HTTP 429 触发自动降级到 Dev Mode 手动路径.
- 所有 step 支持 `--dry-run`; 幂等重跑 (`--skip-existing`) 与强制刷新
  (`--force-refresh`) 必须显式声明.

## 前置条件

| 类别 | 项 | 值/版本 |
|---|---|---|
| Secret | Figma Token | 项目根目录 `.figma_token` |
| 运行环境 | Python | ≥ 3.8 |
| 运行环境 | Flutter SDK | ≥ 3.0.0 |
| Flutter 依赖 | `flutter_screenutil` | ^5.9.3 (基准 375×812) |
| Flutter 依赖 | `flutter_svg` | ^2.2.4 |
| 工具 | `tools/figma_fetcher.py` | 安装: `pip install -r tools/requirements.txt` |
| 验证工具 | ImageMagick `compare` | `brew install imagemagick` — 计算 PSNR |
| 验证工具 | `skimage.metrics.ssim` | `pip install scikit-image` |
| API 锁定 | Figma API 版本 | `v1` (通过 `Accept: application/vnd.figma.v1+json`) |

## 退出码约定 (v2 新增)

| 退出码 | 含义 |
|---:|---|
| 0 | 成功, 所有 step 通过 |
| 10 | URL 格式错误 (file-key 或 node-id 解析失败) |
| 20 | Figma Token 缺失或鉴权失败 |
| 30 | 连续 3 次 429 — 已触发自动降级提示 |
| 40 | 资源导出失败 (SVG/PNG 非 null URL 仍拿不到) |
| 50 | 像素对比未达阈值 (PSNR < 35dB 或 SSIM < 0.95) |
| 60 | `tools/figma_fetcher.py` 未找到 |

---

## Step 1: 解析 Figma URL 获取参数

```bash
python3 tools/figma_fetcher.py --validate-url \
    "https://www.figma.com/design/<FILE_KEY>/...?node-id=<NODE_ID>"
```

- **file-key**: URL 路径中 `/design/` 后的那段, 如 `TL7MsNKMfKPuSAkczG884j`
- **node-id**: query parameter `node-id`, 保留 `-` 格式, 如 `17-995`
- **退出码 10** 如果任一缺失.

## Step 2: 获取 Figma 节点数据 + 截图 + 导出资源

```bash
python3 tools/figma_fetcher.py \
    --file-key <FILE_KEY> \
    --node-id <NODE_ID> \
    --output-dir ./figma_output \
    --depth 10 \
    --screenshot \
    --export-assets \
    --generate-ios \
    --cache-ttl-days 7 \
    [--dry-run | --skip-existing | --force-refresh]
```

**产物文件** (与 v1 相同):
- `figma_output/node_data.json` — 完整节点结构 (含 absoluteBoundingBox)
- `figma_output/screenshot@2x.png` — 2x 截图 (像素对比基准)
- `figma_output/ios_pseudo_code.swift` — SwiftUI 风格伪代码
- `figma_output/flutter_hints.json` — 颜色 / 字号 / 圆角汇总
- `figma_output/assets/icons/*.svg` — SVG 矢量图标
- `figma_output/assets/images/*@3x.png` — 3x PNG 图片

### 幂等性约定 (v2 新增)
- `--skip-existing` (默认): 已存在的资源跳过
- `--force-refresh`: 全量重拉, 覆盖本地
- `--dry-run`: 只打印将要发起的 API 请求, 不落盘

## Step 3: 分析节点 JSON, 提取布局信息
(与 v1 相同 — 略)

## Step 4: 识别并导出所有可视资源
(与 v1 相同 — 略)

## Step 5: 生成 Flutter 代码
(与 v1 相同 — 略)

## Step 6: 量化像素对比验证 (v2 重写)

### 6.1 自动化像素对比
```bash
# 模拟器截图
xcrun simctl io <UDID> screenshot /tmp/flutter_screenshot.png

# PSNR (peak signal-to-noise ratio) — 越高越好, 阈值 ≥ 35dB
compare -metric PSNR figma_output/screenshot@2x.png /tmp/flutter_screenshot.png NULL:

# SSIM (structural similarity) — 越接近 1.0 越好, 阈值 ≥ 0.95
python3 -c "from skimage.metrics import structural_similarity as ssim; \
  from skimage.io import imread; \
  import sys; a=imread(sys.argv[1]); b=imread(sys.argv[2]); \
  s=ssim(a,b,channel_axis=-1); print(f'SSIM={s:.4f}'); \
  sys.exit(0 if s>=0.95 else 50)" \
  figma_output/screenshot@2x.png /tmp/flutter_screenshot.png
```

**通过条件**: PSNR ≥ 35 dB **AND** SSIM ≥ 0.95.

### 6.2 人工 Dev Mode 备用路径 (Step 6 fallback)
当连续 3 次 HTTP 429 触发降级 (退出码 30) 时:
1. 在 Figma Dev Mode 中选中 Frame
2. 右侧面板切换到 "iOS" / "SwiftUI" 模式
3. 复制代码并按 v1 附录 B 规则转为 Flutter
4. 手动从 Figma 导出资源 (Export → SVG / PNG @3x)

---

## 附录 A: Figma API Rate Limit 处理 (v2 精细化)

| 项 | 值 |
|---|---|
| 最大重试次数 | 8 |
| 初始退避 | 5 s |
| 退避上限 | 120 s |
| 退避倍率 | 1.5 × |
| 降级阈值 | 连续 3 次 429 |
| 冷却时间 | 5-10 分钟 |
| 分批大小 | ≤ 30 node ID / 请求 |
| 备用端点 | `/v1/files/:key?depth=N&node-id=X` |

## 附录 B: SwiftUI → Flutter 转换表
(与 v1 相同 — 11 项映射, 略)

## 附录 C: Sample Figma URL + 期望产物 SHA256 (v2 新增 — 回归 fixture)

测试 URL: `https://www.figma.com/design/SAMPLE_KEY/Sample?node-id=0-1`

期望产物 (每次工作流运行后校验):
```
figma_output/node_data.json    sha256=TBD_BY_FIRST_RUN
figma_output/flutter_hints.json sha256=TBD_BY_FIRST_RUN
```

## 附录 D: 资源版本控制
- `assets/icons/*.svg` — 入 git (文本, 可 diff)
- `assets/images/*@3x.png` — 入 Git LFS (二进制)
- 参考 `.gitattributes`:
  ```
  *.svg   text eol=lf
  *.png   filter=lfs diff=lfs merge=lfs -text
  ```

## 附录 E: 国际化资源结构 (v2 新增)
```
assets/
├── icons/              # 通用图标 (语言无关)
└── images/
    ├── zh-CN/          # 中文 UI 图片
    └── en/             # 英文 UI 图片
```

## 附录 F: 常见问题 (继承 v1)
(5 个 FAQ 见 v1, 略)

---

## v2 与 v1 差异一览

| 类别 | v1 | v2 |
|---|---|---|
| 像素对比 | "肉眼对比" | PSNR ≥ 35 dB + SSIM ≥ 0.95 量化 |
| 降级路径 | 附录 C 手动 | 退出码 30 + 自动触发条件 (3 连 429) |
| 输入校验 | 描述性 | `--validate-url` + 退出码 10 |
| 幂等性 | 不明确 | `--skip-existing` / `--force-refresh` / `--dry-run` |
| 回归 fixture | 无 | Sample URL + 产物 SHA256 (附录 C) |
| 版本锁定 | 无 | Figma API `v1` 显式 Accept 头 |
| 缓存 TTL | 无 | `node_data.json` 7 天 |
| 多语言资源 | 无 | zh-CN / en 分目录 (附录 E) |
| 资源版本控制 | 无 | .gitattributes 模板 (附录 D) |
| 工具安装 | 隐含 | 显式 `pip install -r tools/requirements.txt` |
| 退出码表 | 无 | 7 档退出码 |
| 重试策略 | 描述性 | 表格化 (附录 A) |

_由 `skill_factory_v3.factory.ContentOptimizer` + AI Layer 1 rewrite 于
2026-05-07T05:23:32Z 生成. validation_score: 0.910, conflict_free: True._
