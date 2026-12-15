# 标准装置 SVG 图元库、自检清单与合成示例（v5）

## 一、可复用科研装置 SVG 图元（嵌入 `<g id="layer-units">`）

> 所有文本保持 `<text>` 可编辑并预留 `>= 14px` 内边距；设备名称、端口与温压流量数值必须严格来自 `/input` 材料。

### 1. 管式/固定床反应器（含外置加热套与催化床层）
```xml
<g id="unit_reactor">
  <rect x="420" y="185" width="144" height="226" rx="12" fill="none" stroke="#D95F02" stroke-width="2" stroke-dasharray="7 4"/>
  <rect x="440" y="205" width="104" height="186" rx="8" fill="#EFF6FF" stroke="#0072B2" stroke-width="2"/>
  <rect x="448" y="274" width="88" height="52" rx="4" fill="#F5F3FF" stroke="#8B5CF6" stroke-width="1.6"/>
  <text x="492" y="242" text-anchor="middle" font-size="14" font-weight="600" fill="#1E293B">Fixed-Bed Reactor</text>
  <text x="492" y="305" text-anchor="middle" font-size="12" fill="#4C1D95">Catalyst Bed</text>
</g>
```

### 2. 冷凝分离器 / 分离柱（内嵌蛇管轮廓）
```xml
<g id="unit_condenser">
  <rect x="680" y="215" width="116" height="156" rx="16" fill="#ECFDF5" stroke="#009E73" stroke-width="2"/>
  <path d="M706 240 L770 260 L706 280 L770 300 L706 320" fill="none" stroke="#0072B2" stroke-width="2"/>
  <text x="738" y="352" text-anchor="middle" font-size="13" fill="#065F46">Condenser</text>
</g>
```

### 3. 质量流量计（MFC）、泵阀与传感仪表徽章
```xml
<g id="unit_mfc">
  <rect x="180" y="268" width="116" height="58" rx="8" fill="#F8FAFC" stroke="#0072B2" stroke-width="2"/>
  <text x="238" y="302" text-anchor="middle" font-size="13" fill="#0F172A">MFC-1</text>
</g>
<g id="unit_valve">
  <polygon points="340,285 362,297 340,309" fill="#FFFFFF" stroke="#334155" stroke-width="1.8"/>
  <polygon points="384,285 362,297 384,309" fill="#FFFFFF" stroke="#334155" stroke-width="1.8"/>
  <text x="362" y="328" text-anchor="middle" font-size="11.5" fill="#475569">Valve V1</text>
</g>
<g id="unit_sensor">
  <circle cx="612" cy="205" r="24" fill="#F1F5F9" stroke="#475569" stroke-width="1.8"/>
  <text x="612" y="210" text-anchor="middle" font-size="12" font-weight="600" fill="#334155">TC-1</text>
</g>
```

### 4. 技术路线阶段泳道卡（`Phase -> Method -> Milestone`）
```xml
<g id="phase_card_1">
  <rect x="64" y="110" width="330" height="196" rx="10" fill="#F8FAFC" stroke="#334155" stroke-width="1.8"/>
  <rect x="64" y="110" width="330" height="38" rx="10" fill="#1E3A8A"/>
  <text x="229" y="134" text-anchor="middle" font-size="14" font-weight="600" fill="#FFFFFF">Phase 1: Material Preparation</text>
  <text x="84" y="180" font-size="13" fill="#1E293B">Method: Hydrothermal synthesis</text>
  <text x="84" y="216" font-size="13" fill="#1E293B">Output: Pure-phase powder</text>
  <text x="84" y="256" font-size="12.5" font-weight="600" fill="#92400E">Milestone: Purity &gt;= 98%</text>
</g>
```

### 5. 光学 / 激光光路模块（光源 + 透镜/分束镜 + 探测器）
```xml
<g id="unit_optics">
  <rect x="120" y="250" width="110" height="46" rx="6" fill="#FFF7ED" stroke="#D95F02" stroke-width="2"/>
  <text x="175" y="278" text-anchor="middle" font-size="12.5" font-weight="600" fill="#9A3412">Laser Source</text>
  <ellipse cx="320" cy="273" rx="10" ry="34" fill="#E0F2FE" stroke="#0284C7" stroke-width="1.8"/>
  <text x="320" y="324" text-anchor="middle" font-size="11.5" fill="#334155">Lens L1</text>
  <rect x="405" y="251" width="44" height="44" fill="#F8FAFC" stroke="#475569" stroke-width="1.6"/>
  <line x1="405" y1="295" x2="449" y2="251" stroke="#475569" stroke-width="1.6" stroke-dasharray="4 3"/>
  <text x="427" y="314" text-anchor="middle" font-size="11.5" fill="#334155">BS</text>
  <rect x="520" y="250" width="106" height="46" rx="6" fill="#F1F5F9" stroke="#475569" stroke-width="2"/>
  <text x="573" y="278" text-anchor="middle" font-size="12.5" fill="#0F172A">Detector</text>
</g>
```

