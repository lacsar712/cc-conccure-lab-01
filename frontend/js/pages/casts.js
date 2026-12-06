/* 混凝土试块养护台 · 试块浇筑 */
(function () {
  const api = "/api/casts";
  const title = "试块浇筑";
  async function refresh() {
    const rows = await CU.get(api);
    CU.renderTable(document.getElementById("data-table"), rows.items || [], ["id", "status", "note"]);
    const sum = await CU.get(api + "/summary");
    document.getElementById("summary-box").textContent = JSON.stringify(sum, null, 2);
  }
  function bind() {
    CU.wireChrome();
    document.getElementById("btn-refresh").onclick = () => refresh().catch((e) => CU.flash(e, true));
    document.getElementById("action-form").onsubmit = async (e) => {
      e.preventDefault();
      try {
        const fd = new FormData(e.target);
        const body = {};
        fd.forEach((v, k) => { body[k] = v; });
        await CU.post(api, body);
        CU.flash(title + "已写入", false);
        e.target.reset();
        await refresh();
      } catch (ex) { CU.flash(ex, true); }
    };
    document.getElementById("collect-form").onsubmit = async (e) => {
      e.preventDefault();
      try {
        const fd = new FormData(e.target);
        const blocks = fd.getAll("blocks");
        const cast_no = String(fd.get("cast_no") || "").trim();
        await CU.post(api + "/collect", { cast_no, blocks });
        CU.flash("收浆已升正：A/B/C 三行明细同事务落账", false);
        await refresh();
      } catch (ex) { CU.flash(ex, true); }
    };
    document.getElementById("btn-detail").onclick = async () => {
      try {
        const id = document.getElementById("detail-id").value.trim();
        const out = await CU.get(api + "/detail?id=" + encodeURIComponent(id));
        document.getElementById("detail-out").textContent = JSON.stringify(out.item, null, 2);
      } catch (ex) { CU.flash(ex, true); }
    };
    document.getElementById("btn-cross").onclick = async () => {
      try {
        const ref = document.getElementById("cross-ref").value.trim();
        const out = await CU.get("/api/gate/snapshot?ref=" + encodeURIComponent(ref));
        document.getElementById("cross-out").textContent = JSON.stringify(out, null, 2);
        CU.renderReadiness(document.getElementById("readiness-box"), out.readiness);
      } catch (ex) { CU.flash(ex, true); }
    };
  }
  function start() {
    bind();
    setTimeout(async () => {
      try { await CU.boot(title); await refresh(); }
      catch (e) { CU.flash(e, true); }
    }, 50);
  }
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", start);
  else start();
})();
