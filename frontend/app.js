// "Remember me" on the login page decides where the session token is
// stored: checked -> localStorage (survives closing the browser),
// unchecked -> sessionStorage (cleared when the tab closes). These
// helpers check both so it works either way. Matching copies live in
// login.js, since that page can't import from here.
function getAuthToken() { return localStorage.getItem("authToken") || sessionStorage.getItem("authToken"); }
function getAuthUsername() { return localStorage.getItem("authUsername") || sessionStorage.getItem("authUsername"); }
function getAuthRole() { return localStorage.getItem("authRole") || sessionStorage.getItem("authRole"); }
function clearAuthSession() {
  localStorage.removeItem("authToken"); localStorage.removeItem("authUsername"); localStorage.removeItem("authRole");
  sessionStorage.removeItem("authToken"); sessionStorage.removeItem("authUsername"); sessionStorage.removeItem("authRole");
}

// Redirect to the login page immediately if there's no session token.
// This runs before anything else so there's no flash of dashboard content.
if (!getAuthToken()) {
  window.location.href = "login.html";
}

const API_BASE_URL =
    window.location.hostname === "localhost" ||
    window.location.hostname === "127.0.0.1"
        ? "http://127.0.0.1:8000"
        : "https://student-attendance-api-br93.onrender.com";
let charts = {};
let allForecasts = [];
let studentIds = [];

const $ = (id) => document.getElementById(id);

function initPasswordToggles(scope = document) {
  scope.querySelectorAll(".toggle-password").forEach((btn) => {
    if (btn.dataset.wired) return;
    btn.dataset.wired = "1";
    btn.addEventListener("click", () => {
      const input = document.getElementById(btn.dataset.target);
      if (!input) return;
      const showing = input.type === "text";
      input.type = showing ? "password" : "text";
      btn.classList.toggle("is-visible", !showing);
      btn.setAttribute("aria-label", showing ? "Show password" : "Hide password");
    });
  });
}
const pageTitles = {
  dashboard: "Overview Dashboard",
  students: "All Students",
  details: "Student Details",
  model: "Model Performance",
  data: "Data",
  account: "Account"
};

