"""Shared read-only HTML/CSS shell for monitor/ — Orca-inspired multi-pane dark CLI workspace (pure Python stdlib,
zero external assets, ~50 lines optional zero-dep inline JS for shortcuts & pane resize)."""
from __future__ import annotations

import html

STYLE = """
:root {
  --bg: #0d0f12;
  --bg-rail: #12151a;
  --bg-elev: #171b22;
  --bg-hover: #1c212b;
  --bg-active: #202735;
  --border: #242a35;
  --border-soft: #1a1f28;
  --text: #e2e6ee;
  --text-2: #9ea7b8;
  --muted: #677185;
  --accent: #58a6ff;
  --ok: #3fb950;
  --warn: #e3b341;
  --bad: #f85149;
  --purple: #bc8cff;
  --target-bg: #332912;
  --left-w: 220px;
  --right-w: 280px;
  --mono: ui-monospace, "SF Mono", SFMono-Regular, Menlo, Monaco, Consolas, "PingFang SC", "Hiragino Sans GB", monospace;
}

* { box-sizing: border-box; }
html, body { margin: 0; padding: 0; height: 100%; }
body {
  font-family: var(--mono);
  font-size: 12.5px;
  line-height: 1.5;
  color: var(--text);
  background: var(--bg);
  font-variant-numeric: tabular-nums;
  -webkit-font-smoothing: antialiased;
  display: grid;
  grid-template-rows: 34px minmax(0, 1fr) 26px;
  height: 100vh;
  overflow: hidden;
}

a { color: var(--accent); text-decoration: none; }
a:hover { text-decoration: underline; }
pre { margin: 0; font: inherit; white-space: pre-wrap; word-break: break-word; }

.dim { color: var(--muted); }
.t-ok { color: var(--ok); }
.t-info { color: var(--accent); }
.t-warn { color: var(--warn); }
.t-bad { color: var(--bad); font-weight: 600; }
.t-purple { color: var(--purple); }
.num { white-space: nowrap; }

/* Custom subtle scrollbars */
::-webkit-scrollbar { width: 7px; height: 7px; }
::-webkit-scrollbar-track { background: transparent; }
::-webkit-scrollbar-thumb { background: #262c38; border-radius: 3px; }
::-webkit-scrollbar-thumb:hover { background: #363f50; }

/* Top compact titlebar (~34px, Orca-style for --app windows) */
.topbar {
  background: var(--bg-rail);
  border-bottom: 1px solid var(--border);
  padding: 0 12px;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  min-width: 0;
  user-select: none;
}
.brand-row {
  display: flex;
  align-items: center;
  gap: 6px;
  min-width: 0;
  overflow: hidden;
  white-space: nowrap;
}
.brand {
  font-weight: 700;
  color: var(--text);
  letter-spacing: 0.04em;
  font-size: 12px;
}
.brand:hover { color: var(--accent); text-decoration: none; }
.crumb-sep { color: var(--muted); }
.crumb { color: var(--text-2); overflow: hidden; text-overflow: ellipsis; }
.crumb-cur { color: var(--text); font-weight: 600; overflow: hidden; text-overflow: ellipsis; }
.topbar-right {
  display: flex;
  align-items: center;
  gap: 8px;
  font-size: 11.5px;
  color: var(--muted);
  white-space: nowrap;
}
.tb-btn {
  background: transparent;
  border: 1px solid var(--border);
  color: var(--text-2);
  font: inherit;
  font-size: 11.5px;
  padding: 1px 6px;
  border-radius: 3px;
  cursor: pointer;
  line-height: 1.4;
}
.tb-btn:hover { background: var(--bg-hover); color: var(--text); text-decoration: none; }
.tb-sep { color: var(--border); }

/* 3-pane Workspace Grid */
.workspace {
  display: grid;
  grid-template-columns: var(--left-w) 4px minmax(0, 1fr) 4px var(--right-w);
  min-height: 0;
  overflow: hidden;
}
.workspace.no-right {
  grid-template-columns: var(--left-w) 4px minmax(0, 1fr);
}
body.hide-left .workspace {
  grid-template-columns: 0 0 minmax(0, 1fr) 4px var(--right-w);
}
body.hide-left .workspace.no-right {
  grid-template-columns: 0 0 minmax(0, 1fr);
}
body.hide-right .workspace {
  grid-template-columns: var(--left-w) 4px minmax(0, 1fr) 0 0;
}
body.hide-left.hide-right .workspace {
  grid-template-columns: 0 0 minmax(0, 1fr) 0 0;
}
body.hide-left .sidebar, body.hide-left .gutter[data-resize="left"] { display: none; }
body.hide-right .inspector, body.hide-right .gutter[data-resize="right"] { display: none; }

.gutter {
  background: var(--bg-rail);
  cursor: col-resize;
  position: relative;
  user-select: none;
}
.gutter::after {
  content: "";
  position: absolute;
  top: 0; bottom: 0; left: 1px;
  width: 1px;
  background: var(--border);
}
.gutter:hover::after, .gutter.dragging::after {
  background: var(--accent);
  width: 2px;
}

/* Left Sidebar */
.sidebar {
  background: var(--bg-rail);
  overflow-y: auto;
  min-height: 0;
  padding: 8px 8px 16px;
  display: flex;
  flex-direction: column;
  gap: 10px;
  font-size: 12px;
}
.nav-search input {
  width: 100%;
  background: var(--bg);
  border: 1px solid var(--border);
  border-radius: 3px;
  color: var(--text);
  font: inherit;
  font-size: 11.5px;
  padding: 4px 7px;
  outline: none;
}
.nav-search input:focus { border-color: var(--accent); }
.nav-search input::placeholder { color: var(--muted); }

.nav-needs {
  border: 1px solid var(--border);
  border-radius: 3px;
  background: var(--bg);
  padding: 5px 7px;
}
.nav-needs.has-needs {
  border-color: rgba(248, 81, 73, 0.45);
  border-left: 2px solid var(--bad);
}
.nav-needs-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 6px;
  color: var(--text);
  font-size: 11.5px;
  font-weight: 600;
}
.nav-needs-head:hover { text-decoration: none; }
.nav-needs-list {
  margin-top: 4px;
  display: flex;
  flex-direction: column;
  gap: 2px;
}
.nav-need-item {
  color: var(--text-2);
  font-size: 11px;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}
.nav-need-item:hover { color: var(--text); }
.nav-need-more { font-size: 11px; color: var(--muted); }

.nav-sec { display: flex; flex-direction: column; gap: 3px; }
.nav-sec-title {
  font-size: 10.5px;
  font-weight: 700;
  color: var(--muted);
  letter-spacing: 0.08em;
  padding: 2px 4px;
}
.nav-proj { display: flex; flex-direction: column; }
.nav-proj-sum {
  cursor: pointer;
  list-style: none;
  display: flex;
  align-items: center;
  gap: 5px;
  padding: 3px 4px;
  border-radius: 3px;
  color: var(--text);
  font-weight: 600;
  user-select: none;
}
.nav-proj-sum::-webkit-details-marker { display: none; }
.nav-proj-sum:hover { background: var(--bg-hover); }
.nav-proj-name { flex: 1 1 auto; min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.nav-proj-body { display: flex; flex-direction: column; gap: 1px; padding-left: 4px; }

.nav-row {
  display: flex;
  align-items: center;
  gap: 5px;
  padding: 3px 6px;
  border-radius: 3px;
  color: var(--text-2);
  min-width: 0;
}
.nav-row:hover { background: var(--bg-hover); color: var(--text); text-decoration: none; }
.nav-row.is-active {
  background: var(--bg-active);
  color: var(--text);
  font-weight: 600;
}
.nav-stem { color: var(--border); font-size: 11px; flex: 0 0 auto; }
.nav-glyph { flex: 0 0 auto; font-size: 11px; width: 1.2ch; text-align: center; }
.nav-label { flex: 1 1 auto; min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.nav-meta { flex: 0 0 auto; font-size: 10.5px; color: var(--muted); white-space: nowrap; }
.nav-badge {
  flex: 0 0 auto;
  font-size: 10.5px;
  padding: 0 5px;
  border-radius: 3px;
  background: var(--bg-elev);
  color: var(--text-2);
}
.nav-badge.bad { background: rgba(248, 81, 73, 0.16); color: var(--bad); }
.nav-badge.info { background: rgba(88, 166, 255, 0.14); color: var(--accent); }

.nav-rover-children {
  padding-left: 14px;
  display: flex;
  flex-direction: column;
  gap: 1px;
}
.nav-active-rover { font-size: 11.5px; color: var(--text); }
.nav-hidden { display: none !important; }

/* Blue breathing indicator for running rovers */
.pulse-dot {
  display: inline-block;
  width: 7px;
  height: 7px;
  border-radius: 50%;
  background: var(--accent);
  box-shadow: 0 0 0 0 rgba(88, 166, 255, 0.7);
  animation: pulse-blue 2s ease-in-out infinite;
  flex: 0 0 auto;
  margin: 0 2px;
}
.pulse-dot.bad {
  background: var(--bad);
  box-shadow: 0 0 0 0 rgba(248, 81, 73, 0.7);
  animation: pulse-red 1.8s ease-in-out infinite;
}
@keyframes pulse-blue {
  0%, 100% { box-shadow: 0 0 0 0 rgba(88, 166, 255, 0.75); opacity: 1; }
  50% { box-shadow: 0 0 0 5px rgba(88, 166, 255, 0); opacity: 0.72; }
}
@keyframes pulse-red {
  0%, 100% { box-shadow: 0 0 0 0 rgba(248, 81, 73, 0.75); opacity: 1; }
  50% { box-shadow: 0 0 0 5px rgba(248, 81, 73, 0); opacity: 0.72; }
}

/* Mission Control 3D orbital telemetry banner on Rover Center */
.orbit-banner {
  position: relative;
  flex: 0 0 auto;
  border: 1px solid var(--border);
  border-radius: 4px;
  background: radial-gradient(ellipse at 20% 50%, #121c2c 0%, #0d1016 68%);
  padding: 10px 14px;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 16px;
  flex-wrap: wrap;
  overflow: hidden;
}
.orbit-banner::before, .orbit-banner::after {
  content: "";
  position: absolute;
  width: 8px;
  height: 8px;
  border-color: rgba(88, 166, 255, 0.45);
  border-style: solid;
  pointer-events: none;
}
.orbit-banner::before { top: 4px; left: 4px; border-width: 1px 0 0 1px; }
.orbit-banner::after { bottom: 4px; right: 4px; border-width: 0 1px 1px 0; }
.orbit-canvas-wrap {
  flex: 0 0 auto;
  display: flex;
  align-items: center;
  justify-content: center;
}
.orbit-canvas {
  display: block;
  width: 280px;
  height: 118px;
}
.orbit-telemetry {
  display: flex;
  flex-direction: column;
  gap: 7px;
  flex: 1 1 220px;
  min-width: 0;
}
.orbit-head-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  flex-wrap: wrap;
}
.orbit-title {
  font-size: 11px;
  font-weight: 700;
  letter-spacing: 0.1em;
  color: var(--text-2);
}
.orbit-mode {
  font-size: 10px;
  font-weight: 700;
  letter-spacing: 0.08em;
  padding: 1px 6px;
  border-radius: 3px;
  border: 1px solid var(--border);
  color: var(--muted);
  background: rgba(13, 15, 18, 0.6);
}
.orbit-mode.live {
  color: var(--accent);
  border-color: rgba(88, 166, 255, 0.45);
  background: rgba(88, 166, 255, 0.1);
}
.orbit-mode.dock {
  color: var(--warn);
  border-color: rgba(227, 179, 65, 0.45);
  background: rgba(227, 179, 65, 0.1);
}
.orbit-stats {
  display: flex;
  flex-wrap: wrap;
  gap: 6px 16px;
  font-size: 12px;
  align-items: center;
}
.orbit-stat { display: inline-flex; align-items: center; gap: 5px; white-space: nowrap; }
.gpu-tag {
  display: inline-block;
  font-size: 11px;
  color: var(--text-2);
  background: var(--bg-elev);
  border: 1px solid var(--border);
  border-radius: 3px;
  padding: 0 4px;
  margin: 1px 3px 1px 0;
}

/* Center Main Pane */
.main-pane {
  display: flex;
  flex-direction: column;
  min-width: 0;
  min-height: 0;
  background: var(--bg);
}
.pane-tabs {
  flex: 0 0 auto;
  background: var(--bg-rail);
  border-bottom: 1px solid var(--border);
  padding: 3px 12px;
  min-height: 32px;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 6px 10px;
  flex-wrap: wrap;
}
.pane-tabs-left, .pane-tabs-right {
  display: flex;
  align-items: center;
  gap: 4px;
  flex-wrap: wrap;
}
.ptab {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  padding: 4px 9px;
  border-radius: 3px;
  font-size: 12px;
  color: var(--text-2);
}
.ptab:hover { background: var(--bg-hover); color: var(--text); text-decoration: none; }
.ptab.is-active {
  background: var(--bg-active);
  color: var(--text);
  font-weight: 600;
}

.pane-scroll {
  flex: 1 1 auto;
  overflow-y: auto;
  min-height: 0;
  padding: 14px 18px 42px;
  display: flex;
  flex-direction: column;
  gap: 16px;
}

/* Full-pane document header inside Center Pane */
.doc-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  padding-bottom: 8px;
  border-bottom: 1px solid var(--border);
  font-size: 12px;
  flex-wrap: wrap;
}
.doc-title { font-weight: 700; color: var(--text); word-break: break-all; }
.doc-actions { display: inline-flex; gap: 10px; flex: 0 0 auto; font-size: 11.5px; }

/* Right Inspector */
.inspector {
  background: var(--bg-rail);
  overflow-y: auto;
  min-height: 0;
  padding: 10px 12px 32px;
  display: flex;
  flex-direction: column;
  gap: 14px;
  font-size: 12px;
}
.insp-sec { display: flex; flex-direction: column; gap: 6px; }
.insp-head {
  display: flex;
  align-items: center;
  gap: 6px;
  font-size: 11px;
  font-weight: 700;
  color: var(--muted);
  letter-spacing: 0.06em;
  text-transform: uppercase;
}
.insp-head .sec-rule { background: var(--border); }
.insp-kv {
  display: grid;
  grid-template-columns: auto minmax(0, 1fr);
  gap: 3px 10px;
  align-items: baseline;
}
.insp-k { color: var(--muted); white-space: nowrap; }
.insp-v { color: var(--text); word-break: break-word; min-width: 0; }

/* Orca-style Changes list in Right Inspector */
.chg-list { display: flex; flex-direction: column; gap: 2px; font-size: 11.5px; }
.chg-row {
  display: grid;
  grid-template-columns: 1.8ch minmax(0, 1fr) auto;
  gap: 6px;
  align-items: baseline;
  padding: 2px 4px;
  border-radius: 3px;
}
.chg-row:hover { background: var(--bg-hover); }
.chg-st { font-weight: 700; text-align: center; }
.chg-path { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; color: var(--text); }
.chg-dir { color: var(--muted); font-size: 11px; margin-left: 5px; }
.chg-stat { white-space: nowrap; font-size: 11px; display: inline-flex; gap: 4px; }
.chg-group-title { font-size: 11px; color: var(--warn); font-weight: 600; margin-top: 2px; }
.chg-commit {
  display: flex;
  gap: 6px;
  font-size: 11.5px;
  padding: 1px 4px;
  align-items: baseline;
}
.chg-commit-sub { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; color: var(--text-2); flex: 1 1 auto; }

/* Bottom Status Bar (~26px) */
.statusbar {
  background: var(--bg-rail);
  border-top: 1px solid var(--border);
  padding: 0 12px;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  font-size: 11.5px;
  color: var(--muted);
  overflow: hidden;
  white-space: nowrap;
}
.sb-left, .sb-right {
  display: flex;
  align-items: center;
  gap: 12px;
  min-width: 0;
}
.sb-left { overflow-x: auto; }
.sb-cl { color: var(--text-2); display: inline-flex; align-items: center; gap: 5px; }
.sb-cl:hover { color: var(--text); text-decoration: none; }
.sb-cname { color: var(--text); font-weight: 600; }
.sb-sep { color: var(--border); }

/* Terminal section headers */
.sec { display: flex; flex-direction: column; gap: 8px; }
.sec-head {
  display: flex;
  align-items: center;
  gap: 8px;
  font-size: 12px;
  line-height: 1.3;
}
.sec-title {
  font-weight: 700;
  color: var(--text);
  white-space: nowrap;
}
.sec-title::before {
  content: "── ";
  color: var(--muted);
  font-weight: 400;
}
.sec-title.major::before {
  content: "══ ";
  color: var(--text-2);
}
.sec-title.plain::before { content: none; }
.sec-rule {
  flex: 1 1 auto;
  height: 1px;
  background: var(--border);
  min-width: 12px;
}
.sec-note { font-size: 11.5px; color: var(--muted); white-space: nowrap; }
.sec-count { color: var(--muted); font-weight: 400; }

/* Status inline token */
.st { white-space: nowrap; }
.st-ok { color: var(--ok); }
.st-info { color: var(--accent); }
.st-warn { color: var(--warn); }
.st-bad { color: var(--bad); font-weight: 600; }
.st-purple { color: var(--purple); }
.st-dim { color: var(--muted); }
.st-list { display: inline-flex; flex-wrap: wrap; gap: 2px 10px; }

/* NEEDS YOU */
.needs-box {
  border-left: 2px solid var(--bad);
  background: rgba(248, 81, 73, 0.06);
  padding: 6px 10px;
  display: flex;
  flex-direction: column;
  gap: 4px;
}
.needs-row { display: flex; align-items: baseline; gap: 8px; }
.needs-ok { color: var(--ok); padding-left: 2px; }

/* Minimalist terminal tables */
.table-wrap { overflow-x: auto; }
table.t {
  width: 100%;
  border-collapse: collapse;
  font-size: 12px;
}
table.t th {
  text-align: left;
  font-weight: 600;
  color: var(--muted);
  padding: 5px 8px;
  border-top: 1px solid var(--border);
  border-bottom: 1px solid var(--border);
  white-space: nowrap;
}
table.t td {
  padding: 6px 8px;
  border-bottom: 1px solid var(--border-soft);
  vertical-align: top;
}
table.t tbody tr:last-child td { border-bottom: 1px solid var(--border); }
table.t tbody tr:hover td { background: var(--bg-hover); }
table.t th.r, table.t td.r { text-align: right; }
.empty { color: var(--muted); padding: 4px 2px; font-size: 12px; }

/* Unicode slot bar & budget bar */
.lane { white-space: nowrap; }
.lane-bar { letter-spacing: 0.03em; margin-right: 5px; }
.lane-bar .on { color: var(--accent); }
.lane-bar .on-warn { color: var(--warn); }
.lane-bar .on-full { color: var(--bad); }
.lane-bar .off { color: #454f63; }
.lane-sub { color: var(--muted); font-size: 11.5px; margin-left: 6px; }

/* Cluster compact block in inspector */
.cl-card {
  border: 1px solid var(--border);
  border-radius: 3px;
  padding: 7px 9px;
  background: var(--bg);
  display: flex;
  flex-direction: column;
  gap: 4px;
}
.cl-card-head { display: flex; align-items: baseline; justify-content: space-between; gap: 8px; }
.cl-lane-row { display: flex; align-items: baseline; gap: 6px; font-size: 11.5px; flex-wrap: wrap; }
.cl-lane-lbl { color: var(--muted); width: 4ch; }

/* Collapsible sections */
details.fold > summary { cursor: pointer; list-style: none; user-select: none; }
details.fold > summary::-webkit-details-marker { display: none; }
.caret { color: var(--muted); display: inline-block; width: 1.4ch; }
details > summary .caret::before { content: "▸"; }
details[open] > summary .caret::before { content: "▾"; }
.fold-body { margin-top: 6px; }

/* Header blocks */
.meta-head {
  display: flex;
  flex-direction: column;
  gap: 6px;
  padding-bottom: 10px;
  border-bottom: 1px solid var(--border);
}
.meta-title-row {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  gap: 10px;
  flex-wrap: wrap;
}
.meta-title {
  margin: 0;
  font-size: 14px;
  font-weight: 700;
  color: var(--text);
  display: inline-flex;
  align-items: baseline;
  gap: 10px;
  flex-wrap: wrap;
}
.cmd-links {
  display: inline-flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
  font-size: 12px;
}
.cmd-links a, .cmd-links span { white-space: nowrap; }
.kv-lines { display: flex; flex-direction: column; gap: 3px; font-size: 12px; }
.kv-line { display: flex; flex-wrap: wrap; gap: 4px 20px; }
.kv-pair { display: inline-flex; gap: 7px; align-items: baseline; }
.kv-k { color: var(--muted); min-width: 5ch; }
.kv-v { color: var(--text); word-break: break-all; }

.note-line {
  border-left: 2px solid var(--bad);
  background: rgba(248, 81, 73, 0.06);
  padding: 3px 8px;
  color: var(--bad);
  font-size: 12px;
}

/* Experiment question + conclusion */
.exp-id-col { display: flex; flex-direction: column; gap: 2px; max-width: 190px; overflow-wrap: anywhere; }
.exp-qa { display: flex; flex-direction: column; gap: 4px; min-width: 0; overflow-wrap: anywhere; }
.exp-q { color: var(--text-2); line-height: 1.5; }
.exp-concl { display: flex; align-items: baseline; gap: 6px; color: var(--text); line-height: 1.5; }
.exp-concl-tree { color: var(--ok); flex: 0 0 auto; }
.exp-concl.abandoned .exp-concl-tree { color: var(--warn); }
.hero-concl {
  border-left: 2px solid var(--ok);
  background: rgba(63, 185, 80, 0.06);
  padding: 5px 10px;
  display: flex;
  flex-direction: column;
  gap: 2px;
}
.hero-concl.abandoned {
  border-left-color: var(--warn);
  background: rgba(227, 179, 65, 0.06);
}

/* Record tree */
.tree { display: flex; flex-direction: column; gap: 2px; font-size: 12px; }
.tree-row { display: flex; align-items: baseline; gap: 5px; flex-wrap: nowrap; min-width: 0; }
.tree-row > a, .tree-row > span:not(.tree-stem) { min-width: 0; word-break: break-word; }
.tree-stem { color: var(--muted); white-space: pre; flex: 0 0 auto; }

/* Rover OUTLINE */
.ol { display: flex; flex-direction: column; gap: 8px; }
.ol-turn { display: flex; flex-direction: column; gap: 2px; }
.ol-head { display: flex; align-items: baseline; gap: 8px; flex-wrap: wrap; }
.ol-id { font-weight: 700; }
.ol-tree { display: flex; flex-direction: column; gap: 2px; padding-left: 2ch; }
.ol-branch {
  display: grid;
  grid-template-columns: 2.5ch 5.5ch minmax(0, 1fr);
  gap: 4px;
  align-items: baseline;
  font-size: 12px;
}
.ol-branch-stem { color: var(--muted); }
.ol-branch-k { color: var(--muted); }
.ol-branch-v { color: var(--text); word-break: break-word; min-width: 0; }
.ol-dirty { border-left: 2px solid var(--warn); padding-left: 8px; }

/* Rover trajectory turns */
.turn {
  display: flex;
  flex-direction: column;
  gap: 7px;
  padding-top: 2px;
  scroll-margin-top: 12px;
}
.turn-head {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
  padding: 5px 8px;
  background: var(--bg-rail);
  border: 1px solid var(--border);
  border-radius: 3px;
  font-size: 12px;
}
.turn-title { font-weight: 700; color: var(--text); }
.turn-meta { color: var(--muted); margin-left: auto; display: inline-flex; gap: 10px; flex-wrap: wrap; }
.turn-label {
  font-size: 10.5px;
  font-weight: 700;
  color: var(--muted);
  letter-spacing: 0.07em;
  margin-bottom: 3px;
}
.state-box {
  border-left: 2px solid var(--border);
  padding: 3px 0 3px 10px;
  color: var(--text-2);
  font-size: 12px;
}
details.state-fold > summary { cursor: pointer; list-style: none; }
details.state-fold > summary::-webkit-details-marker { display: none; }
.state-toggle { display: inline-block; margin-top: 3px; font-size: 11.5px; color: var(--accent); }
.state-less { display: none; margin-top: 0; margin-bottom: 3px; }
details.state-fold[open] > summary .state-preview,
details.state-fold[open] > summary .state-more { display: none; }
details.state-fold[open] > summary .state-less { display: inline-block; }

/* Action rows */
.actions { display: flex; flex-direction: column; gap: 2px; }
.act-row, details.act > summary {
  display: grid;
  grid-template-columns: 1.5ch 5.5ch 12.5ch minmax(0, 1fr) auto;
  gap: 7px;
  align-items: baseline;
  padding: 3px 6px;
  border-radius: 3px;
  font-size: 12px;
  scroll-margin-top: 12px;
}
.act-row:hover, details.act > summary:hover { background: var(--bg-hover); }
.act-row.say {
  border-left: 2px solid var(--accent);
  background: rgba(88, 166, 255, 0.05);
  padding-left: 8px;
  margin: 2px 0;
}
.act-row.failed, details.act.failed > summary {
  border-left: 2px solid var(--bad);
  background: rgba(248, 81, 73, 0.06);
  padding-left: 8px;
}
.act-row.text-dim { color: var(--muted); }
.act-idx { text-align: right; color: var(--muted); white-space: nowrap; }
.act-tag { white-space: nowrap; }
.act-body { min-width: 0; word-break: break-word; }
.act-tail { color: var(--muted); white-space: nowrap; display: inline-flex; gap: 8px; font-size: 11.5px; }

details.act > summary { cursor: pointer; list-style: none; }
details.act > summary::-webkit-details-marker { display: none; }
details.act > summary .act-caret { color: var(--muted); }
details.act > summary .act-caret::before { content: "▸"; }
details.act[open] > summary .act-caret::before { content: "▾"; }
details.act.grp > summary { color: var(--muted); }
details.act > pre.act-full {
  margin: 3px 0 7px 6ch;
  padding: 8px 10px;
  background: var(--bg-elev);
  border: 1px solid var(--border);
  border-radius: 3px;
  font-size: 11.5px;
  line-height: 1.5;
  overflow-x: auto;
  color: var(--text-2);
}
details.act > .items {
  margin: 2px 0 6px 2ch;
  padding-left: 1ch;
  border-left: 1px solid var(--border);
  display: flex;
  flex-direction: column;
  gap: 2px;
}

/* Raw document view */
.doc-pre {
  padding: 10px 0 10px 12px;
  border-left: 2px solid var(--border);
  font-size: 12px;
  line-height: 1.6;
  overflow-x: auto;
  color: var(--text);
}
.rundir-list {
  display: flex;
  flex-direction: column;
  gap: 5px;
  padding-left: 1ch;
  font-size: 11.5px;
}

/* Rover mini job rows in inspector */
.rjob-row {
  display: grid;
  grid-template-columns: auto minmax(0, 1fr) auto;
  gap: 6px;
  align-items: baseline;
  font-size: 11.5px;
  padding: 2px 4px;
  border-radius: 3px;
}
.rjob-row:hover { background: var(--bg-hover); }
.rjob-id { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; color: var(--text-2); }

/* Anchor highlight */
.act-row:target, details.act:target > summary, .turn:target > .turn-head {
  background: var(--target-bg);
  border-color: var(--warn);
}

/* Responsive fallback on narrow viewports */
@media (max-width: 900px) {
  body { height: auto; overflow: auto; grid-template-rows: 34px auto 26px; }
  .workspace, .workspace.no-right { display: flex; flex-direction: column; overflow: visible; }
  .gutter { display: none; }
  .sidebar, .inspector { border-bottom: 1px solid var(--border); max-height: 45vh; }
}
"""

