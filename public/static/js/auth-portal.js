/**
 * Shared Authentication Portal (Customer / Restaurant / Driver / Admin)
 * - Connects #modal_login -> POST /api/v1/auth/login (with MAX_LOGIN_ATTEMPTS 429 lockout display)
 * - Connects #modal_register -> POST /api/v1/auth/register
 * - Connects logout -> POST /api/v1/auth/logout + clears localStorage session
 * - Provides 1-click demo login buttons for all 4 roles
 */
(function () {
  "use strict";

  const ROLE_REDIRECT = {
    CUSTOMER: "/",
    RESTAURANT_MANAGER: "/restaurant/orders",
    DRIVER: "/driver/order-board",
    ADMIN: "/admin/dashboard",
  };

  function getToken() {
    try {
      return localStorage.getItem("labep-token") || "";
    } catch {
      return "";
    }
  }

  function getRefreshToken() {
    try {
      return localStorage.getItem("labep-refresh-token") || "";
    } catch {
      return "";
    }
  }

  function getUser() {
    try {
      const raw = localStorage.getItem("labep-user");
      return raw ? JSON.parse(raw) : null;
    } catch {
      return null;
    }
  }

  function saveSession(authData) {
    try {
      if (authData.access_token)
        localStorage.setItem("labep-token", authData.access_token);
      if (authData.refresh_token)
        localStorage.setItem("labep-refresh-token", authData.refresh_token);
      if (authData.user)
        localStorage.setItem("labep-user", JSON.stringify(authData.user));
    } catch {
      // ignore storage errors
    }
    syncAuthBadges();
    window.App?.ui?.syncAccount();
  }

  function clearSession() {
    try {
      localStorage.removeItem("labep-token");
      localStorage.removeItem("labep-refresh-token");
      localStorage.removeItem("labep-user");
    } catch {
      // ignore
    }
    syncAuthBadges();
    window.App?.ui?.syncAccount();
  }

  function showBannerToast(message, isError) {
    let el = document.getElementById("globalAuthToast");
    if (!el) {
      el = document.createElement("div");
      el.id = "globalAuthToast";
      el.className =
        "fixed top-5 right-5 z-[9999] rounded-xl px-4 py-2.5 text-xs font-semibold shadow-xl border transition-all";
      document.body.appendChild(el);
    }
    el.className = `fixed top-5 right-5 z-[9999] rounded-xl px-4 py-2.5 text-xs font-semibold shadow-xl border transition-all ${
      isError
        ? "bg-red-700 text-white border-red-800"
        : "bg-[#143e31] text-white border-[#146345]"
    }`;
    el.textContent = message;
    el.hidden = false;
    clearTimeout(el._timer);
    el._timer = setTimeout(() => {
      el.hidden = true;
    }, 3200);
  }

  function syncAuthBadges() {
    const user = getUser();
    const hasToken = Boolean(getToken());
    document.querySelectorAll("[data-auth-badge]").forEach((el) => {
      if (hasToken && user) {
        el.textContent = `${user.full_name || user.username || user.email}`;
      } else {
        el.textContent = "Chưa đăng nhập";
      }
    });
    document.querySelectorAll("[data-auth-logout]").forEach((btn) => {
      btn.hidden = !hasToken;
      btn.classList.toggle("hidden", !hasToken);
    });
    document.querySelectorAll("[data-auth-trigger], [data-auth-login-link]").forEach((btn) => {
      btn.hidden = hasToken;
      btn.classList.toggle("hidden", hasToken);
    });
  }

  async function performLogin(username, password, targetUrlOverride) {
    const errBox = document.getElementById("loginErrorMsg");
    if (errBox) {
      errBox.textContent = "";
      errBox.classList.add("hidden");
    }
    const resp = await fetch("/api/v1/auth/login", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ phone_number: username, username, password }),
    });
    const data = await resp.json().catch(() => ({}));
    if (!resp.ok) {
      const detail = data.detail;
      const msg =
        (typeof detail === "string" ? detail : detail?.message) ||
        "Đăng nhập không thành công.";
      if (detail && typeof detail === "object") {
        try {
          sessionStorage.setItem("labep_pending_auth", JSON.stringify(detail));
        } catch {}
      }
      if (errBox) {
        errBox.textContent = msg;
        if (detail && typeof detail === "object" && detail.next_action === "VERIFY_OTP") {
          const actionLink = document.createElement("a");
          actionLink.href = `/login?phone=${encodeURIComponent(detail.phone_number || username)}&step=otp`;
          actionLink.textContent = " Xác thực OTP ngay →";
          actionLink.style.cssText = "display:inline-block;margin-left:6px;font-weight:700;color:#146345;text-decoration:underline;";
          errBox.appendChild(actionLink);
        } else if (detail && typeof detail === "object" && detail.account_status === "REJECTED") {
          const actionLink = document.createElement("a");
          actionLink.href = `/login?phone=${encodeURIComponent(detail.phone_number || username)}&step=resubmit`;
          actionLink.textContent = " Cập nhật hồ sơ KYC →";
          actionLink.style.cssText = "display:inline-block;margin-left:6px;font-weight:700;color:#146345;text-decoration:underline;";
          errBox.appendChild(actionLink);
        }
        errBox.classList.remove("hidden");
      }
      showBannerToast(msg, true);
      return false;
    }
    saveSession(data);
    document.getElementById("modal_login")?.close();
    showBannerToast(`✓ Xin chào ${data.user?.full_name || username}!`);
    const target = ROLE_REDIRECT[data.user?.role] || targetUrlOverride;
    if (target && target !== window.location.pathname) {
      window.location.replace(target);
    } else {
      window.location.reload();
    }
    return true;
  }

  async function performLogout() {
    const token = getToken();
    const refresh = getRefreshToken();
    if (token) {
      try {
        await fetch("/api/v1/auth/logout", {
          method: "POST",
          headers: {
            "Content-Type": "application/json",
            Authorization: `Bearer ${token}`,
          },
          body: JSON.stringify({ refresh_token: refresh || null }),
        });
      } catch {
        // clear local state anyway
      }
    }
    clearSession();
    showBannerToast("✓ Đã xóa phiên đăng nhập trên thiết bị này.");
    if (window.location.pathname !== "/") {
      window.location.replace("/");
    } else {
      window.location.reload();
    }
  }

  function initModals() {
    const loginModal = document.getElementById("modal_login");
    const loginForm = document.getElementById("loginModalForm");
    if (loginForm) {
      loginForm.addEventListener("submit", async function (e) {
        e.preventDefault();
        const username = (
          document.getElementById("loginUsernameInput")?.value || ""
        ).trim();
        const rawPass =
          document.getElementById("loginPasswordInput")?.value || "";
        const password = rawPass === "••••••••" ? "12345678" : rawPass;
        const roleSelect = document.getElementById("loginRoleSelect");
        try {
          await performLogin(username, password, roleSelect?.value);
        } catch {
          showBannerToast("Không thể kết nối máy chủ đăng nhập.", true);
        }
      });
    }

    if (loginModal) {
      loginModal.querySelectorAll("[data-quick-login]").forEach((btn) => {
        btn.addEventListener("click", async () => {
          const email = btn.getAttribute("data-quick-login");
          const pass = btn.getAttribute("data-quick-pass") || "12345678";
          const target = btn.getAttribute("data-quick-redirect");
          if (email) {
            const uInput = document.getElementById("loginUsernameInput");
            const pInput = document.getElementById("loginPasswordInput");
            if (uInput) uInput.value = email;
            if (pInput) pInput.value = pass;
            await performLogin(email, pass, target);
          }
        });
      });
    }

    const regForm = document.getElementById("registerModalForm");
    if (regForm) {
      regForm.addEventListener("submit", async function (e) {
        e.preventDefault();
        const errBox = document.getElementById("registerErrorMsg");
        if (errBox) {
          errBox.textContent = "";
          errBox.classList.add("hidden");
        }
        const fullName = document
          .getElementById("regFullNameInput")
          ?.value.trim();
        const phone = document.getElementById("regPhoneInput")?.value.trim();
        const role =
          document.getElementById("regRoleSelect")?.value || "CUSTOMER";
        const email = document.getElementById("regEmailInput")?.value.trim();
        const password = document.getElementById("regPasswordInput")?.value;
        try {
          const resp = await fetch("/api/v1/auth/register", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({
              full_name: fullName,
              phone,
              role,
              email,
              password,
            }),
          });
          const data = await resp.json().catch(() => ({}));
          if (!resp.ok) {
            const msg = data.detail || "Không thể đăng ký tài khoản.";
            if (errBox) {
              errBox.textContent = msg;
              errBox.classList.remove("hidden");
            }
            showBannerToast(msg, true);
            return;
          }
          if (data.user?.status === "PENDING_APPROVAL") {
            clearSession();
            document.getElementById("modal_register")?.close();
            showBannerToast(
              "Đăng ký thành công. Hồ sơ đối tác đang chờ quản trị viên duyệt.",
            );
            return;
          }
          saveSession(data);
          document.getElementById("modal_register")?.close();
          showBannerToast("✓ Tạo tài khoản & đăng nhập thành công!");
          const target = ROLE_REDIRECT[data.user?.role] || "/";
          if (target !== window.location.pathname)
            window.location.replace(target);
          else window.location.reload();
        } catch {
          showBannerToast("Lỗi kết nối máy chủ.", true);
        }
      });
    }

    document.querySelectorAll("[data-auth-trigger]").forEach((btn) => {
      btn.addEventListener("click", () => {
        window.location.href = "/login";
      });
    });
    document.querySelectorAll("[data-auth-logout]").forEach((btn) => {
      btn.addEventListener("click", performLogout);
    });
    syncAuthBadges();
    window.App?.ui?.syncAccount();
    const params = new URLSearchParams(window.location.search);
    if (params.get("login") === "1") {
      if (!getToken()) {
        window.location.replace("/login");
        return;
      }
      params.delete("login");
      const nextUrl =
        window.location.pathname +
        (params.toString() ? "?" + params.toString() : "");
      window.history.replaceState(null, "", nextUrl);
    }
  }

  window.LaBepAuth = {
    getToken,
    getRefreshToken,
    getUser,
    saveSession,
    clearSession,
    login: performLogin,
    logout: performLogout,
    syncAuthBadges,
  };

  document.addEventListener("DOMContentLoaded", initModals);
})();
