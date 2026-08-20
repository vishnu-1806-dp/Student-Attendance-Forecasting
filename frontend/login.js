const API_BASE_URL =
    window.location.hostname === "localhost" ||
    window.location.hostname === "127.0.0.1"
        ? "http://127.0.0.1:8000"
        : "https://student-attendance-api-br93.onrender.com";
const $ = (id) => document.getElementById(id);

function initPasswordToggles() {
  document.querySelectorAll(".toggle-password").forEach(btn => {
    btn.addEventListener("click", () => {
      const input = $(btn.dataset.target);
      const visible = input.type === "text";
      input.type = visible ? "password" : "text";
      btn.textContent = visible ? "Show" : "Hide";
    });
  });
}

initPasswordToggles();

if (localStorage.getItem("authToken") || sessionStorage.getItem("authToken")) {
  window.location.href = "index.html";
}

const savedUsername = localStorage.getItem("rememberedUsername");
if (savedUsername) {
  $("username").value = savedUsername;
  $("remember").checked = true;
}

function showError(message) {
  const el = $("loginError");
  el.textContent = message;
  el.className = "auth-message error-box";
}

$("loginForm").addEventListener("submit", async (e) => {
  e.preventDefault();

  const username = $("username").value.trim();
  const password = $("password").value;
  const submitBtn = $("loginSubmit");

  if (!username || !password) return;

  submitBtn.disabled = true;
  submitBtn.innerHTML = "Signing in…";

  try {
    const res = await fetch(`${API_BASE_URL}/auth/login`, {
      method: "POST",
      headers: {"Content-Type": "application/json"},
      body: JSON.stringify({username, password})
    });

    const data = await res.json();

    if (!res.ok) {
      throw new Error(data.detail || "Sign in failed. Check your credentials.");
    }

    localStorage.removeItem("authToken");
    localStorage.removeItem("authUsername");
    localStorage.removeItem("authRole");
    localStorage.removeItem("authFullName");
    localStorage.removeItem("authDepartment");
    localStorage.removeItem("authStudentStart");
    localStorage.removeItem("authStudentEnd");

    sessionStorage.removeItem("authToken");
    sessionStorage.removeItem("authUsername");
    sessionStorage.removeItem("authRole");

    const storage = $("remember").checked ? localStorage : sessionStorage;

    storage.setItem("authToken", data.access_token);
    storage.setItem("authUsername", data.username);
    storage.setItem("authRole", data.role);
    storage.setItem("authFullName", data.full_name || "");
    storage.setItem("authDepartment", data.department || "");
    storage.setItem("authStudentStart", data.student_start ?? "");
    storage.setItem("authStudentEnd", data.student_end ?? "");

    if ($("remember").checked) {
      localStorage.setItem("rememberedUsername", username);
    } else {
      localStorage.removeItem("rememberedUsername");
    }

    window.location.href = "index.html";
  } catch (err) {
    showError(err.message || "Could not connect to the backend. Start the API and try again.");
    submitBtn.disabled = false;
    submitBtn.innerHTML = "Sign in <span>→</span>";
  }
});