SCRIPT = r"""
(() => {
  const S = localStorage, R = document.documentElement, B = document.body;
  const setW = (k, v) => { R.style.setProperty(k, v + 'px'); S.setItem('cape:' + k, v); };
  ['--left-w', '--right-w'].forEach(k => { const v = +S.getItem('cape:' + k); if (v >= 160 && v <= 560) R.style.setProperty(k, v + 'px'); });
  const syncToggle = (cls, key) => { if (S.getItem('cape:' + key) === '1') B.classList.add(cls); };
  syncToggle('hide-left', 'hl'); syncToggle('hide-right', 'hr');
  const toggle = (cls, key) => { B.classList.toggle(cls); S.setItem('cape:' + key, B.classList.contains(cls) ? '1' : '0'); };
  document.getElementById('btn-left')?.addEventListener('click', () => toggle('hide-left', 'hl'));
  document.getElementById('btn-right')?.addEventListener('click', () => toggle('hide-right', 'hr'));

  // Draggable resize gutters
  document.querySelectorAll('.gutter').forEach(g => g.addEventListener('mousedown', e => {
    e.preventDefault(); g.classList.add('dragging');
    const side = g.dataset.resize;
    const move = ev => {
      const w = side === 'left' ? ev.clientX : window.innerWidth - ev.clientX;
      setW(side === 'left' ? '--left-w' : '--right-w', Math.max(170, Math.min(540, w)));
    };
    const up = () => { g.classList.remove('dragging'); window.removeEventListener('mousemove', move); window.removeEventListener('mouseup', up); };
    window.addEventListener('mousemove', move); window.addEventListener('mouseup', up);
  }));

  // Sidebar live filter
  const inp = document.getElementById('nav-filter');
  const applyFilter = () => {
    const q = (inp?.value || '').trim().toLowerCase();
    document.querySelectorAll('[data-nav-item]').forEach(el => {
      el.classList.toggle('nav-hidden', !!q && !(el.dataset.search || '').includes(q));
    });
    document.querySelectorAll('[data-nav-group]').forEach(gr => {
      const any = [...gr.querySelectorAll('[data-nav-item]')].some(el => !el.classList.contains('nav-hidden'));
      gr.classList.toggle('nav-hidden', !!q && !any && !(gr.dataset.search || '').includes(q));
      if (q && any) { gr.open = true; gr.querySelectorAll('details').forEach(d => d.open = true); }
    });
  };
  inp?.addEventListener('input', applyFilter);

  // Orca-style keyboard shortcuts: / filter, [ ] toggle sidebars, r reload
  document.addEventListener('keydown', e => {
    if (e.metaKey || e.ctrlKey || e.altKey) return;
    if (document.activeElement === inp) {
      if (e.key === 'Escape') { inp.value = ''; applyFilter(); inp.blur(); }
      return;
    }
    if (/INPUT|TEXTAREA|SELECT/.test(document.activeElement?.tagName || '')) return;
    if (e.key === '/') { e.preventDefault(); B.classList.remove('hide-left'); setTimeout(() => { inp?.focus(); inp?.select(); }, 0); }
    else if (e.key === '[') toggle('hide-left', 'hl');
    else if (e.key === ']') toggle('hide-right', 'hr');
    else if (e.key === 'r') location.reload();
  });

  // Low-power Mission Control wireframe globe + orbits on Rover Center
  // Zero timer / 0% CPU in standby (0 live rovers); calm ~6.5 FPS (~150ms) when rovers are flying.
  const cv = document.getElementById('orbit-canvas');
  if (cv && cv.getContext) {
    const ctx = cv.getContext('2d');
    const dpr = Math.min(window.devicePixelRatio || 1, 1.5);
    const W = 280, H = 114, cx = W * 0.5, cy = H * 0.52, R = 32, TILT = 0.36;
    cv.width = Math.round(W * dpr); cv.height = Math.round(H * dpr);
    ctx.scale(dpr, dpr);
    const fleet = (() => { try { return JSON.parse(cv.dataset.fleet || '[]'); } catch { return []; } })();
    const reduced = window.matchMedia?.('(prefers-reduced-motion: reduce)')?.matches;
    const animate = fleet.length > 0 && !reduced;

    // Cache gradients once (zero per-frame allocations)
    const sphGrad = ctx.createRadialGradient(cx - R * 0.35, cy - R * 0.35, 3, cx, cy, R);
    sphGrad.addColorStop(0, '#152942'); sphGrad.addColorStop(0.7, '#0d1828'); sphGrad.addColorStop(1, '#08101c');
    const stars = Array.from({ length: 16 }, (_, i) => [((i * 89 + 17) % (W - 12)) + 6, ((i * 47 + 9) % (H - 12)) + 6]);

    const sats = fleet.length ? fleet.slice(0, 6).map((f, i) => ({
      label: (f.slug || 'RV').slice(0, 10),
      color: f.tone === 'bad' ? '#f85149' : (f.status === 'landed' ? '#e3b341' : '#58a6ff'),
      a: R * (1.62 + (i % 3) * 0.24),
      b: R * (0.56 + (i % 2) * 0.14),
      inc: -0.42 + i * 0.26,
      speed: f.status === 'landed' ? 0.18 : (0.45 + (i % 3) * 0.12),
      phase: i * 1.35,
      live: f.status === 'active',
    })) : [
      { label: '', color: '#3b6ea8', a: R * 1.8, b: R * 0.6, inc: -0.34, speed: 0, phase: 0.7, live: false },
      { label: '', color: '#29486d', a: R * 1.54, b: R * 0.5, inc: 0.4, speed: 0, phase: 3.4, live: false },
    ];

    const cTilt = Math.cos(TILT), sTilt = Math.sin(TILT);
    const projSphere = (lat, lon, rot) => {
      const cl = Math.cos(lat), sl = Math.sin(lat), ln = lon + rot;
      const x = R * cl * Math.sin(ln), y0 = -R * sl, z0 = R * cl * Math.cos(ln);
      return [cx + x, cy + y0 * cTilt - z0 * sTilt, y0 * sTilt + z0 * cTilt];
    };
    const projOrbit = (s, th) => {
      const x0 = s.a * Math.cos(th), y0 = s.b * Math.sin(th), z0 = Math.sin(th);
      const ci = Math.cos(s.inc), si = Math.sin(s.inc);
      return [cx + x0 * ci - y0 * si, cy + x0 * si + y0 * ci, z0];
    };

    const drawOrbitHalf = (s, front) => {
      ctx.save();
      ctx.beginPath();
      let on = false;
      for (let i = 0; i <= 40; i++) {
        const [x, y, z] = projOrbit(s, (i / 40) * Math.PI * 2);
        if ((z >= 0) === front) { if (!on) { ctx.moveTo(x, y); on = true; } else ctx.lineTo(x, y); }
        else on = false;
      }
      ctx.strokeStyle = s.live ? (front ? 'rgba(88,166,255,0.4)' : 'rgba(88,166,255,0.12)')
                               : (front ? 'rgba(110,145,190,0.26)' : 'rgba(110,145,190,0.09)');
      if (!s.live) ctx.setLineDash([2, 3]);
      ctx.lineWidth = s.live && front ? 1.05 : 0.8;
      ctx.stroke();
      ctx.restore();
    };

    const drawSat = (s, t, front) => {
      const th = t * s.speed + s.phase;
      const [x, y, z] = projOrbit(s, th);
      if ((z >= 0) !== front) return;
      if (!front && Math.hypot(x - cx, y - cy) < R - 1) return;
      if (s.live && front) {
        ctx.beginPath();
        for (let k = 0; k <= 8; k++) {
          const [tx, ty] = projOrbit(s, th - (0.42 * k) / 8);
          if (k === 0) ctx.moveTo(tx, ty); else ctx.lineTo(tx, ty);
        }
        ctx.strokeStyle = s.color; ctx.globalAlpha = 0.45; ctx.lineWidth = 1.4; ctx.stroke();
      }
      ctx.globalAlpha = front ? 1 : 0.4;
      ctx.fillStyle = s.live ? '#e8f3ff' : s.color;
      ctx.beginPath(); ctx.arc(x, y, s.live ? 2.3 : 1.7, 0, Math.PI * 2); ctx.fill();
      if (s.live && front) {
        ctx.strokeStyle = s.color; ctx.globalAlpha = 0.55; ctx.lineWidth = 1;
        ctx.beginPath(); ctx.arc(x, y, 4.6, 0, Math.PI * 2); ctx.stroke();
        ctx.globalAlpha = 0.9;
        ctx.font = '9px ui-monospace, SFMono-Regular, Menlo, monospace';
        ctx.fillStyle = s.color; ctx.fillText(s.label, x + 6, y - 3);
      }
      ctx.globalAlpha = 1;
    };

    let t = 0;
    const draw = () => {
      if (document.hidden) return;
      ctx.clearRect(0, 0, W, H);
      ctx.fillStyle = 'rgba(165,192,228,0.22)';
      stars.forEach(([x, y]) => ctx.fillRect(x, y, 1, 1));

      sats.forEach(s => drawOrbitHalf(s, false));
      sats.forEach(s => drawSat(s, t, false));

      // Wireframe sphere (3 parallels x 6 meridians)
      ctx.fillStyle = sphGrad; ctx.beginPath(); ctx.arc(cx, cy, R, 0, Math.PI * 2); ctx.fill();
      const rot = t * 0.2;
      [-30, 0, 30].forEach(deg => {
        const lat = deg * Math.PI / 180;
        ctx.beginPath(); let on = false;
        for (let i = 0; i <= 32; i++) {
          const [x, y, z] = projSphere(lat, (i / 32) * Math.PI * 2, rot);
          if (z >= 0) { if (!on) { ctx.moveTo(x, y); on = true; } else ctx.lineTo(x, y); } else on = false;
        }
        ctx.strokeStyle = deg === 0 ? 'rgba(88,166,255,0.32)' : 'rgba(88,166,255,0.15)';
        ctx.lineWidth = deg === 0 ? 0.85 : 0.65; ctx.stroke();
      });
      for (let m = 0; m < 6; m++) {
        const lon = (m / 6) * Math.PI * 2;
        ctx.beginPath(); let on = false;
        for (let i = -14; i <= 14; i++) {
          const [x, y, z] = projSphere((i / 14) * Math.PI * 0.5, lon, rot);
          if (z >= 0) { if (!on) { ctx.moveTo(x, y); on = true; } else ctx.lineTo(x, y); } else on = false;
        }
        ctx.strokeStyle = 'rgba(88,166,255,0.15)'; ctx.lineWidth = 0.65; ctx.stroke();
      }
      const [gx, gy, gz] = projSphere(28.4 * Math.PI / 180, 0.5, rot);
      if (gz > 4) { ctx.fillStyle = '#3fb950'; ctx.beginPath(); ctx.arc(gx, gy, 1.7, 0, Math.PI * 2); ctx.fill(); }
      ctx.strokeStyle = 'rgba(88,166,255,0.4)'; ctx.lineWidth = 1;
      ctx.beginPath(); ctx.arc(cx, cy, R, 0, Math.PI * 2); ctx.stroke();

      sats.forEach(s => drawOrbitHalf(s, true));
      sats.forEach(s => drawSat(s, t, true));

      ctx.font = '9px ui-monospace, SFMono-Regular, Menlo, monospace';
      ctx.fillStyle = 'rgba(120,145,180,0.6)';
      ctx.fillText('LEO · 28.5°', 6, 12);
      ctx.fillText(fleet.length ? 'TRACKING' : 'STANDBY', 6, H - 5);
    };

    draw();
    if (animate) setInterval(() => { t += 0.15; draw(); }, 150);
  }
})();
"""