function showLoading(show) { $("loading").classList.toggle("hidden", !show); }
function toast(message) { const el = $("toast"); el.textContent = message; el.classList.remove("hidden"); setTimeout(() => el.classList.add("hidden"), 2800); }
function pct(v) { return `${(Number(v) * 100).toFixed(1)}%`; }
function riskClass(risk) { return risk === "High Risk" ? "red" : risk === "At Risk" ? "amber" : "green"; }
function riskBadge(risk) { return `<span class="badge ${riskClass(risk)}">${risk}</span>`; }
function escapeHtml(v) { return String(v ?? "").replace(/[&<>'"]/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;","'":"&#39;",'"':"&quot;"}[c])); }
function destroyChart(name) { if (charts[name]) { charts[name].destroy(); delete charts[name]; } }

async function api(path, options = {}) {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), options.timeout || 15000);
  try {
    const token = getAuthToken();
    const headers = { ...(options.headers || {}) };
    if (token) headers["Authorization"] = `Bearer ${token}`;
    let res;
    try {
      res = await fetch(`${API_BASE_URL}${path}`, { ...options, headers, signal: controller.signal });
    } catch (networkErr) {
      if (networkErr.name === "AbortError") throw networkErr;
      // fetch() itself throws "Failed to fetch" / TypeError when it can't even
      // reach the server (backend not started, wrong port, CORS block, etc).
      // Surface something actionable instead of the raw browser message.
      throw new Error(
        `Can't reach the backend at ${API_BASE_URL}. Make sure it's running ` +
        `(uvicorn backend.main:app --reload --port 8000) and that no firewall ` +
        `or ad-blocker is blocking localhost requests.`
      );
    }
    const text = await res.text();
    let data = {};
    try { data = text ? JSON.parse(text) : {}; } catch { data = { detail: text }; }
    if (res.status === 401) { logout(); throw new Error("Session expired — please log in again."); }
    if (!res.ok) throw new Error(data.detail || `Backend returned HTTP ${res.status}`);
    return data;
  } catch (err) {
    if (err.name === "AbortError") throw new Error("The backend request timed out.");
    throw err;
  } finally { clearTimeout(timer); }
}

function logout() {
  clearAuthSession();
  window.location.href = "login.html";
}

async function checkHealth() {
  try {
    await api("/health", { timeout: 4000 });
    $("healthDot").className = "dot green";
    $("healthText").textContent = "Backend connected";
  } catch {
    $("healthDot").className = "dot red";
    $("healthText").textContent = "Backend unavailable";
  }
}

function setPage(page) {
  document.querySelectorAll(".page").forEach(p => p.classList.remove("active"));
  document.querySelectorAll(".nav-item").forEach(b => b.classList.remove("active"));
  $(`page-${page}`).classList.add("active");
  document.querySelector(`.nav-item[data-page="${page}"]`).classList.add("active");
  $("pageTitle").textContent = pageTitles[page];
  if (page === "dashboard") loadDashboard();
  if (page === "students") loadStudents();
  if (page === "details") loadDetails();
  if (page === "model") loadModel();
  if (page === "data") loadData();
  if (page === "account") loadAccount();
}

document.querySelectorAll(".nav-item").forEach(btn => btn.addEventListener("click", () => setPage(btn.dataset.page)));

function initAccount() {
  const username = getAuthUsername() || "—";
  const role = getAuthRole() || "";
  $("accountUsername").textContent = username;
  $("accountRole").textContent = role;
  $("logoutBtn").addEventListener("click", logout);
  loadCurrentUserAssignment();

  // Only admins can upload/replace the dataset — hide that page for faculty.
  // (The backend enforces this independently on /data/upload; this just
  // keeps the nav from offering a page faculty accounts can't use.)
  if (role !== "admin") {
    const dataNavItem = document.querySelector('.nav-item[data-page="data"]');
    if (dataNavItem) dataNavItem.style.display = "none";
  }
}

async function loadCurrentUserAssignment() {
  const el = $("accountAssignment");
  if (!el) return;
  try {
    const user = await api("/auth/me");
    if (user.role === "admin") el.textContent = "All Departments";
    else if (user.student_start != null) el.textContent = `${user.department} · Students ${user.student_start}-${user.student_end}`;
  } catch (_) {}
}

async function loadDashboard() {
  showLoading(true);
  try {
    const ov = await api("/overview");
    $("page-dashboard").innerHTML = `
      <div class="grid grid-4">
        <div class="card metric"><div class="label">Total Students</div><div class="value">${ov.n_students}</div><div class="sub">Students with valid forecasts</div></div>
        <div class="card metric"><div class="label">Historical Average</div><div class="value">${Number(ov.avg_historical_attendance_pct).toFixed(1)}%</div><div class="sub">Average across Months 1–5</div></div>
        <div class="card metric"><div class="label">Predicted Month 6</div><div class="value">${Number(ov.avg_predicted_month_6_pct).toFixed(1)}%</div><div class="sub">Forecasted cohort average</div></div>
        <div class="card metric"><div class="label">Forecast Change</div><div class="value">${(ov.avg_predicted_month_6_pct - ov.avg_historical_attendance_pct >= 0 ? "+" : "")}${(ov.avg_predicted_month_6_pct - ov.avg_historical_attendance_pct).toFixed(1)} pts</div><div class="sub">Predicted vs historical average</div></div>
      </div>
      <div class="grid grid-2" style="margin-top:16px">
        <div class="card"><div class="section-head"><div><h2>Risk Distribution</h2><p>Students grouped by predicted Month 6 attendance.</p></div></div><div class="chart-wrap"><canvas id="riskChart"></canvas></div></div>
        <div class="card"><div class="section-head"><div><h2>Risk Summary</h2><p>Use these counts to prioritize faculty attention.</p></div></div>
          <div class="grid" style="gap:12px;margin-top:18px">
            <div class="metric"><div class="label"><span class="dot red"></span>High Risk</div><div class="value">${ov.high_risk_count}</div></div>
            <div class="metric"><div class="label"><span class="dot amber"></span>At Risk</div><div class="value">${ov.at_risk_count}</div></div>
            <div class="metric"><div class="label"><span class="dot green"></span>On Track</div><div class="value">${ov.on_track_count}</div></div>
          </div>
        </div>
      </div>`;
    destroyChart("risk");
    charts.risk = new Chart($("riskChart"), { type: "bar", data: { labels: ["On Track", "At Risk", "High Risk"], datasets: [{ data: [ov.on_track_count, ov.at_risk_count, ov.high_risk_count], backgroundColor: ["#2aa66b", "#e2a21a", "#c83b3b"], borderRadius: 7, maxBarThickness: 70 }] }, options: { responsive: true, maintainAspectRatio: false, plugins: { legend: { display: false } }, scales: { y: { beginAtZero: true, ticks: { precision: 0 } } } } });
    $("lastUpdated").textContent = `Updated ${new Date().toLocaleTimeString([], {hour:"2-digit", minute:"2-digit"})}`;
  } catch (e) { $("page-dashboard").innerHTML = `<div class="error-box">${escapeHtml(e.message)}</div>`; }
  finally { showLoading(false); }
}

async function loadStudents() {
  showLoading(true);
  try {
    const data = await api("/forecast"); allForecasts = data.forecasts || [];
    renderStudentTable(allForecasts);
  } catch (e) { $("page-students").innerHTML = `<div class="error-box">${escapeHtml(e.message)}</div>`; }
  finally { showLoading(false); }
}

function renderStudentTable(data) {
  const rows = data.map(r => `<tr>
    <td><span class="student-link" data-student="${escapeHtml(r.student_id)}">${escapeHtml(r.student_id)}</span></td>
    <td><strong>${escapeHtml(r.department || "Unknown")}</strong></td>
        <td>${pct(r.month_1_attendance)}</td><td>${pct(r.month_2_attendance)}</td><td>${pct(r.month_3_attendance)}</td><td>${pct(r.month_4_attendance)}</td><td>${pct(r.month_5_attendance)}</td>
    <td><strong>${pct(r.predicted_month_6_attendance)}</strong></td><td>${riskBadge(r.risk_level)}</td>
  </tr>`).join("");
  $("page-students").innerHTML = `
    <div class="card">
      <div class="section-head"><div><h2>All Students</h2><p>Five-month attendance history and Month 6 forecast.</p></div><button class="btn btn-secondary" id="downloadCsv">Download CSV</button></div>
      <div class="toolbar"><input id="studentSearch" placeholder="Search student ID..." /><select id="riskFilter"><option value="All">All risk levels</option><option>High Risk</option><option>At Risk</option><option>On Track</option></select><select id="sortBy"><option value="student_id">Student ID</option><option value="predicted_month_6_attendance">Predicted Month 6</option><option value="overall_attendance">Historical Average</option><option value="risk_level">Risk Level</option></select><select id="sortDir"><option value="asc">Ascending</option><option value="desc">Descending</option></select></div>
      <div class="table-wrap"><table class="table"><thead><tr><th>Student ID</th><th>Department</th><th>M1</th><th>M2</th><th>M3</th><th>M4</th><th>M5</th><th>Predicted M6</th><th>Risk</th></tr></thead><tbody id="studentRows">${rows}</tbody></table></div>
      <div id="studentCount" class="muted" style="font-size:12px;margin-top:10px">Showing ${data.length} students</div>
    </div>`;
  const filter = () => {
    let view = [...allForecasts]; const q = $("studentSearch").value.trim().toLowerCase(); const risk = $("riskFilter").value; const sort = $("sortBy").value; const dir = $("sortDir").value === "asc" ? 1 : -1;
    if (q) view = view.filter(r => r.student_id.toLowerCase().includes(q)); if (risk !== "All") view = view.filter(r => r.risk_level === risk);
    view.sort((a,b) => { const av = a[sort], bv = b[sort]; return (av < bv ? -1 : av > bv ? 1 : 0) * dir; });
    $("studentRows").innerHTML = view.map(r => `<tr><td><span class="student-link" data-student="${escapeHtml(r.student_id)}">${escapeHtml(r.student_id)}</span></td><td><strong>${escapeHtml(r.department || "Unknown")}</strong></td><td>${pct(r.month_1_attendance)}</td><td>${pct(r.month_2_attendance)}</td><td>${pct(r.month_3_attendance)}</td><td>${pct(r.month_4_attendance)}</td><td>${pct(r.month_5_attendance)}</td><td><strong>${pct(r.predicted_month_6_attendance)}</strong></td><td>${riskBadge(r.risk_level)}</td></tr>`).join("") || `<tr><td colspan="9" class="empty">No students match the current filters.</td></tr>`;
    $("studentCount").textContent = `Showing ${view.length} of ${allForecasts.length} students`;
    bindStudentLinks();
  };
  ["studentSearch","riskFilter","sortBy","sortDir"].forEach(id => $(id).addEventListener("input", filter));
  $("downloadCsv").addEventListener("click", () => downloadCSV(allForecasts, "attendance_forecast.csv"));
  bindStudentLinks();
}

function bindStudentLinks() { document.querySelectorAll(".student-link").forEach(el => el.addEventListener("click", () => { setPage("details"); loadDetails(el.dataset.student); })); }
function downloadCSV(rows, filename) { if (!rows.length) return toast("No data to download."); const cols = Object.keys(rows[0]); const csv = [cols.join(","), ...rows.map(r => cols.map(c => JSON.stringify(r[c] ?? "")).join(","))].join("\n"); const blob = new Blob([csv], {type:"text/csv;charset=utf-8"}); const a = document.createElement("a"); a.href = URL.createObjectURL(blob); a.download = filename; a.click(); URL.revokeObjectURL(a.href); }

async function loadDetails(preselected = "") {
  showLoading(true);
  try {
    if (!studentIds.length) studentIds = (await api("/students")).student_ids || [];
    const sid = preselected || studentIds[0];
    const f = await api(`/forecast/${encodeURIComponent(sid)}`);
    renderDetails(f);
  } catch (e) { $("page-details").innerHTML = `<div class="error-box">${escapeHtml(e.message)}</div>`; }
  finally { showLoading(false); }
}

function renderDetails(f) {
  const options = studentIds.map(id => `<option value="${escapeHtml(id)}" ${id === f.student_id ? "selected" : ""}>${escapeHtml(id)}</option>`).join("");
  const trendWord = f.attendance_trend > .01 ? "Improving" : f.attendance_trend < -.01 ? "Declining" : "Stable";
  $("page-details").innerHTML = `
    <div class="card"><div class="section-head"><div><h2>Student Details</h2><p>Historical attendance pattern and forecast for the selected student.</p></div><select id="studentSelect" class="select-control">${options}</select></div>
      <div class="detail-hero"><div><div class="student-id">${escapeHtml(f.student_id)}</div></div><div class="risk-big"><div class="num">${pct(f.predicted_month_6_attendance)}</div>${riskBadge(f.risk_level)}<div class="muted" style="margin-top:5px">Predicted Month 6</div></div></div>
    </div>
    <div class="grid grid-3" style="margin-top:16px"><div class="card metric"><div class="label">Historical Average</div><div class="value">${pct(f.overall_attendance)}</div></div><div class="card metric"><div class="label">Recent Average</div><div class="value">${pct(f.recent_attendance)}</div></div><div class="card metric"><div class="label">Trend</div><div class="value" style="font-size:22px">${trendWord}</div></div></div>
    <div class="grid grid-2" style="margin-top:16px"><div class="card"><div class="section-head"><div><h2>Attendance Trend</h2><p>Month 6 is the model forecast.</p></div></div><div class="chart-wrap"><canvas id="studentChart"></canvas></div></div>
      <div class="card"><div class="section-head"><div><h2>Prediction Factors</h2><p>Values returned by the existing backend feature engineering.</p></div></div><div class="kv"><div><small>Recent attendance</small><strong>${pct(f.recent_attendance)}</strong></div><div><small>Overall trend</small><strong>${f.attendance_trend >= 0 ? "+" : ""}${Number(f.attendance_trend).toFixed(4)} / month</strong></div><div><small>Volatility</small><strong>${Number(f.attendance_volatility).toFixed(3)}</strong></div><div><small>Total absences</small><strong>${f.absence_count} days</strong></div><div><small>Longest absence streak</small><strong>${f.absence_streak} days</strong></div><div><small>Predicted risk</small><strong>${riskBadge(f.risk_level)}</strong></div></div></div></div>
    <div style="margin-top:16px" class="${f.risk_level === "On Track" ? "card" : "card"}"><strong>${f.risk_level === "On Track" ? "On Track" : "Attention Recommended"}</strong><p class="muted" style="margin-bottom:0">${f.risk_level === "On Track" ? `${escapeHtml(f.student_id)} is predicted to remain above the 75% attendance threshold in Month 6.` : `${escapeHtml(f.student_id)} is predicted to fall below the 75% attendance threshold in Month 6. Academic staff can review the student's attendance history and follow up as appropriate.`}</p></div>`;
  $("studentSelect").addEventListener("change", e => loadDetails(e.target.value));
  destroyChart("student");
  charts.student = new Chart($("studentChart"), { type:"line", data:{ labels:["Month 1","Month 2","Month 3","Month 4","Month 5","Month 6 (Predicted)"], datasets:[{ label:"Attendance", data:[f.month_1_attendance,f.month_2_attendance,f.month_3_attendance,f.month_4_attendance,f.month_5_attendance,f.predicted_month_6_attendance].map(x=>x*100), borderColor:"#315efb", backgroundColor:"rgba(49,94,251,.08)", fill:true, tension:.28, pointRadius:5, pointBackgroundColor:["#315efb","#315efb","#315efb","#315efb","#315efb", "#c83b3b"] }]}, options:{responsive:true,maintainAspectRatio:false,scales:{y:{min:0,max:100,ticks:{callback:v=>v+"%"}}},plugins:{legend:{display:false}}} });
}

async function loadModel() {
  showLoading(true);
  try {
    const r = await api("/model-info");
    const m = r.test_set_metrics, cv = r.cross_validation;
    const imp = Object.entries(r.feature_importances).sort((a,b)=>a[1]-b[1]);
    const pva = r.predicted_vs_actual_sample || [];
    $("page-model").innerHTML = `
      <div class="card"><div class="section-head"><div><h2>Model Information</h2><p>${escapeHtml(r.task)}</p></div><span class="badge green">${escapeHtml(r.model)}</span></div><div class="kv"><div><small>Train/test strategy</small><strong>${escapeHtml(r.split_strategy)}</strong></div><div><small>Training students</small><strong>${r.n_train_samples}</strong></div><div><small>Test students</small><strong>${r.n_test_samples}</strong></div><div><small>Students skipped</small><strong>${r.n_students_skipped}</strong></div></div></div>
      <div class="grid grid-4" style="margin-top:16px"><div class="card metric"><div class="label">MAE</div><div class="value">${(m.mae*100).toFixed(2)} pts</div><div class="sub">Mean absolute error</div></div><div class="card metric"><div class="label">RMSE</div><div class="value">${(m.rmse*100).toFixed(2)} pts</div><div class="sub">Penalizes larger errors</div></div><div class="card metric"><div class="label">R² Score</div><div class="value">${Number(m.r2).toFixed(3)}</div><div class="sub">Variance explained</div></div><div class="card metric"><div class="label">Risk Agreement</div><div class="value">${(m.at_risk_flag_agreement*100).toFixed(1)}%</div><div class="sub">Predicted vs actual category</div></div></div>
      <div class="card" style="margin-top:16px"><div class="section-head"><div><h2>5-Fold Cross-Validation</h2><p>${escapeHtml(cv.method)}</p></div></div><div class="grid grid-2"><div class="metric"><div class="label">CV MAE</div><div class="value">${(cv.mae_mean*100).toFixed(2)} ± ${(cv.mae_std*100).toFixed(2)} pts</div></div><div class="metric"><div class="label">CV R²</div><div class="value">${Number(cv.r2_mean).toFixed(3)} ± ${Number(cv.r2_std).toFixed(3)}</div></div></div><div class="table-wrap" style="margin-top:16px"><table class="table"><thead><tr><th>Fold</th><th>MAE</th><th>R²</th></tr></thead><tbody>${cv.mae_per_fold.map((x,i)=>`<tr><td>Fold ${i+1}</td><td>${(x*100).toFixed(2)} pts</td><td>${Number(cv.r2_per_fold[i]).toFixed(3)}</td></tr>`).join("")}</tbody></table></div></div>
      <div class="grid grid-2" style="margin-top:16px"><div class="card"><div class="section-head"><div><h2>Feature Importance</h2><p>Relative importance reported by the model.</p></div></div><div class="chart-wrap tall"><canvas id="importanceChart"></canvas></div></div><div class="card"><div class="section-head"><div><h2>Predicted vs Actual</h2><p>Sample from the held-out test students.</p></div></div><div class="chart-wrap tall"><canvas id="pvaChart"></canvas></div></div></div>`;
    destroyChart("importance"); destroyChart("pva");
    charts.importance = new Chart($("importanceChart"), {type:"bar",data:{labels:imp.map(x=>x[0]),datasets:[{data:imp.map(x=>x[1]),backgroundColor:"#315efb",borderRadius:5}]},options:{indexAxis:"y",responsive:true,maintainAspectRatio:false,plugins:{legend:{display:false}}}});
    charts.pva = new Chart($("pvaChart"), {type:"scatter",data:{datasets:[{label:"Students",data:pva.map(x=>({x:x.actual_month_6*100,y:x.predicted_month_6*100})),backgroundColor:"#315efb",pointRadius:5},{type:"line",label:"Perfect prediction",data:[{x:0,y:0},{x:100,y:100}],borderColor:"#98a2b3",borderDash:[6,6],pointRadius:0}]},options:{responsive:true,maintainAspectRatio:false,scales:{x:{min:0,max:100,title:{display:true,text:"Actual Month 6 %"}},y:{min:0,max:100,title:{display:true,text:"Predicted Month 6 %"}}}}});
  } catch (e) { $("page-model").innerHTML = `<div class="error-box">${escapeHtml(e.message)}</div>`; }
  finally { showLoading(false); }
}

async function loadData() {
  showLoading(true);
  try {
    const data = await api("/forecast");
    const preview = (data.forecasts || []).slice(0, 20);
    $("page-data").innerHTML = `
      <div class="card"><div class="section-head"><div><h2>Attendance Data</h2><p>Upload a CSV to replace the backend's in-memory dataset. The existing model is not retrained.</p></div></div>
        <div class="upload-box"><strong>Upload attendance CSV</strong><input id="csvFile" type="file" accept=".csv,text/csv" /><div><button class="btn btn-primary" id="uploadBtn">Upload Dataset</button></div><div id="uploadStatus" class="muted" style="margin-top:10px"></div></div>
      </div>
      <div class="card" style="margin-top:16px"><div class="section-head"><div><h2>Current Forecast Preview</h2><p>First 20 students with valid predictions.</p></div><span class="muted">${data.count} valid forecasts</span></div><div class="table-wrap"><table class="table"><thead><tr><th>Student</th><th>M1</th><th>M2</th><th>M3</th><th>M4</th><th>M5</th><th>Predicted M6</th><th>Risk</th></tr></thead><tbody>${preview.map(r=>`<tr><td>${escapeHtml(r.student_id)}</td><td>${pct(r.month_1_attendance)}</td><td>${pct(r.month_2_attendance)}</td><td>${pct(r.month_3_attendance)}</td><td>${pct(r.month_4_attendance)}</td><td>${pct(r.month_5_attendance)}</td><td>${pct(r.predicted_month_6_attendance)}</td><td>${riskBadge(r.risk_level)}</td></tr>`).join("")}</tbody></table></div></div>`;
    $("uploadBtn").addEventListener("click", uploadData);
  } catch (e) { $("page-data").innerHTML = `<div class="error-box">${escapeHtml(e.message)}</div>`; }
  finally { showLoading(false); }
}

async function uploadData() {
  const file = $("csvFile").files[0]; if (!file) return toast("Choose a CSV file first.");
  const fd = new FormData(); fd.append("file", file); $("uploadStatus").textContent = "Uploading...";
  try { const result = await api("/data/upload", { method:"POST", body:fd, timeout:30000 }); $("uploadStatus").textContent = `Loaded ${result.rows_loaded} rows across ${result.n_students} students.`; toast("Dataset uploaded successfully."); studentIds = []; await loadData(); } catch(e) { $("uploadStatus").textContent = e.message; }
}

function pwField(id, label, extraAttrs = "") {
  return `
    <label>${label}
      <div class="password-field">
        <input type="password" id="${id}" ${extraAttrs} />
        <button type="button" class="toggle-password" data-target="${id}" aria-label="Show password">
          <svg class="icon-eye-open" viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" stroke-width="1.8"><path d="M1 12s4-7 11-7 11 7 11 7-4 7-11 7-11-7-11-7Z"/><circle cx="12" cy="12" r="3"/></svg>
          <svg class="icon-eye-closed" viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" stroke-width="1.8"><path d="M3 3l18 18M10.6 10.6a3 3 0 0 0 4.24 4.24M9.9 4.24A11 11 0 0 1 12 4c7 0 11 7 11 7a13.2 13.2 0 0 1-3.2 3.9M6.5 6.5A13.4 13.4 0 0 0 1 11s4 7 11 7c1.4 0 2.7-.24 3.9-.66"/></svg>
        </button>
      </div>
    </label>`;
}

async function loadAccount() {
  const username = getAuthUsername() || "";
  const role = getAuthRole() || "";
  const isAdmin = role === "admin";

  $("page-account").innerHTML = `
    <div class="card">
      <div class="section-head"><div><h2>Change Password</h2><p>Signed in as <strong>${escapeHtml(username)}</strong> (${escapeHtml(role)}).</p></div></div>
      <form id="changePasswordForm" class="account-form">
        ${pwField("currentPassword", "Current password", 'required autocomplete="current-password"')}
        ${pwField("newPassword", "New password", 'required minlength="6" autocomplete="new-password"')}
        ${pwField("confirmPassword", "Confirm new password", 'required minlength="6" autocomplete="new-password"')}
        <button class="btn btn-primary" type="submit">Update password</button>
        <div id="changePasswordStatus" class="muted" style="margin-top:2px"></div>
      </form>
    </div>
    ${isAdmin ? `
    <div class="card" style="margin-top:16px">
      <div class="section-head"><div><h2>Reset a User's Password</h2><p>Admin-only. Use this when someone forgets their password — no email required.</p></div></div>
      <form id="resetPasswordForm" class="account-form">
        <label>Account<select id="resetUsername"></select></label>
        ${pwField("resetNewPassword", "New password", 'required minlength="6" autocomplete="new-password"')}
        <button class="btn btn-primary" type="submit">Reset password</button>
        <div id="resetPasswordStatus" class="muted" style="margin-top:2px"></div>
      </form>
    </div>
    <div class="card" style="margin-top:16px">
      <div class="section-head"><div><h2>All Accounts</h2></div></div>
      <div class="table-wrap"><table class="table"><thead><tr><th>Faculty ID</th><th>Name</th><th>Role</th><th>Department</th><th>Student Range</th><th>Created</th><th>Action</th></tr></thead><tbody id="userListBody"></tbody></table></div>
    </div>` : ""}
  `;

  initPasswordToggles($("page-account"));

  $("changePasswordForm").addEventListener("submit", async (e) => {
    e.preventDefault();
    const currentPassword = $("currentPassword").value;
    const newPassword = $("newPassword").value;
    const confirmPassword = $("confirmPassword").value;
    const statusEl = $("changePasswordStatus");
    if (newPassword !== confirmPassword) { statusEl.textContent = "New passwords don't match."; return; }
    statusEl.textContent = "Updating...";
    try {
      await api("/auth/change-password", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ current_password: currentPassword, new_password: newPassword }) });
      statusEl.textContent = "Password updated.";
      toast("Password updated.");
      e.target.reset();
    } catch (err) { statusEl.textContent = err.message; }
  });

  if (isAdmin) {
    try {
      const { users } = await api("/auth/users");
      $("resetUsername").innerHTML = users.map(u => `<option value="${escapeHtml(u.username)}">${escapeHtml(u.username)} (${escapeHtml(u.role)})</option>`).join("");
      $("userListBody").innerHTML = users.map(u => {
        const range = u.student_start != null ? `${u.student_start}-${u.student_end}` : "All Students";
        return `<tr><td><strong>${escapeHtml(u.username)}</strong></td><td>${escapeHtml(u.full_name || u.username)}</td><td>${riskBadgeRole(u.role)}</td><td>${escapeHtml(u.department || "All")}</td><td>${escapeHtml(range)}</td><td>${escapeHtml(new Date(u.created_at).toLocaleDateString())}</td><td>${u.role === "faculty" ? `<button class="btn btn-danger delete-faculty" data-username="${escapeHtml(u.username)}">Delete</button>` : `<span class="muted">Protected</span>`}</td></tr>`;
      }).join("");
      document.querySelectorAll(".delete-faculty").forEach(btn => btn.addEventListener("click", async () => {
        const username = btn.dataset.username;
        if (!confirm(`Delete faculty account "${username}"?`)) return;
        try {
          await api(`/auth/users/${encodeURIComponent(username)}`, { method: "DELETE" });
          toast(`Faculty account ${username} deleted.`);
          await loadAccount();
        } catch (err) { toast(err.message); }
      }));
    } catch (err) { toast(err.message); }

    $("resetPasswordForm").addEventListener("submit", async (e) => {
      e.preventDefault();
      const username = $("resetUsername").value;
      const newPassword = $("resetNewPassword").value;
      const statusEl = $("resetPasswordStatus");
      statusEl.textContent = "Resetting...";
      try {
        await api(`/auth/users/${encodeURIComponent(username)}/reset-password`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ new_password: newPassword }) });
        statusEl.textContent = `Password reset for ${username}.`;
        toast(`Password reset for ${username}.`);
        e.target.reset();
      } catch (err) { statusEl.textContent = err.message; }
    });
  }
}

function riskBadgeRole(role) { return `<span class="badge ${role === "admin" ? "green" : "amber"}">${escapeHtml(role)}</span>`; }

initAccount();
checkHealth();
setPage("dashboard");
setInterval(checkHealth, 30000);