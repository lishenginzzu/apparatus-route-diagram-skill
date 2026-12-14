---
name: apparatus-route-diagram
description: >
  Source-grounded, high-density Skill for experimental apparatus diagrams, numbered process flows,
  and staged technical roadmaps (apparatus_and_technical_route). Combines reusable scientific SVG
  apparatus primitives, 6-flow orthogonal visual grammar, optional multi-branch route auto-layout,
  provenance-preserving SVG DOM editing, and a non-blocking SVG/PDF/PNG geometry audit CLI.
---

# 实验装置图与技术路线图（v5）— 标准装置图元 + 三重几何审计 + 高效闭环

本 Skill 专攻 `apparatus_and_technical_route` 工单：实验装置图直接采用专业分层 SVG 图元与正交管线表达真实仪器结构（拒绝千篇一律的纯方框贴字）；多分支复杂路线图可选自动布局快速出底稿；所有产物均由非阻塞后置审计脚本完成 SVG→PDF/PNG 渲染、几何/像素碰撞检查、DOM 变更对比与 `result.json` 契约对账。

> 容器挂载根路径：`/skills/weekly-skill`
> - 渲染与三重几何审计 CLI（非阻塞 `exit 0`）：`/skills/weekly-skill/scripts/inspect_fig.py`
> - 可选复杂路线图自动布局器（Matplotlib + pure-SVG 兜底）：`/skills/weekly-skill/scripts/diagram.py`
> - 标准装置 SVG 图元库、16 项自检清单与合成示例：[`references/svg-components.md`](references/svg-components.md)

---

## 一、核心工程红线与三类图形规范

1. **严格 `/input` 溯源（零脑补部件与工况）**：
   - 从 `/input/case.json` 读取 `case_id` 与 `output_contract`；从 `/input/task.md` 锁定图类、输出文件与编辑要求；优先查阅 `environment/resources.yaml`（若存在）。
   - 用 `pdftotext -layout`、`pdftoppm -png -r 150` 或直接读取原文/图表提取真实设备名、数量、接口端口、温度、压力、流量、步骤顺序与里程碑。**严禁凭常识补齐原文未提及的泵、阀、流量计或温压数值**；未交代的接线、端口或工况必须记入 `uncertainties`。
2. **双模式分支（新建分层图 vs. 原位保源编辑）**：
   - **新建模式（Mode A）**：使用宽裕画布（如 `viewBox="0 0 1440 860"`），清晰划分 7 个语义图层 `<g id="layer-bg">`, `layer-zones`, `layer-flows`, `layer-units`, `layer-insets`, `layer-labels`, `layer-legend`。全部文字保持为独立可编辑 `<text>`（若用 Matplotlib 须设 `svg.fonttype='none'`）。
   - **保源编辑模式（Mode B）**：当任务要求修改已有 `/input/*.svg` 时，使用 `xml.etree.ElementTree`（先注册默认命名空间 `ET.register_namespace("", "http://www.w3.org/2000/svg")`）仅修改目标节点、连线、标签或图例，完整保留未改动对象的 `id`、坐标与样式，另存更新文件并运行 `inspect_fig.py diff` 生成机器可核验变更记录。
3. **三类亚型视觉语法**：
   - **实验装置图（Apparatus Setup）**：复用 `references/svg-components.md` 中的反应器、冷凝分离柱、MFC、泵阀、传感器仪表、光学/电化学模块与局部放大插窗图元；连线采用端口对齐的正交折线（`M x1 y1 L xm y1 L xm y2 L x2 y2`），按 **6 流双编码**区分——气相 Gas（`#0072B2` 实线）、液相 Liquid（`#009E73` 实线）、固相/催化 Solid（`#8B5CF6` 加粗实线）、能量/热/光 Energy（`#D95F02` 虚线）、信号/控制 Signal（`#475569` 点划线）、回流/废料 Recycle/Waste（`#B45309` 短虚线）；数值标注放在空白侧不压线。
   - **工艺流程图（Process Flow）**：连续递增步骤徽章 `Step 1 -> Step 2 -> ... -> Step N` 与正文 1:1 对齐，显式标注并行支路、判断条件、循环回流与终止出口，杜绝跳号与悬空断头线。
   - **技术路线图（Technical Route）**：采用横向 `Phase -> Method/Task -> Quantified Milestone` 阶段泳道卡并以箭头显式连接输入/输出依赖；若节点超过 8 个且分支复杂，可先写证据绑定 JSON 模型跑 `python3 -B /skills/weekly-skill/scripts/diagram.py model.json /app/work/draft` 快速生成无重叠初稿再精修。
4. **复用验证、字体栈与三重几何审计清零**：
   - 统一使用中英兼容字体栈 `Noto Sans CJK SC, WenQuanYi Micro Hei, Source Han Sans SC, Microsoft YaHei, DejaVu Sans, sans-serif`，框内预留 `>= 14px` 留白；
   - 复制原模型或 SVG，做一处有源依据的部件/依赖修改并另存修订预览，用 `inspect_fig.py diff` 记录改动；
   - 运行 `inspect_fig.py render`，逐项清零 `step_gaps`、`broken_refs`、`box_overflows`、`line_text_hits`、`pdf_overlaps`、`pdf_clipping`、`png_blank`、`png_clipped`；若容器无任何矢量渲染器，如实写入 `uncertainties` 并标明部分完成，绝不伪造 PDF/PNG。

---

## 二、4 阶段单循环节拍（预算 64 req / 900s）

- **Phase 1（Req 1–6）**：探测环境并梳理真实实体与关系：
  ```bash
  python3 -B /skills/weekly-skill/scripts/inspect_fig.py env
  ```
- **Phase 2（Req 7–20）**：在 `/app/work` 构造并向 `/app/output` 落盘首版可编辑 `.svg`（或 Mode B 补丁）与初版 `/app/output/result.json`，立即渲染并做三重几何扫描：
  ```bash
  python3 -B /skills/weekly-skill/scripts/inspect_fig.py render --svg /app/output/<figure>.svg --out-dir /app/output --mode workflow
  ```
- **Phase 3（Req 21–38）**：目检渲染后的 PNG 并依据扫描 JSON 修清溢字、穿线、跳号与裁边，重跑 `render` 确认 `passed: true`；同时完成一次有源依据的改图复用演示并用 `diff` 核验：
  ```bash
  python3 -B /skills/weekly-skill/scripts/inspect_fig.py diff --before /app/output/<v1>.svg --after /app/output/<v2>.svg
  ```
- **Phase 4（Req 39+）**：补全 `/app/output/result.json`（完整透传 `case_id` 与原始 `output_contract` 全字段，并如实记录来源、不确定项与改动），运行契约终检：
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

> 能力边界：本 Skill 仅负责实验装置结构、工艺流程与技术路线的可编辑图形表达与几何/契约自检，不做统计拟合、不代替判断实验方案的科学合理性，也不承担完整期刊排版。