def plural(n: int, noun: str) -> str:
    return f"{n} {noun}" + ("" if n == 1 else "s")


def esc(s) -> str:
    return html.escape(str(s), quote=True)


def status_tone(status: str | None) -> str:
    s = (status or "").lower()
    if any(k in s for k in ("fail", "lost", "interrupted", "left", "error")):
        return "bad"
    if any(k in s for k in ("running", "active", "starting", "spawning")):
        return "info"
    if any(k in s for k in ("done", "caught", "concluded")):
        return "ok"
    if any(k in s for k in ("pending", "queued", "salvaged", "landed", "collected", "waiting")):
        return "warn"
    return "dim"


def status_glyph(tone: str) -> str:
    return {"ok": "✓", "info": "●", "warn": "○", "bad": "✗", "purple": "◇", "dim": "·"}.get(tone, "·")


def status_token(status: str | None) -> str:
    tone = status_tone(status)
    return f"<span class='st st-{tone}'>{status_glyph(tone)} {esc(status or '?')}</span>"


def section_head(title: str, note: str = "", count: int | None = None, major: bool = False) -> str:
    cnt = f" <span class='sec-count'>({count})</span>" if count is not None else ""
    cls = "sec-title major" if major else "sec-title"
    note_html = f"<span class='sec-note'>{esc(note)}</span>" if note else ""
    return f"<div class='sec-head'><span class='{cls}'>{esc(title)}{cnt}</span><span class='sec-rule'></span>{note_html}</div>"


