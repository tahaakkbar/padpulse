(() => {
  "use strict";

  // Standard W3C Gamepad API index -> canonical PadPulse button id
  const INDEX_TO_BTN = [
    "south", "east", "west", "north",
    "lb", "rb", "lt", "rt",
    "select", "start", "l3", "r3",
    "dpad_up", "dpad_down", "dpad_left", "dpad_right",
    "home",
  ];

  const REMAP_BUTTONS = [
    ["south", "A / Cross"], ["east", "B / Circle"], ["west", "X / Square"], ["north", "Y / Tri"],
    ["lb", "LB / L1"], ["rb", "RB / R1"], ["lt", "LT / L2"], ["rt", "RT / R2"],
    ["l3", "L3 Click"], ["r3", "R3 Click"], ["start", "Start"], ["select", "Select"],
    ["dpad_up", "D-Pad Up"], ["dpad_down", "D-Pad Down"], ["dpad_left", "D-Pad Left"], ["dpad_right", "D-Pad Right"],
  ];

  const LAYOUT_LABELS = {
    xbox: { south: "A", east: "B", west: "X", north: "Y", lb: "LB", rb: "RB", lt: "LT", rt: "RT", l3: "L3", r3: "R3" },
    playstation: { south: "✕", east: "○", west: "□", north: "△", lb: "L1", rb: "R1", lt: "L2", rt: "R2", l3: "L3", r3: "R3" },
    switch: { south: "B", east: "A", west: "Y", north: "X", lb: "L", rb: "R", lt: "ZL", rt: "ZR", l3: "LS", r3: "RS" },
    generic: { south: "B1", east: "B2", west: "B3", north: "B4", lb: "L1", rb: "R1", lt: "L2", rt: "R2", l3: "L3", r3: "R3" },
  };

  const FALLBACK_PROFILES = [
    {
      schema_version: 1,
      id: "default-standard",
      name: "Standard Balanced",
      layout: "auto",
      tags: ["default"],
      sticks: {
        left: { inner_deadzone: 0.08, outer_deadzone: 0.98, deadzone_mode: "radial", curve: "linear", exponent: 1.0 },
        right: { inner_deadzone: 0.08, outer_deadzone: 0.98, deadzone_mode: "radial", curve: "linear", exponent: 1.0 },
      },
      triggers: { left: { deadzone: 0.02, sensitivity: 1.0 }, right: { deadzone: 0.02, sensitivity: 1.0 } },
      button_remap: {},
    },
  ];

  const SECTORS = 72;
  const state = {
    simMode: false,
    layoutOverride: "auto",
    profiles: [...FALLBACK_PROFILES],
    activeProfile: structuredClone(FALLBACK_PROFILES[0]),
    prevButtons: {},
    lastPressTime: {},
    bounces: 0,
    eventLines: [],
    lastPollTime: null,
    pollDeltas: [],
    sticks: {
      left: { sectors: new Float32Array(SECTORS), driftSamples: [] },
      right: { sectors: new Float32Array(SECTORS), driftSamples: [] },
    },
    simPhase: 0,
    lastFrame: performance.now(),
  };

  const $ = (id) => document.getElementById(id);
  const el = {
    layoutSelect: $("layoutSelect"),
    simToggle: $("simToggle"),
    simControls: $("simControls"),
    simDrift: $("simDrift"),
    simDriftVal: $("simDriftVal"),
    simSweep: $("simSweep"),
    simButtons: $("simButtons"),
    connBadge: $("connBadge"),
    deviceName: $("deviceName"),
    deviceMapping: $("deviceMapping"),
    detectedLayout: $("detectedLayout"),
    activeCount: $("activeCount"),
    hzValue: $("hzValue"),
    avgMs: $("avgMs"),
    jitterMs: $("jitterMs"),
    peakHz: $("peakHz"),
    minMs: $("minMs"),
    maxMs: $("maxMs"),
    pollSamples: $("pollSamples"),
    bounceBadge: $("bounceBadge"),
    eventLog: $("eventLog"),
    barLT: $("barLT"), barRT: $("barRT"),
    valLT: $("valLT"), valRT: $("valRT"),
    lblLT: $("lblLT"), lblRT: $("lblRT"),
    leftCanvas: $("leftStickCanvas"),
    rightCanvas: $("rightStickCanvas"),
    pollingCanvas: $("pollingCanvas"),
    curveCanvas: $("curveCanvas"),
    profileSelect: $("profileSelect"),
    innerDz: $("innerDz"), innerDzVal: $("innerDzVal"),
    outerDz: $("outerDz"), outerDzVal: $("outerDzVal"),
    dzMode: $("dzMode"),
    curveSelect: $("curveSelect"),
    expWrap: $("expWrap"), curveExp: $("curveExp"), expVal: $("expVal"),
    btnExport: $("btnExport"), importFile: $("importFile"), btnSaveServer: $("btnSaveServer"),
    profileMsg: $("profileMsg"),
    remapTable: $("remapTable"),
    btnClearTests: $("btnClearTests"), btnVibrate: $("btnVibrate"), btnClearRemap: $("btnClearRemap"),
  };

  function clamp(v, lo, hi) {
    if (Number.isNaN(v)) return lo <= 0 && hi >= 0 ? 0 : lo;
    return Math.min(hi, Math.max(lo, v));
  }

  function applyCurve(m, curve, exp) {
    const x = clamp(m, 0, 1);
    if (curve === "aggressive") return Math.pow(x, 0.65);
    if (curve === "precision") return Math.pow(x, 1.8);
    if (curve === "s-curve") return x * x * (3 - 2 * x);
    if (curve === "custom") return Math.pow(x, clamp(exp, 0.25, 4.0));
    return x;
  }

  function remapStick(x, y, cfg) {
    const inner = clamp(cfg.inner_deadzone, 0, 0.95);
    const outer = clamp(cfg.outer_deadzone, inner + 0.01, 1.0);
    const curve = cfg.curve || "linear";
    const exp = cfg.exponent || 1.0;

    if (cfg.deadzone_mode === "axial") {
      const scaleAxis = (val) => {
        const a = Math.abs(clamp(val, -1, 1));
        if (a <= inner) return 0;
        const scaled = clamp((a - inner) / (outer - inner), 0, 1);
        return Math.sign(val) * applyCurve(scaled, curve, exp);
      };
      return [scaleAxis(x), scaleAxis(y)];
    }

    const cx = clamp(x, -1, 1);
    const cy = clamp(y, -1, 1);
    const mag = Math.hypot(cx, cy);
    if (mag <= inner || mag === 0) return [0, 0];
    const scaled = clamp((mag - inner) / (outer - inner), 0, 1);
    const curved = applyCurve(scaled, curve, exp);
    return [(cx / mag) * curved, (cy / mag) * curved];
  }

  function detectLayout(name) {
    if (state.layoutOverride !== "auto") return state.layoutOverride;
    const n = (name || "").toLowerCase();
    if (n.includes("dualsense") || n.includes("dualshock") || n.includes("playstation") || n.includes("054c")) {
      return "playstation";
    }
    if (n.includes("switch") || n.includes("pro controller") || n.includes("joy-con") || n.includes("nintendo") || n.includes("057e")) {
      return "switch";
    }
    if (n.includes("xbox") || n.includes("xinput") || n.includes("045e")) {
      return "xbox";
    }
    return "generic";
  }

  function applyLayoutLabels(layout) {
    const map = LAYOUT_LABELS[layout] || LAYOUT_LABELS.generic;
    el.detectedLayout.textContent = layout.charAt(0).toUpperCase() + layout.slice(1);
    ["south", "east", "west", "north", "lb", "rb", "l3", "r3"].forEach((id) => {
      const node = $(`txt-${id}`);
      if (node) node.textContent = map[id];
    });
    el.lblLT.textContent = `${map.lt} Trigger`;
    el.lblRT.textContent = `${map.rt} Trigger`;
  }

  function recordStickSample(side, rx, ry) {
    const buf = state.sticks[side];
    const mag = Math.hypot(rx, ry);
    if (mag >= 0.55) {
      let angle = Math.atan2(ry, rx);
      if (angle < 0) angle += Math.PI * 2;
      const idx = Math.floor((angle / (Math.PI * 2)) * SECTORS) % SECTORS;
      if (mag > buf.sectors[idx]) buf.sectors[idx] = mag;
    }
    // Collect resting drift samples only when stick is near center
    if (mag < 0.25) {
      buf.driftSamples.push([rx, ry]);
      if (buf.driftSamples.length > 180) buf.driftSamples.shift();
    }
  }

  function getCircularityStats(sectors) {
    let count = 0;
    let errSum = 0;
    for (let i = 0; i < sectors.length; i++) {
      if (sectors[i] > 0) {
        count++;
        errSum += Math.abs(sectors[i] - 1.0) * 100.0;
      }
    }
    return { count, avgErr: count ? errSum / count : null };
  }

  function getDriftClassification(samples) {
    if (samples.length < 10) return { label: "Measuring", cls: "badge-idle", offset: 0 };
    let sx = 0, sy = 0, maxMag = 0;
    for (const [x, y] of samples) {
      sx += x; sy += y;
      const m = Math.hypot(x, y);
      if (m > maxMag) maxMag = m;
    }
    const offset = Math.hypot(sx / samples.length, sy / samples.length);
    if (offset < 0.03 && maxMag < 0.05) return { label: `None (${offset.toFixed(3)})`, cls: "badge-good", offset };
    if (offset < 0.07 && maxMag < 0.10) return { label: `Minor (${offset.toFixed(3)})`, cls: "badge-warn", offset };
    if (offset < 0.15) return { label: `Moderate (${offset.toFixed(3)})`, cls: "badge-warn", offset };
    return { label: `Severe (${offset.toFixed(3)})`, cls: "badge-bad", offset };
  }

  function drawStick(canvas, rx, ry, ox, oy, cfg, sectors) {
    const ctx = canvas.getContext("2d");
    const w = canvas.width;
    const h = canvas.height;
    const cx = w / 2;
    const cy = h / 2;
    const radius = w * 0.40;

    ctx.clearRect(0, 0, w, h);

    // Outer boundary circle
    ctx.strokeStyle = "#2b3d5d";
    ctx.lineWidth = 1.5;
    ctx.beginPath();
    ctx.arc(cx, cy, radius, 0, Math.PI * 2);
    ctx.stroke();

    // Crosshairs
    ctx.strokeStyle = "#1b273d";
    ctx.beginPath();
    ctx.moveTo(cx - radius - 8, cy); ctx.lineTo(cx + radius + 8, cy);
    ctx.moveTo(cx, cy - radius - 8); ctx.lineTo(cx, cy + radius + 8);
    ctx.stroke();

    // Inner deadzone ring
    ctx.strokeStyle = "rgba(239, 68, 68, 0.55)";
    ctx.setLineDash([4, 4]);
    ctx.beginPath();
    ctx.arc(cx, cy, radius * cfg.inner_deadzone, 0, Math.PI * 2);
    ctx.stroke();

    // Outer deadzone ring
    ctx.strokeStyle = "rgba(56, 189, 248, 0.35)";
    ctx.beginPath();
    ctx.arc(cx, cy, radius * cfg.outer_deadzone, 0, Math.PI * 2);
    ctx.stroke();
    ctx.setLineDash([]);

    // Circularity sweep polygon
    let hasPoints = false;
    ctx.beginPath();
    for (let i = 0; i < SECTORS; i++) {
      if (sectors[i] <= 0) continue;
      const angle = ((i + 0.5) / SECTORS) * Math.PI * 2;
      const px = cx + Math.cos(angle) * sectors[i] * radius;
      const py = cy + Math.sin(angle) * sectors[i] * radius;
      if (!hasPoints) { ctx.moveTo(px, py); hasPoints = true; }
      else ctx.lineTo(px, py);
    }
    if (hasPoints) {
      ctx.closePath();
      ctx.strokeStyle = "rgba(245, 158, 11, 0.8)";
      ctx.fillStyle = "rgba(245, 158, 11, 0.12)";
      ctx.lineWidth = 1.5;
      ctx.fill();
      ctx.stroke();
    }

    // Raw dot
    const rpx = cx + clamp(rx, -1.15, 1.15) * radius;
    const rpy = cy + clamp(ry, -1.15, 1.15) * radius;
    ctx.fillStyle = "#38bdf8";
    ctx.beginPath();
    ctx.arc(rpx, rpy, 6, 0, Math.PI * 2);
    ctx.fill();

    // Remapped output dot
    const opx = cx + clamp(ox, -1, 1) * radius;
    const opy = cy + clamp(oy, -1, 1) * radius;
    ctx.fillStyle = "#22c55e";
    ctx.strokeStyle = "#dcfce7";
    ctx.lineWidth = 1.5;
    ctx.beginPath();
    ctx.arc(opx, opy, 5, 0, Math.PI * 2);
    ctx.fill();
    ctx.stroke();
  }

  function drawPollingChart() {
    const canvas = el.pollingCanvas;
    const ctx = canvas.getContext("2d");
    const w = canvas.width, h = canvas.height;
    ctx.clearRect(0, 0, w, h);

    const data = state.pollDeltas;
    if (!data.length) return;

    const maxScale = Math.max(25, ...data);
    const barW = w / 80;
    for (let i = 0; i < data.length; i++) {
      const val = data[i];
      const bh = clamp((val / maxScale) * (h - 20), 2, h - 10);
      ctx.fillStyle = val <= 8.5 ? "#22c55e" : val <= 18 ? "#38bdf8" : "#f59e0b";
      ctx.fillRect(w - (data.length - i) * barW, h - bh, Math.max(2, barW - 1), bh);
    }

    // Target 8ms (125Hz) line
    const y8 = h - clamp((8.0 / maxScale) * (h - 20), 2, h - 10);
    ctx.strokeStyle = "rgba(255,255,255,0.22)";
    ctx.setLineDash([4, 4]);
    ctx.beginPath(); ctx.moveTo(0, y8); ctx.lineTo(w, y8); ctx.stroke();
    ctx.setLineDash([]);
    ctx.fillStyle = "#8ea0bd";
    ctx.font = "10px ui-monospace, monospace";
    ctx.fillText("125Hz (8ms)", 6, Math.max(12, y8 - 4));
  }

  function drawCurvePlot() {
    const canvas = el.curveCanvas;
    const ctx = canvas.getContext("2d");
    const w = canvas.width, h = canvas.height;
    const pad = 20;
    const pw = w - pad * 2;
    const ph = h - pad * 2;

    ctx.clearRect(0, 0, w, h);

    // Grid
    ctx.strokeStyle = "#1b273d";
    ctx.lineWidth = 1;
    for (let i = 0; i <= 4; i++) {
      const gx = pad + (pw / 4) * i;
      const gy = pad + (ph / 4) * i;
      ctx.beginPath(); ctx.moveTo(gx, pad); ctx.lineTo(gx, pad + ph); ctx.stroke();
      ctx.beginPath(); ctx.moveTo(pad, gy); ctx.lineTo(pad + pw, gy); ctx.stroke();
    }

    // Diagonal linear reference
    ctx.strokeStyle = "rgba(142,160,189,0.35)";
    ctx.setLineDash([4, 4]);
    ctx.beginPath(); ctx.moveTo(pad, pad + ph); ctx.lineTo(pad + pw, pad); ctx.stroke();
    ctx.setLineDash([]);

    const cfg = state.activeProfile.sticks.left;
    ctx.strokeStyle = "#38bdf8";
    ctx.lineWidth = 2.5;
    ctx.beginPath();
    for (let i = 0; i <= 80; i++) {
      const input = i / 80;
      const [out] = remapStick(input, 0, cfg);
      const px = pad + input * pw;
      const py = pad + ph - out * ph;
      if (i === 0) ctx.moveTo(px, py);
      else ctx.lineTo(px, py);
    }
    ctx.stroke();

    ctx.fillStyle = "#8ea0bd";
    ctx.font = "10px ui-monospace, monospace";
    ctx.fillText("in", w - 18, h - 6);
    ctx.fillText("out", 4, 14);
  }

  function logEvent(msg) {
    const t = new Date().toLocaleTimeString([], { hour12: false, minute: "2-digit", second: "2-digit" });
    state.eventLines.unshift(`[${t}] ${msg}`);
    if (state.eventLines.length > 35) state.eventLines.pop();
    el.eventLog.textContent = state.eventLines.join("\n");
  }

  function getActiveSnapshot(now) {
    const gamepads = navigator.getGamepads ? Array.from(navigator.getGamepads()).filter(Boolean) : [];
    if (gamepads.length && !state.simMode) {
      const gp = gamepads[0];
      const buttons = {};
      INDEX_TO_BTN.forEach((name, idx) => {
        const b = gp.buttons[idx];
        buttons[name] = b ? Boolean(b.pressed || b.value > 0.5) : false;
      });
      const lt = gp.buttons[6] ? gp.buttons[6].value : 0;
      const rt = gp.buttons[7] ? gp.buttons[7].value : 0;
      return {
        connected: true,
        id: gp.id,
        mapping: gp.mapping || "non-standard",
        buttons,
        lt, rt,
        lx: gp.axes[0] || 0,
        ly: gp.axes[1] || 0,
        rx: gp.axes[2] || 0,
        ry: gp.axes[3] || 0,
        gamepad: gp,
      };
    }

    if (state.simMode) {
      const dt = (now - state.lastFrame) / 1000;
      state.simPhase += dt * 1.9;
      const drift = parseFloat(el.simDrift.value) || 0;
      const sweep = el.simSweep.checked;
      const pulse = el.simButtons.checked;

      // Simulate realistic slightly oval circularity error + resting drift
      const lx = sweep
        ? Math.cos(state.simPhase) * (0.98 + 0.05 * Math.sin(state.simPhase * 2))
        : drift + Math.sin(state.simPhase * 3.1) * 0.008;
      const ly = sweep
        ? Math.sin(state.simPhase) * (0.95 + 0.04 * Math.cos(state.simPhase * 3))
        : drift * 0.65 + Math.cos(state.simPhase * 2.7) * 0.007;
      const rx = drift * 0.7 + Math.sin(state.simPhase * 4.2) * 0.006;
      const ry = -drift * 0.5 + Math.cos(state.simPhase * 3.7) * 0.005;

      const buttons = {};
      INDEX_TO_BTN.forEach((b) => { buttons[b] = false; });
      if (pulse) {
        const step = Math.floor(state.simPhase * 1.5) % 8;
        const seq = ["south", "east", "west", "north", "lb", "rb", "dpad_up", "start"];
        buttons[seq[step]] = true;
      }
      return {
        connected: true,
        id: "PadPulse Simulated DualSense (Demo Mode)",
        mapping: "standard (simulated)",
        buttons,
        lt: pulse ? (Math.sin(state.simPhase) + 1) / 2 : 0,
        rt: pulse ? (Math.cos(state.simPhase) + 1) / 2 : 0,
        lx, ly, rx, ry,
        gamepad: null,
      };
    }

    return { connected: false };
  }

  function updatePolling(now) {
    if (state.lastPollTime !== null) {
      const delta = now - state.lastPollTime;
      if (delta > 0.5 && delta < 250) {
        state.pollDeltas.push(delta);
        if (state.pollDeltas.length > 80) state.pollDeltas.shift();
      }
    }
    state.lastPollTime = now;

    const ds = state.pollDeltas;
    if (!ds.length) return;
    const avg = ds.reduce((a, b) => a + b, 0) / ds.length;
    const min = Math.min(...ds);
    const max = Math.max(...ds);
    const jitter = ds.reduce((a, b) => a + Math.abs(b - avg), 0) / ds.length;
    el.hzValue.textContent = Math.round(1000 / avg);
    el.avgMs.textContent = avg.toFixed(1);
    el.jitterMs.textContent = jitter.toFixed(1);
    el.peakHz.textContent = `${Math.round(1000 / min)} Hz`;
    el.minMs.textContent = `${min.toFixed(1)} ms`;
    el.maxMs.textContent = `${max.toFixed(1)} ms`;
    el.pollSamples.textContent = String(ds.length);
  }

  function tick(now) {
    const snap = getActiveSnapshot(now);
    state.lastFrame = now;

    if (!snap.connected) {
      el.connBadge.textContent = "No controller detected";
      el.connBadge.className = "badge badge-idle";
      drawStick(el.leftCanvas, 0, 0, 0, 0, state.activeProfile.sticks.left, state.sticks.left.sectors);
      drawStick(el.rightCanvas, 0, 0, 0, 0, state.activeProfile.sticks.right, state.sticks.right.sectors);
      requestAnimationFrame(tick);
      return;
    }

    el.connBadge.textContent = state.simMode ? "Demo Simulator Active" : "Connected";
    el.connBadge.className = "badge badge-good";
    el.deviceName.textContent = snap.id;
    el.deviceMapping.textContent = snap.mapping;
    applyLayoutLabels(detectLayout(snap.id));
    updatePolling(now);

    // Update buttons + bounce detection
    let activeCount = 0;
    const remap = state.activeProfile.button_remap || {};
    INDEX_TO_BTN.forEach((btn) => {
      const pressed = Boolean(snap.buttons[btn]);
      if (pressed) activeCount++;
      const node = $(`pad-${btn}`);
      if (node) node.classList.toggle("active", pressed);

      const wasPressed = Boolean(state.prevButtons[btn]);
      if (pressed && !wasPressed) {
        const last = state.lastPressTime[btn];
        if (last !== undefined && (now - last) < 15.0) {
          state.bounces++;
          el.bounceBadge.textContent = `${state.bounces} bounce${state.bounces === 1 ? "" : "s"}`;
          el.bounceBadge.className = "badge badge-bad";
          logEvent(`⚠ CHATTER on ${btn} (${(now - last).toFixed(1)} ms)`);
        } else {
          const target = remap[btn] ? ` → ${remap[btn]}` : "";
          logEvent(`Press ${btn}${target}`);
        }
        state.lastPressTime[btn] = now;
      }
      state.prevButtons[btn] = pressed;
    });
    el.activeCount.textContent = String(activeCount);

    // Update triggers
    const ltPct = Math.round(clamp(snap.lt, 0, 1) * 100);
    const rtPct = Math.round(clamp(snap.rt, 0, 1) * 100);
    el.barLT.style.width = `${ltPct}%`; el.valLT.textContent = `${ltPct}%`;
    el.barRT.style.width = `${rtPct}%`; el.valRT.textContent = `${rtPct}%`;

    // Move SVG stick caps
    const lCap = $("pad-l3"), rCap = $("pad-r3"), lTxt = $("txt-l3"), rTxt = $("txt-r3");
    if (lCap) {
      lCap.setAttribute("cx", String(162 + snap.lx * 18));
      lCap.setAttribute("cy", String(138 + snap.ly * 18));
      lTxt.setAttribute("x", String(162 + snap.lx * 18));
      lTxt.setAttribute("y", String(142 + snap.ly * 18));
    }
    if (rCap) {
      rCap.setAttribute("cx", String(388 + snap.rx * 18));
      rCap.setAttribute("cy", String(186 + snap.ry * 18));
      rTxt.setAttribute("x", String(388 + snap.rx * 18));
      rTxt.setAttribute("y", String(190 + snap.ry * 18));
    }

    // Stick diagnostics & drawing
    recordStickSample("left", snap.lx, snap.ly);
    recordStickSample("right", snap.rx, snap.ry);

    const [lox, loy] = remapStick(snap.lx, snap.ly, state.activeProfile.sticks.left);
    const [rox, roy] = remapStick(snap.rx, snap.ry, state.activeProfile.sticks.right);

    drawStick(el.leftCanvas, snap.lx, snap.ly, lox, loy, state.activeProfile.sticks.left, state.sticks.left.sectors);
    drawStick(el.rightCanvas, snap.rx, snap.ry, rox, roy, state.activeProfile.sticks.right, state.sticks.right.sectors);

    $("leftRaw").textContent = `${snap.lx.toFixed(3)}, ${snap.ly.toFixed(3)}`;
    $("leftOut").textContent = `${lox.toFixed(3)}, ${loy.toFixed(3)}`;
    $("leftMag").textContent = Math.hypot(snap.lx, snap.ly).toFixed(3);
    const lc = getCircularityStats(state.sticks.left.sectors);
    $("leftCirc").textContent = lc.avgErr !== null ? `${lc.avgErr.toFixed(2)}%` : "—";
    $("leftSectors").textContent = `${lc.count} / ${SECTORS}`;

    $("rightRaw").textContent = `${snap.rx.toFixed(3)}, ${snap.ry.toFixed(3)}`;
    $("rightOut").textContent = `${rox.toFixed(3)}, ${roy.toFixed(3)}`;
    $("rightMag").textContent = Math.hypot(snap.rx, snap.ry).toFixed(3);
    const rc = getCircularityStats(state.sticks.right.sectors);
    $("rightCirc").textContent = rc.avgErr !== null ? `${rc.avgErr.toFixed(2)}%` : "—";
    $("rightSectors").textContent = `${rc.count} / ${SECTORS}`;

    const ld = getDriftClassification(state.sticks.left.driftSamples);
    $("leftDriftBadge").textContent = `Drift: ${ld.label}`;
    $("leftDriftBadge").className = `badge ${ld.cls}`;

    const rd = getDriftClassification(state.sticks.right.driftSamples);
    $("rightDriftBadge").textContent = `Drift: ${rd.label}`;
    $("rightDriftBadge").className = `badge ${rd.cls}`;

    drawPollingChart();
    requestAnimationFrame(tick);
  }

  function syncCurveControlsFromProfile() {
    const l = state.activeProfile.sticks.left;
    el.innerDz.value = l.inner_deadzone;
    el.innerDzVal.textContent = Number(l.inner_deadzone).toFixed(2);
    el.outerDz.value = l.outer_deadzone;
    el.outerDzVal.textContent = Number(l.outer_deadzone).toFixed(2);
    el.dzMode.value = l.deadzone_mode || "radial";
    el.curveSelect.value = l.curve || "linear";
    el.curveExp.value = l.exponent || 1.0;
    el.expVal.textContent = Number(l.exponent || 1.0).toFixed(2);
    el.expWrap.classList.toggle("hidden", el.curveSelect.value !== "custom");
    drawCurvePlot();
  }

  function renderRemapTable() {
    el.remapTable.innerHTML = "";
    const remap = state.activeProfile.button_remap || {};
    for (const [btn, label] of REMAP_BUTTONS) {
      const row = document.createElement("div");
      row.className = "remap-row";
      const sp = document.createElement("span");
      sp.textContent = label;
      const inp = document.createElement("input");
      inp.type = "text";
      inp.placeholder = "default";
      inp.value = remap[btn] || "";
      inp.addEventListener("change", () => {
        const val = inp.value.trim();
        if (!val) delete state.activeProfile.button_remap[btn];
        else state.activeProfile.button_remap[btn] = val;
      });
      row.append(sp, inp);
      el.remapTable.appendChild(row);
    }
  }

  function setStatus(msg, isErr = false) {
    el.profileMsg.textContent = msg;
    el.profileMsg.classList.toggle("err", isErr);
  }

  function populateProfileDropdown() {
    el.profileSelect.innerHTML = "";
    for (const p of state.profiles) {
      const opt = document.createElement("option");
      opt.value = p.id;
      opt.textContent = p.name;
      if (p.id === state.activeProfile.id) opt.selected = true;
      el.profileSelect.appendChild(opt);
    }
  }

  async function loadProfilesFromServer() {
    const applyProfiles = (data) => {
      if (Array.isArray(data?.profiles) && data.profiles.length) {
        state.profiles = data.profiles;
        state.activeProfile = structuredClone(data.profiles[0]);
        populateProfileDropdown();
        syncCurveControlsFromProfile();
        renderRemapTable();
        return true;
      }
      return false;
    };

    try {
      const res = await fetch("/api/profiles");
      if (res.ok && applyProfiles(await res.json())) return;
    } catch {
      // Fall through to static GitHub Pages bundle
    }

    try {
      const res = await fetch("./profiles.json");
      if (res.ok) applyProfiles(await res.json());
    } catch {
      // Keep built-in fallback profile
    }
  }

  function wireEvents() {
    el.layoutSelect.addEventListener("change", () => {
      state.layoutOverride = el.layoutSelect.value;
      if (state.layoutOverride !== "auto") applyLayoutLabels(state.layoutOverride);
    });

    el.simToggle.addEventListener("click", () => {
      state.simMode = !state.simMode;
      el.simToggle.textContent = `Demo Simulator: ${state.simMode ? "On" : "Off"}`;
      el.simToggle.classList.toggle("active", state.simMode);
      el.simControls.classList.toggle("hidden", !state.simMode);
      state.lastPollTime = null;
    });

    el.simDrift.addEventListener("input", () => {
      el.simDriftVal.textContent = Number(el.simDrift.value).toFixed(2);
    });

    const applySliderChanges = () => {
      const inner = parseFloat(el.innerDz.value);
      const outer = Math.max(inner + 0.05, parseFloat(el.outerDz.value));
      el.outerDz.value = outer.toFixed(2);
      el.innerDzVal.textContent = inner.toFixed(2);
      el.outerDzVal.textContent = outer.toFixed(2);
      const exp = parseFloat(el.curveExp.value);
      el.expVal.textContent = exp.toFixed(2);
      el.expWrap.classList.toggle("hidden", el.curveSelect.value !== "custom");

      for (const side of ["left", "right"]) {
        state.activeProfile.sticks[side].inner_deadzone = inner;
        state.activeProfile.sticks[side].outer_deadzone = outer;
        state.activeProfile.sticks[side].deadzone_mode = el.dzMode.value;
        state.activeProfile.sticks[side].curve = el.curveSelect.value;
        state.activeProfile.sticks[side].exponent = exp;
      }
      drawCurvePlot();
    };
    [el.innerDz, el.outerDz, el.dzMode, el.curveSelect, el.curveExp].forEach((c) => {
      c.addEventListener("input", applySliderChanges);
      c.addEventListener("change", applySliderChanges);
    });

    el.profileSelect.addEventListener("change", () => {
      const found = state.profiles.find((p) => p.id === el.profileSelect.value);
      if (found) {
        state.activeProfile = structuredClone(found);
        syncCurveControlsFromProfile();
        renderRemapTable();
        setStatus(`Loaded "${found.name}".`);
      }
    });

    el.btnClearTests.addEventListener("click", () => {
      state.sticks.left.sectors.fill(0);
      state.sticks.right.sectors.fill(0);
      state.sticks.left.driftSamples = [];
      state.sticks.right.driftSamples = [];
      state.pollDeltas = [];
      state.lastPollTime = null;
      state.bounces = 0;
      state.eventLines = [];
      el.bounceBadge.textContent = "0 bounces";
      el.bounceBadge.className = "badge badge-good";
      el.hzValue.textContent = "0";
      el.avgMs.textContent = "0.0";
      el.jitterMs.textContent = "0.0";
      el.peakHz.textContent = "0 Hz";
      el.minMs.textContent = "0.0 ms";
      el.maxMs.textContent = "0.0 ms";
      el.pollSamples.textContent = "0";
      el.eventLog.textContent = "Tests reset.";
      drawPollingChart();
    });

    el.btnVibrate.addEventListener("click", () => {
      const gps = navigator.getGamepads ? Array.from(navigator.getGamepads()).filter(Boolean) : [];
      const gp = gps[0];
      if (gp && gp.vibrationActuator && gp.vibrationActuator.playEffect) {
        gp.vibrationActuator.playEffect("dual-rumble", { duration: 250, strongMagnitude: 0.7, weakMagnitude: 0.4 });
        setStatus("Rumble pulse sent.");
      } else {
        setStatus("No rumble-capable hardware controller connected.", true);
      }
    });

    el.btnClearRemap.addEventListener("click", () => {
      state.activeProfile.button_remap = {};
      renderRemapTable();
      setStatus("Cleared all button remaps.");
    });

    el.btnExport.addEventListener("click", () => {
      const blob = new Blob([JSON.stringify(state.activeProfile, null, 2)], { type: "application/json" });
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = `${state.activeProfile.id}.json`;
      a.click();
      URL.revokeObjectURL(url);
      setStatus(`Exported ${state.activeProfile.id}.json`);
    });

    el.importFile.addEventListener("change", async () => {
      const file = el.importFile.files[0];
      if (!file) return;
      try {
        const parsed = JSON.parse(await file.text());
        if (!parsed.id || !parsed.name || !parsed.sticks) {
          throw new Error("Missing required fields (id, name, sticks).");
        }
        state.activeProfile = parsed;
        if (!state.profiles.some((p) => p.id === parsed.id)) state.profiles.push(parsed);
        populateProfileDropdown();
        syncCurveControlsFromProfile();
        renderRemapTable();
        setStatus(`Imported "${parsed.name}".`);
      } catch (err) {
        setStatus(`Import failed: ${err.message}`, true);
      }
      el.importFile.value = "";
    });

    el.btnSaveServer.addEventListener("click", async () => {
      try {
        const res = await fetch("/api/profiles", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(state.activeProfile),
        });
        const data = await res.json();
        if (!res.ok) throw new Error((data.details || [data.error]).join("; "));
        setStatus(`Saved ${data.saved} to local profiles/ directory.`);
      } catch (err) {
        setStatus(`Save failed (use Export JSON in static mode): ${err.message}`, true);
      }
    });
  }

  window.addEventListener("gamepadconnected", (e) => {
    logEvent(`Connected: ${e.gamepad.id}`);
  });
  window.addEventListener("gamepaddisconnected", (e) => {
    logEvent(`Disconnected: ${e.gamepad.id}`);
  });

  populateProfileDropdown();
  syncCurveControlsFromProfile();
  renderRemapTable();
  wireEvents();
  loadProfilesFromServer();
  requestAnimationFrame(tick);
})();
