import { authService } from "./authService.js";

// Google Cloud Console -> APIs & Services -> Credentials -> OAuth 2.0 Client ID (Web application) se copy karke yahan daalo
const GOOGLE_CLIENT_ID = "941130779855-4mknhpn276psi67noo5ef87tpm861au0.apps.googleusercontent.com";

let mode = "login"; // "login" | "signup"

const authBox = document.getElementById("authBox");
const profileBox = document.getElementById("profileBox");
const loginTab = document.getElementById("loginTab");
const signupTab = document.getElementById("signupTab");
const nameField = document.getElementById("nameField");
const nameInput = document.getElementById("nameInput");
const emailInput = document.getElementById("emailInput");
const passwordInput = document.getElementById("passwordInput");
const submitBtn = document.getElementById("submitBtn");
const authForm = document.getElementById("authForm");
const statusMsg = document.getElementById("statusMsg");
const logoutBtn = document.getElementById("logoutBtn");

const userAvatar = document.getElementById("userAvatar");
const userName = document.getElementById("userName");
const userEmail = document.getElementById("userEmail");
const userProvider = document.getElementById("userProvider");

function showMessage(text, type = "error") {
  statusMsg.textContent = text;
  statusMsg.className = `msg ${type}`;
}

function clearMessage() {
  statusMsg.textContent = "";
  statusMsg.className = "msg";
}

function setMode(nextMode) {
  mode = nextMode;
  clearMessage();
  if (mode === "signup") {
    signupTab.classList.add("active");
    loginTab.classList.remove("active");
    nameField.style.display = "block";
    submitBtn.textContent = "Create Account";
  } else {
    loginTab.classList.add("active");
    signupTab.classList.remove("active");
    nameField.style.display = "none";
    submitBtn.textContent = "Sign In";
  }
}

loginTab.addEventListener("click", () => setMode("login"));
signupTab.addEventListener("click", () => setMode("signup"));

authForm.addEventListener("submit", async (e) => {
  e.preventDefault();
  clearMessage();
  submitBtn.disabled = true;

  try {
    if (mode === "signup") {
      await authService.signUpWithEmail(
        nameInput.value,
        emailInput.value,
        passwordInput.value
      );
    } else {
      await authService.signInWithEmail(emailInput.value, passwordInput.value);
    }
    authForm.reset();
  } catch (err) {
    showMessage(err.message || "Authentication failed.", "error");
  } finally {
    submitBtn.disabled = false;
  }
});

logoutBtn.addEventListener("click", () => {
  clearMessage();
  authService.signOut();
});

authService.subscribe((user) => {
  if (user) {
    authBox.classList.add("hidden");
    profileBox.classList.add("active");
    userName.textContent = user.name;
    userEmail.textContent = user.email;
    userProvider.textContent =
      user.provider === "google" ? "Signed in with Google" : "Signed in with Email";

    if (user.avatar) {
      userAvatar.src = user.avatar;
    } else {
      const initial = encodeURIComponent((user.name || "M")[0].toUpperCase());
      userAvatar.src = `data:image/svg+xml;utf8,<svg xmlns='http://www.w3.org/2000/svg' width='56' height='56'><rect width='56' height='56' rx='28' fill='%23EDE9FE'/><text x='50%' y='56%' dominant-baseline='middle' text-anchor='middle' font-size='22' font-family='sans-serif' fill='%231E1B3A'>${initial}</text></svg>`;
    }
  } else {
    profileBox.classList.remove("active");
    authBox.classList.remove("hidden");
    authService.initGoogleSignIn({
      clientId: GOOGLE_CLIENT_ID,
      buttonContainerId: "googleBtnWrap",
      onError: (msg) => showMessage(msg, "info"),
    });
  }
});