### 6. 电化学 / 生物反应池（三电极或培养腔）
```xml
<g id="unit_echem_cell">
  <rect x="420" y="220" width="160" height="145" rx="12" fill="#ECFEFF" stroke="#0891B2" stroke-width="2"/>
  <line x1="462" y1="196" x2="462" y2="322" stroke="#1E293B" stroke-width="4"/>
  <line x1="500" y1="196" x2="500" y2="322" stroke="#0F766E" stroke-width="4"/>
  <line x1="538" y1="196" x2="538" y2="322" stroke="#B45309" stroke-width="4"/>
  <text x="462" y="188" text-anchor="middle" font-size="11" fill="#1E293B">WE</text>
  <text x="500" y="188" text-anchor="middle" font-size="11" fill="#0F766E">RE</text>
  <text x="538" y="188" text-anchor="middle" font-size="11" fill="#B45309">CE</text>
  <text x="500" y="352" text-anchor="middle" font-size="12.5" font-weight="600" fill="#155E75">Reaction Cell</text>
</g>
```

### 7. 局部微尺度放大插窗（Zoom Inset）
使用虚线连接框（`stroke="#475569" stroke-dasharray="5 4"`）将核心反应区或电极界面引出至空白处的独立 `<g id="layer-insets">` 详图框，清晰展示微通道、膜层或催化界面。

---

## 二、16 项交付自检清单

1. **实体全溯源**：所有部件名、数量、端口、步骤号与里程碑均来自 `/input` 原材料。
2. **零脑补红线**：绝不虚构原文未写的泵、传感器、管线或温压数值。
3. **契约严格对齐**：`result.json` 完整保留 `/input/case.json` 的 `case_id` 与 `output_contract` 全字段。
4. **六流视觉双编码**：气/液/固/能/信号/回流废料颜色与线型清晰区分，且图例与正文 1:1 一致。
5. **正交端口对齐**：连线按端口正交走线，无反向箭头与悬空断头线。
6. **步骤连续递增**：流程图的 `Step 1..N` 与原文顺序逐条一致（`step_gaps == []`）。
7. **路线依赖显式**：技术路线图清晰呈现阶段目标、方法、输入输出、依赖与量化里程碑。
8. **局部放大详图**：存在微通道、催化床层或复杂装配时提供虚线放大插窗。
9. **框内零溢字**：`box_overflows == []`，文本框与边界保留 `>= 14px` 留白。
10. **管线零穿字**：`line_text_hits == []`，工况与流向标注避开线条置于空白侧。
11. **引用零悬空**：`broken_refs == []`，全部 `url(#...)` 均已在 `<defs>` 定义。
12. **PDF 几何眼清零**：`pdf_overlaps == []` 且 `pdf_clipping == []`。
13. **PNG 像素眼合格**：`png_blank == False` 且 `png_clipped == False`。
14. **中文字体可读**：核查 `env` 报告的 CJK 字体并在 PNG 中目检中文无方框乱码。
15. **保源改图与复用验证**：修改原图时保留未改对象 `id` 与样式，产出修订预览并通过 `inspect_fig.py diff` 记录变更。
16. **诚实降级与边界**：缺失参数标注 `"Not specified"` 并记入 `uncertainties`；若缺少矢量渲染器仅交付真实 `.svg` 并如实标注，绝不伪造 PDF/PNG。

---

## 三、[Synthetic Example — 仅作接口演示，严禁照抄入正式案例]

- **合成装置示例**：原文写明 `Step 1 进料气 CO2/H2 经 MFC-1 计量` → `Step 2 固定床反应器 (350 °C)` → `Step 3 冷凝分离器` 并由 `TC-1` 采集温度信号。在 `<g id="layer-units">` 中组合上方反应器、冷凝器、MFC 与传感器图元，用正交折线配 `arr-gas`/`arr-liquid`/`arr-signal` 连接端口，运行 `python3 -B /skills/weekly-skill/scripts/inspect_fig.py render --svg /app/output/setup.svg --out-dir /app/output --mode workflow` 验证 `passed: true`。
- **可选自动路线图示例**：复杂多分支技术路线可写 UTF-8 JSON（`title`, `nodes[{id, label, group, shape, source}]`, `edges[{from, to, kind, label, source}]`）调用 `python3 -B /skills/weekly-skill/scripts/diagram.py model.json /app/work/route` 快速出底稿。
