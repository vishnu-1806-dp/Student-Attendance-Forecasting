const API_BASE_URL =
    window.location.hostname === "localhost" ||
    window.location.hostname === "127.0.0.1"
        ? "http://127.0.0.1:8000"
        : "https://student-attendance-api-br93.onrender.com";
const $ = (id) => document.getElementById(id);

if (localStorage.getItem("authToken") || sessionStorage.getItem("authToken")) {
  window.location.href = "index.html";
}

document.querySelectorAll(".toggle-password").forEach(btn => {
  btn.addEventListener("click", () => {
    const input = $(btn.dataset.target);
    const visible = input.type === "text";
    input.type = visible ? "password" : "text";
    btn.textContent = visible ? "Show" : "Hide";
  });
});

function message(text, type = "error") {
  const el = $("registerMessage");
  el.textContent = text;
  el.className = `auth-message ${type}`;
}

const departmentMap = {
  CSE: "CSE_1_1000",
  ECE: "ECE_1001_2000",
  IT: "IT_2001_3000",
  EEE: "EEE_3001_4000"
};

async function loadFacultySlots() {
  const select = $("department");

  try {
    const res = await fetch(`${API_BASE_URL}/auth/faculty-slots`);
    const data = await res.json();

    if (!res.ok) {
      throw new Error(data.detail || "Could not load faculty groups.");
    }

    select.innerHTML = '<option value="">Select department</option>';

    data.slots.forEach(slot => {
      const option = document.createElement("option");
      option.value = slot.key;
      option.textContent = slot.department;
      option.disabled = !slot.available;
      select.appendChild(option);
    });
  } catch (err) {
    select.innerHTML = '<option value="">Unable to load departments</option>';
    message(err.message || "Could not connect to the backend.");
  }
}

loadFacultySlots();

$("registerForm").addEventListener("submit", async (e) => {
  e.preventDefault();

  const full_name = $("fullName").value.trim();
  const username = $("regUsername").value.trim();
  const department = $("department").value;
  const password = $("regPassword").value;
  const confirm_password = $("confirmPassword").value;

  if (password !== confirm_password) {
    return message("Passwords do not match.");
  }

  if (!department) {
    return message("Please select an available department.");
  }

  const btn = $("registerSubmit");
  btn.disabled = true;
  btn.innerHTML = "Creating account…";

  try {
    const res = await fetch(`${API_BASE_URL}/auth/register`, {
      method: "POST",
      headers: {"Content-Type": "application/json"},
      body: JSON.stringify({
        full_name,
        username,
        password,
        assignment_key: department
      })
    });

    const data = await res.json();

    if (!res.ok) {
      throw new Error(data.detail || "Registration failed.");
    }

    message("Account created successfully. Redirecting to sign in…", "success");

    setTimeout(() => {
      window.location.href = "login.html";
    }, 900);
  } catch (err) {
    message(err.message || "Could not connect to the backend.");
    btn.disabled = false;
    btn.innerHTML = "Create account <span>→</span>";
  }
});
