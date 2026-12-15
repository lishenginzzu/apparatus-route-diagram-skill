---
name: apparatus-route-diagram
description: >
  Source-grounded, high-density Skill for experimental apparatus diagrams, numbered process flows,
  and staged technical roadmaps (apparatus_and_technical_route). Combines reusable scientific SVG
  apparatus primitives, 6-flow orthogonal visual grammar, optional multi-branch route auto-layout,
  provenance-preserving SVG DOM editing, and a non-blocking SVG/PDF/PNG geometry audit CLI.
---

# 实验装置图与技术路线图（v5.1）— 跨学科装置图元 + 三重几何审计 + 精准核对闭环

本 Skill 专攻 `apparatus_and_technical_route` 工单：实验装置图采用专业分层 SVG 图元与正交管线表达真实仪器结构（拒绝千篇一律的纯方框贴字）；多分支复杂路线图可选自动布局快速出底稿；所有产物由非阻塞审计 CLI 完成 SVG→PDF/PNG 渲染、几何/像素防重检测、DOM 变更对比与 `result.json` 契约对账。

> 容器挂载路径：`/skills/weekly-skill`
> - 渲染与三重几何审计 CLI（非阻塞 `exit 0`）：`/skills/weekly-skill/scripts/inspect_fig.py`
> - 可选复杂路线图自动布局器（Matplotlib + pure-SVG 兜底）：`/skills/weekly-skill/scripts/diagram.py`
> - 跨学科装置 SVG 图元库、16 项自检清单与合成示例：[`references/svg-components.md`](references/svg-components.md)

---

## 一、核心工程红线与三类图形规范

1. **严格 `/input` 溯源与契约对齐（零脑补、零命名冲突）**：
   - 从 `/input/case.json` 读取 `case_id` 与 `output_contract`；从 `/input/task.md` 锁定图类、目标文件名与编辑要求；优先查阅 `environment/resources.yaml`（若存在）。
   - 用 `pdftotext -layout`、`pdftoppm -png -r 150` 或直接读取原文/图表，**动手前先列出「部件总数与名称清单 + 有向端口连接表（起止/流向/工况数值）+ 缺失参数表」**。**严禁脑补原文未提的泵、阀、流量计或温压数值**；缺失项记入 `uncertainties`。
   - **严格服从 `task.md` 与 `output_contract` 规定的输出文件名与目录结构**，不覆盖或塞入与契约冲突的多余文件。
2. **双模式分支（新建分层图 vs. 原位保源编辑）**：
   - **Mode A（新建）**：宽裕画布（如 `viewBox="0 0 1440 860"`），划分 7 个语义图层 `layer-bg`, `layer-zones`, `layer-flows`, `layer-units`, `layer-insets`, `layer-labels`, `layer-legend`；全部文字保持可编辑 `<text>`（若用 Matplotlib 须设 `svg.fonttype='none'`）。
   - **Mode B（保源改图）**：修改已有 `/input/*.svg` 时，用 `xml.etree.ElementTree`（先调 `ET.register_namespace("", "http://www.w3.org/2000/svg")`）仅修改目标元素，完整保留未改对象的 `id`、坐标与样式，另存更新文件并跑 `inspect_fig.py diff`。
3. **三类亚型视觉语法**：
   - **实验装置图（Apparatus）**：复用 `references/svg-components.md` 的反应器、冷凝器、MFC/泵阀、传感器、光学光路、电化学/生物池与放大插窗图元；连线用端口对齐正交折线（`M x1 y1 L xm y1 L xm y2 L x2 y2`），按 **6 流双编码**区分——气相 Gas（`#0072B2` 实线）、液相 Liquid（`#009E73` 实线）、固相/催化 Solid（`#8B5CF6` 加粗实线）、能量/热/光 Energy（`#D95F02` 虚线）、信号/控制 Signal（`#475569` 点划线）、回流/废料 Recycle/Waste（`#B45309` 短虚线）；工况标在空白侧不压线。
   - **工艺流程图（Process Flow）**：连续递增步骤徽章 `Step 1 -> Step 2 -> ... -> Step N` 与正文 1:1 对应，显式标注并行支路、判断条件、循环回流与终止出口，杜绝跳号与断头线。
   - **技术路线图（Technical Route）**：横向 `Phase -> Method/Task -> Quantified Milestone` 阶段泳道卡配显式依赖箭头；若节点多于 8 个且分支复杂，可先写证据绑定 JSON 跑 `python3 -B /skills/weekly-skill/scripts/diagram.py model.json /app/work/draft` 快速出初稿再精修。