def insp_head(title: str, count: int | None = None) -> str:
    cnt = f" ({count})" if count is not None else ""
    return f"<div class='insp-head'><span>{esc(title)}{esc(cnt)}</span><span class='sec-rule'></span></div>"


def shell_page(
    title: str,
    main_html: str,
    *,
    sidebar_html: str,
    statusbar_html: str,
    inspector_html: str = "",
    tabs_html: str = "",
    crumbs: list[tuple[str, str | None]] | None = None,
    right_html: str = "",
    refresh: int | None = None,
) -> str:
    """Render the Orca-inspired multi-pane dark CLI workspace."""
    meta = f"<meta http-equiv='refresh' content='{int(refresh)}'>" if refresh else ""
    parts = ["<a class='brand' href='/'>CAPE CANAVERAL</a>"]
    for label, href in crumbs or []:
        parts.append("<span class='crumb-sep'>/</span>")
        if href:
            parts.append(f"<a class='crumb' href='{esc(href)}'>{esc(label)}</a>")
        else:
            parts.append(f"<span class='crumb-cur'>{esc(label)}</span>")

    has_right = bool(inspector_html)
    toggle_right = "<button id='btn-right' class='tb-btn' title='Toggle right inspector (])'>◨</button>" if has_right else ""
    tb_right = (
        "<div class='topbar-right'>"
        f"{right_html}"
        "<button id='btn-left' class='tb-btn' title='Toggle sidebar ([)'>◧</button>"
        f"{toggle_right}"
        "<a class='tb-btn' href='javascript:location.reload()' title='Reload (r)'>↻</a>"
        "</div>"
    )
    header = f"<header class='topbar'><div class='brand-row'>{''.join(parts)}</div>{tb_right}</header>"

    tabs_bar = f"<div class='pane-tabs'>{tabs_html}</div>" if tabs_html else ""
    center_body = f"<div class='pane-scroll'>{main_html}</div>"

    right_pane = (
        f"<div class='gutter' data-resize='right'></div><aside class='inspector'>{inspector_html}</aside>"
        if has_right else ""
    )
    ws_cls = "workspace" if has_right else "workspace no-right"
    workspace = (
        f"<div class='{ws_cls}'>"
        f"<aside class='sidebar'>{sidebar_html}</aside>"
        "<div class='gutter' data-resize='left'></div>"
        f"<main class='main-pane'>{tabs_bar}{center_body}</main>"
        f"{right_pane}"
        "</div>"
    )
    footer = f"<footer class='statusbar'>{statusbar_html}</footer>"
    return (
        f"<!DOCTYPE html><html lang='en'><head><meta charset='utf-8'>"
        f"<meta name='viewport' content='width=device-width, initial-scale=1'>"
        f"{meta}<title>{esc(title)} · Cape Canaveral</title>"
        f"<style>{STYLE}</style></head><body>{header}{workspace}{footer}"
        f"<script>{SCRIPT}</script></body></html>"
    )


def page(title: str, body: str, crumbs: list[tuple[str, str | None]] | None = None,
         right_html: str = "", refresh: int | None = None) -> str:
    """Fallback single-pane wrapper (used for 404/500 error pages without querying lab state)."""
    return shell_page(
        title,
        body,
        sidebar_html="<div class='empty' style='padding:6px'>nav unavailable</div>",
        statusbar_html="<div class='sb-left'><a class='sb-cl' href='/'>← lab</a></div><div class='sb-right'></div>",
        crumbs=crumbs,
        right_html=right_html,
        refresh=refresh,
    )
