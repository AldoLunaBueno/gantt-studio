(() => {
  "use strict";

  const SPANISH_MONTHS = ["Ene", "Feb", "Mar", "Abr", "May", "Jun", "Jul", "Ago", "Sep", "Oct", "Nov", "Dic"];
  const DEFAULT_PALETTE = ["#003B71", "#0D6E6E", "#2B4C7E", "#5B4B8A", "#9A3412", "#1E6B52", "#6D28D9", "#334155"];
  const ZOOM_PX_PER_DAY = { compact: 10, weeks: 16, days: 28 };
  const ROW_HEIGHT = 38;

  const state = {
    projects: [],
    activeSlug: null,
    model: null,
    selectedId: null,
    hoveredId: null,
    collapsedGroups: new Set(),
    zoom: "compact",
    autoSchedule: true,
    undoStack: [],
    saveTimer: null,
    isSaving: false,
  };

  // DOM refs
  const elProjectSelect = document.getElementById("project-select");
  const elBtnNewProject = document.getElementById("btn-new-project");
  const elStatsPills = document.getElementById("stats-pills");
  const elProjectStart = document.getElementById("project-start-input");
  const elAutoSchedule = document.getElementById("auto-schedule-toggle");
  const elSaveStatus = document.getElementById("save-status");
  const elBtnOutdent = document.getElementById("btn-outdent");
  const elBtnIndent = document.getElementById("btn-indent");
  const elBtnMoveUp = document.getElementById("btn-move-up");
  const elBtnMoveDown = document.getElementById("btn-move-down");
  const elBtnAddGroup = document.getElementById("btn-add-group");
  const elWbsPane = document.getElementById("wbs-pane");
  const elWbsBody = document.getElementById("wbs-body");
  const elSplitter = document.getElementById("splitter");
  const elGanttHeaderScroll = document.getElementById("gantt-header-scroll");
  const elGanttHeader = document.getElementById("gantt-header");
  const elGanttBodyScroll = document.getElementById("gantt-body-scroll");
  const elGanttCanvas = document.getElementById("gantt-canvas");
  const elGanttGrid = document.getElementById("gantt-grid");
  const elGanttLinks = document.getElementById("gantt-links");
  const elGanttRows = document.getElementById("gantt-rows");
  const elInspector = document.getElementById("inspector");
  const elInspWbs = document.getElementById("insp-wbs");
  const elInspTitle = document.getElementById("insp-title");
  const elInspContent = document.getElementById("inspector-content");
  const elBtnCompile = document.getElementById("btn-compile-pdf");
  const elBtnViewPdf = document.getElementById("btn-view-pdf");
  const elBtnDownloadGan = document.getElementById("btn-download-gan");
  const elBtnExportMspdi = document.getElementById("btn-export-mspdi");
  const elBtnUndo = document.getElementById("btn-undo");
  const elBtnTheme = document.getElementById("btn-theme");
  const elBtnSettings = document.getElementById("btn-project-settings");
  const elSettingsModal = document.getElementById("settings-modal");
  const elBtnCloseSettings = document.getElementById("btn-close-settings");
  const elSetProjectName = document.getElementById("set-project-name");
  const elSetProjectCompany = document.getElementById("set-project-company");
  const elSetRolesList = document.getElementById("set-roles-list");
  const elSetNewRole = document.getElementById("set-new-role");
  const elBtnAddRole = document.getElementById("btn-add-role");
  const elBtnCloseInsp = document.getElementById("btn-close-inspector");
  const elStatusLegend = document.getElementById("status-legend");
  const elPdfModal = document.getElementById("pdf-modal");
  const elPdfIframe = document.getElementById("pdf-iframe");
  const elPdfPathLabel = document.getElementById("pdf-path-label");
  const elPdfOpenTab = document.getElementById("pdf-open-tab");
  const elPdfDownload = document.getElementById("pdf-download");
  const elBtnClosePdf = document.getElementById("btn-close-pdf");
  const elTooltip = document.getElementById("drag-tooltip");
  const elToast = document.getElementById("toast");
  const elToastMsg = document.getElementById("toast-msg");
  const elToastLink = document.getElementById("toast-link");

  // Helpers
  function parseDate(iso) {
    const [y, m, d] = iso.split("-").map(Number);
    return new Date(Date.UTC(y, m - 1, d));
  }

  function formatDateIso(date) {
    return `${date.getUTCFullYear()}-${String(date.getUTCMonth() + 1).padStart(2, "0")}-${String(date.getUTCDate()).padStart(2, "0")}`;
  }

  function formatDateShort(iso) {
    const [, m, d] = iso.split("-");
    return `${d}/${m}`;
  }

  function addDaysIso(iso, days) {
    const dt = parseDate(iso);
    dt.setUTCDate(dt.getUTCDate() + days);
    return formatDateIso(dt);
  }

  function diffDays(isoA, isoB) {
    return Math.round((parseDate(isoB) - parseDate(isoA)) / 86400000);
  }

  function lightenHex(hex, factor = 0.22) {
    const clean = (hex || "#1F6AA5").replace("#", "");
    if (clean.length !== 6) return "#2B6CB0";
    const r = Math.min(255, Math.round(parseInt(clean.slice(0, 2), 16) + (255 - parseInt(clean.slice(0, 2), 16)) * factor));
    const g = Math.min(255, Math.round(parseInt(clean.slice(2, 4), 16) + (255 - parseInt(clean.slice(2, 4), 16)) * factor));
    const b = Math.min(255, Math.round(parseInt(clean.slice(4, 6), 16) + (255 - parseInt(clean.slice(4, 6), 16)) * factor));
    return `#${r.toString(16).padStart(2, "0")}${g.toString(16).padStart(2, "0")}${b.toString(16).padStart(2, "0")}`;
  }

  let toastTimer = null;
  function showToast(msg, isError = false, linkUrl = "") {
    elToastMsg.textContent = msg;
    if (linkUrl) {
      elToastLink.href = linkUrl;
      elToastLink.classList.remove("hidden");
    } else {
      elToastLink.classList.add("hidden");
    }
    elToast.classList.toggle("is-error", isError);
    elToast.classList.remove("hidden");
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => elToast.classList.add("hidden"), linkUrl ? 6000 : 3500);
  }

  function setSaveStatus(text, cls = "") {
    elSaveStatus.textContent = text;
    elSaveStatus.className = `save-status ${cls}`.trim();
  }

  function cloneModel(model) {
    return JSON.parse(JSON.stringify(model));
  }

  function pushUndo() {
    if (!state.model) return;
    state.undoStack.push(cloneModel(state.model));
    if (state.undoStack.length > 40) state.undoStack.shift();
    elBtnUndo.disabled = state.undoStack.length === 0;
  }

  function scheduleAutoSave() {
    setSaveStatus("Guardando…", "is-saving");
    clearTimeout(state.saveTimer);
    state.saveTimer = setTimeout(() => saveSchedule({ silent: true }), 650);
  }

  function getPxPerDay() {
    return ZOOM_PX_PER_DAY[state.zoom] || 16;
  }

  function recomputeSchedule({ cascade = false } = {}) {
    const m = state.model;
    if (!m || !m.tasks.length) return 0;

    const byId = new Map(m.tasks.map((t) => [t.id, t]));
    const childrenMap = new Map();
    for (const t of m.tasks) {
      if (t.parentId) {
        if (!childrenMap.has(t.parentId)) childrenMap.set(t.parentId, []);
        childrenMap.get(t.parentId).push(t);
      }
    }

    for (const t of m.tasks) {
      t.isGroup = (childrenMap.get(t.id) || []).length > 0;
      if (!t.isGroup) {
        t.duration = t.isMilestone ? 0 : Math.max(1, Number(t.duration) || 1);
        t.endExclusive = t.isMilestone ? t.start : addDaysIso(t.start, t.duration);
      }
    }

    let shiftedCount = 0;
    if (cascade) {
      const shiftedIds = new Set();
      for (let iter = 0; iter < m.tasks.length + 2; iter++) {
        let changed = false;
        for (const dep of m.dependencies) {
          const src = byId.get(dep.from);
          const tgt = byId.get(dep.to);
          if (!src || !tgt || src.isGroup || tgt.isGroup) continue;
          const minStart = dep.type === "1" ? src.start : src.endExclusive;
          if (diffDays(minStart, tgt.start) < 0) {
            tgt.start = minStart;
            tgt.endExclusive = tgt.isMilestone ? tgt.start : addDaysIso(tgt.start, tgt.duration);
            shiftedIds.add(tgt.id);
            changed = true;
          }
        }
        if (!changed) break;
      }
      shiftedCount = shiftedIds.size;
    }

    let topCounter = 0;
    const orderedTasks = [];
    function walk(parentId, prefix, depth, topIdx) {
      const siblings = m.tasks.filter((t) => (t.parentId || null) === parentId);
      siblings.forEach((t, idx) => {
        const myTop = depth === 0 ? ++topCounter : topIdx;
        t.wbs = prefix ? `${prefix}.${idx + 1}` : `${idx + 1}`;
        t.depth = depth;
        t.topGroupIndex = myTop;
        orderedTasks.push(t);
        if (t.isGroup) {
          walk(t.id, t.wbs, depth + 1, myTop);
          const kids = childrenMap.get(t.id) || [];
          if (kids.length) {
            let minS = kids[0].start;
            let maxE = kids[0].endExclusive;
            for (const k of kids) {
              if (k.start < minS) minS = k.start;
              if (k.endExclusive > maxE) maxE = k.endExclusive;
            }
            t.start = minS;
            t.endExclusive = maxE;
            t.duration = Math.max(0, diffDays(minS, maxE));
          }
        }
      });
    }
    walk(null, "", 0, 1);
    m.tasks = orderedTasks;

    let projStart = m.tasks[0].start;
    let projEnd = m.tasks[0].endExclusive;
    for (const t of m.tasks) {
      if (t.start < projStart) projStart = t.start;
      if (t.endExclusive > projEnd) projEnd = t.endExclusive;
    }
    m.projectStart = projStart;
    m.projectEndExclusive = projEnd;
    m.totalDays = Math.max(1, diffDays(projStart, projEnd));
    m.totalWeeks = Math.max(1, Math.ceil(m.totalDays / 7));

    return shiftedCount;
  }

  function getVisibleTasks() {
    const m = state.model;
    if (!m) return [];
    const byId = new Map(m.tasks.map((t) => [t.id, t]));
    return m.tasks.filter((t) => {
      let cur = t.parentId ? byId.get(t.parentId) : null;
      while (cur) {
        if (state.collapsedGroups.has(cur.id)) return false;
        cur = cur.parentId ? byId.get(cur.parentId) : null;
      }
      return true;
    });
  }

  function getWeeksLabel(task) {
    const m = state.model;
    const startOff = Math.max(0, diffDays(m.projectStart, task.start));
    if (task.isMilestone) {
      const boundary = startOff > 0 ? startOff - 1 : 0;
      const w = Math.min(m.totalWeeks, Math.floor(boundary / 7) + 1);
      return `S${w}`;
    }
    const endIncOff = Math.max(startOff, diffDays(m.projectStart, task.endExclusive) - 1);
    const ws = Math.min(m.totalWeeks, Math.floor(startOff / 7) + 1);
    const we = Math.min(m.totalWeeks, Math.floor(endIncOff / 7) + 1);
    return ws === we ? `S${ws}` : `S${ws}–S${we}`;
  }

  function getDurationLabel(task) {
    if (task.isMilestone) return "Hito";
    return `${task.duration}d`;
  }

  function getTaskColor(task) {
    if (task.color && /^#[0-9a-fA-F]{6}$/.test(task.color)) return task.color;
    const idx = ((task.topGroupIndex || 1) - 1) % DEFAULT_PALETTE.length;
    const base = DEFAULT_PALETTE[idx];
    return task.isGroup ? base : lightenHex(base, 0.22);
  }

  function render() {
    const m = state.model;
    if (!m) {
      elStatsPills.innerHTML = "";
      elWbsBody.innerHTML = `<div style="padding:16px" class="empty-hint">No hay cronogramas en este workspace. Pulsa <strong>+ Nuevo</strong> arriba para crear uno.</div>`;
      elGanttRows.innerHTML = "";
      elGanttLinks.innerHTML = "";
      updateOutlineButtons();
      return;
    }

    const leafCount = m.tasks.filter((t) => !t.isGroup && !t.isMilestone).length;
    const hitoCount = m.tasks.filter((t) => t.isMilestone).length;
    const endInc = addDaysIso(m.projectEndExclusive, -1);

    elProjectStart.value = m.projectStart;
    elStatsPills.innerHTML = `
      <span class="stat-pill">${m.totalWeeks} sem. (${m.totalDays} d)</span>
      <span class="stat-pill">${leafCount} act. · ${hitoCount} hitos</span>
      <span class="stat-pill">${formatDateShort(m.projectStart)} – ${formatDateShort(endInc)}</span>
    `;

    elBtnDownloadGan.href = `/api/projects/${encodeURIComponent(state.activeSlug)}/gan?download=1`;
    elBtnDownloadGan.download = `${state.activeSlug}.gan`;
    elBtnExportMspdi.href = `/api/projects/${encodeURIComponent(state.activeSlug)}/mspdi`;
    elBtnExportMspdi.download = `${state.activeSlug}_msproject.xml`;

    // Leyenda dinámica desde los bloques raíz del .gan
    const rootGroups = m.tasks.filter((t) => t.depth === 0);
    let legendHtml = rootGroups.slice(0, 6).map((g, i) => {
      const short = g.name.length > 22 ? `${g.name.slice(0, 20)}…` : g.name;
      return `<span><i class="swatch" style="background:${getTaskColor(g)}"></i>${i + 1}. ${escapeHtml(short)}</span>`;
    }).join("");
    if (hitoCount > 0) {
      legendHtml += `<span><i class="swatch diamond" style="background:var(--hito)"></i>Hito</span>`;
    }
    elStatusLegend.innerHTML = legendHtml;

    const visible = getVisibleTasks();
    const pxPerDay = getPxPerDay();
    const totalColsDays = Math.max(m.totalWeeks * 7 + 7, m.totalDays + 7);
    const canvasWidth = totalColsDays * pxPerDay;
    const canvasHeight = Math.max(visible.length * ROW_HEIGHT, elGanttBodyScroll.clientHeight || 400);

    renderTimelineHeader(totalColsDays, pxPerDay);
    renderWbsTable(visible);
    renderGanttGrid(totalColsDays, pxPerDay, canvasWidth, canvasHeight);
    renderGanttRows(visible, pxPerDay, canvasWidth);
    renderDependencyLinks(visible, pxPerDay, canvasWidth, canvasHeight);
    renderInspector();
    updateOutlineButtons();
  }

  function renderTimelineHeader(totalColsDays, pxPerDay) {
    const m = state.model;
    const totalWeeks = Math.ceil(totalColsDays / 7);
    elGanttHeader.style.width = `${totalColsDays * pxPerDay}px`;

    const months = [];
    for (let w = 0; w < totalWeeks; w++) {
      const mid = parseDate(addDaysIso(m.projectStart, w * 7 + 3));
      const label = `${SPANISH_MONTHS[mid.getUTCMonth()]} ${mid.getUTCFullYear()}`;
      if (months.length && months[months.length - 1].label === label) months[months.length - 1].weeks += 1;
      else months.push({ label, startWeek: w, weeks: 1 });
    }

    let monthsHtml = '<div class="gantt-months-row">';
    for (const mo of months) {
      const left = mo.startWeek * 7 * pxPerDay;
      const width = mo.weeks * 7 * pxPerDay;
      const text = mo.weeks === 1 ? mo.label.split(" ")[0] : mo.label;
      monthsHtml += `<div class="gantt-month-cell" style="left:${left}px;width:${width}px">${text}</div>`;
    }
    monthsHtml += "</div>";

    let weeksHtml = '<div class="gantt-weeks-row">';
    if (state.zoom === "days") {
      for (let d = 0; d < totalColsDays; d++) {
        const dtIso = addDaysIso(m.projectStart, d);
        const label = d % 7 === 0 ? `S${d / 7 + 1}·${dtIso.slice(8, 10)}` : dtIso.slice(8, 10);
        weeksHtml += `<div class="gantt-week-cell" style="left:${d * pxPerDay}px;width:${pxPerDay}px;font-size:10px">${label}</div>`;
      }
    } else {
      for (let w = 0; w < totalWeeks; w++) {
        const dateHint = formatDateShort(addDaysIso(m.projectStart, w * 7));
        const label = state.zoom === "weeks" ? `S${w + 1} · ${dateHint}` : `S${w + 1}`;
        weeksHtml += `<div class="gantt-week-cell" style="left:${w * 7 * pxPerDay}px;width:${7 * pxPerDay}px">${label}</div>`;
      }
    }
    weeksHtml += "</div>";
    elGanttHeader.innerHTML = monthsHtml + weeksHtml;
  }

  function renderWbsTable(visible) {
    elWbsBody.innerHTML = "";
    const frag = document.createDocumentFragment();

    for (const task of visible) {
      const row = document.createElement("div");
      row.className = "wbs-row";
      row.dataset.id = task.id;
      if (task.isGroup && task.depth === 0) row.classList.add("is-group");
      else if (task.isGroup) row.classList.add("is-subgroup");
      if (task.isMilestone) row.classList.add("is-milestone");
      if (task.id === state.selectedId) row.classList.add("is-selected");
      if (task.id === state.hoveredId) row.classList.add("is-hovered");

      const collapsed = state.collapsedGroups.has(task.id);
      const chevron = task.isGroup
        ? `<button class="chevron-btn" data-collapse="${task.id}">${collapsed ? "▸" : "▾"}</button>`
        : "";
      const addBtn = !task.isMilestone
        ? `<button class="add-child-btn" data-add-child="${task.id}" title="Añadir subactividad dentro de ${escapeAttr(task.wbs)}">+</button>`
        : "";
      const roleText = (task.resources || []).join(", ") || "—";
      const indentPx = task.depth * 13;

      row.innerHTML = `
        <div class="wbs-code">${task.wbs}</div>
        <div class="wbs-name-cell" style="padding-left:${indentPx}px">
          ${chevron}
          <span class="wbs-name-text" title="${escapeHtml(task.name)}">${escapeHtml(task.name)}</span>
          ${addBtn}
        </div>
        <div class="wbs-sem">${getWeeksLabel(task)}</div>
        <div class="wbs-dur">${getDurationLabel(task)}</div>
        <div class="wbs-role" title="${escapeHtml(roleText)}">${escapeHtml(roleText)}</div>
      `;

      row.addEventListener("click", (ev) => {
        const collapseBtn = ev.target.closest("[data-collapse]");
        if (collapseBtn) { ev.stopPropagation(); toggleCollapse(collapseBtn.dataset.collapse); return; }
        const addChildBtn = ev.target.closest("[data-add-child]");
        if (addChildBtn) { ev.stopPropagation(); addSubtask(addChildBtn.dataset.addChild); return; }
        selectTask(task.id, { scrollToBar: true, openInspector: true });
      });

      row.addEventListener("mouseenter", () => setHovered(task.id));
      row.addEventListener("mouseleave", () => setHovered(null));
      frag.appendChild(row);
    }
    elWbsBody.appendChild(frag);
  }

  function renderGanttGrid(totalColsDays, pxPerDay, width, height) {
    elGanttCanvas.style.width = `${width}px`;
    elGanttCanvas.style.height = `${height}px`;
    const totalWeeks = Math.ceil(totalColsDays / 7);
    let html = "";
    for (let w = 0; w < totalWeeks; w++) {
      const left = w * 7 * pxPerDay;
      if (w % 2 === 1) html += `<div class="grid-week-alt" style="left:${left}px;width:${7 * pxPerDay}px"></div>`;
      html += `<div class="grid-week-line" style="left:${left}px"></div>`;
    }
    elGanttGrid.innerHTML = html;
  }

  function renderGanttRows(visible, pxPerDay, width) {
    const m = state.model;
    elGanttRows.innerHTML = "";
    elGanttRows.style.width = `${width}px`;
    const frag = document.createDocumentFragment();

    for (const task of visible) {
      const row = document.createElement("div");
      row.className = "gantt-row";
      row.dataset.id = task.id;
      if (task.isGroup && task.depth === 0) row.classList.add("is-group");
      else if (task.isGroup) row.classList.add("is-subgroup");
      if (task.isMilestone) row.classList.add("is-milestone");
      if (task.id === state.selectedId) row.classList.add("is-selected");
      if (task.id === state.hoveredId) row.classList.add("is-hovered");

      const leftPx = diffDays(m.projectStart, task.start) * pxPerDay;
      const color = getTaskColor(task);

      if (task.isGroup) {
        const gbar = document.createElement("div");
        gbar.className = `gantt-group-bar${task.depth > 0 ? " is-subgroup-bar" : ""}${task.id === state.selectedId ? " is-selected" : ""}`;
        gbar.style.left = `${leftPx}px`;
        gbar.style.width = `${Math.max(8, task.duration * pxPerDay)}px`;
        gbar.style.background = color;
        gbar.style.color = color;
        gbar.title = `${task.wbs} ${task.name} (${getWeeksLabel(task)})`;
        gbar.addEventListener("click", (ev) => {
          ev.stopPropagation();
          selectTask(task.id, { scrollToRow: true, openInspector: true });
        });
        row.appendChild(gbar);
      } else if (task.isMilestone) {
        const diamond = document.createElement("div");
        diamond.className = `gantt-milestone${task.id === state.selectedId ? " is-selected" : ""}`;
        diamond.style.left = `${leftPx}px`;
        diamond.title = `${task.wbs} ${task.name} (${formatDateShort(task.start)})`;
        diamond.addEventListener("mousedown", (ev) => startDrag(ev, task, "move"));
        diamond.addEventListener("click", (ev) => {
          ev.stopPropagation();
          selectTask(task.id, { scrollToRow: true, openInspector: true });
        });
        row.appendChild(diamond);
      } else {
        const barW = Math.max(14, task.duration * pxPerDay);
        const bar = document.createElement("div");
        bar.className = `gantt-bar${task.id === state.selectedId ? " is-selected" : ""}`;
        bar.style.left = `${leftPx}px`;
        bar.style.width = `${barW}px`;
        bar.style.background = color;
        bar.title = `${task.wbs} ${task.name} · ${formatDateShort(task.start)} → ${formatDateShort(addDaysIso(task.endExclusive, -1))} (${task.duration}d)`;

        const hLeft = document.createElement("div");
        hLeft.className = "resize-handle left";
        hLeft.addEventListener("mousedown", (ev) => startDrag(ev, task, "resize-left"));

        const label = document.createElement("span");
        label.className = "gantt-bar-label";
        label.textContent = barW > 65 ? `${task.wbs} · ${task.duration}d` : `${task.duration}d`;

        const hRight = document.createElement("div");
        hRight.className = "resize-handle right";
        hRight.addEventListener("mousedown", (ev) => startDrag(ev, task, "resize-right"));

        bar.appendChild(hLeft);
        bar.appendChild(label);
        bar.appendChild(hRight);
        bar.addEventListener("mousedown", (ev) => {
          if (!ev.target.classList.contains("resize-handle")) startDrag(ev, task, "move");
        });
        bar.addEventListener("click", (ev) => {
          ev.stopPropagation();
          selectTask(task.id, { scrollToRow: true, openInspector: true });
        });
        row.appendChild(bar);
      }

      row.addEventListener("click", () => selectTask(task.id, { openInspector: true }));
      row.addEventListener("mouseenter", () => setHovered(task.id));
      row.addEventListener("mouseleave", () => setHovered(null));
      frag.appendChild(row);
    }
    elGanttRows.appendChild(frag);
  }

  function renderDependencyLinks(visible, pxPerDay, width, height) {
    const m = state.model;
    const rowIdxById = new Map(visible.map((t, idx) => [t.id, idx]));
    const taskById = new Map(visible.map((t) => [t.id, t]));

    elGanttLinks.setAttribute("width", String(width));
    elGanttLinks.setAttribute("height", String(height));
    elGanttLinks.setAttribute("viewBox", `0 0 ${width} ${height}`);

    let svg = `
      <defs>
        <marker id="arrow-normal" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="6" markerHeight="6" orient="auto-start-reverse">
          <path d="M 0 1.5 L 8.5 5 L 0 8.5 z" fill="var(--link)" />
        </marker>
        <marker id="arrow-active" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="6.5" markerHeight="6.5" orient="auto-start-reverse">
          <path d="M 0 1.5 L 8.5 5 L 0 8.5 z" fill="var(--link-active)" />
        </marker>
      </defs>
    `;

    const activeFocus = state.selectedId || state.hoveredId;
    const normalPaths = [];
    const activePaths = [];

    for (const dep of m.dependencies) {
      const src = taskById.get(dep.from);
      const tgt = taskById.get(dep.to);
      if (!src || !tgt || src.isGroup || tgt.isGroup) continue;

      const y1 = rowIdxById.get(src.id) * ROW_HEIGHT + ROW_HEIGHT / 2;
      const y2 = rowIdxById.get(tgt.id) * ROW_HEIGHT + ROW_HEIGHT / 2;
      const x1 = src.isMilestone
        ? diffDays(m.projectStart, src.start) * pxPerDay + 8
        : diffDays(m.projectStart, src.endExclusive) * pxPerDay;
      const x2 = tgt.isMilestone
        ? diffDays(m.projectStart, tgt.start) * pxPerDay - 8
        : diffDays(m.projectStart, tgt.start) * pxPerDay;

      const isActive = activeFocus && (dep.from === activeFocus || dep.to === activeFocus);
      const gap = 8;
      let dPath;
      if (x2 >= x1 + gap) {
        const midX = x1 + Math.min(gap, (x2 - x1) / 2);
        dPath = `M ${x1} ${y1} L ${midX} ${y1} L ${midX} ${y2} L ${x2} ${y2}`;
      } else {
        const midY = y1 < y2 ? y2 - ROW_HEIGHT / 2 : y2 + ROW_HEIGHT / 2;
        dPath = `M ${x1} ${y1} L ${x1 + gap} ${y1} L ${x1 + gap} ${midY} L ${x2 - gap} ${midY} L ${x2 - gap} ${y2} L ${x2} ${y2}`;
      }

      const pathEl = `<path d="${dPath}" fill="none" stroke="${isActive ? "var(--link-active)" : "var(--link)"}" stroke-width="${isActive ? 2 : 1.15}" opacity="${isActive ? 0.95 : 0.55}" marker-end="url(#${isActive ? "arrow-active" : "arrow-normal"})" />`;
      (isActive ? activePaths : normalPaths).push(pathEl);
    }
    elGanttLinks.innerHTML = svg + normalPaths.join("") + activePaths.join("");
  }

  function selectTask(taskId, { scrollToBar = false, scrollToRow = false, openInspector = false } = {}) {
    state.selectedId = taskId;
    if (openInspector) elInspector.classList.remove("collapsed");
    render();

    if (scrollToBar && taskId) {
      const task = state.model.tasks.find((t) => t.id === taskId);
      if (task) {
        const pxPerDay = getPxPerDay();
        const barCenterPx = (diffDays(state.model.projectStart, task.start) + task.duration / 2) * pxPerDay;
        elGanttBodyScroll.scrollTo({ left: Math.max(0, barCenterPx - elGanttBodyScroll.clientWidth * 0.45), behavior: "smooth" });
      }
    }

    if (scrollToRow && taskId) {
      const rowEl = elWbsBody.querySelector(`.wbs-row[data-id="${taskId}"]`);
      if (rowEl) rowEl.scrollIntoView({ block: "nearest", behavior: "smooth" });
    }
  }

  function setHovered(taskId) {
    if (state.hoveredId === taskId) return;
    state.hoveredId = taskId;
    document.querySelectorAll(".wbs-row.is-hovered, .gantt-row.is-hovered").forEach((el) => el.classList.remove("is-hovered"));
    if (taskId) document.querySelectorAll(`[data-id="${taskId}"]`).forEach((el) => el.classList.add("is-hovered"));
    if (!state.selectedId && state.model) {
      const visible = getVisibleTasks();
      const pxPerDay = getPxPerDay();
      const totalColsDays = Math.max(state.model.totalWeeks * 7 + 7, state.model.totalDays + 7);
      renderDependencyLinks(visible, pxPerDay, totalColsDays * pxPerDay, Math.max(visible.length * ROW_HEIGHT, elGanttBodyScroll.clientHeight || 400));
    }
  }

  function toggleCollapse(groupId) {
    if (state.collapsedGroups.has(groupId)) state.collapsedGroups.delete(groupId);
    else state.collapsedGroups.add(groupId);
    render();
  }

  function startDrag(ev, task, mode) {
    if (ev.button !== 0 || task.isGroup) return;
    ev.preventDefault();
    ev.stopPropagation();

    selectTask(task.id, { openInspector: false });
    pushUndo();

    const startX = ev.clientX;
    const origStart = task.start;
    const origDuration = task.duration;
    const pxPerDay = getPxPerDay();
    let moved = false;

    const onMove = (moveEv) => {
      const deltaDays = Math.round((moveEv.clientX - startX) / pxPerDay);
      if (deltaDays === 0 && !moved) return;
      moved = true;

      if (mode === "move") {
        task.start = addDaysIso(origStart, deltaDays);
      } else if (mode === "resize-right") {
        task.duration = Math.max(1, origDuration + deltaDays);
      } else if (mode === "resize-left") {
        const clamped = Math.min(origDuration - 1, deltaDays);
        task.start = addDaysIso(origStart, clamped);
        task.duration = Math.max(1, origDuration - clamped);
      }

      const shifted = recomputeSchedule({ cascade: state.autoSchedule });
      render();

      const endStr = task.isMilestone ? formatDateShort(task.start) : formatDateShort(addDaysIso(task.endExclusive, -1));
      const cascadeNote = shifted > 0 ? ` · +${shifted} dep. ajustadas` : "";
      elTooltip.textContent = `${task.wbs} · ${getWeeksLabel(task)} (${formatDateShort(task.start)} → ${endStr}, ${task.duration}d)${cascadeNote}`;
      elTooltip.style.left = `${moveEv.clientX + 14}px`;
      elTooltip.style.top = `${moveEv.clientY - 34}px`;
      elTooltip.classList.remove("hidden");
    };

    const onUp = () => {
      window.removeEventListener("mousemove", onMove);
      window.removeEventListener("mouseup", onUp);
      elTooltip.classList.add("hidden");
      if (!moved) {
        state.undoStack.pop();
        elBtnUndo.disabled = state.undoStack.length === 0;
      } else {
        scheduleAutoSave();
      }
    };

    window.addEventListener("mousemove", onMove);
    window.addEventListener("mouseup", onUp);
  }

  function renderInspector() {
    const m = state.model;
    if (!m || !state.selectedId) {
      elInspWbs.textContent = "EDT";
      elInspTitle.textContent = "Inspector";
      elInspContent.innerHTML = `<p class="empty-hint">Haz clic en cualquier fila o barra del Gantt para inspeccionar y editar sus propiedades.</p>`;
      return;
    }

    const task = m.tasks.find((t) => t.id === state.selectedId);
    if (!task) return;

    elInspWbs.textContent = task.isGroup ? `Bloque ${task.wbs}` : task.isMilestone ? `Hito ${task.wbs}` : `Actividad ${task.wbs}`;
    elInspTitle.textContent = `${getWeeksLabel(task)} · ${getDurationLabel(task)}`;

    const currentPredIds = new Set(m.dependencies.filter((d) => d.to === task.id).map((d) => d.from));
    const currentResIds = new Set(task.resourceIds || []);
    const candidatePreds = m.tasks.filter((t) => !t.isGroup && t.id !== task.id);

    elInspContent.innerHTML = `
      <div class="field">
        <label>Nombre</label>
        <input id="f-name" type="text" value="${escapeAttr(task.name)}" />
      </div>

      ${task.isGroup ? `
        <div class="field">
          <label>Color del grupo (actualiza subniveles y LaTeX)</label>
          <div class="color-row">
            <input id="f-color" type="color" value="${escapeAttr(getTaskColor(task))}" />
            <span class="empty-hint">${escapeHtml(getTaskColor(task))}</span>
          </div>
        </div>
        <div class="empty-hint">
          Rango calculado automáticamente: ${formatDateShort(task.start)} → ${formatDateShort(addDaysIso(task.endExclusive, -1))} (${task.duration} días).
        </div>
        <button id="f-add-child" class="btn btn-secondary">+ Añadir subactividad en ${escapeHtml(task.wbs)}</button>
        <button id="f-delete-group" class="btn btn-danger">Eliminar grupo y subniveles</button>
      ` : `
        <div class="field-row">
          <div class="field">
            <label>Inicio</label>
            <input id="f-start" type="date" value="${task.start}" />
          </div>
          <div class="field">
            <label>Duración (días)</label>
            <input id="f-dur" type="number" min="0" max="365" value="${task.duration}" ${task.isMilestone ? "disabled" : ""} />
          </div>
        </div>

        <label class="check-item">
          <input id="f-milestone" type="checkbox" ${task.isMilestone ? "checked" : ""} />
          <span>Es hito (0 días)</span>
        </label>

        ${!task.isMilestone ? `<button id="f-make-subgroup" class="btn btn-secondary">+ Desglosar en subactividades (${escapeHtml(task.wbs)}.1)</button>` : ""}

        <div class="field">
          <label>Roles responsables</label>
          <div id="f-resources" class="check-list">
            ${m.resources.map((r) => `
              <label class="check-item">
                <input type="checkbox" value="${escapeAttr(r.id)}" ${currentResIds.has(r.id) ? "checked" : ""} />
                <span>${escapeHtml(r.name)}</span>
              </label>
            `).join("")}
          </div>
        </div>

        <div class="field">
          <label>Predecesoras (Fin-a-Inicio)</label>
          <div id="f-preds" class="check-list">
            ${candidatePreds.map((p) => `
              <label class="check-item">
                <input type="checkbox" value="${escapeAttr(p.id)}" ${currentPredIds.has(p.id) ? "checked" : ""} />
                <span><strong>${p.wbs}</strong> ${escapeHtml(p.name)}</span>
              </label>
            `).join("")}
          </div>
        </div>

        <button id="f-delete" class="btn btn-danger">Eliminar actividad</button>
      `}
    `;

    const fName = document.getElementById("f-name");
    fName.addEventListener("change", () => {
      pushUndo();
      task.name = fName.value.trim() || task.name;
      render();
      scheduleAutoSave();
    });

    if (task.isGroup) {
      const fColor = document.getElementById("f-color");
      fColor.addEventListener("input", () => {
        task.color = fColor.value;
        const barTint = lightenHex(task.color, 0.22);
        const descIds = collectDescendantIds(task.id);
        m.tasks.forEach((child) => {
          if (descIds.has(child.id) && !child.isMilestone) {
            child.color = child.isGroup ? lightenHex(task.color, 0.12) : barTint;
          }
        });
        render();
        scheduleAutoSave();
      });
      document.getElementById("f-add-child").addEventListener("click", () => addSubtask(task.id));
      document.getElementById("f-delete-group").addEventListener("click", () => {
        if (!window.confirm(`¿Eliminar '${task.wbs} ${task.name}' y todas sus subactividades?`)) return;
        deleteTaskSubtree(task.id);
      });
      return;
    }

    const btnMakeSub = document.getElementById("f-make-subgroup");
    if (btnMakeSub) {
      btnMakeSub.addEventListener("click", () => addSubtask(task.id));
    }

    const fStart = document.getElementById("f-start");
    const fDur = document.getElementById("f-dur");
    const fMilestone = document.getElementById("f-milestone");

    fStart.addEventListener("change", () => {
      if (!fStart.value) return;
      pushUndo();
      task.start = fStart.value;
      recomputeSchedule({ cascade: state.autoSchedule });
      render();
      scheduleAutoSave();
    });

    fDur.addEventListener("change", () => {
      pushUndo();
      task.duration = Math.max(1, parseInt(fDur.value, 10) || 1);
      recomputeSchedule({ cascade: state.autoSchedule });
      render();
      scheduleAutoSave();
    });

    fMilestone.addEventListener("change", () => {
      pushUndo();
      task.isMilestone = fMilestone.checked;
      task.duration = task.isMilestone ? 0 : Math.max(1, task.duration || 3);
      recomputeSchedule({ cascade: state.autoSchedule });
      render();
      scheduleAutoSave();
    });

    document.getElementById("f-resources").addEventListener("change", (ev) => {
      if (ev.target.tagName !== "INPUT") return;
      pushUndo();
      const checkedIds = [...document.querySelectorAll("#f-resources input:checked")].map((i) => i.value);
      const resById = new Map(m.resources.map((r) => [r.id, r.name]));
      task.resourceIds = checkedIds;
      task.resources = checkedIds.map((id) => resById.get(id)).filter(Boolean);
      render();
      scheduleAutoSave();
    });

    document.getElementById("f-preds").addEventListener("change", (ev) => {
      if (ev.target.tagName !== "INPUT") return;
      pushUndo();
      const predId = ev.target.value;
      if (ev.target.checked) m.dependencies.push({ from: predId, to: task.id, type: "2" });
      else m.dependencies = m.dependencies.filter((d) => !(d.from === predId && d.to === task.id));
      recomputeSchedule({ cascade: state.autoSchedule });
      render();
      scheduleAutoSave();
    });

    document.getElementById("f-delete").addEventListener("click", () => {
      deleteTaskSubtree(task.id);
    });
  }

  function collectDescendantIds(rootId) {
    const m = state.model;
    const ids = new Set();
    const stack = [rootId];
    while (stack.length) {
      const cur = stack.pop();
      for (const t of m.tasks) {
        if (t.parentId === cur && !ids.has(t.id)) {
          ids.add(t.id);
          stack.push(t.id);
        }
      }
    }
    return ids;
  }

  function getSiblings(parentId) {
    if (!state.model) return [];
    const normParent = parentId || null;
    return state.model.tasks.filter((t) => (t.parentId || null) === normParent);
  }

  function getOutlineCapabilities(task) {
    if (!task || !state.model) {
      return { canMoveUp: false, canMoveDown: false, canIndent: false, canOutdent: false, prevSibling: null, nextSibling: null };
    }
    const siblings = getSiblings(task.parentId);
    const idx = siblings.findIndex((s) => s.id === task.id);
    const prevSibling = idx > 0 ? siblings[idx - 1] : null;
    const nextSibling = idx >= 0 && idx < siblings.length - 1 ? siblings[idx + 1] : null;
    return {
      canMoveUp: Boolean(prevSibling),
      canMoveDown: Boolean(nextSibling),
      canIndent: Boolean(prevSibling && !prevSibling.isMilestone),
      canOutdent: Boolean(task.parentId),
      prevSibling,
      nextSibling,
    };
  }

  function updateOutlineButtons() {
    const task = state.model && state.selectedId ? state.model.tasks.find((t) => t.id === state.selectedId) : null;
    const caps = getOutlineCapabilities(task);
    elBtnMoveUp.disabled = !caps.canMoveUp;
    elBtnMoveDown.disabled = !caps.canMoveDown;
    elBtnIndent.disabled = !caps.canIndent;
    elBtnOutdent.disabled = !caps.canOutdent;
    elBtnIndent.title = caps.prevSibling?.isMilestone
      ? "No se puede indentar dentro de un hito"
      : "Aplicar sangría: convertir en subactividad de la anterior (Alt+Shift+→)";
  }

  function extractSubtree(rootId) {
    const m = state.model;
    const subtreeIds = collectDescendantIds(rootId);
    subtreeIds.add(rootId);
    return {
      subtree: m.tasks.filter((t) => subtreeIds.has(t.id)),
      rest: m.tasks.filter((t) => !subtreeIds.has(t.id)),
    };
  }

  function findSubtreeLastIndex(taskList, rootId) {
    const ids = new Set([rootId]);
    let added = true;
    while (added) {
      added = false;
      for (const t of taskList) {
        if (t.parentId && ids.has(t.parentId) && !ids.has(t.id)) {
          ids.add(t.id);
          added = true;
        }
      }
    }
    let lastIdx = -1;
    for (let i = 0; i < taskList.length; i++) {
      if (ids.has(taskList[i].id)) lastIdx = i;
    }
    return lastIdx;
  }

  function pruneHierarchyDependencies() {
    const m = state.model;
    if (!m) return;
    const byId = new Map(m.tasks.map((t) => [t.id, t]));
    function isAncestor(ancId, nodeId) {
      let cur = byId.get(nodeId);
      while (cur && cur.parentId) {
        if (cur.parentId === ancId) return true;
        cur = byId.get(cur.parentId);
      }
      return false;
    }
    m.dependencies = m.dependencies.filter(
      (d) => d.from !== d.to && !isAncestor(d.from, d.to) && !isAncestor(d.to, d.from)
    );
  }

  function getRootTask(task, byId) {
    let cur = task;
    while (cur && cur.parentId && byId.has(cur.parentId)) {
      cur = byId.get(cur.parentId);
    }
    return cur;
  }

  function syncHierarchyColors(movedTaskId, oldParentId) {
    const m = state.model;
    if (!m) return;
    const byId = new Map(m.tasks.map((t) => [t.id, t]));
    const moved = byId.get(movedTaskId);
    if (!moved) return;

    if (!moved.parentId) {
      if (!moved.isMilestone) {
        const baseColor = DEFAULT_PALETTE[((moved.topGroupIndex || 1) - 1) % DEFAULT_PALETTE.length];
        moved.color = baseColor;
        const descIds = collectDescendantIds(moved.id);
        for (const t of m.tasks) {
          if (descIds.has(t.id) && !t.isMilestone) {
            t.color = t.isGroup ? lightenHex(baseColor, 0.12) : lightenHex(baseColor, 0.22);
          }
        }
      }
    } else {
      const root = getRootTask(moved, byId);
      const rootBase = root ? getTaskColor(root) : DEFAULT_PALETTE[0];
      const affected = collectDescendantIds(moved.id);
      affected.add(moved.id);
      if (moved.parentId && moved.parentId !== root.id) {
        affected.add(moved.parentId);
      }
      for (const t of m.tasks) {
        if (affected.has(t.id) && !t.isMilestone && t.depth > 0) {
          t.color = t.isGroup ? lightenHex(rootBase, 0.12) : lightenHex(rootBase, 0.22);
        }
      }
    }

    if (oldParentId && byId.has(oldParentId)) {
      const oldParent = byId.get(oldParentId);
      if (!oldParent.isMilestone && oldParent.depth > 0 && !oldParent.isGroup) {
        const oldRoot = getRootTask(oldParent, byId);
        const oldRootBase = oldRoot ? getTaskColor(oldRoot) : DEFAULT_PALETTE[0];
        oldParent.color = lightenHex(oldRootBase, 0.22);
      }
    }
  }

  function finishOutlineChange(taskId) {
    render();
    const rowEl = elWbsBody.querySelector(`.wbs-row[data-id="${CSS.escape(taskId)}"]`);
    if (rowEl) rowEl.scrollIntoView({ block: "nearest", behavior: "smooth" });
    scheduleAutoSave();
  }

  function moveTaskUp(taskId = state.selectedId) {
    const m = state.model;
    const task = m && taskId ? m.tasks.find((t) => t.id === taskId) : null;
    const caps = getOutlineCapabilities(task);
    if (!caps.canMoveUp) return;

    pushUndo();
    const { subtree, rest } = extractSubtree(task.id);
    const targetIdx = rest.findIndex((t) => t.id === caps.prevSibling.id);
    rest.splice(targetIdx, 0, ...subtree);
    m.tasks = rest;
    recomputeSchedule({ cascade: state.autoSchedule });
    finishOutlineChange(task.id);
  }

  function moveTaskDown(taskId = state.selectedId) {
    const m = state.model;
    const task = m && taskId ? m.tasks.find((t) => t.id === taskId) : null;
    const caps = getOutlineCapabilities(task);
    if (!caps.canMoveDown) return;

    pushUndo();
    const { subtree, rest } = extractSubtree(task.id);
    const lastIdx = findSubtreeLastIndex(rest, caps.nextSibling.id);
    rest.splice(lastIdx + 1, 0, ...subtree);
    m.tasks = rest;
    recomputeSchedule({ cascade: state.autoSchedule });
    finishOutlineChange(task.id);
  }

  function indentTask(taskId = state.selectedId) {
    const m = state.model;
    const task = m && taskId ? m.tasks.find((t) => t.id === taskId) : null;
    const caps = getOutlineCapabilities(task);
    if (!caps.canIndent) return;

    pushUndo();
    const oldParentId = task.parentId || null;
    const newParent = caps.prevSibling;
    const { subtree, rest } = extractSubtree(task.id);
    const lastIdx = findSubtreeLastIndex(rest, newParent.id);
    task.parentId = newParent.id;
    rest.splice(lastIdx + 1, 0, ...subtree);
    m.tasks = rest;
    state.collapsedGroups.delete(newParent.id);
    pruneHierarchyDependencies();
    recomputeSchedule({ cascade: state.autoSchedule });
    syncHierarchyColors(task.id, oldParentId);
    finishOutlineChange(task.id);
  }

  function outdentTask(taskId = state.selectedId) {
    const m = state.model;
    const task = m && taskId ? m.tasks.find((t) => t.id === taskId) : null;
    const caps = getOutlineCapabilities(task);
    if (!caps.canOutdent) return;

    const oldParent = m.tasks.find((t) => t.id === task.parentId);
    if (!oldParent) return;

    pushUndo();
    const oldParentId = oldParent.id;
    const { subtree, rest } = extractSubtree(task.id);
    const lastIdx = findSubtreeLastIndex(rest, oldParentId);
    task.parentId = oldParent.parentId || null;
    rest.splice(lastIdx + 1, 0, ...subtree);
    m.tasks = rest;
    pruneHierarchyDependencies();
    recomputeSchedule({ cascade: state.autoSchedule });
    syncHierarchyColors(task.id, oldParentId);
    finishOutlineChange(task.id);
  }

  function deleteTaskSubtree(rootId) {
    const m = state.model;
    pushUndo();
    const toRemove = collectDescendantIds(rootId);
    toRemove.add(rootId);
    m.tasks = m.tasks.filter((t) => !toRemove.has(t.id));
    m.dependencies = m.dependencies.filter((d) => !toRemove.has(d.from) && !toRemove.has(d.to));
    state.selectedId = null;
    if (m.tasks.length) recomputeSchedule({ cascade: false });
    render();
    scheduleAutoSave();
  }

  function addGroup() {
    const m = state.model;
    if (!m) return;
    pushUndo();
    const maxId = m.tasks.reduce((acc, t) => Math.max(acc, parseInt(t.id, 10) || 0), 100);
    const grpId = String(maxId + 1);
    const childId = String(maxId + 2);
    const grpCount = m.tasks.filter((t) => t.depth === 0).length;
    const grpColor = DEFAULT_PALETTE[grpCount % DEFAULT_PALETTE.length];
    const startIso = m.projectEndExclusive || m.projectStart;

    m.tasks.push(
      {
        id: grpId,
        parentId: null,
        wbs: "",
        name: `Bloque ${grpCount + 1}: Nueva Fase`,
        start: startIso,
        endExclusive: addDaysIso(startIso, 5),
        duration: 5,
        isMilestone: false,
        isGroup: true,
        depth: 0,
        topGroupIndex: grpCount + 1,
        color: grpColor,
        resources: [],
        resourceIds: [],
        predecessors: [],
      },
      {
        id: childId,
        parentId: grpId,
        wbs: "",
        name: "Actividad inicial",
        start: startIso,
        endExclusive: addDaysIso(startIso, 5),
        duration: 5,
        isMilestone: false,
        isGroup: false,
        depth: 1,
        topGroupIndex: grpCount + 1,
        color: lightenHex(grpColor, 0.22),
        resources: [m.resources[0]?.name].filter(Boolean),
        resourceIds: [m.resources[0]?.id].filter(Boolean),
        predecessors: [],
      }
    );
    recomputeSchedule({ cascade: false });
    selectTask(grpId, { scrollToBar: true, scrollToRow: true, openInspector: true });
    scheduleAutoSave();
  }

  function addSubtask(groupId) {
    const m = state.model;
    const group = m.tasks.find((t) => t.id === groupId);
    if (!group || group.isMilestone) return;
    pushUndo();

    const wasLeaf = !group.isGroup;
    const maxId = m.tasks.reduce((acc, t) => Math.max(acc, parseInt(t.id, 10) || 0), 100);
    const newId = String(maxId + 1);
    const siblings = m.tasks.filter((t) => t.parentId === groupId);
    const lastSibling = siblings[siblings.length - 1];
    const startIso = lastSibling ? lastSibling.endExclusive : group.start;
    const initDur = wasLeaf ? Math.max(1, group.duration || 3) : 3;

    const newTask = {
      id: newId,
      parentId: groupId,
      wbs: "",
      name: wasLeaf ? "Subactividad 1" : "Nueva actividad",
      start: startIso,
      endExclusive: addDaysIso(startIso, initDur),
      duration: initDur,
      isMilestone: false,
      isGroup: false,
      depth: (group.depth || 0) + 1,
      topGroupIndex: group.topGroupIndex,
      color: lightenHex(getTaskColor(group), wasLeaf ? 0.14 : 0.22),
      resources: group.resources?.length ? [...group.resources] : [m.resources[1]?.name || m.resources[0]?.name].filter(Boolean),
      resourceIds: group.resourceIds?.length ? [...group.resourceIds] : [m.resources[1]?.id || m.resources[0]?.id].filter(Boolean),
      predecessors: [],
    };

    // Si `group` antes era una hoja con dependencias, trasladarlas a su primera subactividad hoja
    if (wasLeaf) {
      for (const dep of m.dependencies) {
        if (dep.from === groupId) dep.from = newId;
        if (dep.to === groupId) dep.to = newId;
      }
    }

    m.tasks.push(newTask);
    state.collapsedGroups.delete(groupId);
    recomputeSchedule({ cascade: false });
    selectTask(newId, { scrollToBar: true, scrollToRow: true, openInspector: true });
    scheduleAutoSave();
  }

  // API multi-diagrama
  async function loadProjectList(preferredSlug = null) {
    const res = await fetch("/api/projects");
    const data = await res.json();
    state.projects = data.projects || [];

    elProjectSelect.innerHTML = state.projects.length
      ? state.projects.map((p) => `<option value="${escapeAttr(p.slug)}">${escapeHtml(p.name)} (${escapeHtml(p.filename)})</option>`).join("")
      : `<option value="">(Sin cronogramas)</option>`;

    const target = preferredSlug && state.projects.some((p) => p.slug === preferredSlug)
      ? preferredSlug
      : state.projects[0]?.slug || null;

    if (target) {
      elProjectSelect.value = target;
      await loadProject(target);
    } else {
      state.activeSlug = null;
      state.model = null;
      render();
    }
  }

  async function loadProject(slug) {
    const res = await fetch(`/api/projects/${encodeURIComponent(slug)}`);
    if (!res.ok) throw new Error("No se pudo cargar el cronograma");
    state.activeSlug = slug;
    state.model = await res.json();
    state.selectedId = null;
    state.undoStack = [];
    elBtnUndo.disabled = true;
    recomputeSchedule({ cascade: false });
    setSaveStatus("Sincronizado");
    render();
  }

  async function createNewProject() {
    const name = window.prompt("Nombre del nuevo cronograma:", "Nuevo Proyecto");
    if (!name || !name.trim()) return;
    try {
      const res = await fetch("/api/projects", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ name: name.trim() }),
      });
      const data = await res.json();
      if (!res.ok || !data.ok) throw new Error(data.error || "No se pudo crear");
      await loadProjectList(data.project.slug);
      showToast(`Cronograma '${data.project.filename}' creado.`);
    } catch (err) {
      showToast(err.message, true);
    }
  }

  async function saveSchedule({ silent = false } = {}) {
    if (!state.model || !state.activeSlug || state.isSaving) return;
    clearTimeout(state.saveTimer);
    state.isSaving = true;
    setSaveStatus("Guardando…", "is-saving");
    try {
      const res = await fetch(`/api/projects/${encodeURIComponent(state.activeSlug)}`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(state.model),
      });
      const data = await res.json();
      if (!res.ok || !data.ok) throw new Error(data.error || "Error al guardar");
      state.model.etag = data.schedule.etag;
      setSaveStatus("Guardado");
      if (!silent) showToast(`Guardado ${state.activeSlug}.gan y sincronizado a LaTeX.`);
    } catch (err) {
      setSaveStatus("Error al guardar", "is-error");
      showToast(err.message, true);
    } finally {
      state.isSaving = false;
    }
  }

  function openPdfModal(pdfUrl, pdfPath) {
    elPdfPathLabel.textContent = pdfPath || `build/${state.activeSlug}.pdf`;
    elPdfOpenTab.href = pdfUrl;
    elPdfDownload.href = `${pdfUrl}${pdfUrl.includes("?") ? "&" : "?"}download=1`;
    elPdfDownload.download = `${state.activeSlug}.pdf`;
    elPdfIframe.src = pdfUrl;
    elPdfModal.classList.remove("hidden");
  }

  function closePdfModal() {
    elPdfModal.classList.add("hidden");
    elPdfIframe.src = "about:blank";
  }

  async function compilePdf() {
    if (!state.activeSlug) return;
    await saveSchedule({ silent: true });
    const origText = elBtnCompile.textContent;
    elBtnCompile.disabled = true;
    elBtnCompile.textContent = "Compilando…";
    try {
      const res = await fetch(`/api/projects/${encodeURIComponent(state.activeSlug)}/compile-pdf`, { method: "POST" });
      const data = await res.json();
      if (!res.ok || !data.ok) throw new Error(data.error || "Error al compilar PDF");
      const kb = Math.round((data.sizeBytes || 0) / 1024);
      openPdfModal(data.pdfUrl, data.pdfPath);
      showToast(`PDF compilado (${kb} KB).`, false, data.pdfUrl);
    } catch (err) {
      showToast(err.message, true);
    } finally {
      elBtnCompile.disabled = false;
      elBtnCompile.textContent = origText;
    }
  }

  // Scroll & splitter
  let syncingScroll = false;
  elWbsBody.addEventListener("scroll", () => {
    if (syncingScroll) return;
    syncingScroll = true;
    elGanttBodyScroll.scrollTop = elWbsBody.scrollTop;
    syncingScroll = false;
  });
  elGanttBodyScroll.addEventListener("scroll", () => {
    elGanttHeaderScroll.scrollLeft = elGanttBodyScroll.scrollLeft;
    if (syncingScroll) return;
    syncingScroll = true;
    elWbsBody.scrollTop = elGanttBodyScroll.scrollTop;
    syncingScroll = false;
  });

  elSplitter.addEventListener("mousedown", (ev) => {
    ev.preventDefault();
    elSplitter.classList.add("dragging");
    const onMove = (mEv) => {
      elWbsPane.style.width = `${Math.max(280, Math.min(window.innerWidth * 0.72, mEv.clientX))}px`;
    };
    const onUp = () => {
      elSplitter.classList.remove("dragging");
      window.removeEventListener("mousemove", onMove);
      window.removeEventListener("mouseup", onUp);
    };
    window.addEventListener("mousemove", onMove);
    window.addEventListener("mouseup", onUp);
  });

  // Listeners
  elProjectSelect.addEventListener("change", () => {
    if (elProjectSelect.value) loadProject(elProjectSelect.value).catch((e) => showToast(e.message, true));
  });
  elBtnNewProject.addEventListener("click", createNewProject);
  elBtnAddGroup.addEventListener("click", addGroup);
  elBtnMoveUp.addEventListener("click", () => moveTaskUp());
  elBtnMoveDown.addEventListener("click", () => moveTaskDown());
  elBtnIndent.addEventListener("click", () => indentTask());
  elBtnOutdent.addEventListener("click", () => outdentTask());

  elProjectStart.addEventListener("change", () => {
    if (!state.model || !elProjectStart.value) return;
    const delta = diffDays(state.model.projectStart, elProjectStart.value);
    if (delta === 0) return;
    pushUndo();
    for (const t of state.model.tasks) {
      t.start = addDaysIso(t.start, delta);
      t.endExclusive = addDaysIso(t.endExclusive, delta);
    }
    recomputeSchedule({ cascade: false });
    render();
    scheduleAutoSave();
  });

  elAutoSchedule.addEventListener("change", () => { state.autoSchedule = elAutoSchedule.checked; });

  document.querySelectorAll(".seg-btn").forEach((btn) => {
    btn.addEventListener("click", () => {
      document.querySelectorAll(".seg-btn").forEach((b) => b.classList.remove("active"));
      btn.classList.add("active");
      state.zoom = btn.dataset.zoom;
      render();
    });
  });

  function openSettingsModal() {
    if (!state.model) return;
    elSetProjectName.value = state.model.name || "";
    elSetProjectCompany.value = state.model.company || "";
    renderRolesManager();
    elSettingsModal.classList.remove("hidden");
  }

  function closeSettingsModal() {
    elSettingsModal.classList.add("hidden");
  }

  function syncTaskRoleNamesFromIds() {
    const m = state.model;
    const resById = new Map(m.resources.map((r) => [r.id, r.name]));
    for (const t of m.tasks) {
      t.resourceIds = (t.resourceIds || []).filter((rid) => resById.has(rid));
      t.resources = t.resourceIds.map((rid) => resById.get(rid));
    }
  }

  function renderRolesManager() {
    const m = state.model;
    if (!m) return;
    elSetRolesList.innerHTML = m.resources.length
      ? m.resources.map((r) => `
          <div class="role-row" data-role-id="${escapeAttr(r.id)}">
            <input type="text" class="input-compact" value="${escapeAttr(r.name)}" />
            <button class="btn btn-outline btn-sm" data-del-role="${escapeAttr(r.id)}" title="Eliminar rol">✕</button>
          </div>
        `).join("")
      : `<div class="empty-hint">No hay roles definidos aún.</div>`;

    elSetRolesList.querySelectorAll(".role-row input").forEach((inp) => {
      inp.addEventListener("change", () => {
        const rid = inp.closest(".role-row").dataset.roleId;
        const role = m.resources.find((r) => r.id === rid);
        if (!role) return;
        const nextName = inp.value.trim();
        if (!nextName) {
          inp.value = role.name;
          return;
        }
        pushUndo();
        role.name = nextName;
        syncTaskRoleNamesFromIds();
        render();
        scheduleAutoSave();
      });
    });

    elSetRolesList.querySelectorAll("[data-del-role]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const rid = btn.dataset.delRole;
        pushUndo();
        m.resources = m.resources.filter((r) => r.id !== rid);
        syncTaskRoleNamesFromIds();
        renderRolesManager();
        render();
        scheduleAutoSave();
      });
    });
  }

  function addRoleFromModal() {
    const m = state.model;
    if (!m) return;
    const name = elSetNewRole.value.trim();
    if (!name) return;
    pushUndo();
    const maxId = m.resources.reduce((acc, r) => Math.max(acc, parseInt(r.id, 10) || 0), -1);
    m.resources.push({ id: String(maxId + 1), name });
    elSetNewRole.value = "";
    renderRolesManager();
    render();
    scheduleAutoSave();
  }

  elBtnCompile.addEventListener("click", compilePdf);
  elBtnViewPdf.addEventListener("click", () => {
    if (!state.activeSlug) return;
    openPdfModal(`/api/projects/${encodeURIComponent(state.activeSlug)}/pdf?t=${Date.now()}`, `build/${state.activeSlug}.pdf`);
  });
  elBtnClosePdf.addEventListener("click", closePdfModal);
  elPdfModal.addEventListener("click", (ev) => { if (ev.target === elPdfModal) closePdfModal(); });
  elBtnSettings.addEventListener("click", openSettingsModal);
  elBtnCloseSettings.addEventListener("click", closeSettingsModal);
  elSettingsModal.addEventListener("click", (ev) => { if (ev.target === elSettingsModal) closeSettingsModal(); });
  elBtnAddRole.addEventListener("click", addRoleFromModal);
  elSetNewRole.addEventListener("keydown", (ev) => {
    if (ev.key === "Enter") { ev.preventDefault(); addRoleFromModal(); }
  });
  elSetProjectName.addEventListener("change", () => {
    if (!state.model) return;
    const next = elSetProjectName.value.trim();
    if (!next) { elSetProjectName.value = state.model.name; return; }
    pushUndo();
    state.model.name = next;
    const opt = elProjectSelect.querySelector(`option[value="${CSS.escape(state.activeSlug)}"]`);
    if (opt) opt.textContent = `${next} (${state.activeSlug}.gan)`;
    render();
    scheduleAutoSave();
  });
  elSetProjectCompany.addEventListener("change", () => {
    if (!state.model) return;
    pushUndo();
    state.model.company = elSetProjectCompany.value.trim();
    scheduleAutoSave();
  });
  elBtnCloseInsp.addEventListener("click", () => elInspector.classList.add("collapsed"));

  elBtnUndo.addEventListener("click", () => {
    if (!state.undoStack.length) return;
    state.model = state.undoStack.pop();
    if (state.selectedId && !state.model.tasks.some((t) => t.id === state.selectedId)) {
      state.selectedId = null;
    }
    elBtnUndo.disabled = state.undoStack.length === 0;
    recomputeSchedule({ cascade: false });
    render();
    scheduleAutoSave();
  });

  elBtnTheme.addEventListener("click", () => {
    const html = document.documentElement;
    html.setAttribute("data-theme", html.getAttribute("data-theme") === "dark" ? "light" : "dark");
  });

  window.addEventListener("keydown", (ev) => {
    const modalOpen = !elSettingsModal.classList.contains("hidden") || !elPdfModal.classList.contains("hidden");
    const isEditingField = ["INPUT", "TEXTAREA", "SELECT"].includes(document.activeElement?.tagName) || document.activeElement?.isContentEditable;

    if ((ev.ctrlKey || ev.metaKey) && ev.key.toLowerCase() === "s") {
      ev.preventDefault();
      saveSchedule({ silent: false });
      return;
    }
    if (ev.key === "Escape") {
      if (!elSettingsModal.classList.contains("hidden")) closeSettingsModal();
      else if (!elPdfModal.classList.contains("hidden")) closePdfModal();
      else elInspector.classList.add("collapsed");
      return;
    }
    if (modalOpen || isEditingField) return;

    if ((ev.ctrlKey || ev.metaKey) && ev.key.toLowerCase() === "z") {
      ev.preventDefault();
      elBtnUndo.click();
    } else if (ev.altKey && ev.shiftKey && state.selectedId) {
      if (ev.key === "ArrowUp") { ev.preventDefault(); moveTaskUp(); }
      else if (ev.key === "ArrowDown") { ev.preventDefault(); moveTaskDown(); }
      else if (ev.key === "ArrowRight") { ev.preventDefault(); indentTask(); }
      else if (ev.key === "ArrowLeft") { ev.preventDefault(); outdentTask(); }
    } else if (!ev.altKey && !ev.shiftKey && !ev.ctrlKey && !ev.metaKey && state.model && (ev.key === "ArrowUp" || ev.key === "ArrowDown")) {
      const visible = getVisibleTasks();
      if (!visible.length) return;
      const curIdx = visible.findIndex((t) => t.id === state.selectedId);
      if (curIdx === -1) return;
      const nextIdx = ev.key === "ArrowUp" ? Math.max(0, curIdx - 1) : Math.min(visible.length - 1, curIdx + 1);
      if (nextIdx !== curIdx) {
        ev.preventDefault();
        selectTask(visible[nextIdx].id, {
          scrollToRow: true,
          openInspector: !elInspector.classList.contains("collapsed"),
        });
      }
    }
  });

  function escapeHtml(str) {
    return String(str).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  }
  function escapeAttr(str) { return escapeHtml(str); }

  loadProjectList().catch((err) => showToast(err.message, true));
})();
