/* Shared API client: one refresh operation for concurrent 401s, no fake success. */
class ApiError extends Error {
  constructor(status, detail) {
    super(typeof detail === "string" ? detail : JSON.stringify(detail));
    this.status = status;
  }
}
class ApiClient {
  constructor() {
    this.refreshing = null;
  }
  get token() {
    return localStorage.getItem("labep-token") || "";
  }
  get user() {
    try {
      return JSON.parse(localStorage.getItem("labep-user") || "null");
    } catch {
      return null;
    }
  }
  async refresh() {
    if (!this.refreshing) {
      this.refreshing = (async () => {
        const token = localStorage.getItem("labep-refresh-token");
        if (!token) throw new ApiError(401, "Vui lòng đăng nhập.");
        const r = await fetch("/api/v1/auth/refresh", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ refresh_token: token }),
        });
        const data = await r.json();
        if (!r.ok) {
          ["labep-token", "labep-refresh-token", "labep-user"].forEach((k) =>
            localStorage.removeItem(k),
          );
          throw new ApiError(
            r.status,
            data.detail || "Phiên đăng nhập đã hết hạn.",
          );
        }
        localStorage.setItem("labep-token", data.access_token);
        if (data.refresh_token)
          localStorage.setItem("labep-refresh-token", data.refresh_token);
        if (data.user)
          localStorage.setItem("labep-user", JSON.stringify(data.user));
      })().finally(() => {
        this.refreshing = null;
      });
    }
    return this.refreshing;
  }
  async request(url, options = {}, retry = true) {
    const headers = new Headers(options.headers || {});
    if (this.token) headers.set("Authorization", `Bearer ${this.token}`);
    let body = options.body;
    if (body && !(body instanceof FormData) && typeof body !== "string") {
      headers.set("Content-Type", "application/json");
      body = JSON.stringify(body);
    }
    const r = await fetch(url, { ...options, headers, body });
    if (r.status === 401 && retry && !url.includes("/auth/")) {
      await this.refresh();
      return this.request(url, options, false);
    }
    const data = await r.json().catch(() => ({}));
    if (!r.ok)
      throw new ApiError(
        r.status,
        Array.isArray(data.detail)
          ? data.detail.map((x) => `${x.loc?.slice(-1)}: ${x.msg}`).join("; ")
          : data.detail || "Không thể xử lý yêu cầu.",
      );
    return data;
  }
  get(url) {
    return this.request(url);
  }
  post(url, body) {
    return this.request(url, { method: "POST", body });
  }
  put(url, body) {
    return this.request(url, { method: "PUT", body });
  }
  patch(url, body) {
    return this.request(url, { method: "PATCH", body });
  }
  delete(url) {
    return this.request(url, { method: "DELETE" });
  }
}
class View {
  static label(value) {
    return (
      {
        PENDING: "Chờ xác nhận",
        PENDING_CONFIRMATION: "Chờ quán xác nhận",
        CONFIRMED: "Đã xác nhận",
        PREPARING: "Đang chuẩn bị",
        COOKING: "Đang chế biến",
        READY_FOR_PICKUP: "Món đã sẵn sàng",
        WAITING_FOR_DRIVER: "Chờ tài xế",
        PICKED_UP: "Đã lấy món",
        DELIVERING: "Đang giao",
        OUT_FOR_DELIVERY: "Đang giao",
        COMPLETED: "Đã hoàn tất",
        DELIVERED: "Đã giao",
        CANCELLED: "Đã hủy",
        REJECTED: "Quán từ chối",
        ASSIGNED: "Đã nhận cuốc",
        ARRIVED_AT_STORE: "Đã tới quán",
        PAID: "Đã thanh toán",
        UNPAID: "Chưa thanh toán",
        REFUNDED: "Đã hoàn tiền",
        FAILED: "Không thành công",
        ACTIVE: "Đang hoạt động",
        SUSPENDED: "Đã khóa",
        PENDING_APPROVAL: "Chờ duyệt",
        CUSTOMER: "Khách hàng",
        RESTAURANT_MANAGER: "Chủ quán",
        DRIVER: "Tài xế",
        ADMIN: "Quản trị viên",
        COD: "Tiền mặt khi nhận",
        WALLET: "Ví nội bộ",
        UNASSIGNED: "Chưa có tài xế",
        DELAYED: "Đơn trễ",
        NO_DRIVER_ACCEPTED: "Chưa có tài xế nhận",
      }[value] ||
      value ||
      "—"
    );
  }
  static escape(value) {
    return String(value ?? "").replace(
      /[&<>"']/g,
      (c) =>
        ({
          "&": "&amp;",
          "<": "&lt;",
          ">": "&gt;",
          '"': "&quot;",
          "'": "&#39;",
        })[c],
    );
  }
  static money(value) {
    return Number(value || 0).toLocaleString("vi-VN") + "đ";
  }
  static date(value) {
    return value ? new Date(value).toLocaleString("vi-VN") : "—";
  }
  static toast(message) {
    let el = document.getElementById("appToast");
    if (!el) {
      el = document.createElement("div");
      el.id = "appToast";
      el.className = "toast";
      el.setAttribute("role", "status");
      document.body.append(el);
    }
    el.textContent = message;
    el.hidden = false;
    clearTimeout(this.timer);
    this.timer = setTimeout(() => (el.hidden = true), 5000);
  }
  static async run(button, fn) {
    if (button?.disabled) return;
    if (button) button.disabled = true;
    try {
      return await fn();
    } catch (e) {
      this.toast(e.message);
      return null;
    } finally {
      if (button) button.disabled = false;
    }
  }
  static error(el, e) {
    el.innerHTML = `<p role="alert" class="app-error">${this.escape(e.message)}</p>`;
  }
  static pager(data) {
    return `<div class="app-row"><button data-page="${data.page - 1}" ${data.page <= 1 ? "disabled" : ""}>← Trước</button><span>Trang ${data.page} / ${Math.max(1, data.total_pages || 0)} • ${data.total ?? data.total_drivers ?? 0} kết quả</span><button data-page="${data.page + 1}" ${data.page >= (data.total_pages || 1) ? "disabled" : ""}>Sau →</button></div>`;
  }
  static requireLogin(root, role) {
    if (!App.api.token || (role && App.api.user?.role !== role)) {
      root.innerHTML =
        '<p class="app-error">Vui lòng đăng nhập đúng vai trò để sử dụng trang này.</p><button data-login>Đăng nhập</button>';
      root.querySelector("[data-login]").onclick = () =>
        document.getElementById("modal_login")?.showModal();
      return false;
    }
    return true;
  }
  static field(label, name, value = "", type = "text", attrs = "") {
    return `<label class="app-field">${this.escape(label)}<input name="${name}" type="${type}" value="${this.escape(value)}" ${attrs}></label>`;
  }
  static values(form) {
    return Object.fromEntries(new FormData(form));
  }
  static dialog(title, body) {
    const d = document.createElement("dialog");
    d.className = "app-dialog";
    d.innerHTML = `<button type="button" class="app-close" aria-label="Đóng">×</button><h2>${this.escape(title)}</h2>${body}`;
    d.querySelector(".app-close").onclick = () => d.close();
    d.addEventListener("close", () => d.remove(), { once: true });
    document.body.append(d);
    d.showModal();
    return d;
  }
  static image(value) {
    return typeof value === "string" &&
      /^(https?:\/\/|\/static\/|\/api\/v1\/common\/uploads\/)/.test(value)
      ? this.escape(value)
      : "";
  }
}
window.App = { api: new ApiClient(), View };
