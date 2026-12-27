(() => {
  // frontend/state.js
  var ui = {
    suppliers: [],
    state: void 0,
    page: ["#ledger", "#history"].includes(location.hash) ? 2 : location.hash === "#plans" ? 1 : 0,
    q: "",
    filters: {},
    idx: 1,
    selected: /* @__PURE__ */ new Set(),
    range: 7,
    riskTab: 0,
    catMode: 0,
    timer: void 0,
    expanded: false,
    byLine: false,
    dates: { key: "", from: "", to: "" },
    slice: [],
    previewIndex: 0,
    section: 0,
    seq: 0,
    identity: ""
  };

  // frontend/assistant/weknora.js
  var login = document.querySelector("meta[name=sy-weknora]")?.content;
  var origin = login && new URL(login).origin;
  var pane;
  var frame;
  var mcpActive;
  var mode = "";
  var identity = "";
  var timer;
  var serial = 0;
  function reset(message = "") {
    serial++;
    clearTimeout(timer);
    frame?.remove();
    frame = null;
    identity = "";
    if (pane) {
      $("wk-info").hidden = false;
      $("wk-message").textContent = message;
      $("wk-retry").hidden = !message;
    }
  }
  async function checkUser() {
    const r = await fetch("/api/method/senyuan.wk_membership.current", { cache: "no-store" });
    if (!r.ok) throw Error();
    const { email, mcp_active } = (await r.json()).message;
    if (!email || identity && identity !== email) throw Error();
    mcpActive = mcp_active;
    return email;
  }
  async function connect() {
    const current = ++serial;
    try {
      const user = await checkUser();
      if (current !== serial) return;
      if (frame) return;
      identity = user;
      $("wk-info").hidden = false;
      $("wk-message").textContent = "正在登录并连接个人采购工具…";
      $("wk-retry").hidden = true;
      frame = document.createElement("iframe");
      frame.title = "森远采购助手原生对话";
      frame.referrerPolicy = "no-referrer";
      frame.src = login;
      $("wk-content").prepend(frame);
      timer = setTimeout(() => reset("连接超时，请重试。"), 5e4);
    } catch {
      if (current === serial) reset("登录已失效或无采购权限，请重新登录工作台。");
    }
  }
  var onReturn;
  function hide({ refresh: refresh2 = true } = {}) {
    mode = "";
    if (pane) pane.hidden = true;
    document.body.classList.remove("wk-page", "wk-dock");
    $("wk-menu")?.classList.remove("on");
    $("wk-launch")?.setAttribute("aria-expanded", "false");
    if (refresh2) onReturn();
  }
  function show(next) {
    if ($("dlg")?.open) return;
    if (!pane) {
      pane = document.createElement("section");
      pane.id = "wk-pane";
      pane.setAttribute("aria-label", "采购助手");
      pane.innerHTML = '<header><b>森远采购助手</b><span></span><button id="wk-mode"></button><button id="wk-close">收起</button></header><div class="wk-note">对话使用外部模型，请仅上传获准处理的资料。</div><div id="wk-content"><div id="wk-info"><span id="wk-message"></span><button id="wk-retry" hidden>重新连接</button></div></div>';
      document.body.append(pane);
      $("wk-mode").onclick = () => show(mode === "page" ? "dock" : "page");
      $("wk-close").onclick = hide;
      $("wk-retry").onclick = connect;
      window.addEventListener("message", (e) => {
        if (!frame || e.origin !== origin || e.source !== frame.contentWindow || e.data?.source !== "sy-weknora") return;
        if (e.data.type === "displayed" && /^[0-9a-f]{36}$/.test(e.data.handle)) {
          const { handle, nonce } = e.data;
          const target = e.source;
          fetch("/api/method/senyuan.wk_review.displayed", {
            method: "POST",
            headers: { "Content-Type": "application/json", "X-Frappe-CSRF-Token": document.querySelector("meta[name=csrf]").content },
            body: JSON.stringify({ handle })
          }).then((r) => r.ok ? r.json() : null).catch(() => null).then((res) => {
            if (target === frame?.contentWindow)
              target.postMessage({ source: "sy-frappe", type: "displayed", nonce, handle, ok: res?.message === true }, origin);
          });
          return;
        }
        if (e.data.type === "review" && /^[0-9a-f]{36}$/.test(e.data.handle)) {
          const { handle, nonce } = e.data;
          const target = e.source;
          fetch("/api/method/senyuan.wk_review.details?handle=" + handle, { cache: "no-store" }).then((r) => r.ok ? r.json() : null).catch(() => null).then((res) => {
            if (target === frame?.contentWindow)
              target.postMessage({ source: "sy-frappe", type: "review", nonce, handle, review: res?.message }, origin);
          });
          return;
        }
        if (e.data.type === "identify") e.source.postMessage({ source: "sy-frappe", email: identity, mcpActive }, origin);
        if (e.data.type === "ready") {
          clearTimeout(timer);
          $("wk-info").hidden = true;
        }
        if (e.data.type === "error") reset(e.data.message || "连接失败");
      });
      document.addEventListener("click", (e) => {
        if (mode === "page" && e.target.closest("#side nav button:not(#wk-menu)")) hide();
      }, true);
      const check2 = async () => {
        if (!frame || document.hidden) return;
        try {
          await checkUser();
        } catch {
          reset("账号或权限已变化，请刷新工作台。");
        }
      };
      setInterval(check2, 3e4);
      document.addEventListener("visibilitychange", check2);
      window.addEventListener("pagehide", () => {
        hide({ refresh: false });
        reset();
      });
    }
    if (mode === "page" && next === "dock") onReturn();
    mode = next;
    pane.hidden = false;
    document.body.classList.toggle("wk-page", mode === "page");
    document.body.classList.toggle("wk-dock", mode === "dock");
    $("wk-menu")?.classList.toggle("on", mode === "page");
    $("wk-launch")?.setAttribute("aria-expanded", "true");
    $("wk-mode").textContent = mode === "page" ? "侧栏模式" : "全屏模式";
    connect();
  }
  function renderWeKnora(refreshWorkspace) {
    onReturn = refreshWorkspace;
    if (!login) return;
    const entry2 = document.createElement("button");
    entry2.id = "wk-menu";
    entry2.title = "森远采购助手 · WeKnora";
    entry2.innerHTML = icon("Bot", 19) + "<span>采购助手</span>";
    entry2.onclick = () => show("page");
    entry2.classList.toggle("on", mode === "page");
    $("side").querySelector("nav").append(entry2);
    const btn2 = document.createElement("button");
    btn2.id = "wk-launch";
    btn2.title = "打开采购助手侧栏";
    btn2.className = "bare";
    btn2.innerHTML = icon("Bot", 16) + "<span>采购助手</span>";
    btn2.setAttribute("aria-expanded", String(!!mode));
    btn2.onclick = () => mode === "dock" ? hide() : show("dock");
    $("bar").lastElementChild.prepend(btn2);
  }
  var signout = "sy-wk-signout";
  function closeAssistant() {
    if (!frame) return Promise.resolve();
    return new Promise((resolve) => {
      const target = frame.contentWindow;
      function finish() {
        window.removeEventListener("message", listener);
        clearTimeout(expire);
        if (frame?.contentWindow === target) reset("账号已退出，请重新登录。");
        resolve();
      }
      function listener(e) {
        if (e.origin === origin && e.source === target && e.data?.source === "sy-weknora" && e.data.type === "signed-out") finish();
      }
      window.addEventListener("message", listener);
      const expire = setTimeout(finish, 2800);
      target.postMessage({ source: "sy-frappe", type: "signout" }, origin);
    });
  }
  window.addEventListener("storage", (e) => {
    if (e.key === signout) void closeAssistant();
  });
  async function signOutAssistant() {
    try {
      localStorage.setItem(signout, String(Date.now()));
    } catch {
    }
    await closeAssistant();
  }

  // frontend/dashboard/metrics.js
  var inScope = (r, f) => ["purchaseCategory", "buyer"].every((k) => !f[k] || (f[k] === "*" ? !r[k] : f[k] === r[k]));
  var active = (r) => !["已归档", "已取消"].includes(r.phase) && r.order !== "已取消";
  var placed = (r) => ["部分下单", "已下单"].includes(r.order);
  var waiting = (r) => active(r) && ["未下单", "部分下单"].includes(r.order);
  var pending = (r) => active(r) && placed(r) && r.arr !== "已到货";
  var dated = (r) => Number.isInteger(r.dueDays);
  var risk = (r) => pending(r) && dated(r) && r.dueDays <= 3;
  var over = (r) => risk(r) && r.dueDays < 0;
  var soon = (r) => risk(r) && r.dueDays >= 0;
  var noOrder = (r) => active(r) && r.order === "未下单" && r.arr !== "已到货" && dated(r);
  var atRisk = (r) => risk(r) || rules["4–7 天到期"](r) || rules.超期未下单(r) || rules.临期待下单(r) || rules.交期待补(r);
  var rules = {
    待下单: waiting,
    待到货: pending,
    交付风险: risk,
    已逾期: over,
    即将到期: soon,
    "4–7 天到期": (r) => pending(r) && dated(r) && r.dueDays >= 4 && r.dueDays <= 7,
    超期未下单: (r) => noOrder(r) && r.dueDays < 0,
    临期待下单: (r) => noOrder(r) && r.dueDays >= 0 && r.dueDays <= 7,
    交期待补: (r) => active(r) && (placed(r) || r.order === "未下单") && r.arr !== "已到货" && !dated(r),
    交付关注: atRisk,
    已到货: (r) => active(r) && r.arr === "已到货",
    待付款: (r) => active(r) && r.pay !== "已付款",
    发票待结: (r) => active(r) && r.bill !== "已结",
    到货待付款: (r) => rules.已到货(r) && rules.待付款(r),
    到货发票待结: (r) => rules.已到货(r) && rules.发票待结(r),
    缺少合同: (r) => active(r) && !r.contract,
    供应商待补: (r) => active(r) && !r.vendor,
    有效明细: active,
    已下单明细: (r) => r.phase !== "已取消" && placed(r),
    已完成: (r) => ["已归档", "待审核"].includes(r.phase) && r.order !== "已取消" && r.arr === "已到货" && r.pay === "已付款" && r.bill === "已结",
    参与统计: (r) => r.phase !== "已取消" && r.order !== "已取消"
  };
  var supplierFilters = {
    历史采购: "参与统计",
    当前待交付: "待到货",
    逾期未交付: "已逾期"
  };
  function rankSuppliers(rows, mode2) {
    const include = rules[supplierFilters[mode2]];
    const counts = /* @__PURE__ */ new Map();
    for (const r of rows) {
      if (!r.vendor || !include(r)) continue;
      counts.set(r.vendor, (counts.get(r.vendor) || 0) + 1);
    }
    return Array.from(counts, ([name, count2]) => ({ name, count: count2 })).sort(
      (a, b) => b.count - a.count || a.name.localeCompare(b.name, "zh-CN")
    );
  }
  var offset = (iso, days) => new Date(Date.parse(iso) + days * 864e5).toISOString().slice(0, 10);
  function period(today2, mode2, from, to) {
    if (mode2 === "自定义") return { from, to };
    if (mode2 === "本月") return { from: today2.slice(0, 8) + "01", to: today2 };
    const weekday = (new Date(today2).getUTCDay() + 6) % 7;
    return { from: offset(today2, mode2 === "本周" ? -weekday : 0), to: today2 };
  }
  var events = [
    ["新增计划", "份", "ClipboardList", "createdDay"],
    ["新增台账", "条", "BookOpenText", "generatedDay"],
    ["下单登记", "条", "ShoppingCart", "ordered"],
    ["到货登记", "条", "PackageCheck", "received"]
  ];
  function eventsFor(plans, rows, from, to) {
    const within = (d) => d && d >= from && d <= to;
    return events.map(([, , , key], i) => (i === 0 ? plans : rows).filter((r) => within(r[key])).length);
  }
  function timeline(plans, rows, end, n) {
    const monthly = n === 12;
    const [y, m] = end.split("-").map(Number);
    const buckets = /* @__PURE__ */ new Map();
    for (let i = n - 1; i >= 0; i--) {
      const from = monthly ? new Date(Date.UTC(y, m - 1 - i, 1)).toISOString().slice(0, 10) : offset(end, -i);
      const to = monthly && i ? new Date(Date.UTC(y, m - i, 0)).toISOString().slice(0, 10) : monthly ? end : from;
      buckets.set(from.slice(0, monthly ? 7 : 10), { from, to, values: events.map(() => 0) });
    }
    events.forEach(([, , , key], i) => {
      for (const record of i === 0 ? plans : rows) {
        const day3 = record[key];
        if (!day3 || day3 > end) continue;
        const bucket = buckets.get(day3.slice(0, monthly ? 7 : 10));
        if (bucket) bucket.values[i]++;
      }
    });
    return [...buckets.values()];
  }
  function summary(state2, filters, range) {
    const plans = state2.plans.filter((p) => inScope(p, filters)), rows = state2.rows.filter((r) => inScope(r, filters));
    const count2 = eventsFor(plans, rows, range.from, range.to);
    const pendingLines = plans.reduce((n, p) => n + p.lines.filter((l) => l.progress !== "已生成").length, 0);
    const groups2 = /* @__PURE__ */ new Map();
    const groupFor = (r) => {
      const key = JSON.stringify([r.purchaseCategory, r.buyer]);
      if (!groups2.has(key))
        groups2.set(key, {
          group: r.purchaseCategory,
          buyer: r.buyer,
          person: r.buyerName,
          lines: 0,
          total: 0,
          ordered: 0,
          pending: 0,
          risks: 0,
          done: 0,
          split: [0, 0, 0, 0],
          quantities: /* @__PURE__ */ new Map()
        });
      return groups2.get(key);
    };
    for (const p of plans) groupFor(p).lines += p.lines.length;
    const warnings = [];
    let priced = 0, missing = 0, cents = 0n;
    for (const r of rows) {
      if (!rules.参与统计(r)) continue;
      const g = groupFor(r);
      g.total++;
      if (placed(r)) g.ordered++;
      if (pending(r)) g.pending++;
      if (atRisk(r)) {
        warnings.push(r);
        g.risks++;
      }
      if (rules.已完成(r)) g.done++;
      if (active(r)) g.split[waiting(r) ? 0 : pending(r) ? 1 : r.phase === "待审核" ? 3 : 2]++;
      if (r.qtyValue && Number(r.qtyValue) > 0) {
        const unit = r.qtyUnit || "（无单位）";
        g.quantities.set(unit, (g.quantities.get(unit) || 0) + Number(r.qtyValue));
      }
      if (!placed(r)) continue;
      if (r.ordered && r.ordered >= range.from && r.ordered <= range.to) {
        if (r.estimated == null || r.order === "部分下单") missing++;
        else {
          priced++;
          cents += BigInt(r.estimated.replace(".", ""));
        }
      }
    }
    return {
      plans,
      rows,
      count: count2,
      pendingLines,
      groups: [...groups2.values()].sort((a, b) => b.risks - a.risks || b.total - a.total),
      warnings: warnings.sort((a, b) => (a.dueDays ?? Infinity) - (b.dueDays ?? Infinity)),
      priced,
      missing,
      cents
    };
  }

  // frontend/export/spreadsheet.js
  function exportPlanLines() {
    const results = asLines(planMatches());
    if (!results.length) return toast("未找到可导出的明细");
    const keys = Object.keys(planHeaders);
    exportSheet(
      [Object.values(planHeaders), ...results.map((r) => keys.map((k) => r[k] ?? ""))],
      keys,
      "采购计划明细"
    );
  }
  function download(blob, name) {
    let a = document.createElement("a");
    a.href = URL.createObjectURL(blob);
    a.download = name;
    a.click();
    setTimeout(() => URL.revokeObjectURL(a.href), 2e4);
  }
  var utf = new TextEncoder();
  var dec = new TextDecoder();
  function pack(parts) {
    let files = [], dirs = [], offset2 = 0, size = 0;
    const u16 = (n) => [n & 255, n >>> 8 & 255], u32 = (n) => [...u16(n), ...u16(n >>> 16)];
    for (let [path, str] of Object.entries(parts)) {
      let data = utf.encode(str), name = utf.encode(path), crc = -1;
      for (let b of data) {
        crc ^= b;
        for (let i = 0; i < 8; i++) crc = crc >>> 1 ^ (crc & 1 ? 3988292384 : 0);
      }
      let h = [
        20,
        0,
        0,
        0,
        0,
        0,
        0,
        0,
        33,
        0,
        ...u32(~crc),
        ...u32(data.length),
        ...u32(data.length),
        ...u16(name.length),
        0,
        0
      ], start2 = new Uint8Array([80, 75, 3, 4, ...h, ...name]), end = new Uint8Array([80, 75, 1, 2, 20, 0, ...h, ...Array(10).fill(0), ...u32(offset2), ...name]);
      files.push(start2, data);
      dirs.push(end);
      size += end.length;
      offset2 += start2.length + data.length;
    }
    return new Blob(
      [
        ...files,
        ...dirs,
        new Uint8Array([
          80,
          75,
          5,
          6,
          0,
          0,
          0,
          0,
          ...u16(dirs.length),
          ...u16(dirs.length),
          ...u32(size),
          ...u32(offset2),
          0,
          0
        ])
      ],
      { type: "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet" }
    );
  }
  function exportRows() {
    let a = ui.selected.size ? [...ui.selected].map(get) : filtered();
    if (!a.length) return toast("没有可导出的记录");
    const extras = extensions().filter((f) => f.export), core = [...columns, "importDay", "ordered", "received"], keys = [...core, ...extras.map(extKey)], names = [...core.map((k) => labels[k]), ...extras.map((f) => f.label)];
    exportSheet(
      [names, ...a.map((r) => keys.map((k) => k === "vendor" ? r.vendor || r.sheet || "" : r[k] ?? ""))],
      keys,
      "采购台账"
    );
  }
  function excelLetter(i) {
    let out = "";
    for (i++; i; i = Math.floor((i - 1) / 26)) out = String.fromCharCode(65 + (i - 1) % 26) + out;
    return out;
  }
  function exportSheet(data, keys, sheet) {
    let xml = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>', ns = "http://schemas.openxmlformats.org/", o = ns + "officeDocument/2006/relationships", s = ns + "spreadsheetml/2006/main", rel = (t, path) => xml + '<Relationships xmlns="' + ns + 'package/2006/relationships"><Relationship Id="rId1" Type="' + o + "/" + t + '" Target="' + path + '"/></Relationships>', mime = "application/vnd.openxmlformats-officedocument.spreadsheetml.";
    let body = data.map(
      (r, j) => '<row r="' + (j + 1) + '">' + r.map((v, i) => {
        let ref2 = excelLetter(i) + (j + 1);
        return typeof v === "number" || keys[i] === "price" && /^\d+(\.\d+)?$/.test(v) ? '<c r="' + ref2 + '"><v>' + v + "</v></c>" : '<c r="' + ref2 + '" t="inlineStr"><is><t xml:space="preserve">' + esc(v).replace(/[\x00-\x08\x0b\x0c\x0e-\x1f]/g, "") + "</t></is></c>";
      }).join("") + "</row>"
    ).join("");
    let book = pack({
      "[Content_Types].xml": xml + '<Types xmlns="' + ns + 'package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" ContentType="application/xml"/><Override PartName="/xl/workbook.xml" ContentType="' + mime + 'sheet.main+xml"/><Override PartName="/xl/worksheets/sheet1.xml" ContentType="' + mime + 'worksheet+xml"/></Types>',
      "_rels/.rels": rel("officeDocument", "xl/workbook.xml"),
      "xl/workbook.xml": xml + '<workbook xmlns="' + s + '" xmlns:r="' + o + '"><sheets><sheet name="' + sheet + '" sheetId="1" r:id="rId1"/></sheets></workbook>',
      "xl/_rels/workbook.xml.rels": rel("worksheet", "worksheets/sheet1.xml"),
      "xl/worksheets/sheet1.xml": xml + '<worksheet xmlns="' + s + '"><sheetViews><sheetView workbookViewId="0"><pane ySplit="1" topLeftCell="A2" state="frozen"/></sheetView></sheetViews><cols>' + keys.map(
        (k, i) => '<col min="' + (i + 1) + '" max="' + (i + 1) + '" width="' + (["spec", "file", "note", "memo"].includes(k) ? 36 : 21) + '" customWidth="1"/>'
      ).join("") + "</cols><sheetData>" + body + '</sheetData><autoFilter ref="A1:' + excelLetter(keys.length - 1) + data.length + '"/></worksheet>'
    });
    download(book, "森远采购-" + sheet + "-" + today + ".xlsx");
    toast("已导出 " + (data.length - 1) + " 条记录");
  }

  // frontend/api/workbench.js
  function to64(file) {
    return new Promise((resolve, reject) => {
      let r = new FileReader();
      r.onload = () => resolve(r.result.split(",")[1]);
      r.onerror = reject;
      r.readAsDataURL(file);
    });
  }
  async function rpc(name, data = null, params = {}) {
    const url = "/api/method/senyuan.api." + name + "?" + new URLSearchParams(params);
    const res = await fetch(url, {
      method: data ? "POST" : "GET",
      headers: {
        "Content-Type": "application/json",
        "X-Frappe-CSRF-Token": document.querySelector("meta[name=csrf]").content,
        Accept: "application/json"
      },
      body: data ? JSON.stringify({ data }) : void 0,
      cache: "no-store"
    });
    let json = await res.json().catch(() => ({}));
    if (!res.ok || json.exc_type) {
      if (res.status === 403 || res.status === 401) throw Error("登录已失效或没有采购权限，请重新登录。");
      let msg = "";
      try {
        msg = JSON.parse(JSON.parse(json._server_messages)[0]).message;
      } catch {
      }
      if (!msg || !/[一-龥]/.test(msg))
        msg = res.status === 413 ? "附件或请求过大。" : "操作失败，请核对编号、日期和附件后重试。";
      throw Error(msg.replace(/<[^>]*>/g, "").slice(0, 180));
    }
    return json.message;
  }
  async function sync({ background = false } = {}) {
    const previous = ui.state;
    const next = await rpc("workspace");
    if (background && (previous !== ui.state || $("dlg").open)) return false;
    ui.state = next;
    ui.suppliers = ui.state.suppliers;
    ui.state.rows.forEach(describePending);
    return true;
  }
  async function refresh() {
    try {
      await sync();
      ui.selected.clear();
      render();
      toast("已刷新");
    } catch (e) {
      toast(e.message);
    }
  }
  async function send(name, data) {
    let r = await rpc(name, data);
    try {
      await sync();
    } catch {
      throw Error("已提交，请刷新页面查看结果。");
    }
    return r;
  }
  async function fetchFile(kind, code) {
    let d = await rpc("original", null, { kind, code });
    return original(d.filename, d.raw);
  }
  async function fileDownload(kind, k) {
    try {
      let f = await fetchFile(kind, k);
      download(f, f.name);
    } catch (e) {
      if ($("dlg").open) error(e.message);
      else toast(e.message);
    }
  }
  function downloadPlan(no) {
    return fileDownload("plan", no);
  }
  function dlContract(no) {
    return fileDownload("contract", no);
  }
  async function logout() {
    await signOutAssistant();
    const r = await fetch("/api/method/logout", {
      method: "POST",
      headers: {
        "X-Frappe-CSRF-Token": document.querySelector("meta[name=csrf]").content,
        Accept: "application/json"
      }
    });
    if (r.ok) location.assign("/login?redirect-to=%2Fprocurement");
    else toast("退出失败，请刷新后再试");
  }

  // frontend/ledger/review.js
  var phaseList = ["全部台账", "进行中", "待确认", "待审核", "已归档", "已取消"];
  function phaseTabs() {
    return '<div class="tools between"><div class="tabs phase-tabs">' + phaseList.map(
      (v, i) => btn(
        v + " " + (i ? ui.state.rows.filter((r) => r.phase === v).length : ui.state.rows.length),
        "switchTab(" + i + ")",
        "",
        ui.section === i ? "on" : ""
      )
    ).join("") + "</div>" + btn("修改记录", "auditView()", "History") + "</div>";
  }
  function switchTab(i) {
    ui.section = i;
    ui.idx = 1;
    ui.selected.clear();
    render();
  }
  function phaseChip(r) {
    return tag(
      r.phase,
      r.phase === "已归档" ? "g" : r.phase === "待确认" ? "y" : r.phase === "已取消" ? "" : "b"
    );
  }
  function ref(r) {
    if (!r.raw) return "";
    return '<details class="item"><summary style="cursor:pointer">Excel 原始记录 · ' + esc(r.sheet) + " · 第 " + r.line + ' 行</summary><div class="grid">' + hl.map(
      (t, i) => '<p style="white-space:pre-wrap;overflow-wrap:anywhere"><small>' + t + "</small><br>" + esc(r.raw[i] || "—") + "</p>"
    ).join("") + "</div></details>";
  }
  function evidence(r) {
    if (!r.raw) return "";
    return '<div class="notice" style="white-space:pre-wrap;overflow-wrap:anywhere">原表到货　' + esc(r.raw[12] || "空白") + "\n原表付款　" + esc(r.raw[11] || "空白") + "\n原表发票　" + esc(r.raw[13] || "空白") + "</div>" + ref(r);
  }
  function guardEdit() {
    if ($("dlg").open && $("dlg").querySelector("form")?.dataset.changed) {
      error("有未保存的改动，请先保存或取消。");
      return true;
    }
    return false;
  }
  function describePending(r) {
    const unknown = [
      ["到货", "arr", 12],
      ["付款", "pay", 11],
      ["发票", "bill", 13]
    ].filter(([_, k]) => r[k] === "待确认");
    r.unknown = unknown.map((x) => x[0]).join("、");
    const raw = unknown.map((x) => String(r.raw?.[x[2]] || "").trim());
    r.cause = !unknown.length ? "" : !r.raw ? "尚未登记" : raw.every((x) => !x) ? "仅有空白" : raw.every(Boolean) ? "仅有非标准写法" : "空白和非标准写法并存";
    r.explain = unknown.map(([name], i) => {
      const s = raw[i];
      if (!s) return name + (r.raw ? "栏为空" : "未登记");
      if (name === "到货" && s === "已发货") return "已发货，未确认收货";
      if (name === "发票" && s === "发票已开") return "已开票，未确认结清";
      if (name === "付款" && /预付|定金|订金/.test(s)) return "有预付款记录，需核对余款";
      return name + "需核对「" + s + "」";
    }).join("；");
  }
  function archiveSelected() {
    const rows = filtered().filter((r) => ui.selected.has(r.id));
    if (!rows.length) return toast("请勾选待审核记录，或在待审核页选择全部筛选结果");
    if (rows.length !== ui.selected.size || rows.some(
      (r) => r.phase !== "待审核" || r.arr !== "已到货" || r.pay !== "已付款" || r.bill !== "已结" || r.order === "已取消"
    ))
      return toast("请选择全部到货、款项付清、发票已结的待审核记录");
    if (rows.length > 5e3) return toast("本批最多 5000 条，请先按供应商等条件筛选");
    const vendors = new Set(rows.map((r) => r.vendor || r.sheet || "未填"));
    const preview2 = grid(
      ["台账编号", "计划日期", "供应商", "品名", "合同号", "到货", "付款", "发票"],
      rows.map(
        (r) => "<tr>" + [r.ledger, r.date, r.vendor || r.sheet, r.name, r.contract, r.arr, r.pay, r.bill].map(cell).join("") + "</tr>"
      )
    );
    const revisions = Object.fromEntries(rows.map((r) => [r.id, r.rev]));
    modal(
      "批量审核归档 · " + rows.length + " 条",
      '<div class="notice">本批共 ' + rows.length + " 条，涉及 " + vendors.size + ' 个供应商分组。提交后逐条记录审核账号和时间。若有人同时修改，本批不提交。</div><div class="archive-preview">' + preview2 + '</div><label class="field">审核说明（可选）<textarea name="reason" maxlength="500"></textarea></label><label><input type="checkbox" name="checked" required> 我已核实以上 ' + rows.length + " 条全部到货、款项付清、发票已结</label>",
      "确认归档 " + rows.length + " 条",
      async (d) => {
        if (!d.checked) return error("请先核实所选记录");
        const result = await send("batch_review", { rows: revisions, confirmed: true, reason: d.reason });
        $("dlg").close();
        ui.selected.clear();
        ui.idx = 1;
        render();
        toast("已审核归档 " + result.count + " 条");
      },
      "wide"
    );
  }
  function toggleFilteredReview() {
    const ready = filtered().filter((r) => r.phase === "待审核");
    if (!ready.length) return toast("当前没有可审核记录");
    if (ready.length > 5e3) return toast("请先筛选至 5000 条以内");
    ui.selected = ui.selected.size === ready.length && ready.every((r) => ui.selected.has(r.id)) ? /* @__PURE__ */ new Set() : new Set(ready.map((r) => r.id));
    drawList();
  }
  function reviewTools() {
    const button = $("bulk-review"), all = $("bulk-all");
    if (!button) return;
    const rows = filtered(), ready = rows.filter((r) => r.phase === "待审核");
    button.disabled = !ui.selected.size || rows.some((r) => ui.selected.has(r.id) && r.phase !== "待审核");
    all.hidden = ui.section !== 3;
    all.disabled = ready.length === 0;
    all.textContent = (ready.length && ui.selected.size === ready.length ? "取消全选" : "全选筛选结果") + "（" + ready.length + " 条）";
    if ($("pending-hint"))
      $("pending-hint").textContent = "当前 " + rows.length + " 条待确认，其中到货 " + rows.filter((r) => r.arr === "待确认").length + " 条、付款 " + rows.filter((r) => r.pay === "待确认").length + " 条、发票 " + rows.filter((r) => r.bill === "待确认").length + " 条，同一条可能涉及多项。";
  }
  function reviewView(id) {
    if (guardEdit()) return;
    const r = get(id), back = r.phase === "已归档";
    const body = '<div class="item"><b>' + esc(r.name) + "　" + esc(r.spec) + "</b><p>" + esc(r.vendor || r.sheet || "供应商未填") + "　" + esc(r.amount || r.qty || "数量待确认") + "　合同 " + esc(r.contract || "未填") + "</p><p>到货　" + esc(r.arr) + "　付款　" + esc(r.pay) + "　发票　" + esc(r.bill) + "</p><p>" + esc(r.memo) + "</p></div>" + evidence(r);
    modal(
      (back ? "重新打开" : "审核归档") + " · " + r.ledger,
      body + (back ? "<p>已由 " + esc(displayUser(r.approver)) + " 于 " + esc(r.approved) + " 归档。重新打开后按现有到货、付款、发票和取消状态重新分类。</p>" : '<p>请核对三项进度及原始记录。确认后该条台账将锁定，修改前需重新打开。</p><label><input type="checkbox" required name="checked"> 我已核实全部到货、款项付清、发票已结</label>') + '<label class="field">' + (back ? "重新打开原因（必填）" : "审核说明（可选）") + '<textarea name="reason" maxlength="500" ' + (back ? "required" : "") + "></textarea></label>",
      back ? "确认重新打开" : "确认归档",
      async (d) => {
        if (back && !d.reason.trim()) return error("请填写原因");
        let next = await send("review", {
          id,
          rev: r.rev,
          action: back ? "reopen" : "approve",
          reason: d.reason
        });
        $("dlg").close();
        ui.selected.clear();
        render();
        toast(r.ledger + " · " + next);
      },
      ""
    );
  }
  var displayUser = (v) => v === "Administrator" ? "管理员（Administrator）" : v;
  function auditView(id = "") {
    if (guardEdit()) return;
    modal(
      "修改记录" + (id ? " · " + esc(id) : ""),
      '<div class="tools"><input id="audit-filter" type="search" maxlength="80" aria-label="搜索修改记录" placeholder="台账编号、操作账号、字段或内容" style="min-width:255px;padding:8px;border:1px solid #ced9e7;border-radius:6px">' + (id ? "" : '<label><input id="include-import" type="checkbox"> 含历史导入</label>') + btn("查询", "loadAudit(0)") + '</div><div id="audits"></div>',
      "",
      null,
      "wide"
    );
    let box = $("audits"), ticket = 0;
    window.loadAudit = async (start2) => {
      const key = ++ticket;
      box.textContent = "正在查询…";
      try {
        const res = await rpc("audit", null, {
          ledger: id,
          keyword: $("audit-filter").value,
          imports: $("include-import")?.checked ? "1" : "0",
          offset: start2
        });
        if (key !== ticket || !box.isConnected) return;
        box.innerHTML = (res.items.length ? grid(
          [
            "操作时间（北京时间）",
            "台账编号",
            "操作账号",
            "操作方式",
            "修改字段",
            "修改前",
            "修改后",
            "说明或原因"
          ],
          res.items.map(
            (t) => "<tr>" + [
              t.creation,
              t.ledger,
              displayUser(t.operator_id),
              t.action_type,
              t.field_label,
              t.before_value,
              t.after_value,
              t.reason
            ].map(cell).join("") + "</tr>"
          )
        ) : '<p class="item">暂无匹配记录' + (id ? "" : "，可勾选「含历史导入」查看导入时的状态") + "。</p>") + '<div class="actions">' + btn("上一页", "loadAudit(" + (start2 - 50) + ")", "", "", !start2) + btn("下一页", "loadAudit(" + (start2 + 50) + ")", "", "", !res.more) + "</div>";
      } catch (e) {
        box.textContent = e.message;
      }
    };
    $("audit-filter").onkeydown = (e) => {
      if (e.key === "Enter") {
        e.preventDefault();
        loadAudit(0);
      }
    };
    if (!id) $("include-import").onchange = () => loadAudit(0);
    loadAudit(0);
  }

  // frontend/tables/list.js
  var columns = [
    "ledger",
    "phase",
    "name",
    "spec",
    "code",
    "vendor",
    "no",
    "generatedDay",
    "purchaseCategory",
    "buyerName",
    "amount",
    "eta",
    "order",
    "arr",
    "pay",
    "bill",
    "contract",
    "price",
    "date",
    "n",
    "qty",
    "due",
    "src",
    "oa",
    "note",
    "memo",
    "file",
    "category"
  ];
  var hl = [
    "计划日期",
    "序号",
    "品名",
    "规格／材质",
    "数量",
    "供货时间",
    "产品编码",
    "备注",
    "单价",
    "出处",
    "0A",
    "付款情况",
    "是否到货",
    "发票情况",
    "合同号",
    "合同"
  ];
  var cell = (x) => `<td title="${esc(x)}">${esc(x || "—")}</td>`;
  var check = (r) => `<td><input type="checkbox" aria-label="选择明细" ${r.phase === "已归档" ? "disabled" : ""} ${ui.selected.has(r.id) ? "checked" : ""} onchange="tick('${r.id}',this.checked)"></td>`;
  function drawList() {
    if (ui.page === 0) return render();
    const pl = ui.page === 1, lines = pl && ui.byLine, groups2 = pl ? planMatches() : [];
    let a = pl ? lines ? asLines(groups2) : groups2.map((g) => g.p) : filtered();
    dateSummary(groups2, a);
    let size = pl && !lines ? 12 : 20, pages = Math.max(1, Math.ceil(a.length / size));
    ui.idx = Math.min(ui.idx, pages);
    ui.slice = a.slice((ui.idx - 1) * size, ui.idx * size);
    let h = lines ? [
      "计划编号",
      "序号",
      "品名",
      "规格／材质",
      "需求数量",
      "计划供货时间",
      "产品编码",
      "计划日期",
      "导入日期",
      "出处",
      "采购类别",
      "采购负责人",
      "计划备注",
      "生成进度",
      "操作"
    ] : pl ? ["计划编号", "计划日期", "导入日期", "出处", "采购类别", "采购负责人", "物料明细", "台账生成进度", "原始文件", "操作"] : [
      '<input id="all" aria-label="勾选本页" type="checkbox" onchange="tickAll(this.checked)">',
      ...columns.map((k) => labels[k]),
      ...extensions().filter((f) => f.column).map((f) => esc(f.label)),
      "操作"
    ];
    let rows = ui.slice.map((r) => {
      if (lines) {
        const no = attr(r.no);
        return "<tr><td>" + link(esc(r.no), "detail(" + no + ")") + "</td>" + [r.n, r.name, r.spec, r.qty, r.due, r.code, r.date].map(cell).join("") + stampCell(r, true) + cell(r.src) + cell(r.purchaseCategory || "未分类") + cell(r.buyerName || "待分配") + cell(r.note) + "<td>" + tag(r.progress, r.progress === "已生成" ? "g" : "y") + "</td><td>" + link("查看计划", "detail(" + no + ")") + "</td></tr>";
      }
      if (pl) {
        let n = count(r), t = r.lines.length, no = attr(r.no), c = pstate(r);
        return `<tr><td>${btn(esc(r.no), "detail(" + no + ")", "", "link planlink")}${r.warning ? "<br>" + tag(r.pending?.length ? "暂存 " + r.pending.length + " 行" : "编号待核对", "y") : ""}</td>${cell(r.date)}${stampCell(r, true)}${cell(r.src)}${cell(r.purchaseCategory || "未分类")}${cell(r.buyerName || "待分配")}<td>${t} 条${groups2.find((g) => g.p === r).matches.length < t ? "<small>匹配 " + groups2.find((g) => g.p === r).matches.length + " 条</small>" : ""}</td><td><div class="flex">${tag(c, c === "已生成" ? "g" : n ? "b" : "y")}<small>${n} / ${t}</small></div><div class="progress"><div style="width:${100 * n / t}%"></div></div></td><td>${r.file ? btn("查看原件 · " + r.sheetNames.length + " 张", "preview(" + no + ")", "FileSpreadsheet", "link") : "手动创建"}</td><td>${link("查看明细", "detail(" + no + ")")}　${n === t ? link("查看台账", "go(2,{no:" + no + "})") : link("生成台账", "generate(" + no + ")")}</td></tr>`;
      }
      let ac = "edit('" + r.id + "')";
      return '<tr id="tr' + r.id + '">' + check(r) + columns.map((k) => {
        let v = r[k], quick2 = "quick('" + r.id + "','" + k + "')";
        if (k === "purchaseCategory") return cell(v || "未分类");
        if (k === "buyerName") return cell(v || "待分配");
        if (k === "generatedDay") return stampCell(r, false);
        if (k === "ledger") return "<td>" + btn(v, ac, "", "link serial") + "</td>";
        if (k === "phase")
          return "<td>" + phaseChip(r) + (v === "待审核" ? "<br>" + link("审核归档", "reviewView('" + r.id + "')") : "") + "</td>";
        if (k === "no")
          return "<td>" + (v ? link(esc(v), "detail(" + attr(v) + ")") + "<small>第 " + esc(r.planRow ?? r.n) + " 行</small>" : "—") + "</td>";
        if (k === "name")
          return `<td>${link(esc(v), ac)}</td>`;
        if (k === "vendor" && !v && r.sheet === "杂项") v = "杂项";
        if (k === "amount" && !v && r.raw && r.raw[4]) v = "原表 " + r.raw[4];
        if (k === "price" && !v && r.raw && !/^\d+(\.\d+)?$/.test(r.raw[8]) && r.raw[8])
          v = "原表 " + r.raw[8];
        if (r.phase === "已归档") return cell(v);
        if (stages[k]) return "<td>" + btn(status(v), quick2, "", "inline") + "</td>";
        if (["vendor", "amount", "price", "eta", "contract"].includes(k))
          return "<td>" + btn(
            esc(v || "待填写") + (k === "eta" && risk(r) ? "<br>" : ""),
            k === "contract" ? ac : quick2,
            "",
            "inline " + (!v ? "soft" : "")
          ) + (k === "eta" && risk(r) ? "<div>" + riskLabel(r) + "</div>" : "") + "</td>";
        return cell(v);
      }).join("") + extensions().filter((f) => f.column).map((f) => cell(r[extKey(f)])).join("") + "<td>" + link(r.phase === "已归档" ? "查看" : "编辑", ac) + "</td></tr>";
    });
    $("list").innerHTML = grid(h, rows, lines ? "fixed limit plans sy-detail-lines" : pl ? "fixed limit plans" : "fixed limit work") + `<div class="pager flex"><span class="grow">共 ${a.length} ${pl && !lines ? "份" : "条"}</span>${btn("", "move(-1)", "ChevronLeft", "", ui.idx <= 1)}${Array.from(
      { length: pages },
      (_, i) => i + 1
    ).filter((j) => j === 1 || j === pages || Math.abs(j - ui.idx) <= 1).map(
      (j, i, l) => (i && j - l[i - 1] > 1 ? "…" : "") + btn(j, "idx=" + j + ";drawList()", "", j === ui.idx ? "active" : "")
    ).join("")}${btn("", "move(1)", "ChevronRight", "", ui.idx >= pages)}</div>`;
    if (!pl) updateCheck();
  }
  function move(i) {
    ui.idx += i;
    drawList();
  }
  function tick(id, v) {
    v ? ui.selected.add(id) : ui.selected.delete(id);
    updateCheck();
  }
  function tickAll(v) {
    ui.slice.filter((r) => r.phase !== "已归档").forEach((r) => {
      v ? ui.selected.add(r.id) : ui.selected.delete(r.id);
      $("tr" + r.id).querySelector("input").checked = v;
    });
    updateCheck();
  }
  function updateCheck() {
    let n = 0, total = ui.slice.filter((r) => r.phase !== "已归档").length;
    for (let r of ui.slice) {
      let s = ui.selected.has(r.id);
      if (s) n++;
      $("tr" + r.id).classList.toggle("selected", s);
    }
    $("selected").textContent = "已选 " + ui.selected.size + " 条";
    $("all").disabled = !total;
    $("all").checked = !!n && n === total;
    $("all").indeterminate = n > 0 && n < total;
    reviewTools();
  }

  // frontend/api/confirmation.js
  var csrf = () => document.querySelector("meta[name=csrf]").content;
  function checkExpiry(response) {
    if (response.headers.get("X-SY-Review-Expired") === "1")
      throw Object.assign(Error("核对已超时，请重新核对。"), { expired: true });
  }
  async function mcp(method, params = {}) {
    const res = await fetch("/api/v2/mcp", {
      method: "POST",
      credentials: "same-origin",
      cache: "no-store",
      headers: { "Content-Type": "application/json", "X-Frappe-CSRF-Token": csrf(), Accept: "application/json" },
      body: JSON.stringify({ id: ++ui.seq, jsonrpc: "2.0", method, params })
    });
    checkExpiry(res);
    const v = await res.json().catch(() => ({})), r = v.result;
    if (!res.ok || !r || r.isError) {
      const t = String(r?.content?.[0]?.text || v.error?.message || "");
      throw Error(
        /[一-龥]/.test(t) ? t.replace(/<[^>]*>/g, "").slice(0, 155) : res.status === 403 ? "当前用户没有采购助手权限，请重新登录。" : "服务未能完成请求，请核对输入后重试。"
      );
    }
    return r.structuredContent?.result ?? r;
  }
  function tool(name, data) {
    return mcp("tools/call", {
      name: "call_method",
      arguments: { method: "senyuan." + name, args: data ? { data } : {} }
    });
  }
  async function verify() {
    const me = await tool("agent.who");
    if (ui.identity && ui.identity !== me.identity) throw Error("账号已切换，请刷新工作台");
    ui.identity = me.identity;
    return me;
  }
  var start = verify;
  var escRows = (head, rows) => grid(
    head,
    rows.map(
      (row) => "<tr>" + row.map((v) => '<td title="' + esc(v) + '">' + esc(v ?? "") + "</td>").join("") + "</tr>"
    )
  );
  var wire = (sel, cb) => $("dlg").querySelectorAll(sel).forEach((e, i) => e.onclick = () => cb(e, i));
  async function confirmOnce(ticket) {
    await verify();
    const res = await fetch("/api/method/senyuan.agent.confirm", {
      method: "POST",
      headers: { "Content-Type": "application/json", "X-Frappe-CSRF-Token": csrf(), Accept: "application/json" },
      body: JSON.stringify({ ticket })
    });
    checkExpiry(res);
    const v = await res.json().catch(() => ({}));
    if (!res.ok || !v.message) {
      let t = "确认失败或预览已过期，请刷新核对。";
      try {
        t = JSON.parse(JSON.parse(v._server_messages)[0]).message;
      } catch {
      }
      throw Error(t.replace(/<[^>]*>/g, "").slice(0, 180));
    }
    await sync();
    ui.selected.clear();
    drawList();
    return v.message;
  }

  // frontend/suppliers/selection.js
  async function pickPlans(opts = {}) {
    try {
      await start();
    } catch (e) {
      toast(e.message);
      return;
    }
    const ids = opts.ids && new Set(opts.ids);
    const plans = ui.state.plans.filter(
      (p) => (!opts.nos || opts.nos.includes(p.no)) && p.lines.some((l) => !linked(p.no, l.n))
    );
    if (!plans.length) return modal("生成台账", "<p>没有可分配的需求，请查看计划及已关联台账。</p>");
    const h = plans.map((p, i) => {
      const ls = p.lines.filter((l) => !linked(p.no, l.n) && (!ids || ids.has(l.sourceLine)));
      if (!ls.length) return "";
      return '<details class="sa-plan" ' + (plans.length === 1 || ids || i === 0 ? "open" : "") + '><summary><label><input type="checkbox" class="sa-all"> ' + esc(p.no) + "　" + esc(p.date) + "　" + assignmentText(p) + "　" + ls.length + " 条待处理</label></summary>" + warning(p) + grid(
        ["选择", "序号", "品名", "规格 / 材质", "需求", "剩余", "进度"],
        ls.map(
          (l) => '<tr><td><input type="checkbox" name="sa-line" value="' + esc(l.sourceLine) + '" ' + ((opts.nos || ids) && (!opts.numbers || opts.numbers.includes(String(l.n))) ? "checked" : "") + "></td>" + [l.n, l.name, l.spec ?? "", l.qty, l.remaining + l.unit, l.progress].map(cell).join("") + "</tr>"
        )
      ) + "</details>";
    }).join("");
    if (!h) return modal("生成台账", "查询结果中没有待分配明细。");
    modal(
      "选择采购明细",
      '<p class="small">可跨计划勾选，只展示尚未全部分配的明细。请核对表头及异常提示。</p>' + h,
      "查询供应商与已有台账",
      async (d, form) => {
        const ids2 = new Set(new FormData(form).getAll("sa-line")), batches = [];
        if (!ids2.size) throw Error("请选择至少一条需求");
        for (const p of plans) {
          const lines = p.lines.filter((l) => ids2.has(l.sourceLine));
          if (!lines.length) continue;
          const input = { no: p.no, rev: p.rev, numbers: lines.map((l) => l.n) };
          const info = await tool("api.recommend_suppliers", input);
          batches.push({ p, lines, input, info });
        }
        if (form.isConnected && $("dlg").open) choices(batches);
      },
      "wide"
    );
    wire(
      ".sa-all",
      (x) => x.closest("details").querySelectorAll("[name=sa-line]").forEach((y) => y.checked = x.checked)
    );
  }
  function choices(batches) {
    const all = batches.flatMap((b) => b.lines.map((l) => ({ b, l, m: b.info.find((x) => x.n === l.n) })));
    const vendor = (v = "", qty = "") => '<div class="sa-part"><input placeholder="选择或填写供应商" maxlength="140" list="sa-vendors" class="sa-v" value="' + esc(v) + '"><input type="number" min="0.000001" step="0.000001" placeholder="采购数量" class="sa-q" value="' + esc(qty) + '"></div>';
    let html = '<datalist id="sa-vendors">' + ui.suppliers.map((s) => '<option value="' + esc(s) + '">').join("") + '</datalist><div class="flex"><input id="sa-mass" list="sa-vendors" placeholder="批量填写供应商"><button type="button" id="sa-fill">填入空白项</button><small>取消勾选可暂缓处理</small></div>';
    html = '<div class="actions" style="flex-wrap:wrap"><button type="button" class="blue" id="sa-adopt">一键采用推荐</button><small id="sa-adopt-note" role="status">仅填入已勾选行的唯一推荐，保留已选供应商、拆分和数量。</small></div>' + html;
    html += all.map(({ p, b, l, m }, i) => {
      const v = m.defaultVendor || "";
      return '<section class="sa-card"><label><input type="checkbox" checked class="sa-use"> <b>' + esc(b.p.no) + " · 第 " + l.n + " 条　" + esc(l.name) + "</b>　待分配 " + esc(l.remaining + l.unit) + '</label><p class="small">' + esc([l.spec, l.code, l.drawing, l.note].filter(Boolean).join("　")) + "</p>" + (m.flags.length || b.p.warning ? '<label class="notice warn"><input type="checkbox" class="sa-review"> 已核对 ' + esc([...new Set(m.flags.map((x) => x.reason))].join("、") || b.p.warning) + "</label><details><summary>查看异常依据</summary>" + m.flags.map((x) => "<div>" + esc([x.reason, x.id, x.spec, x.code].join(" ")) + "</div>").join("") + "</details>" : "") + (m.possible.length ? '<div class="notice warn">疑似重复，请先选择操作。<select class="sa-action"><option value="">请核对</option><option value="new">确认是不同需求，继续新建</option>' + m.possible.map(
        (x) => '<option value="' + esc(x.id) + '" ' + (x.blocked ? "disabled" : "") + ">关联 " + esc(x.id + " " + x.vendor + " " + x.qty + " " + (x.blocked || "")) + "</option>"
      ).join("") + "</select></div>" + m.possible.map(
        (x) => "<small>" + esc(
          [
            x.id,
            x.item,
            x.spec,
            x.code,
            x.day,
            x.qty,
            x.vendor,
            x.contract,
            x.arrival,
            x.payment,
            x.invoice,
            x.blocked
          ].filter(Boolean).join(" · ")
        ) + "</small>"
      ).join("<br>") : "") + '<div class="sa-new"><div class="actions">' + (m.options.map(
        (x, j) => '<button type="button" class="sa-opt" data-j="' + j + '">' + (m.bulkVendor === x.vendor ? "可一键采用 · " : "") + esc(x.vendor) + " · " + x.count + " 条 / " + esc(x.last) + " · " + ({
          exact: "完全匹配",
          drawing: "图号参考",
          no_code: "品名和规格一致，编码不全",
          no_spec: "品名和编码一致，规格不全"
        }[x.kind] || "参考") + "</button>"
      ).join("") || "<small>暂无历史匹配，请人工选择。</small>") + "</div>" + extForm({}, false, true) + '<div class="sa-parts"><div class="sa-parts-head"><button type="button" class="sa-reset">重置</button></div>' + vendor(v, l.remaining) + '</div><div class="actions"><button type="button" class="sa-split">拆分采购</button><span class="sa-balance"></span></div><div class="sa-diff" hidden><input type="text" placeholder="数量差异原因" class="sa-reason" maxlength="100"> <label><input type="checkbox" class="sa-close"> 余量无需采购</label> <label><input type="checkbox" class="sa-over"> 确认超量采购</label></div></div></section>';
    }).join("") + '<label><input id="sa-add" type="checkbox"> 已核对并同意新增名录外供应商（如有）</label>';
    modal(
      "选择供应商与分配数量",
      html,
      "预览入账清单",
      async (d, form) => {
        const out = batches.map((b) => ({
          ...b.input,
          numbers: [],
          confirmed: true,
          parts: {},
          vendors: {},
          links: {},
          reviews: {},
          acknowledged: {},
          add_supplier: $("sa-add").checked
        }));
        const add = await Promise.all(
          [...form.querySelectorAll(".sa-card")].map(
            (card) => card.querySelector(".sa-use").checked && (card.querySelector(".sa-action")?.value ?? "new") === "new" ? readExt(card) : {}
          )
        );
        form.querySelectorAll(".sa-card").forEach((card, i) => {
          const { b, l, m } = all[i], v = out[batches.indexOf(b)], k = l.n;
          if (!card.querySelector(".sa-use").checked) return;
          const review = card.querySelector(".sa-review");
          if (review && !review.checked) throw Error(b.p.no + " 第 " + k + " 条需要复核");
          v.numbers.push(k);
          v.reviews[k] = m.review;
          const act = card.querySelector(".sa-action")?.value ?? "new";
          if (!act) throw Error("请先核对疑似重复项");
          v.parts[k] = { rev: l.allocRev };
          if (act === "new") {
            const rows = [...card.querySelectorAll(".sa-part")].map((t) => ({
              vendor: t.querySelector(".sa-v").value.trim(),
              qty: t.querySelector(".sa-q").value
            }));
            v.vendors[k] = rows[0].vendor;
            v.acknowledged[k] = m.possible.map((x) => x.id).sort();
            Object.assign(v.parts[k], add[i], {
              rows,
              bulk: card.dataset.adopted === "1",
              reason: card.querySelector(".sa-reason").value,
              over: card.querySelector(".sa-over").checked,
              close: card.querySelector(".sa-close").checked
            });
          } else v.links[k] = { id: act, rev: m.possible.find((x) => x.id === act).rev, confirmed: true };
        });
        const batches2 = out.filter((v) => v.numbers.length);
        if (!batches2.length) throw Error("请勾选至少一条需要处理的明细");
        const r = await tool("agent.prepare", { kind: "generate", batches: batches2 });
        if (!form.isConnected || !$("dlg").open) return;
        const preview2 = document.createElement("div");
        preview2.innerHTML = '<div class="notice">暂缓 ' + (all.length - batches2.reduce((n, v) => n + v.numbers.length, 0)) + " 条。请核对以下供应商、数量和操作，提交后正式入账。</div>" + (r.warnings || []).map((msg) => '<div class="notice" role="alert">' + esc(msg) + "</div>").join("") + escRows(["计划", "序号", "物料", "操作", "供应商 / 原因", "数量"], r.summary);
        const stack = form.querySelector(".body .stack"), submit = form.querySelector("[type=submit]"), back = document.createElement("button");
        back.type = "button";
        back.textContent = "返回修改";
        stack.hidden = true;
        stack.style.display = "none";
        stack.after(preview2);
        submit.before(back);
        submit.textContent = "确认生成与关联";
        const previous = form.onsubmit;
        back.onclick = () => {
          form.onsubmit = previous;
          stack.hidden = false;
          stack.style.display = "";
          back.remove();
          preview2.remove();
          submit.textContent = "预览入账清单";
          error("");
        };
        form.onsubmit = async (e) => {
          e.preventDefault();
          if (submit.disabled) return;
          submit.disabled = back.disabled = true;
          try {
            const v = await confirmOnce(r.ticket);
            const note = "已处理 " + v.ids.length + " 条台账　" + v.ids.join("、");
            modal("处理完成", esc(note));
          } catch (ex) {
            error(ex.message);
            back.disabled = false;
          }
        };
      },
      "wide"
    );
    const cards = [...$("dlg").querySelectorAll(".sa-card")];
    const adopt = $("sa-adopt");
    const eligible = (card, i) => all[i].m.bulkVendor && card.querySelector(".sa-use").checked && (card.querySelector(".sa-action")?.value ?? "new") === "new" && card.querySelectorAll(".sa-part").length === 1 && !card.querySelector(".sa-v").value.trim();
    function updateCount() {
      const n = cards.filter(eligible).length;
      adopt.textContent = "一键采用推荐（" + n + "）";
      adopt.disabled = !n;
    }
    adopt.onclick = () => {
      let count2 = 0;
      cards.forEach((card, i) => {
        if (!eligible(card, i)) return;
        card.querySelector(".sa-v").value = all[i].m.bulkVendor;
        card.dataset.adopted = "1";
        count2++;
      });
      $("sa-adopt-note").textContent = "已填入 " + count2 + " 条唯一供应商推荐，未提交。请核对后预览。";
      updateCount();
    };
    cards.forEach((c, i) => {
      const { l, m } = all[i], one = (k) => c.querySelector(".sa-" + k);
      function calc() {
        c.querySelectorAll("[data-extension]").forEach(
          (input) => input.disabled = !one("use").checked || (one("action")?.value ?? "new") !== "new"
        );
        const left = Math.round(
          (+l.remaining - [...c.querySelectorAll(".sa-q")].reduce((n, x) => n + Number(x.value), 0)) * 1e6
        ) / 1e6;
        one("diff").hidden = !left;
        one("balance").textContent = left > 0 ? "剩余 " + left + l.unit : left < 0 ? "超量 " + -left + l.unit : "已分配完毕";
        one("new").hidden = !!one("action") && one("action").value !== "new";
      }
      if (m.defaultVendor) c.dataset.adopted = "1";
      calc();
      c.oninput = c.onchange = (e) => {
        if (e.target.matches(".sa-v,.sa-action")) delete c.dataset.adopted;
        calc();
        if (e.target.matches(".sa-v,.sa-action,.sa-use")) updateCount();
      };
      c.querySelectorAll(".sa-opt").forEach(
        (x) => x.onclick = () => {
          one("v").value = m.options[x.dataset.j].vendor;
          delete c.dataset.adopted;
          updateCount();
        }
      );
      one("split").onclick = () => {
        delete c.dataset.adopted;
        one("parts").insertAdjacentHTML("beforeend", vendor());
        const row = one("parts").lastElementChild;
        row.insertAdjacentHTML("beforeend", '<button type="button">移除</button>');
        row.lastElementChild.onclick = () => {
          row.remove();
          calc();
          updateCount();
        };
        calc();
        updateCount();
      };
      one("reset").onclick = () => {
        c.querySelectorAll(".sa-v").forEach((input) => input.value = "");
        delete c.dataset.adopted;
        updateCount();
      };
      calc();
    });
    updateCount();
    $("sa-fill").onclick = () => {
      cards.forEach((c) => {
        const v = c.querySelector(".sa-v");
        if (c.querySelector(".sa-use").checked && !v.value) {
          v.value = $("sa-mass").value;
          delete c.dataset.adopted;
        }
      });
      updateCount();
    };
  }

  // frontend/settings.js
  var meta = (key) => document.querySelector("meta[name=" + key + "]")?.content;
  var uploadMB = Number(meta("sy-upload"));
  if (!Number.isInteger(uploadMB) || uploadMB < 1 || uploadMB > 10) throw Error("附件配置无效");
  var fileLimit = uploadMB * 1024 ** 2;

  // frontend/plans/import.js
  async function uploadPlan() {
    try {
      await start();
    } catch (e) {
      toast(e.message);
      return;
    }
    modal(
      "导入采购计划",
      '<label class="file">选择采购计划（可多选，最多 10 份 .xlsx，每份不超过 ' + uploadMB + ' MB）<input type="file" multiple accept=".xlsx" id="sy-file"></label><p class="small">仅在内网读取。原件和其他工作表一并保留，确认前不会写入正式计划。</p><div id="sy-read"></div>'
    );
    $("sy-file").onchange = async (e) => {
      const files = Array.from(e.target.files);
      if (files.length > 10) {
        e.target.value = "";
        error("本次选择了 " + files.length + " 份，请分批上传，每批最多 10 份。");
        return;
      }
      if (files.length > 1) {
        uploadBatch(files);
        return;
      }
      const f = files[0];
      if (!f) return;
      try {
        if (f.size > fileLimit) throw Error("文件不能超过 " + uploadMB + " MB");
        $("sy-read").textContent = "正在检查工作表与物料明细…";
        await inspect(f, "");
      } catch (err) {
        error(err.message);
      }
    };
  }
  function uploadBatch(files) {
    modal(
      "批量导入采购计划",
      '<div id="sy-batch"></div>',
      "",
      null,
      "wide",
      '<span id="sy-confirm-area" class="actions"></span>'
    );
    const panel = $("sy-batch"), actions = $("sy-confirm-area");
    const inspectFile = async (file, sheet) => tool("agent.inspect_plan", { filename: file.name, filedata: await to64(file), sheet, batch: true });
    const dispose = window.mountPlanBatch(
      panel,
      files,
      inspectFile,
      (data) => tool("agent.prepare", data),
      (preview2, back, renew) => {
        const adjust = document.createElement("button"), submit = document.createElement("button");
        adjust.type = submit.type = "button";
        adjust.textContent = "返回修改";
        submit.className = "blue";
        submit.textContent = (preview2.warnings?.length ? "确认按独立需求导入" : "确认批量导入") + "（" + preview2.count + " 份）";
        actions.replaceChildren(adjust, submit);
        adjust.onclick = () => {
          error("");
          actions.replaceChildren();
          back();
        };
        submit.onclick = async () => {
          if (submit.disabled) return;
          const buttons = Array.from($("dlg").querySelectorAll("button"));
          buttons.forEach((b) => b.disabled = true);
          submit.textContent = "正在提交…";
          try {
            const res = await confirmOnce(preview2.ticket);
            if (!panel.isConnected || !$("dlg").open) return;
            modal(
              "已导入 " + res.plans.length + " 份计划",
              "<p>" + res.plans.map(esc).join("、") + "</p><p>原件已保存。可继续选择明细，核对供应商后生成台账。</p>",
              "选择明细",
              () => pickPlans({ nos: res.plans })
            );
          } catch (e) {
            if (panel.isConnected && e.expired) {
              actions.replaceChildren();
              await renew();
            } else if (panel.isConnected) {
              error(e.message + " 请核对计划列表后重试。");
              submit.remove();
            }
          } finally {
            buttons.forEach((b) => b.disabled = false);
          }
        };
      },
      { assignmentFields, bindAssignment, assignmentText }
    );
    $("dlg").addEventListener("close", dispose, { once: true });
  }
  async function inspect(file, sheet, previous) {
    const current = $("dlg").querySelector("form");
    const result = await tool("agent.inspect_plan", { filename: file.name, filedata: await to64(file), sheet });
    if (!$("dlg").open || !current.isConnected) return;
    const r = result, pick = '<label>需求工作表　<select id="sy-sheet"><option value="">选择工作表</option>' + r.sheets.map((x) => "<option " + (x === r.sheet ? "selected" : "") + ">" + esc(x) + "</option>").join("") + "</select></label>";
    if (!r.key) modal("选择需求工作表", pick);
    else {
      const flags = r.lines.filter((l) => l.flags.length).length;
      const evidence2 = "表头 " + (r.no || "缺编号") + "　" + (r.date || "缺日期") + "　/　文件名 " + (r.fileno || "无编号") + "　" + (r.fileday || "无日期");
      modal(
        "核对计划 · " + r.lines.length + " 条可导入，" + r.pending.length + " 条待处理",
        (previous ? '<div class="notice warn">核对超时，已重新读取原件并保留填写的信息，请再次确认。</div>' : "") + pick + '<p class="small">共 ' + r.sheets.length + " 张工作表，仅提取选中的一张。" + esc(evidence2) + '</p><div class="grid">' + field("no", previous?.no ?? (r.no || r.fileno), "text", "", "计划编号", true) + field("date", previous?.date ?? (r.date || r.fileday), "date", "", "计划日期", true) + field("src", previous?.src ?? r.src, "text", "", "出处", true) + assignmentFields(previous) + '</div><label class="notice ' + (r.warning ? "warn" : "") + '"><input name="confirmed" type="checkbox" ' + (r.warning ? "required" : "") + "> 已核对编号及日期差异（如调整表头信息须勾选）</label>" + (r.pending.length ? '<div class="notice warn">以下原行随计划暂存，不参与生成</div>' + escRows(
          ["原表行", "原因", "内容"],
          r.pending.map((x) => [x.row, x.reason, x.values.join(" ")])
        ) : "") + "<b>" + flags + " 条需关注</b>" + escRows(
          ["原序号", "品名", "数量", "规格", "编码", "图号", "计划供货", "核对项"],
          r.lines.map((l) => [l.n, l.name, l.qty, l.spec, l.code, l.drawing, l.due, l.flags.join("、")])
        ),
        "检查重复与差异",
        async (d, form) => {
          const recover = async (e, owner) => {
            if (!e.expired) throw e;
            if (owner.isConnected && $("dlg").open) await inspect(file, r.sheet, d);
          };
          const v = await tool("agent.prepare", {
            kind: "import",
            key: r.key,
            no: d.no,
            date: d.date,
            src: d.src,
            purchaseCategory: d.purchaseCategory,
            buyer: d.buyer,
            confirmed: !!d.confirmed
          }).catch((e) => recover(e, form));
          if (!v || !form.isConnected || !$("dlg").open) return;
          if (v.exists) {
            modal(
              "已存在计划 " + esc(v.exists),
              '<div class="notice warn">未写入，未覆盖。' + (v.changes.length ? "请人工核对原计划变更。" : "需求明细一致，请使用已有记录。") + "</div>" + v.changes.map((x) => "<p>" + esc(x) + "</p>").join("") + link("查看原计划", "detail(" + attr(v.exists) + ")")
            );
            return;
          }
          modal(
            "确认导入 " + esc(d.no),
            (v.warnings || []).map((w) => '<div class="notice warn">' + esc(w) + "</div>").join("") + "<p>" + esc(d.date) + "　" + esc(d.src) + "　" + assignmentText(d) + "　" + v.count + " 条需求，另有 " + r.pending.length + " 条暂存。</p><p>导入后仍需单独确认生成台账。</p>",
            v.warnings?.length ? "确认按独立需求导入" : "确认导入",
            async (_, owner) => {
              const res = await confirmOnce(v.ticket).catch((e) => recover(e, owner));
              if (!res || !owner.isConnected || !$("dlg").open) return;
              modal(
                "计划已导入",
                "<p>是否继续为 " + esc(res.plan) + " 选择采购明细并生成台账？</p>",
                "选择明细",
                () => pickPlans({ nos: [res.plan] })
              );
            }
          );
        },
        "wide"
      );
      bindAssignment($("dlg"), previous || {}, true);
    }
    $("sy-sheet").onchange = (e) => {
      if (e.target.value) inspect(file, e.target.value).catch((x) => error(x.message));
    };
  }

  // frontend/plans/details.js
  function conflict(p, l) {
    const norm = (v) => String(v || "").normalize("NFKC").trim().toLowerCase().replace(/\s+/g, " ");
    const code = norm(l.code), spec = norm(l.spec);
    if (!code) return false;
    return p.lines.some(
      (x) => x !== l && (norm(x.code) === code && norm(x.spec) !== spec || spec && norm(x.spec) === spec && norm(x.name) === norm(l.name) && norm(x.code) && norm(x.code) !== code)
    );
  }
  function linesGrid(p, g = false, preview2 = false) {
    let a = p.lines, dup = a.some((l) => conflict(p, l));
    return (dup ? '<div class="notice warn">发现同一编码对应不同规格，或同品名同规格对应不同编码。已保留原行，请核对标记项。</div>' : "") + grid(
      [
        ...g ? [
          `<input type="checkbox" aria-label="全选可生成明细" checked onchange="dlg.querySelectorAll('input[name=row]').forEach(x=>x.checked=this.checked);tally()">`
        ] : [],
        "序号",
        "品名",
        "规格／材质",
        "需求数量",
        "计划供货时间",
        "产品编码",
        "备注",
        ...!preview2 ? ["进度"] : []
      ],
      a.map((l, i) => {
        let done = linked(p.no, l.n);
        return "<tr>" + (g ? "<td>" + (done ? "" : `<input checked name="row" type="checkbox" value="${i}" onchange="tally()">`) + "</td>" : "") + cell(l.n) + cell(l.name) + cell(l.spec) + cell(l.qty) + cell(l.due) + "<td>" + esc(l.code || "—") + (conflict(p, l) ? "<br>" + tag("编码规格异常", "y") : "") + "</td>" + cell([l.note, l.extra].filter(Boolean).join("　")) + (preview2 ? "" : "<td>" + (done ? tag("已生成", "g") : l.progress === "部分生成" ? tag("部分生成 · 剩 " + esc(l.remaining + l.unit), "y") : g ? tag("待生成") : link("编辑", "editLine(" + attr(p.no) + "," + i + ")")) + "</td>") + "</tr>";
      })
    );
  }
  function resolvePlan(no, i) {
    const p = plan(no), x = p.pending[i], v = x.values;
    modal(
      "补正原表第 " + x.row + " 行",
      '<div class="notice">原始值　' + esc(v.join(" / ")) + '</div><div class="grid">' + field("n", v[0], "number", 'min="1" step="1"', "原序号", true) + lineFields({ name: v[1], spec: v[2], qty: v[3], due: parsePlanDate(v[4]), code: v[5], note: v[6] }) + "</div>",
      "确认加入计划",
      async (d) => {
        if (!validateLine(d)) throw Error("请核实品名和数量");
        await send("resolve_plan_row", { no, rev: p.rev, row: x.row, line: { ...d, extra: v[7] } });
        drawList();
        detail(no);
      }
    );
  }
  function detail(no) {
    let p = plan(no);
    modal(
      "计划明细 · " + esc(no),
      (p.pending?.length ? '<details class="notice warn"><summary>暂存待处理 ' + p.pending.length + " 行</summary>" + p.pending.map(
        (x, i) => "<p>原表第 " + esc(x.row) + " 行 " + esc(x.reason) + "　" + esc(x.values.join(" ")) + "　" + link("补正并加入计划", "resolvePlan(" + attr(no) + "," + i + ")") + "</p>"
      ).join("") + "</details>" : "") + `<div class="between actions"><div>${p.date}　${esc(p.src)}　${p.importDay ? "导入时间" : "手动创建时间"} ${esc(p.createdAt || "未记录")}　共 ${p.lines.length} 条　已生成 ${count(p)} 条</div>${p.file ? btn("查看原件 · " + p.sheetNames.length + " 张", "preview(" + attr(no) + ")", "FileSpreadsheet") + " " + btn("下载原件", "downloadPlan(" + attr(no) + ")", "Download") : ""}</div>` + planOwner(p) + warning(p) + linesGrid(p) + `<small>已生成台账的计划明细保留原始记录，交期与实际采购数量可在台账中调整。</small>`,
      "",
      null,
      "wide",
      (count(p) ? btn("查看台账", "go(2,{no:" + attr(no) + "})") : "") + (p.lines.length > count(p) ? btn("生成台账", "generate(" + attr(no) + ")", "Plus", "blue") : "")
    );
  }
  function tally() {
    let n = $("dlg").querySelectorAll("input[name=row]:checked").length;
    $("tally").textContent = "选中 " + n + " 条";
    $("dlg").querySelector("[type=submit]").disabled = !n;
  }
  function generate(no, draft) {
    return pickPlans(no ? { nos: [no] } : {});
  }
  var lineFields = (l = {}) => field("name", l.name, "text", "", "品名", true) + field("spec", l.spec) + field("qty", l.qty, "text", 'placeholder="如 10个"', "需求数量（含单位）", true) + field("due", l.due, "date") + field("code", l.code) + field("note", l.note);
  function validateLine(l) {
    return l.name.trim() && /^\d+(\.\d+)?[^\d.]*$/.test(l.qty.trim()) && parseFloat(l.qty) > 0;
  }
  function editLine(no, i) {
    let p = plan(no), l = p.lines[i];
    modal(
      "修改计划明细 · 第 " + l.n + " 行",
      '<div class="grid">' + lineFields(l) + "</div>",
      "保存修改",
      async (d) => {
        if (!validateLine(d)) return error("请检查品名和数量");
        await send("edit_line", { no, rev: p.rev, line: { ...d, n: l.n } });
        toast("计划明细已修改");
        detail(no);
      }
    );
  }
  function newPlan() {
    modal(
      "手动新增采购计划",
      `<div class="grid">${field("no", "", "text", "", "计划编号", true) + field("date", today, "date", "", "计划日期", true) + field("src", "液压") + assignmentFields()}</div><div class="between"><h3>物料明细</h3>${btn("添加一行", "addLine()", "Plus")}</div><div class="stack" id="lines"></div>`,
      "保存计划",
      (d, f) => {
        let p = {
          no: d.no.trim(),
          src: d.src,
          purchaseCategory: d.purchaseCategory,
          buyer: d.buyer,
          date: d.date,
          lines: [...$("lines").children].map((el, i) => ({
            n: i + 1,
            ...Object.fromEntries([...el.querySelectorAll("input")].map((x) => [x.name, x.value.trim()]))
          }))
        };
        if (!p.lines.length || !p.lines.every(validateLine)) return error("请填写完整的物料明细及有效数量");
        return insertPlan(p);
      }
    );
    bindAssignment($("dlg"), {}, true);
    addLine();
  }
  function addLine() {
    let el = document.createElement("div");
    el.className = "item stack";
    el.innerHTML = '<div class="grid">' + lineFields() + "</div><div>" + link("移除此行", "this.parentElement.parentElement.remove()") + "</div>";
    $("lines").append(el);
    el.scrollIntoView({ block: "nearest" });
  }
  async function insertPlan(p, file) {
    if (!p.no || plan(p.no)) return error("计划编号为空或已存在，请核对");
    let no = await send("create_plan", {
      no: p.no,
      date: p.date,
      src: p.src,
      purchaseCategory: p.purchaseCategory,
      buyer: p.buyer,
      ...file ? { filename: file.name, filedata: await to64(file) } : { lines: p.lines }
    });
    go(1);
    toast("计划已保存，尚未生成台账");
    detail(no);
  }
  function upload() {
    return uploadPlan();
  }
  function warning(p) {
    return p.warning ? '<div class="notice warn">' + esc(p.warning) + "</div>" : "";
  }

  // frontend/plans/workbook.js
  function original(name, raw) {
    if (!raw) throw Error("未读取到附件原件");
    let b = raw;
    return new File([Uint8Array.from(atob(b), (c) => c.charCodeAt(0))], name);
  }
  function parsePlanDate(value) {
    const t = String(value ?? "").trim();
    if (/^\d{5}(?:\.\d+)?$/.test(t))
      return new Date((Math.floor(Number(t)) - 25569) * 864e5).toISOString().slice(0, 10);
    const m = t.match(/(?:^|\D)(20\d\d)[年./-](\d{1,2})[月./-](\d{1,2})(?!\d)/);
    if (!m) return "";
    const iso = m[1] + "-" + pad(m[2]) + "-" + pad(m[3]);
    const day3 = new Date(Date.UTC(+m[1], +m[2] - 1, +m[3]));
    return day3.toISOString().slice(0, 10) === iso ? iso : "";
  }
  function sheetRows(doc, strings, title) {
    let rows = [], last = 1;
    const pos = (v) => [...v.replace(/[^A-Z]/g, "")].reduce((a, c) => a * 26 + c.charCodeAt(0) - 64, 0);
    for (let row of doc.getElementsByTagNameNS("*", "row")) {
      let cells = {}, n = Number(row.getAttribute("r"));
      for (let c of row.getElementsByTagNameNS("*", "c")) {
        let ref2 = c.getAttribute("r"), x = pos(ref2), v = c.getElementsByTagNameNS("*", "v")[0]?.textContent || "", t = c.getAttribute("t");
        let val = t === "s" ? strings[+v] : t === "inlineStr" ? c.textContent : v;
        if (val === "" || val == null) continue;
        if (x > 200 || rows.length >= 5e3) throw Error("工作表太大，请下载原件查看。");
        if (x === 5 && /^\d{5}$/.test(val) && +val > 3e4 && +val < 6e4 && ["计划", "洗扫车对照", "冬季除雪长周期件"].includes(title))
          val = parsePlanDate(val);
        cells[x] = val;
        last = Math.max(last, x);
      }
      if (Object.keys(cells).length) rows.push({ n, cells });
    }
    let merged = {};
    for (let m of doc.getElementsByTagNameNS("*", "mergeCell")) {
      let [a, b] = m.getAttribute("ref").split(":");
      if (a && b && a.match(/\d+/)[0] === b.match(/\d+/)[0])
        merged[a.match(/\d+/)[0] + "-" + pos(a)] = pos(b) - pos(a) + 1;
    }
    return { rows, last, merged };
  }
  function columnLetter(n) {
    return n > 26 ? columnLetter(Math.floor((n - 1) / 26)) + String.fromCharCode(65 + (n - 1) % 26) : String.fromCharCode(n + 64);
  }
  async function preview(no, i = 0) {
    let p = plan(no), ticket = ++ui.previewIndex, priorDialog = $("dlg").open;
    try {
      let file = await fetchFile("plan", no);
      let { rows, last, merged } = await parseBook(file, i);
      if (ui.previewIndex !== ticket || priorDialog && !$("dlg").open) return;
      let tab = p.sheetNames[i], isMain = tab === "计划";
      let tools = p.sheetNames.map((name, j) => btn(esc(name), "preview(" + attr(no) + "," + j + ")", "", j === i ? "on" : "")).join("");
      let head = ["行号", ...Array.from({ length: last }, (_, j) => columnLetter(j + 1))];
      let table = grid(
        head,
        rows.map(({ n, cells }) => {
          let s = '<tr class="' + (isMain && n === 1 ? "titleRow" : isMain && n === 2 ? "headerRow" : "") + '"><td>' + n + "</td>";
          for (let j = 1; j <= last; ) {
            let w = Math.min(last + 1 - j, merged[n + "-" + j] || 1);
            s += '<td colspan="' + w + '">' + esc(cells[j] || "") + "</td>";
            j += w;
          }
          return s + "</tr>";
        })
      );
      modal(
        "原件预览 · " + esc(no),
        '<div class="between actions"><b>' + esc(p.file) + "</b><small>共 " + p.sheetNames.length + " 张工作表　·　隐藏全空行，保留原行号</small></div>" + warning(p) + '<div class="sheetTools">' + tools + "</div>" + table + "<small>当前工作表　" + esc(tab) + "　·　" + rows.length + " 个非空行　·　" + (isMain ? "采购计划明细来源" : "仅作参考，不计入采购需求") + "。此处展示原始内容，完整格式请下载原件。</small>",
        "",
        null,
        "wide book",
        btn("查看计划明细", "detail(" + attr(no) + ")", "ClipboardList") + btn("下载原件", "downloadPlan(" + attr(no) + ")", "Download", "blue")
      );
    } catch (e) {
      modal(
        "原件预览",
        "<p>" + esc(e.message) + "</p>",
        "",
        null,
        "",
        btn("下载原件", "downloadPlan(" + attr(no) + ")", "Download", "blue")
      );
    }
  }
  async function parseBook(file, sheetIndex = -1) {
    if (!/\.xlsx$/i.test(file.name) || file.size > fileLimit)
      throw Error("请使用小于 " + uploadMB + " 兆的 .xlsx 文件。");
    let buf = new Uint8Array(await file.arrayBuffer()), view = new DataView(buf.buffer), u16 = (p) => view.getUint16(p, true), u32 = (p) => view.getUint32(p, true), z = buf.length - 22, dir = /* @__PURE__ */ new Map();
    while (z >= 0 && u32(z) !== 101010256) z--;
    if (z < 0) throw Error("文件格式无法识别。");
    for (let n = u16(z + 10), p = u32(z + 16); n--; ) {
      let length = u16(p + 28), path2 = dec.decode(buf.slice(p + 46, p + 46 + length)), start2 = u32(p + 42);
      dir.set(path2, {
        p: start2 + 30 + u16(start2 + 26) + u16(start2 + 28),
        size: u32(p + 20),
        out: u32(p + 24),
        method: u16(p + 10)
      });
      p += 46 + length + u16(p + 30) + u16(p + 32);
    }
    async function xml(path2) {
      let e = dir.get(path2);
      if (!e || e.out > 16e6) throw Error("缺少计划页或工作表过大。");
      let a = buf.slice(e.p, e.p + e.size);
      if (e.method === 8) {
        let stream = new Blob([a]).stream().pipeThrough(new DecompressionStream("deflate-raw"));
        let reader = stream.getReader(), size = 0, parts = [];
        while (true) {
          let { done, value } = await reader.read();
          if (done) break;
          if ((size += value.length) > 16e6) {
            reader.cancel();
            throw Error("工作表过大。");
          }
          parts.push(value);
        }
        a = new Uint8Array(await new Blob(parts).arrayBuffer());
      }
      return new DOMParser().parseFromString(dec.decode(a), "application/xml");
    }
    let wb = await xml("xl/workbook.xml"), sheets = [...wb.getElementsByTagNameNS("*", "sheet")], sheetNames = sheets.map((s) => s.getAttribute("name")), sh = sheetIndex >= 0 ? sheets[sheetIndex] : sheets.find((x) => x.getAttribute("name").trim() === "计划");
    if (!sh) throw Error("没有名为「计划」的工作表。");
    let rel = await xml("xl/_rels/workbook.xml.rels"), path = [...rel.getElementsByTagNameNS("*", "Relationship")].find((r) => r.getAttribute("Id") === sh.getAttribute("r:id")).getAttribute("Target");
    let strings = dir.has("xl/sharedStrings.xml") ? [...(await xml("xl/sharedStrings.xml")).getElementsByTagNameNS("*", "si")].map((n) => n.textContent) : [];
    let doc = await xml(path.startsWith("/") ? path.slice(1) : "xl/" + path), table = [];
    for (let row of doc.getElementsByTagNameNS("*", "row")) {
      let r = {};
      for (let c of row.getElementsByTagNameNS("*", "c")) {
        let v = c.getElementsByTagNameNS("*", "v")[0]?.textContent || "", t = c.getAttribute("t");
        r[c.getAttribute("r").replace(/\d/g, "")] = (t === "s" ? strings[+v] : t === "inlineStr" ? c.textContent : v)?.trim();
      }
      table.push(r);
    }
    if (sheetIndex >= 0) return sheetRows(doc, strings, sh.getAttribute("name"));
    let title = table[0]?.A || "", lines = table.filter((r) => /^\d+$/.test(r.A)).map((r) => ({
      n: +r.A,
      name: r.B || "",
      spec: r.C || "",
      qty: r.D || "",
      due: parsePlanDate(r.E),
      code: r.F || "",
      note: r.G || "",
      raw: r.E,
      extra: r.H
    }));
    if (!lines.length || lines.length > 2e3 || lines.some((l) => !validateLine(l) || l.raw && !l.due) || new Set(lines.map((l) => l.n)).size !== lines.length)
      throw Error("请核对序号、品名、数量及供货日期，使用现有液压计划列序。");
    let headerNo = title.match(/[A-Za-z]+-\d+/)?.[0] || "", fileNo = file.name.match(/液压(\d+)\.xlsx$/i)?.[1], fileDate = parsePlanDate(file.name), warning2 = "";
    if (fileNo && ("YY-" + fileNo !== headerNo || fileDate && fileDate !== parsePlanDate(title)))
      warning2 = "文件名为 " + file.name + "，表头为 " + headerNo + "（" + parsePlanDate(title) + "）。暂按表头展示，生成前请核对。";
    return {
      sheetNames,
      headerNo,
      fileNo: fileNo ? "YY-" + fileNo : "",
      warning: warning2,
      no: title.match(/[A-Za-z]+-\d+/)?.[0] || "",
      date: parsePlanDate(title),
      src: file.name.includes("液压") ? "液压" : "",
      lines,
      file: file.name
    };
  }

  // frontend/forms/extra-fields.js
  var extensions = () => ui.state.extensions || [];
  var extKey = (f) => "ex_" + f.key;
  function extFilters() {
    return extensions().filter((f) => f.filter).map((f) => {
      const k = extKey(f), list = uniq(ui.state.rows.map((r) => r[k]).filter((v) => v !== "" && v != null));
      return '<select aria-label="' + esc(f.label) + `" style="max-width:180px" onchange="filters['` + k + `']=this.value;refine()"><option value="">全部` + esc(f.label) + "</option>" + list.map(
        (v) => '<option value="' + esc(v) + '" ' + (ui.filters[k] === v ? "selected" : "") + ">" + esc(v) + "</option>"
      ).join("") + "</select>";
    }).join("");
  }
  function extForm(r, archived = false, requiredOnly = false) {
    const fields = extensions().filter((f) => !requiredOnly || f.required && f.edit);
    if (!fields.length) return "";
    return '<h3>扩展信息</h3><div class="grid sy-extras">' + fields.map((f) => {
      const k = extKey(f), v = r[k] ?? f.default ?? "", t = f.type;
      const label = esc(f.label) + (f.required && !archived ? ' <span style="color:#c14b28">*</span>' : "");
      const flags = ' data-extension="' + f.key + '" aria-label="' + esc(f.label) + '" ' + (f.required && !archived && t !== "Check" && !(t === "Attach" && v) ? "required " : "");
      let control = "";
      if (t === "Attach" && v)
        control = '<button type="button" class="link" data-doc="' + esc(r.ledger) + '" data-field="' + f.key + '" onclick="downloadExt(this)">' + esc(v) + "</button>";
      if (!f.edit || archived)
        control = control || '<div style="white-space:pre-wrap">' + esc(v || "—") + "</div>";
      else if (t === "Attach")
        control += '<input type="file" accept=".pdf,.doc,.docx,.png,.jpg,.jpeg" ' + flags + ">";
      else if (t === "Check")
        control = '<input type="checkbox" ' + flags + (v === "是" || String(v) === "1" ? " checked" : "") + ">";
      else if (t === "Select")
        control = "<select " + flags + '><option value="">请选择</option>' + f.options.map(
          (x) => '<option value="' + esc(x) + '" ' + (x === v ? "selected" : "") + ">" + esc(x) + "</option>"
        ).join("") + "</select>";
      else if (t === "Text" || t === "Small Text")
        control = "<textarea " + flags + ' maxlength="10000">' + esc(v) + "</textarea>";
      else if (t === "Link") {
        const id = "ext-options-" + uid();
        control = '<input type="text" autocomplete="off" value="' + esc(v) + '" list="' + id + '" ' + flags + ' onfocus="findExt(this)" oninput="findExt(this)"><datalist id="' + id + '"></datalist>';
      } else {
        const tp = t === "Date" ? "date" : ["Int", "Float", "Currency"].includes(t) ? "number" : "text";
        control = '<input type="' + tp + '" value="' + esc(v) + '" ' + flags + ' maxlength="' + f.length + '" step="' + (t === "Int" ? "1" : "any") + '" ' + (f.nonNegative ? 'min="0"' : "") + ">";
      }
      return '<label class="field" style="min-width:0;overflow-wrap:anywhere">' + label + control + "</label>";
    }).join("") + "</div>";
  }
  function findExt(el) {
    clearTimeout(el.lookup);
    const query = el.value;
    el.lookup = setTimeout(async () => {
      try {
        const rows = await rpc("lookup_extra", null, { key: el.dataset.extension, query });
        if (el.isConnected && el.value === query) el.list.replaceChildren(...rows.map((v) => new Option(v, v)));
      } catch (e) {
        error(e.message);
      }
    }, 190);
  }
  async function downloadExt(button) {
    try {
      const r = await rpc("download_extra", null, { ledger: button.dataset.doc, key: button.dataset.field });
      download(original(r.name, r.content), r.name);
    } catch (e) {
      error(e.message);
    }
  }
  async function readExt(form, row = {}) {
    const extension = {}, extensionFiles = {};
    for (const el of form.querySelectorAll("[data-extension]")) {
      const key = el.dataset.extension;
      if (el.type === "file") {
        const file = el.files[0];
        if (!file) continue;
        if (file.size > fileLimit) throw Error("单个附件不能超过 " + uploadMB + " MB");
        extensionFiles[key] = { name: file.name, data: await to64(file) };
      } else {
        let value = el.type === "checkbox" ? el.checked ? "是" : "否" : el.value;
        if (value !== row["ex_" + key]) extension[key] = value;
      }
    }
    return { extension, extensionFiles };
  }

  // frontend/filters/search.js
  var searchBox = (t) => `<label class="search">${icon("Search", 16)}<input type="search" id="query" placeholder="${t}" value="${esc(ui.q)}" oninput="findEntry(this.value)"></label>`;
  function filter(k, t, arr) {
    return `<select style="max-width:175px" aria-label="${t}" onchange="filters.${k}=this.value;refine()"><option value="">${t}</option>${opt(arr, ui.filters[k])}</select>`;
  }
  function refine() {
    ui.selected.clear();
    ui.idx = 1;
    drawList();
  }
  function supplierFilter(rows) {
    const counts = /* @__PURE__ */ new Map();
    for (const r of rows) {
      let v = r.vendor || r.sheet;
      if (v) counts.set(v, (counts.get(v) || 0) + 1);
    }
    const names = uniq([...counts.keys(), ...ui.suppliers]).sort((a, b) => a.localeCompare(b, "zh-CN"));
    return '<select style="max-width:190px" aria-label="全部供应商" onchange="filters.vendor=this.value;refine()"><option value="">全部供应商</option>' + names.map(
      (n) => '<option value="' + esc(n) + '"' + (n === ui.filters.vendor ? " selected" : "") + ">" + esc(n) + (counts.has(n) ? "（" + counts.get(n) + "）" : "") + "</option>"
    ).join("") + "</select>";
  }
  function findEntry(value) {
    ui.q = value;
    refine();
  }
  var match = (r, s) => !s || Object.entries(r).some(([k, v]) => k !== "rawBook" && typeof v === "string" && v.toLowerCase().includes(s));
  function pstate(p) {
    let n = count(p);
    return n === p.lines.length ? "已生成" : n || p.lines.some((l) => l.progress === "部分生成") ? "部分生成" : "未生成";
  }
  var traceKeys = [
    "source",
    "sheet",
    "line",
    "path",
    "method",
    "prior",
    "basis",
    "approver",
    "approved",
    "unknown",
    "cause",
    "explain"
  ];
  var planHeaders = {
    no: "计划编号",
    date: "计划日期",
    importDay: "导入日期",
    createdDay: "录入日期",
    n: "序号",
    name: "品名",
    spec: "规格／材质",
    qty: "需求数量",
    due: "计划供货时间",
    code: "产品编码",
    src: "出处",
    purchaseCategory: "采购类别",
    buyerName: "采购负责人",
    note: "计划备注",
    progress: "生成进度"
  };
  var dateChoices = () => ui.page === 1 ? { importDay: "导入日期", date: "计划日期", due: "计划供货时间", createdDay: "录入日期（含手动）" } : {
    generatedDay: "台账生成日期",
    date: "计划日期",
    due: "计划供货时间",
    eta: "预计供货时间",
    ordered: "下单日期",
    received: "到货登记日期",
    importDay: "历史导入日期"
  };
  var dateKey = () => ui.dates.key || (ui.page === 1 ? "importDay" : "generatedDay");
  function localDay(offset2 = 0) {
    const [y, m, d] = new Intl.DateTimeFormat("sv-SE", {
      timeZone: "Asia/Shanghai",
      year: "numeric",
      month: "2-digit",
      day: "2-digit"
    }).format(/* @__PURE__ */ new Date()).split("-").map(Number);
    return new Date(Date.UTC(y, m - 1, d + offset2)).toISOString().slice(0, 10);
  }
  function ledgerFilters(a) {
    const more = ["order", "arr", "pay", "bill", "no", "src"];
    const n = ["category", "buyer", ...more].filter((k) => ui.filters[k]).length + extensions().filter((f) => ui.filters[extKey(f)]).length;
    return '<div class="tools sy-ledger-filter">' + searchBox("搜索台账").replace(
      'type="search"',
      'type="search" title="搜索台账号、计划编号、供应商、品名或合同"'
    ) + supplierFilter(a) + groupFilters(ui.filters, false, "purchaseCategory") + filter("type", "全部进度", Object.keys(rules2)) + dateTools() + btn(
      (ui.expanded ? "收起筛选" : "更多筛选") + (n ? " · " + n : ""),
      "expanded=!expanded;render()",
      "SlidersHorizontal",
      "sy-more"
    ) + link("重置", "go(page)") + "</div>" + (ui.expanded ? '<div class="tools sy-optional">' + groupFilters(ui.filters, false, "buyer") + filter("category", "全部物料类别", cats) + more.map((k) => filter(k, "全部" + labels[k], !stages[k] ? uniq(a.map((r) => r[k])) : stages[k])).join("") + extFilters() + "</div>" : "");
  }
  function dateTools() {
    return '<div class="tools sy-dates"><div class="sy-range">' + icon("CalendarDays", 17) + '<select id="sy-datekind" aria-label="日期类型" onchange="dates.key=this.value;refine()">' + Object.entries(dateChoices()).map(
      ([k, t]) => '<option value="' + k + '" ' + (dateKey() === k ? "selected" : "") + ">" + t + "</option>"
    ).join("") + '</select><input id="sy-from" type="date" aria-label="开始日期" title="开始日期（含当天）" value="' + ui.dates.from + '" onchange="dates.from=this.value;refine()"><span>至</span><input id="sy-to" type="date" aria-label="结束日期" title="结束日期（含当天）" value="' + ui.dates.to + '" onchange="dates.to=this.value;refine()"></div><div class="sy-presets">' + ["今天", "昨天", "本月", "不限日期"].map((t, i) => btn(t, "datePreset(" + i + ")", "", "sy-when")).join("") + "</div>" + (ui.page === 1 ? '<span id="sy-datecount" role="status"></span>' : '<select id="sy-quick" aria-label="快捷日期" onchange="datePreset(Number(this.value))"><option value="-1" disabled>自定义</option><option value="0">今天</option><option value="1">昨天</option><option value="2">本月</option><option value="3">不限日期</option></select>') + "</div>";
  }
  function datePreset(i) {
    let start2 = "", end = "";
    if (i === 0 || i === 1) start2 = end = localDay(-i);
    if (i === 2) {
      const [y, m] = localDay().split("-").map(Number);
      start2 = localDay().slice(0, 8) + "01";
      end = new Date(Date.UTC(y, m, 0)).toISOString().slice(0, 10);
    }
    $("sy-from").value = ui.dates.from = start2;
    $("sy-to").value = ui.dates.to = end;
    refine();
  }
  function badRange() {
    return ui.dates.from && ui.dates.to && ui.dates.from > ui.dates.to;
  }
  function inDates(r) {
    if (!ui.dates.from && !ui.dates.to) return true;
    const key = dateKey(), d = String(
      (ui.page === 2 && key === "date" ? r.planDateISO : ui.page === 2 && key === "due" ? r.dueISO : r[key]) || ""
    ).slice(0, 10);
    return /^\d{4}-\d\d-\d\d$/.test(d) && (!ui.dates.from || d >= ui.dates.from) && (!ui.dates.to || d <= ui.dates.to);
  }
  function planView(val) {
    ui.byLine = val;
    ui.idx = 1;
    ui.selected.clear();
    render();
  }
  function planViews() {
    return '<div class="tabs sy-views">' + btn("按计划", "planView(false)", "", ui.byLine ? "" : "on") + btn("按明细", "planView(true)", "", ui.byLine ? "on" : "") + "</div>";
  }
  var lineProgress = (line) => line.progress || "未生成";
  function planMatches() {
    const s = ui.q.trim().toLowerCase(), type = ui.filters.type, byDue = dateKey() === "due", progressMatches = (state2) => type === "未全部生成" ? state2 !== "已生成" : state2 === type, result = [];
    for (const p of ui.state.plans) {
      if (!inScope(p, ui.filters) || !byDue && !inDates(p)) continue;
      if (type && !ui.byLine && !progressMatches(pstate(p))) continue;
      const groupHit = match(p, s);
      const matches = p.lines.filter(
        (l) => (!type || !ui.byLine || progressMatches(lineProgress(l))) && (!byDue || inDates(l)) && (groupHit || match(l, s))
      );
      if (matches.length) result.push({ p, matches });
    }
    return result;
  }
  function asLines(groups2) {
    return groups2.flatMap(
      ({ p, matches }) => matches.map((l) => ({
        ...l,
        no: p.no,
        date: p.date,
        src: p.src,
        purchaseCategory: p.purchaseCategory,
        buyer: p.buyer,
        buyerName: p.buyerName,
        createdAt: p.createdAt,
        importDay: p.importDay,
        createdDay: p.createdDay,
        progress: lineProgress(l)
      }))
    );
  }
  function ledgerMatches(r, s) {
    return inDates(r) && inScope(r, ui.filters) && match(r, s) && Object.entries(ui.filters).every(
      ([k, v]) => !v || ["purchaseCategory", "buyer"].includes(k) || (k === "type" ? rules2[v](r) : (k === "vendor" ? r.vendor || r.sheet : r[k]) === v)
    );
  }
  function filtered() {
    if (ui.page === 1) {
      const groups2 = planMatches();
      return ui.byLine ? asLines(groups2) : groups2.map((g) => g.p);
    }
    const s = ui.q.trim().toLowerCase();
    return ui.state.rows.filter((r) => (!ui.section || r.phase === phaseList[ui.section]) && ledgerMatches(r, s));
  }
  function stampCell(r, pl) {
    const time = r.createdAt || "", day3 = pl ? r.importDay : r.generatedDay;
    const note = day3 ? time.slice(11, 19) : pl ? "手动创建" : "历史导入";
    const tip = day3 ? (pl ? "导入时间" : "台账生成时间") + " " + time : pl ? "手动创建于 " + time : "原台账生成日期未知，导入系统时间 " + time;
    return '<td title="' + esc(tip) + '" class="sy-stamp">' + esc(day3 || "—") + "<small>" + esc(day3 ? note : note + " " + (r.createdDay || "")) + "</small></td>";
  }
  function traceInfo(r) {
    const cells = traceKeys.filter((k) => r[k] !== "" && r[k] != null).map(
      (k) => "<div><small>" + labels[k] + "</small><div>" + esc(k === "approver" ? displayUser(r[k]) : r[k]) + "</div></div>"
    ).join("");
    return '<div class="sy-clock">' + esc(r.importDay ? "历史台账导入时间　" : "台账生成时间　") + esc(r.createdAt || "未记录") + (r.importDay ? "<small>　原始生成时间未知</small>" : "") + '</div><details class="item sy-trace"><summary>来源、归档与待确认信息</summary><div class="grid">' + cells + "</div></details>";
  }
  function dateSummary(groups2, rows) {
    const el = $("sy-datecount");
    el.classList.toggle("sy-range-error", !!badRange());
    el.textContent = badRange() ? "开始日期不能晚于结束日期" : ui.page === 1 ? groups2.length + " 份计划 · " + groups2.reduce((n, t2) => n + t2.matches.length, 0) + " 条明细" : rows.length + " 条台账";
    if (ui.page === 1 && !ui.byLine && !badRange() && groups2.length)
      el.innerHTML += "　" + link("查看匹配明细", "planView(true)");
    if (ui.page === 2) {
      const s = ui.q.trim().toLowerCase(), nums = phaseList.map(() => 0);
      for (const r of ui.state.rows)
        if (ledgerMatches(r, s)) {
          nums[0]++;
          const n = phaseList.indexOf(r.phase);
          if (n > 0) nums[n]++;
        }
      document.querySelectorAll(".phase-tabs button").forEach((e, i) => e.textContent = phaseList[i] + " " + nums[i]);
    }
    const t = localDay(), prev = localDay(-1), [year, month] = t.split("-").map(Number);
    const active2 = [
      ui.dates.from === t && ui.dates.to === t,
      ui.dates.from === prev && ui.dates.to === prev,
      ui.dates.from === t.slice(0, 8) + "01" && ui.dates.to === new Date(Date.UTC(year, month, 0)).toISOString().slice(0, 10),
      !ui.dates.from && !ui.dates.to
    ];
    if ($("sy-quick")) $("sy-quick").value = String(active2.indexOf(true));
    document.querySelectorAll(".sy-when").forEach((b, i) => b.setAttribute("aria-pressed", String(active2[i])));
  }

  // frontend/ledger/edit.js
  function vendorField(v = "", multi = false) {
    return field(
      "vendor",
      v,
      "text",
      'list="vendors" placeholder="' + (multi ? "留空保持原值" : "选择或输入新供应商") + '"'
    ) + '<datalist id="vendors">' + opt(uniq([...ui.suppliers, ...ui.state.rows.map((r) => r.vendor)])) + "</datalist>";
  }
  function contractFields(r = {}, multi = false) {
    return field("contract", r.contract, "text", 'list="contracts" placeholder="选择或填写合同号"') + '<datalist id="contracts">' + opt(Object.keys(ui.state.contracts)) + "</datalist>" + vendorField(r.vendor, multi) + `<label class="file full">${icon("Paperclip")} <span id="fname">选择合同附件（可选）</span><input type="file" id="attach" accept=".pdf,.png,.jpg,.jpeg,.doc,.docx" onchange="document.getElementById('fname').textContent=this.files[0]?.name||'选择合同附件（可选）'"></label>` + (r.file ? '<div class="full small">已关联　' + link(esc(r.file), "dlContract(" + attr(r.contract) + ")") + "</div>" : "");
  }
  function ff(k, v, m = false) {
    if (stages[k]) return selectF(k, stages[k], v, m);
    if (k === "vendor") return vendorField(v, m);
    if (k === "eta") return field(k, v, "date");
    if (k === "price") return field(k, v, "number", 'step="0.0001" min="0"');
    if (k === "amount") return field(k, v, "text", 'placeholder="如 10个"', "采购数量（含单位）", !m);
    return field(k, v);
  }
  function edit(id) {
    let r = get(id), isNew = !r;
    if (!r)
      r = entry(
        { date: today, src: "液压", no: "" },
        { name: "", qty: "", spec: "", code: "", due: "", note: "" }
      );
    let info = isNew ? `<div class="grid">${field("name", "", "text", "", "品名", true) + field("spec") + field("code") + field("src", "液压") + field("date", today, "date", "", "计划日期", true) + field("note")}</div>` : `<div class="item stack" style="gap:6px"><div class="between"><b>${esc(r.name)}</b>${riskLabel(r)}${r.demo ? tag("模拟进度", "b") : ""}</div><p>${esc(r.spec || "未填规格")}　${esc(r.code)}</p><small>${esc(r.no ? "计划 " + r.no + " · 第 " + (r.planRow ?? r.n) + " 行" : "未关联计划")}　${esc(r.date)}　${esc(r.src)}<br>原需求　${esc(r.qty)}　计划供货时间　${esc(r.due || "未填写")}<br>计划备注　${esc(r.note || "无")}</small></div>`;
    if (!isNew)
      info += phaseChip(r) + traceInfo(r) + evidence(r) + (r.allocationReason ? "<p>分配原因　" + esc(r.allocationReason) + "</p>" : "");
    const extras = isNew ? "" : btn("修改记录", "auditView('" + id + "')") + (r.phase === "待审核" ? btn("审核归档", "reviewView('" + id + "')") : r.phase === "已归档" ? btn("重新打开", "reviewView('" + id + "')") : "");
    if (r.phase === "已归档") {
      modal(
        "已归档 · " + r.ledger,
        info + '<div class="grid">' + columns.filter((k) => !["ledger", "phase", "name", "generatedDay"].includes(k)).map(
          (k) => '<div class="item"><small>' + labels[k] + "</small><div>" + esc(r[k] || "—") + "</div></div>"
        ).join("") + "</div>" + extForm(r, true) + (r.file ? link("下载合同", "dlContract(" + attr(r.contract) + ")") : ""),
        "",
        null,
        "drawer",
        extras
      );
      return;
    }
    modal(
      isNew ? "新增台账记录" : "编辑台账 · " + r.ledger,
      info + `<h3>采购执行</h3><div class="grid">${assignmentFields(r)}${["amount", "price", "eta"].map((k) => ff(k, r[k], !!r.raw)).join("")}${isNew ? "" : selectF("category", cats, r.category)}${field("oa", r.oa, "text", "", "原表 0A")}</div><h3>进度状态</h3><div class="grid">${Object.keys(
        stages
      ).map((k) => ff(k, r[k])).join(
        ""
      )}</div><label class="field">补充说明<textarea name="memo" placeholder="例如已到 20 台，余量下周送达">${esc(r.memo)}</textarea></label><h3>合同与供应商</h3><div class="grid">${contractFields(r)}</div><small>同一合同共享供应商和附件。上传后可在已关联合同的明细中下载。</small>` + extForm(r),
      "保存",
      (d) => applyChanges([r], d, isNew),
      "drawer",
      extras
    );
    bindAssignment($("dlg"), { ...r }, isNew);
    if (!isNew) {
      let form = $("dlg").querySelector("form");
      if (r.sourceLine && form.elements.amount) {
        form.elements.amount.readOnly = true;
        form.elements.amount.title = "计划分配数量由生成步骤维护";
      }
      form.addEventListener("input", () => {
        form.dataset.changed = "1";
      });
    }
  }
  function quick(id, k) {
    let r = get(id);
    modal(
      "修改" + labels[k],
      '<div class="notice">' + esc(r.name) + "　" + esc(r.spec) + "<br>" + esc(r.no) + "　" + esc(r.code) + "</div>" + evidence(r) + ff(k, r[k], k === "amount" && !!r.raw),
      "保存",
      (d) => applyChanges([r], d)
    );
  }
  function batch(ct = false) {
    let rows = [...ui.selected].map(get);
    if (!rows.length) return toast("请先勾选需要操作的台账记录");
    let same = uniq(rows.map((r) => r.vendor)), bus = rows.map((r) => r.name).slice(0, 4).join("、");
    modal(
      (ct ? "批量关联合同" : "批量修改台账") + " · " + rows.length + " 条",
      '<div class="notice">' + esc(bus) + (rows.length > 4 ? " 等" : "") + '</div><div class="grid">' + (ct ? contractFields({ vendor: same.length === 1 ? same[0] : "" }, true) : Object.keys(stages).map((k) => ff(k, "", true)).join("") + ff("eta", "", true) + vendorField("", true) + assignmentFields({}, true)) + "</div><small>" + (ct ? "将替换所选行原合同。一个合同只需上传一次附件，已有附件不能直接覆盖。" : "仅修改明确填写的字段，其他值保持不变。") + "</small>",
      ct ? "确认关联" : "确认修改",
      (d) => {
        if (ct && !d.contract.trim()) return error("请填写合同号");
        let data = Object.fromEntries(Object.entries(d).filter(([k, v]) => v.trim()));
        if (!Object.keys(data).length) return error("请至少修改一项");
        return applyChanges(rows, data);
      }
    );
    if (!ct) bindAssignment();
  }
  async function applyChanges(rows, values, isNew = false) {
    let file = $("attach")?.files[0];
    if (values.order === "已取消" && rows.some((r) => r.sourceLine && r.order !== "已取消") && !window.confirm("取消已分配台账后，相关采购和免采数量将恢复为待分配，请确认需求仍需重新处理。"))
      return;
    if (file && file.size > fileLimit) return error("附件不能超过 " + uploadMB + " 兆。");
    if (!isNew && rows.length === 1)
      values = Object.fromEntries(
        Object.entries(values).filter(([k, v]) => String(v).trim() !== String(rows[0][k] ?? "").trim())
      );
    let data = {
      values,
      manual: isNew,
      rows: isNew ? {} : Object.fromEntries(rows.map((r) => [r.ledger, r.rev]))
    };
    if (file) {
      data.filedata = await to64(file);
      data.filename = file.name;
    }
    Object.assign(data, await readExt($("dlg"), isNew ? {} : rows[0]));
    let ids = await send("change", data);
    $("dlg").close();
    let s = document.querySelector("#list .sc"), x = s?.scrollLeft, y = s?.scrollTop;
    if (isNew) go(2);
    else {
      ui.selected.clear();
      render();
      if (s) document.querySelector("#list .sc")?.scrollTo(x, y);
    }
    toast(ids.length ? "成功保存 " + ids.length + " 条台账" : "没有字段变动");
  }

  // frontend/dashboard/home.js
  var state = {
    purchaseCategory: "",
    buyer: "",
    period: "今天",
    from: "",
    to: "",
    trend: "7 天",
    risk: "交付关注",
    rank: "历史采购"
  };
  var colors = ["#2463ec", "#29a2bd", "#e99027", "#199871"];
  var fmt = (n) => n.toLocaleString("zh-CN", { maximumFractionDigits: 6 });
  var cell2 = (text) => `<td title="${esc(text)}">${esc(text || "—")}</td>`;
  var day = (iso) => iso.slice(5).replace("-", "/");
  var empty = (text) => `<div class="home-empty">${esc(text)}</div>`;
  var marker = (i, label) => `<span><i style="--mark:${colors[i]}"></i>${label}</span>`;
  var help = () => modal(
    "看板统计口径",
    `<p><b>期间新增</b><br>新增计划按录入日统计，导入和手动创建的计划每份计一次。台账按生成日统计，排除历史导入。下单和到货按台账当前登记日期逐条计数，部分下单计一次。拆分的台账分别计数。</p>
  <p><b>当前待办和交付</b><br>截至数据刷新时，覆盖所有日期，排除已归档和已取消台账。部分下单可能同时需要下单和跟催到货。已下单看预计供货日，未下单优先看计划供货日。供货日早于今天算超期。</p>
  <p><b>类别执行</b><br>需求按计划归属统计，台账按自身分工统计，排除取消记录。彩条仅含进行中、待确认和待审核的台账，一条只归入一段。到货、付款和发票均完成才计入已完成，历史强制归档不直接算完成。</p>
  <p><b>供应商排行</b><br>按当前采购类别和负责人筛选，覆盖全部日期。按台账条数展示前 6 家，排除已取消和未填供应商的记录。<br>历史采购包含历史导入和已归档台账，下单情况为待确认或未下单也计入。<br>当前待交付统计未归档、已下单或部分下单且尚未到齐的台账。<br>逾期未交付仅统计当前待交付中预计供货日早于今天的台账。</p>
  <p><b>下单金额估算</b><br>按台账单价乘采购数量估算，每条四舍五入到分，缺价、缺数量或部分下单不计金额。</p>`
  );
  function dashboard(root) {
    const today2 = ui.state.today;
    const filters = { purchaseCategory: state.purchaseCategory, buyer: state.buyer };
    const range = period(today2, state.period, state.from, state.to);
    const data = summary(ui.state, filters, range);
    const actions = [];
    const action = (fn) => `data-act="${actions.push(fn) - 1}"`;
    const draw = () => dashboard(root);
    const button = (label, fn, cls = "link", extra = "") => `<button type="button" class="${cls}" ${action(fn)} ${extra}>${label}</button>`;
    const tabs = (key, choices2) => `<div class="tabs">${choices2.map(
      (v) => button(
        v,
        () => {
          if (v === "自定义" && !state.from) {
            state.from = offset(today2, -6);
            state.to = today2;
          }
          state[key] = v;
          draw();
        },
        state[key] === v ? "on" : "",
        `aria-pressed="${v === state[key]}"`
      )
    ).join("")}</div>`;
    const ledger = (type, other = {}, options2 = {}) => go(2, { ...filters, type, ...other }, options2);
    const plans = (other = {}, options2 = {}) => go(1, { ...filters, ...other }, options2);
    const jump = (index, span = range) => {
      const dates = { key: events[index][3], from: span.from, to: span.to };
      if (index === 0) plans({}, { dates });
      else ledger("", {}, { dates });
    };
    const mine = state.buyer === ui.state.currentUser;
    function header() {
      const config = ui.state.canConfigure ? `<a href="/desk/sy-purchase-category" target="_blank" rel="noopener">${icon(
        "Settings2",
        15
      )}分工设置</a>` : "";
      return `<div class="home-title"><h1>概览</h1>
      <div class="tabs">${["部门采购", "我的采购"].map(
        (label, i) => button(
          label,
          () => {
            state.buyer = i ? ui.state.currentUser : "";
            draw();
          },
          mine === !!i ? "on" : "",
          `aria-pressed="${mine === !!i}"`
        )
      ).join("")}</div>
      ${groupFilters(filters, true)}
      <div class="home-actions">${config}${button(icon("CircleHelp", 15) + "统计口径", help, "bare")}
      ${button(icon("Upload", 15) + "导入计划", uploadPlan, "blue")}</div></div>`;
    }
    function kpis() {
      const imported = data.plans.filter(
        (p) => p.importDay && p.importDay >= range.from && p.importDay <= range.to
      ).length;
      const glyphs = ["#2864e8", "#268297", "#bc6811", "#0c8666"];
      const notes = [
        `导入 ${imported} 份 · 手动 ${data.count[0] - imported} 份`,
        "不含历史导入",
        "含部分下单",
        "按到货登记日统计"
      ];
      const pick = state.period === "自定义" ? `<span class="home-custom"><input type="date" data-day="from" aria-label="统计开始日" value="${range.from}">至<input type="date" data-day="to" aria-label="统计结束日" value="${range.to}"></span>` : "";
      return `<section class="panel home-events">
      <div class="home-head"><h2>采购动态</h2><small>${range.from}${range.to === range.from ? "" : " 至 " + range.to}</small>
      <div class="right">${tabs("period", ["今天", "本周", "本月", "自定义"])}</div>${pick}</div>
      <div class="home-kpis">${events.map(
        ([label, unit, glyph], i) => button(
          `<span class="home-label">${icon(glyph, 16)}${label}</span><span><strong>${fmt(
            data.count[i]
          )}</strong> ${unit}</span><small>${notes[i]}</small>`,
          () => jump(i),
          "home-kpi",
          `style="--tint:${glyphs[i]}"`
        )
      ).join("")}</div>
    </section>`;
    }
    const len = parseInt(state.trend, 10), buckets = timeline(data.plans, data.rows, range.to, len);
    function chart() {
      const peak = Math.max(...buckets.flatMap((b) => b.values));
      const tick2 = Math.max(1, Math.ceil(peak / 4)), max = 4 * tick2;
      const grid2 = Array.from(
        { length: 5 },
        (_, i) => `<div style="bottom:${i * 25}%"><span>${fmt(i * tick2)}</span></div>`
      ).join("");
      const band = buckets.map((b, idx) => {
        const caption = len === 12 ? b.from.slice(2, 7).replace("-", "/") : day(b.from);
        const titles = b.values.map((n, i) => events[i][0] + " " + n + " " + events[i][1]);
        const bars = b.values.map(
          (v, i) => button(
            `<span style="height:${100 * v / max}%;--bar:${colors[i]}"></span>`,
            () => jump(i, b),
            "home-bar",
            `aria-label="${caption} ${titles[i]}"`
          )
        ).join("");
        return `<div class="home-band" data-idx="${idx}">${bars}<small>${caption}</small></div>`;
      }).join("");
      return `<section class="panel home-trend"><div class="home-head"><h2>采购趋势</h2><small>截至 ${day(
        range.to
      )}</small>
      <div class="right">${tabs("trend", ["7 天", "30 天", "12 个月"])}</div></div>
      <div class="home-legend">${events.map(([label], i) => marker(i, label)).join("")}</div>
      ${peak ? `<div class="home-graph" data-size="${len}"><div class="home-grid">${grid2}</div>${band}<div class="home-tip" hidden></div></div>` : empty("这段时间没有新增计划、台账或进度登记")}</section>`;
    }
    function tasks() {
      const queue = [
        ["待生成台账", data.pendingLines, () => plans({ type: "未全部生成" }, { byLine: true }), "FilePlus2"],
        ["待下单", "待下单", null, "ShoppingCart"],
        ["待到货", "待到货", null, "Truck"],
        ["已到货待付款", "到货待付款", null, "FileText"],
        ["已到货发票待结", "到货发票待结", null, "NotebookTabs"],
        [
          "待审核归档",
          data.rows.filter((r) => r.phase === "待审核").length,
          () => ledger("", {}, { section: 3 }),
          "ClipboardCheck"
        ]
      ];
      return `<section class="panel home-tasks"><div class="home-head"><h2>当前待办</h2><small>全部日期</small>
      ${button("查看台账" + icon("ChevronRight", 14), () => ledger(""), "link right")}</div>
      <div class="home-queue">${queue.map(([label, type, action2, glyph]) => {
        const n = action2 ? type : data.rows.filter(rules[type]).length;
        return button(
          `${icon(glyph, 16)}${label}<b>${fmt(n)}</b>${icon("ChevronRight", 14)}`,
          action2 || (() => ledger(type)),
          n ? "has-items" : ""
        );
      }).join("")}</div></section>`;
    }
    function watch() {
      const items = [
        ["交付关注", "全部"],
        ["已逾期", "逾期未到"],
        ["即将到期", "3 天内应到"],
        ["4–7 天到期", "4–7 天应到"],
        ["超期未下单", "超期未下单"],
        ["临期待下单", "7 天内待下单"],
        ["交期待补", "缺交期"]
      ];
      const tabs2 = items.map(([key, label]) => {
        const n = data.warnings.filter(rules[key]).length;
        return button(
          `${label}<b>${n}</b>`,
          () => {
            state.risk = key;
            draw();
          },
          key === state.risk ? "selected" : "",
          `aria-pressed="${key === state.risk}"`
        );
      }).join("");
      const rows = data.warnings.filter(rules[state.risk]);
      const body = rows.slice(0, 6).map((r) => {
        const d = r.dueDays, pre = r.order === "未下单";
        const hint = d == null ? "待补交期" : d < 0 ? (pre ? "超计划 " : "逾期 ") + -d + " 天" : d === 0 ? "今日到期" : d + " 天后到期";
        return `<tr><td>${tag(hint, d != null && d < 0 ? "r" : "y")}</td><td>${esc(r.order)}<small>${esc(
          pre ? "待跟进" : r.arr
        )}</small></td>
        <td>${button(esc(r.ledger), () => edit(r.id))}${r.no ? "<small>" + button(esc(r.no), () => detail(r.no)) + "</small>" : ""}</td>
        <td>${esc(r.name)}<small title="${esc(r.spec)}">${esc(r.spec || r.code || "—")}</small></td>
        ${cell2(r.vendor || "待补充")}${cell2(r.amount)}
        <td>${esc(r.deadline || "—")}<small>${pre && r.dueISO ? "计划供货" : "预计供货"}</small></td>
        ${cell2(r.buyerName || "待分配")}<td>${button("处理", () => edit(r.id))}</td></tr>`;
      }).join("");
      return `<section class="panel home-watch"><div class="home-head"><h2>交付风险与提醒</h2><small>全部日期</small>
      ${button("查看全部" + icon("ChevronRight", 14), () => ledger(state.risk), "link right")}</div>
      <div class="home-watch-tabs">${tabs2}</div>
      ${body ? `<div class="sc"><table><thead><tr>${[
        "紧急程度",
        "进度",
        "台账 / 计划",
        "品名 / 规格",
        "供应商",
        "数量",
        "供货日期",
        "负责人",
        "操作"
      ].map((t) => "<th>" + t + "</th>").join("")}</tr></thead><tbody>${body}</tbody></table></div>` : empty("当前范围没有这类交付提醒")}</section>`;
    }
    function breakdown() {
      const rows = data.groups.map((g) => {
        const pick = { purchaseCategory: g.group || "*", buyer: g.buyer || "*" };
        const sum = g.split.reduce((a, b) => a + b, 0);
        const titles = ["待下单", "待到货", "其他跟进", "待审核"];
        const bar = g.split.map((n, i) => n ? `<i style="background:${colors[i]};width:${100 * n / sum}%"></i>` : "").join("");
        const qty = [...g.quantities.entries()].map(([u, v]) => fmt(v) + esc(u)).join("、");
        const metric = (value, type) => button(fmt(value), () => ledger(type, pick));
        return `<tr><td>${button(esc(g.group || "未分类"), () => ledger("参与统计", pick))}</td>${cell2(
          g.person || "待分配"
        )}
        <td>${button(fmt(g.lines), () => plans(pick, { byLine: true }))}</td>
        <td>${metric(g.total, "参与统计")}</td><td>${qty || "—"}</td>
        <td>${metric(g.ordered, "已下单明细")}</td><td>${metric(g.pending, "待到货")}</td><td>${metric(
          g.risks,
          "交付关注"
        )}</td><td>${metric(g.done, "已完成")}</td>
        <td>${sum ? `<div class="home-stack" title="${titles.map((t, i) => t + " " + g.split[i]).join(" · ")}">${bar}</div>` : "—"}</td></tr>`;
      }).join("");
      return `<section class="panel"><div class="home-head"><h2>采购类别及执行情况</h2><small>全部日期 · 按分工统计</small>
      <div class="home-legend right">${["待下单", "待到货", "其他跟进", "待审核"].map((v, i) => marker(i, v)).join("")}</div></div>
      ${rows ? `<div class="sc"><table><thead><tr>${[
        "采购类别",
        "负责人",
        "需求行",
        "台账",
        "采购数量",
        "已下单",
        "待到货",
        "交付关注",
        "已完成",
        "当前任务分布"
      ].map((t) => "<th>" + t + "</th>").join("")}</tr></thead><tbody>${rows}</tbody></table></div>` : empty("没有符合当前分工的计划或台账")}</section>`;
    }
    function suppliers() {
      const list = rankSuppliers(data.rows, state.rank);
      const scope = {
        历史采购: "全部日期 · 含已归档",
        当前待交付: "已下单或部分下单 · 未到齐",
        逾期未交付: "已过预计供货日 · 未到齐"
      }[state.rank];
      const rows = list.slice(0, 6).map(
        (v, i) => button(
          `<span>${String(i + 1).padStart(2, "0")}</span><strong>${esc(
            v.name
          )}</strong><span><i style="width:${v.count * 100 / list[0].count}%"></i></span><b>${fmt(v.count)} 条</b>`,
          () => ledger(supplierFilters[state.rank], { vendor: v.name }),
          "home-rank"
        )
      ).join("");
      const yuan = (data.cents / 100n).toLocaleString("zh-CN") + "." + String(data.cents % 100n).padStart(2, "0");
      const missing = ["供应商待补", "缺少合同"].map(
        (type) => button(
          `${type}　${data.rows.filter(rules[type]).length} 条${icon("ChevronRight", 14)}`,
          () => ledger(type),
          "bare"
        )
      ).join("");
      return `<div class="home-pair"><section class="panel home-suppliers"><div class="home-head"><h2>供应商排行</h2><small>${scope}</small><div class="right">${tabs(
        "rank",
        Object.keys(supplierFilters)
      )}</div></div>
      ${rows ? '<div class="home-ranks">' + rows + "</div>" : empty("暂无符合条件的供应商")}</section>
      <section class="panel home-cost"><div class="home-head"><h2>下单金额估算</h2><small>${range.from === range.to ? range.from : range.from + " 至 " + range.to}</small></div>
      <strong>${data.priced ? "¥ " + yuan : "—"}</strong><small>${data.priced} 条已计价，${data.missing} 条缺价、缺数量或仅部分下单</small>
      <div>${missing}</div></section></div>`;
    }
    const host = document.createElement("div");
    host.className = "sy-home";
    host.innerHTML = header() + kpis() + '<div class="home-pair">' + chart() + tasks() + "</div>" + watch() + breakdown() + suppliers();
    root.replaceChildren(host);
    host.onclick = (e) => {
      const target = e.target.closest("[data-act]");
      if (target) actions[Number(target.dataset.act)]();
    };
    host.onchange = (e) => {
      const { scope, day: day3 } = e.target.dataset;
      if (scope) state[scope] = e.target.value;
      else if (day3) {
        const test = { ...range, [day3]: e.target.value };
        if (!test.from || !test.to || test.from > test.to) {
          e.target.value = range[day3];
          return toast("请填写完整日期，结束日不能早于开始日");
        }
        state[day3] = e.target.value;
      } else return;
      draw();
    };
    const graph = host.querySelector(".home-graph");
    if (graph) {
      const tip = graph.querySelector(".home-tip");
      const update = (e) => {
        const band = e.target.closest(".home-band");
        if (!band) {
          tip.hidden = true;
          return;
        }
        const b = buckets[Number(band.dataset.idx)];
        tip.innerHTML = "<b>" + b.from + (b.from !== b.to ? " 至 " + b.to : "") + "</b>" + b.values.map((n, i) => `<div>${marker(i, events[i][0])}<b>${fmt(n)} ${events[i][1]}</b></div>`).join("");
        tip.hidden = false;
        const x = band.offsetLeft + band.offsetWidth / 2;
        tip.style.left = Math.max(
          0,
          Math.min(
            graph.clientWidth - tip.offsetWidth,
            x > graph.clientWidth / 2 ? x - tip.offsetWidth - 12 : x + 12
          )
        ) + "px";
      };
      graph.onpointerover = graph.onfocusin = update;
      graph.onpointerleave = graph.onfocusout = () => tip.hidden = true;
    }
  }

  // frontend/workspace/navigation.js
  var uid = () => Math.random().toString(36).slice(2, 11);
  function entry(p, l) {
    return {
      ...l,
      no: p.no,
      fileNo: p.fileNo || p.no,
      src: p.src,
      date: p.date,
      id: uid(),
      amount: l.qty,
      eta: l.due,
      vendor: "",
      contract: "",
      price: "",
      oa: "",
      ...ui.state.initial_progress || { order: "未下单", arr: "未到货", pay: "未付款", bill: "未结" },
      memo: "",
      category: cat(l.name),
      logs: []
    };
  }
  var menu = ["概览", "采购计划管理", "采购台账管理"];
  var mi = ["LayoutDashboard", "ClipboardList", "BookOpenText", "Bot"];
  var get = (id) => ui.state.rows.find((r) => r.id === id);
  var plan = (no) => ui.state.plans.find((p) => p.no === no);
  var linked = (no, n) => plan(no)?.lines.find((l) => l.n === n)?.progress === "已生成";
  var count = (p) => p.lines.filter((l) => linked(p.no, l.n)).length;
  function collapse() {
    document.body.classList.toggle("slim");
  }
  function go(p, f = {}, options2 = {}) {
    if ($("dlg").open) $("dlg").close();
    ui.page = p;
    ui.section = options2.section || 0;
    ui.byLine = !!options2.byLine;
    ui.dates = options2.dates || { key: "", from: "", to: "" };
    history.replaceState(null, "", ["#home", "#plans", "#ledger"][p]);
    ui.filters = f;
    ui.q = "";
    ui.idx = 1;
    ui.selected.clear();
    ui.expanded = !!(f.buyer || f.category || f.no || f.vendor || f.pay || f.bill || f.arr);
    if (innerWidth <= 1060) document.body.classList.remove("slim");
    render();
    scrollTo(0, 0);
  }
  async function refreshAfterAssistant() {
    try {
      if (await sync({ background: true })) render();
    } catch (e) {
      toast("未能更新采购数据，请点击“刷新数据”重试。");
    }
  }
  function render() {
    const today2 = ui.state.today;
    $("side").innerHTML = `<div class="brand"><svg width="36" height="36" viewBox="0 0 40 40"><path d="M11 3h27l-6 9H14l-3 4H2z" fill="#82ccff"/><path d="M2 16h28l7 8H9z" fill="#4787ff"/><path d="M37 24l-9 13H1l6-9h18l3-4" fill="#3372ff"/></svg><span>森远采购</span></div><span class="group">工作空间</span><nav>${menu.map((t, i) => `<button class="${ui.page === i ? "on" : ""}" title="${t}" onclick="go(${i})">${icon(mi[i], 19)}<span>${t}</span>${i === 3 ? "<em>待开放</em>" : ""}</button>`).join("")}</nav><svg class="sky" viewBox="0 0 210 160" fill="none" stroke="#46658d" stroke-width=".8"><path d="M-3 66l52-30 46 26 25-14 97 56M-6 84l55-31 42 24 29-17 94 53M49 53v55M120 60v36M0 136l49-28 62 35M-2 156l67-39M16 161l61-35M6 102l30-18v12L6 114zM6 105l30-18M15 97v11m10-17v11M56 67l27 15v19L56 86zM65 72v19m9-14v19M56 76l27 15M-10 70l59-34v-8L0 55M120 48v-7l93 54M152 60V20l15 8v41M152 20l8-4 15 8v49m-8-45 8-4M183 79V37l14 7v43M183 37l7-4 14 7v52m-7-48 7-4" opacity=".62"/><path fill="#1b3457" d="M91 100l37-21 47 26-36 22zM91 100v24l48 27v-24zM139 127l36-22v24l-36 22z"/><path d="M99 106v20m8-16v20m8-15v20m8-15v19m8-14v19m14-15 24-14v14l-24 14zM104 93l47 27m-35-34 47 27M56 151l36-21m71 18 48-28"/></svg><div class="foot">${btn("<span>退出登录</span>", "logout()", "ArrowLeft")}</div>`;
    $("bar").innerHTML = `<div class="flex">${btn('<span class="sy-sr-only">展开或收起导航</span>', "collapse()", "PanelLeft", "bare")}<span class="sep hide"></span><b>${menu[ui.page]}</b></div><div class="flex"><span id="statusSave"></span><span class="flex muted date">${icon("CalendarDays", 15)} ${today2.replace("-", "年").replace("-", "月")}日　星期${"日一二三四五六"[new Date(today2).getUTCDay()]}</span><span class="sep hide"></span>${btn("刷新数据", "refresh()", "RefreshCw", "bare")}<span class="sep"></span><span class="avatar">${esc(ui.state.user.slice(0, 1))}</span><b class="hide">${esc(ui.state.user)}</b></div>`;
    renderWeKnora(refreshAfterAssistant);
    if (ui.page === 0) return dashboard($("view"));
    $("view").innerHTML = listPage();
    drawList();
  }
  var fresh = (r) => placed(r) && r.ordered === ui.state.today;
  var rules2 = { 今日下单: fresh, ...rules };
  function listPage() {
    let pl = ui.page === 1, a = ui.state.rows;
    return `<div class="title"><div class="flex"><h1>${pl ? "采购计划" : "采购台账"}</h1>${pl ? tag(ui.state.plans.length + " 份", "b") : ""}</div><div class="actions">${pl ? btn("导出明细", "exportPlanLines()", "Download") + btn("手动新增", "newPlan()", "Plus") + btn("导入计划", "upload()", "Upload", "blue") : btn("导出表格", "exportRows()", "Download") + (btn("新增记录", "edit()", "Plus") + btn("根据计划生成台账", "generate()", "FilePlus2", "blue"))}</div></div>
<section class="panel${pl ? "" : " sy-ledger-panel"}">${pl ? '<div class="tools">' + planViews() + groupFilters(ui.filters) + searchBox("搜索计划编号、品名或产品编码") + filter("type", "全部进度", ["未生成", "部分生成", "已生成", "未全部生成"]) + link("重置", "go(page)") + "</div>" + dateTools() : phaseTabs() + ledgerFilters(a)}
${pl ? "" : `<div class="tools sy-bulk"><span class="small" id="selected"></span>${btn("批量修改", "batch()", "SquarePen")}${btn("关联合同", "batch(true)", "Paperclip")}<button type="button" id="bulk-all" hidden onclick="toggleFilteredReview()"></button><button type="button" class="blue" id="bulk-review" disabled onclick="archiveSelected()">批量审核归档</button><span id="sy-datecount" role="status"></span></div>`}
${!pl && ui.section === 2 ? '<div id="pending-hint" class="notice"></div>' : ""}<div id="list"></div></section>`;
  }
  async function openReview() {
    const p = new URLSearchParams(location.search), action = p.get("syTask");
    if (!action) return;
    const no = p.get("no"), nums = (p.get("lines") || "").split(",").filter((x) => /^[0-9]+$/.test(x));
    history.replaceState(null, "", location.pathname + location.hash);
    if (action === "import") {
      go(1);
      await uploadPlan();
      return;
    }
    if (action === "generate") {
      go(2);
      if (no) {
        const plan2 = ui.state.plans.find((x) => x.no === no);
        if (!plan2 || nums.some((n) => !plan2.lines.some((l) => String(l.n) === n)))
          return toast("计划或行号已变更，请重新选择。");
      }
      await pickPlans({ nos: no ? [no] : null, numbers: nums.length ? nums : null });
    }
    if (action === "edit") {
      go(2);
      const row = ui.state.rows.find((x) => x.ledger === p.get("ledger"));
      if (row) edit(row.id);
      else toast("台账不存在或不可见。");
    }
  }
  async function boot() {
    $("view").innerHTML = '<div class="empty">正在加载采购数据…</div>';
    try {
      await sync();
      render();
      await openReview();
    } catch (e) {
      $("view").innerHTML = '<div class="empty">' + esc(e.message) + btn("重新加载", "location.reload()") + btn("重新登录", "logout()") + "</div>";
    }
  }

  // frontend/components/controls.js
  var $ = (id) => document.getElementById(id);
  var esc = (x) => String(x ?? "").replace(
    /[&<>"']/g,
    (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]
  );
  var attr = (x) => esc(JSON.stringify(x));
  var icon = (i, s = 17) => '<svg class="i" width="' + s + '" height="' + s + '" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.85" stroke-linejoin="round" stroke-linecap="round" aria-hidden="true">' + icons[i] + "</svg>";
  var btn = (t, a, i = "", cl = "", dis = false) => `<button type="button" class="${cl}" onclick="${a}" ${dis ? "disabled" : ""}>${i ? icon(i, 16) : ""}${t}</button>`;
  var link = (t, a) => btn(t, a, "", "link");
  var tag = (t, c = "") => `<span class="tag ${c}">${esc(t)}</span>`;
  var opt = (arr, v = "") => arr.map((x) => `<option ${String(x) == String(v) ? "selected" : ""} value="${esc(x)}">${esc(x)}</option>`).join("");
  var uniq = (a) => [...new Set(a.filter(Boolean))];
  var pad = (v) => ("0" + v).slice(-2);
  var day2 = (n = 0) => {
    let d = /* @__PURE__ */ new Date();
    d.setDate(d.getDate() + n);
    return [d.getFullYear(), pad(d.getMonth() + 1), pad(d.getDate())].join("-");
  };
  var today = day2();
  var cats = ["管路接头", "油缸类", "泵类", "阀类", "其他"];
  var cat = (n) => cats[/接头|三通|法兰|套筒|丝头/.test(n) ? 0 : /缸/.test(n) ? 1 : /泵/.test(n) ? 2 : /阀/.test(n) ? 3 : 4];
  var stages = {
    order: ["待确认", "未下单", "部分下单", "已下单", "已取消"],
    arr: ["待确认", "未到货", "部分到货", "已到货"],
    pay: ["待确认", "未付款", "部分付款", "已付款"],
    bill: ["待确认", "未结", "部分已结", "已结"]
  };
  var labels = {
    generatedDay: "台账生成日期",
    importDay: "历史导入日期",
    method: "归档方式",
    basis: "归档依据",
    prior: "归档前状态",
    unknown: "待确认项",
    cause: "待确认原因分类",
    explain: "待确认原因",
    phase: "台账状态",
    source: "数据来源",
    sheet: "来源表",
    line: "原表行",
    path: "原合同路径",
    approver: "归档操作人",
    approved: "归档时间",
    ledger: "台账编号",
    name: "品名",
    spec: "规格／材质",
    date: "计划日期",
    code: "产品编码",
    n: "序号",
    qty: "需求数量",
    due: "计划供货时间",
    src: "出处",
    no: "计划编号",
    amount: "采购数量",
    price: "单价",
    vendor: "供应商",
    eta: "预计供货时间",
    contract: "合同号",
    oa: "原表 0A",
    order: "下单情况",
    arr: "到货情况",
    pay: "付款情况",
    bill: "发票情况",
    note: "计划备注",
    memo: "补充说明",
    file: "合同附件",
    category: "物料类别",
    purchaseCategory: "采购类别",
    buyerName: "采购负责人",
    ordered: "下单日期",
    received: "到货登记日期",
    batch: "下单批次"
  };
  function toast(t) {
    clearTimeout(ui.timer);
    $("toast").textContent = t;
    $("toast").hidden = false;
    ui.timer = setTimeout(() => $("toast").hidden = true, 3e3);
  }
  function modal(title, body, ok = "", fn = null, cl = "", extra = "") {
    let d = $("dlg");
    d.className = cl;
    d.innerHTML = `<form><header class="between"><h2>${title}</h2>${btn("", "dlg.close()", "X", "bare")}</header><div class="body stack" style="display:block"><div class="stack">${body}</div></div><footer class="flex actions"><span class="error" id="error"></span>${extra}${btn(ok ? "取消" : "关闭", "dlg.close()")}${ok ? '<button class="blue" type="submit">' + ok + "</button>" : ""}</footer></form>`;
    d.querySelector("form").onsubmit = async (e) => {
      e.preventDefault();
      if (!fn) return;
      let b = e.submitter;
      if (b) b.disabled = true;
      try {
        await fn(Object.fromEntries(new FormData(e.target)), e.target);
      } catch (err) {
        error(err.message);
      } finally {
        if (b) b.disabled = false;
      }
    };
    if (!d.open) d.showModal();
    d.querySelector(".body").scrollTop = 0;
  }
  function error(t) {
    $("error").textContent = t;
  }
  function grid(head, rows, cl = "") {
    return `<div class="sc ${cl}"><table><thead><tr>${head.map((x) => "<th>" + x + "</th>").join("")}</tr></thead><tbody>${rows.join("")}</tbody></table>${rows.length ? "" : '<div class="empty">暂无符合条件的记录</div>'}</div>`;
  }
  function riskLabel(r) {
    let d = r.dueDays;
    return risk(r) ? tag(d < 0 ? "逾期 " + -d + " 天" : d === 0 ? "今日到期" : d + " 天后到期", d < 0 ? "r" : "y") : "";
  }
  function status(s) {
    return tag(
      s || "待确认",
      /^已(到货|付|下单|结)|^发票已结/.test(s) ? "g" : /部分/.test(s) ? "b" : /^未/.test(s) ? "y" : ""
    );
  }
  function field(k, v = "", type = "text", extra = "", label = labels[k], required = false) {
    return `<label class="field">${esc(label)}${required ? " *" : ""}<input name="${k}" type="${type}" value="${esc(v)}" ${extra} ${required ? "required" : ""}></label>`;
  }
  function selectF(k, arr, v, blank = false) {
    return `<label class="field">${labels[k]}<select name="${k}">${blank ? '<option value="">保持原值</option>' : ""}${opt(arr, v)}</select></label>`;
  }

  // frontend/forms/assignment.js
  var groups = () => ui.state.procurementGroups;
  var userList = () => Object.entries(ui.state.purchasers);
  var options = (pairs, selected) => pairs.map(
    ([id, name]) => `<option value="${esc(id)}" ${id === selected ? "selected" : ""}>${esc(name)}</option>`
  ).join("");
  function groupFilters(filters, dashboard2 = false, only = "") {
    const cats2 = new Set(groups().map((r) => r.name)), buyers = new Map(userList());
    for (const item of [...ui.state.plans, ...ui.state.rows]) {
      if (item.purchaseCategory) cats2.add(item.purchaseCategory);
      if (item.buyer) buyers.set(item.buyer, item.buyerName);
    }
    function select(k, label, empty2, entries) {
      if (only && only !== k) return "";
      const bind = dashboard2 ? `data-scope="${k}"` : `onchange="filters.${k}=this.value;refine()"`;
      return `<select aria-label="${label}" class="sy-assignee-filter" ${bind}>${options(
        [["", label], ["*", empty2], ...entries],
        filters[k]
      )}</select>`;
    }
    return select(
      "purchaseCategory",
      "全部采购类别",
      "未分类",
      [...cats2].map((c) => [c, c])
    ) + select("buyer", "全部负责人", "待分配", [...buyers]);
  }
  function assignmentFields(row = {}, multi = false) {
    const group = row.purchaseCategory || "", buyer = row.buyer || "";
    const cats2 = groups().map((c) => [c.name, c.name]), users = userList();
    if (group && !cats2.some((c) => c[0] === group)) cats2.push([group, group + "（停用）"]);
    if (buyer && !users.some((c) => c[0] === buyer)) users.push([buyer, (row.buyerName || buyer) + "（停用）"]);
    return `<label class="field">采购类别<select name="purchaseCategory">${options(
      [["", multi ? "保持原值" : "未分类"], ...cats2],
      group
    )}</select></label>
    <label class="field">采购负责人<select name="buyer">${options(
      [["", multi ? "保持原值" : "待分配"], ...users],
      buyer
    )}</select></label>`;
  }
  function bindAssignment(root = $("dlg"), row = {}, auto = false) {
    const field2 = (k) => root.querySelector('[name="' + k + '"]');
    const group = field2("purchaseCategory"), buyer = field2("buyer");
    const src = field2("src") || root.querySelector('[data-k="src"]');
    const no = field2("no") || root.querySelector('[data-k="no"]');
    function remember() {
      row.purchaseCategory = group.value;
      row.buyer = buyer.value;
    }
    function choose() {
      buyer.value = groups().find((c) => c.name === group.value)?.default_purchaser || "";
      remember();
    }
    let manual = !auto || Object.hasOwn(row, "purchaseCategory");
    group.onchange = () => {
      manual = true;
      choose();
    };
    buyer.onchange = () => {
      manual = true;
      remember();
    };
    function suggest() {
      if (manual) return;
      const source = src?.value.trim(), prefix = no?.value.trim().toUpperCase().match(/^([A-Z0-9]+)-/)?.[1];
      const matched = groups().filter(
        (c) => source && [c.source_label, c.name].includes(source) || prefix && prefix === c.plan_prefix
      );
      group.value = matched.length === 1 ? matched[0].name : "";
      choose();
    }
    src?.addEventListener("input", suggest);
    no?.addEventListener("input", suggest);
    suggest();
  }
  function assignmentText(d) {
    return esc(d.purchaseCategory || "未分类") + " · " + esc(ui.state.purchasers[d.buyer] || d.buyerName || "待分配");
  }
  function planOwner(p) {
    return '<div class="between"><span>采购分工　' + assignmentText(p) + "</span>" + link("调整分工", "assignPlan(" + attr(p.no) + ")") + "</div>";
  }
  function assignPlan(no) {
    const p = ui.state.plans.find((plan2) => plan2.no === no);
    const rows = ui.state.rows.filter((row) => row.no === no && ["进行中", "待确认"].includes(row.phase));
    const data = { ...p };
    modal(
      "调整采购分工 · " + esc(p.no),
      '<div class="grid">' + assignmentFields(p) + "</div><p>新生成的台账将沿用这份计划的分工。待审核、已归档和已取消的记录保持原样。</p>" + (rows.length ? `<label class="notice"><input type="checkbox" name="related"> 同时更新关联的 ${rows.length} 条进行中或待确认台账（覆盖现有分工）</label>` : ""),
      "保存分工",
      async (form) => {
        const payload = { no, rev: p.rev, purchaseCategory: form.purchaseCategory, buyer: form.buyer };
        if (form.related) payload.related = Object.fromEntries(rows.map((r) => [r.ledger, r.rev]));
        const n = await send("assign_plan", payload);
        $("dlg").close();
        render();
        toast("已保存计划分工" + (n ? "，同步更新 " + n + " 条台账" : ""));
      }
    );
    bindAssignment($("dlg"), data);
  }

  // frontend/main.js
  Object.assign(window, {
    render,
    assignPlan,
    go,
    logout,
    collapse,
    refresh,
    exportPlanLines,
    newPlan,
    upload,
    exportRows,
    edit,
    generate,
    batch,
    toggleFilteredReview,
    archiveSelected,
    findEntry,
    refine,
    datePreset,
    planView,
    downloadExt,
    findExt,
    tick,
    tickAll,
    detail,
    preview,
    quick,
    reviewView,
    move,
    drawList,
    tally,
    editLine,
    resolvePlan,
    downloadPlan,
    addLine,
    dlContract,
    auditView,
    switchTab
  });
  for (const k of [
    "page",
    "q",
    "filters",
    "idx",
    "selected",
    "range",
    "riskTab",
    "catMode",
    "expanded",
    "byLine",
    "dates",
    "slice",
    "previewIndex",
    "section"
  ])
    Object.defineProperty(window, k, {
      configurable: true,
      get: () => ui[k],
      set: (v) => {
        ui[k] = v;
      }
    });
  boot();
})();
