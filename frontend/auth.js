const API_BASE_URL =
    window.location.hostname === "localhost" ||
    window.location.hostname === "127.0.0.1"
        ? "http://127.0.0.1:8000"
        : "https://student-attendance-api-br93.onrender.com";
function $(id) { return document.getElementById(id); }
function showError(id, message) { const el = $(id); el.textContent = message; el.classList.remove("hidden"); }
function clearError(id) { const el = $(id); el.textContent = ""; el.classList.add("hidden"); }

async function api(path, options = {}) {
  const response = await fetch(`${API_BASE_URL}${path}`, {
    ...options,
    headers: { "Content-Type": "application/json", ...(options.headers || {}) }
  });
  const text = await response.text();
  let data = {};
  try { data = text ? JSON.parse(text) : {}; } catch { data = { detail: text }; }
  if (!response.ok) throw new Error(data.detail || `Request failed (${response.status})`);
  return data;
}

function initPasswordToggles() {
  document.querySelectorAll(".toggle-password").forEach(btn => {
    btn.addEventListener("click", () => {
      const input = document.getElementById(btn.dataset.target);
      if (!input) return;
      input.type = input.type === "password" ? "text" : "password";
      btn.setAttribute("aria-label", input.type === "password" ? "Show password" : "Hide password");
    });
  });
}

function setDemo(username, password, role) {
  $("username").value = username;
  $("password").value = password;
  document.querySelectorAll(".role-btn").forEach(btn => btn.classList.toggle("is-active", btn.dataset.role === role));
}

function initLogin() {
  const form = $("loginForm");
  if (!form) return;
  let selectedRole = "faculty";
  document.querySelectorAll(".role-btn").forEach(btn => btn.addEventListener("click", () => {
    selectedRole = btn.dataset.role;
    document.querySelectorAll(".role-btn").forEach(x => x.classList.toggle("is-active", x === btn));
  }));
  $("demoAdmin")?.addEventListener("click", () => { setDemo("admin", "admin123", "admin"); selectedRole = "admin"; });
  $("demoFaculty")?.addEventListener("click", () => { setDemo("faculty01", "faculty123", "faculty"); selectedRole = "faculty"; });

  const params = new URLSearchParams(location.search);
  if (params.get("registered")) {
    const msg = document.createElement("div");
    msg.className = "success-box";
    msg.textContent = `Account ${params.get("registered")} created. Please log in.`;
    form.parentElement.insertBefore(msg, form);
  }

  form.addEventListener("submit", async e => {
    e.preventDefault();
    clearError("loginError");
    const button = $("loginButton");
    button.disabled = true;
    button.textContent = "Signing in...";
    try {
      const result = await api("/auth/login", { method: "POST", body: JSON.stringify({ username: $("username").value.trim(), password: $("password").value }) });
      if (result.role !== selectedRole) throw new Error(`This account is registered as ${result.role}.`);
      localStorage.removeItem("authToken"); localStorage.removeItem("authUsername"); localStorage.removeItem("authRole");
      sessionStorage.removeItem("authToken"); sessionStorage.removeItem("authUsername"); sessionStorage.removeItem("authRole");
      const storage = $("rememberMe").checked ? localStorage : sessionStorage;
      storage.setItem("authToken", result.access_token);
      storage.setItem("authUsername", result.username);
      storage.setItem("authRole", result.role);
      location.href = "index.html";
    } catch (err) {
      showError("loginError", err.message);
      button.disabled = false;
      button.textContent = "Login →";
    }
  });
}

async function loadFacultySlots() {
  const select = $("assignment");
  if (!select) return;
  try {
    const result = await api("/auth/faculty-slots");
    select.innerHTML = "";
    result.slots.forEach(slot => {
      const option = document.createElement("option");
      option.value = slot.key;
      option.textContent = slot.available ? slot.label : `${slot.label} — Already Assigned`;
      option.disabled = !slot.available;
      select.appendChild(option);
    });
    const first = result.slots.find(x => x.available);
    if (first) select.value = first.key;
  } catch (err) {
    select.innerHTML = `<option value="">Unable to load groups</option>`;
    showError("registerError", err.message);
  }
}

function initRegister() {
  const form = $("registerForm");
  if (!form) return;
  loadFacultySlots();
  form.addEventListener("submit", async e => {
    e.preventDefault();
    clearError("registerError");
    const password = $("password").value;
    if (password !== $("confirmPassword").value) return showError("registerError", "Passwords do not match.");
    const assignment = $("assignment").value;
    if (!assignment) return showError("registerError", "Please select an available faculty group.");
    const button = $("registerButton");
    button.disabled = true; button.textContent = "Creating account...";
    try {
      await api("/auth/register", { method: "POST", body: JSON.stringify({ full_name: $("fullName").value.trim(), username: $("username").value.trim(), password, assignment_key: assignment }) });
      location.href = `login.html?registered=${encodeURIComponent($("username").value.trim())}`;
    } catch (err) {
      showError("registerError", err.message);
      button.disabled = false; button.textContent = "Create Account →";
    }
  });
}

initPasswordToggles();
initLogin();
initRegister();