4. **字体栈、图例 1:1 一致与三重审计清零**：
   - 优先选用 `inspect_fig.py env` 返回的 `recommended_cjk_font`，字体栈写全 `Noto Sans CJK SC, Noto Sans CJK JP, WenQuanYi Micro Hei, WenQuanYi Zen Hei, Source Han Sans SC, AR PL UMing CN, Microsoft YaHei, SimHei, DejaVu Sans, sans-serif`，框内留白 `>= 14px`；
   - **图例必须与图中实际出现的流类型 1:1 一致**（不多画未出现的线条，也不漏画）；
   - 按任务要求（或在不冲突的前提下）复制模型/SVG 做一处有源依据的修改并输出修订预览，用 `inspect_fig.py diff` 记录改动；
   - 运行 `inspect_fig.py render` 清零 `step_gaps`、`broken_refs`、`box_overflows`、`svg_text_overlaps`、`line_text_hits`、`pdf_overlaps`、`pdf_clipping`、`png_blank`、`png_clipped`；缺渲染器时如实写进 `uncertainties`，绝不伪造 PDF/PNG。

---

## 二、4 阶段单循环节拍（预算 64 req / 900s）

- **Phase 1（Req 1–6）**：探测环境与可用 CJK 字体，梳理实体清单、有向连接与缺失项：
  ```bash
  python3 -B /skills/weekly-skill/scripts/inspect_fig.py env
  ```
- **Phase 2（Req 7–20）**：在 `/app/work` 构造并向 `/app/output` 落盘首版 `.svg`（或 Mode B 补丁）与初版 `/app/output/result.json`，立即渲染并扫描：
  ```bash
  python3 -B /skills/weekly-skill/scripts/inspect_fig.py render --svg /app/output/<figure>.svg --out-dir /app/output --mode workflow
  ```
- **Phase 3（Req 21–38）**：目检渲染后的 PNG 并对照实体清单逐项勾选（核对部件总数、每根箭头方向、步骤连续性、图例 1:1 一致性），清零扫描问题后重跑 `render`；按需完成改图复用演示并跑 `diff`：
  ```bash
  python3 -B /skills/weekly-skill/scripts/inspect_fig.py diff --before /app/output/<v1>.svg --after /app/output/<v2>.svg
  ```
- **Phase 4（Req 39+）**：补全 `/app/output/result.json`（完整透传 `case_id` 与 `output_contract` 全字段，记录来源、不确定项与改动），终检契约与非空产物：
  ```bash
  python3 -B /skills/weekly-skill/scripts/inspect_fig.py verify --result /app/output/result.json --case /input/case.json --out-dir /app/output
  ```

---

## 三、开箱即用 6 流 `<defs>` 箭头定义（直接复用）

```xml
<defs>
  <marker id="arr-gas" viewBox="0 0 10 10" refX="8.5" refY="5" markerWidth="7" markerHeight="7" orient="auto"><path d="M0 1 L9 5 L0 9 Z" fill="#0072B2"/></marker>
  <marker id="arr-liquid" viewBox="0 0 10 10" refX="8.5" refY="5" markerWidth="7" markerHeight="7" orient="auto"><path d="M0 1 L9 5 L0 9 Z" fill="#009E73"/></marker>
  <marker id="arr-solid" viewBox="0 0 10 10" refX="8.5" refY="5" markerWidth="7" markerHeight="7" orient="auto"><path d="M0 1 L9 5 L0 9 Z" fill="#8B5CF6"/></marker>
  <marker id="arr-energy" viewBox="0 0 10 10" refX="8.5" refY="5" markerWidth="7" markerHeight="7" orient="auto"><path d="M0 1 L9 5 L0 9 Z" fill="#D95F02"/></marker>
  <marker id="arr-signal" viewBox="0 0 10 10" refX="8.5" refY="5" markerWidth="6.5" markerHeight="6.5" orient="auto"><path d="M0 1.5 L8.5 5 L0 8.5 Z" fill="#475569"/></marker>
  <marker id="arr-recycle" viewBox="0 0 10 10" refX="8.5" refY="5" markerWidth="7" markerHeight="7" orient="auto"><path d="M0 1 L9 5 L0 9 Z" fill="#B45309"/></marker>
</defs>
```

> 能力边界：仅负责装置结构、工艺流程与技术路线的可编辑图形表达与几何/契约自检，不做统计拟合、不代替判断实验方案的科学合理性，也不承担完整期刊排版。
