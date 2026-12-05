const STORAGE_KEY = "moki_auth_session_v1";
const USERS_KEY = "moki_registered_users_v1";

function decodeJwtPayload(token) {
  try {
    const base64Url = token.split(".")[1];
    const base64 = base64Url.replace(/-/g, "+").replace(/_/g, "/");
    const jsonPayload = decodeURIComponent(
      atob(base64)
        .split("")
        .map((c) => "%" + ("00" + c.charCodeAt(0).toString(16)).slice(-2))
        .join("")
    );
    return JSON.parse(jsonPayload);
  } catch (err) {
    console.error("Failed to decode Google credential:", err);
    return null;
  }
}

class AuthService {
  constructor() {
    this.currentUser = this._loadSession();
    this.listeners = new Set();
    this._googleInitialized = false;
  }

  _loadSession() {
    try {
      const raw = localStorage.getItem(STORAGE_KEY);
      return raw ? JSON.parse(raw) : null;
    } catch {
      return null;
    }
  }

  _saveSession(user) {
    this.currentUser = user;
    if (user) {
      localStorage.setItem(STORAGE_KEY, JSON.stringify(user));
    } else {
      localStorage.removeItem(STORAGE_KEY);
    }
    this._notify();
  }

  _getUsers() {
    try {
      return JSON.parse(localStorage.getItem(USERS_KEY) || "[]");
    } catch {
      return [];
    }
  }

  _saveUsers(users) {
    localStorage.setItem(USERS_KEY, JSON.stringify(users));
  }

  _notify() {
    for (const listener of this.listeners) {
      listener(this.currentUser);
    }
  }

  subscribe(listener) {
    this.listeners.add(listener);
    listener(this.currentUser);
    return () => this.listeners.delete(listener);
  }

  async signUpWithEmail(name, email, password) {
    const cleanName = (name || "").trim();
    const cleanEmail = (email || "").trim().toLowerCase();

    if (!cleanName) {
      throw new Error("Please enter your name.");
    }
    if (!cleanEmail || !cleanEmail.includes("@")) {
      throw new Error("Please enter a valid email address.");
    }
    if (!password || password.length < 6) {
      throw new Error("Password must be at least 6 characters.");
    }

    const users = this._getUsers();
    const exists = users.some((u) => u.email === cleanEmail);
    if (exists) {
      throw new Error("An account with this email already exists. Please sign in.");
    }

    const newUser = {
      id: "usr_" + Date.now(),
      name: cleanName,
      email: cleanEmail,
      password, // Note: Move password hashing/verification to backend in production
      provider: "email",
      avatar: "",
      createdAt: new Date().toISOString(),
    };

    users.push(newUser);
    this._saveUsers(users);

    const sessionUser = {
      id: newUser.id,
      name: newUser.name,
      email: newUser.email,
      provider: "email",
      avatar: "",
      loggedInAt: new Date().toISOString(),
    };

    this._saveSession(sessionUser);
    return sessionUser;
  }

  async signInWithEmail(email, password) {
    const cleanEmail = (email || "").trim().toLowerCase();

    if (!cleanEmail || !password) {
      throw new Error("Email and password are required.");
    }

    const users = this._getUsers();
    const matched = users.find(
      (u) => u.email === cleanEmail && u.password === password
    );

    if (!matched) {
      throw new Error("Invalid email or password.");
    }

    const sessionUser = {
      id: matched.id,
      name: matched.name,
      email: matched.email,
      provider: "email",
      avatar: matched.avatar || "",
      loggedInAt: new Date().toISOString(),
    };

    this._saveSession(sessionUser);
    return sessionUser;
  }

  initGoogleSignIn({ clientId, buttonContainerId, onError }) {
    if (!clientId || clientId.startsWith("YOUR_GOOGLE_CLIENT_ID")) {
      if (onError) {
        onError(
          "Google Client ID set nahi hai. Step 4 mein apna Google Cloud Client ID daalo."
        );
      }
      return;
    }

    const container = document.getElementById(buttonContainerId);
    if (!container) return;

    const tryRender = () => {
      if (!window.google || !window.google.accounts || !window.google.accounts.id) {
        return false;
      }

      if (!this._googleInitialized) {
        window.google.accounts.id.initialize({
          client_id: clientId,
          callback: (response) => {
            const payload = decodeJwtPayload(response.credential);
            if (!payload || !payload.email) {
              if (onError) onError("Google account details read nahi ho paaye.");
              return;
            }

            const googleUser = {
              id: "google_" + payload.sub,
              name: payload.name || payload.email.split("@")[0],
              email: payload.email.toLowerCase(),
              provider: "google",
              avatar: payload.picture || "",
              loggedInAt: new Date().toISOString(),
            };

            this._saveSession(googleUser);
          },
        });
        this._googleInitialized = true;
      }

      container.innerHTML = "";
      window.google.accounts.id.renderButton(container, {
        theme: "outline",
        size: "large",
        text: "continue_with",
        shape: "pill",
        width: 320,
      });
      return true;
    };

    if (!tryRender()) {
      const interval = setInterval(() => {
        if (tryRender()) {
          clearInterval(interval);
        }
      }, 250);
      setTimeout(() => clearInterval(interval), 8000);
    }
  }

  signOut() {
    this._saveSession(null);
  }
}

export const authService = new AuthService();