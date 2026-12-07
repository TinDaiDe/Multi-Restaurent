/* Shared API client: one refresh operation for concurrent 401s, no fake success. */
class ApiError extends Error {
  constructor(status, detail) {
    const message =
      typeof detail === "string"
        ? detail
        : detail && typeof detail === "object" && detail.message
          ? detail.message
          : JSON.stringify(detail);
    super(message);
    this.status = status;
    this.detail = detail;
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
        UNVERIFIED: "Chưa xác thực OTP",
        REJECTED: "Bị từ chối",
        CCCD: "CCCD",
        CCCD_FRONT: "CCCD mặt trước",
        CCCD_BACK: "CCCD mặt sau",
        DRIVER_LICENSE: "Giấy phép lái xe",
        VEHICLE_REG: "Giấy đăng ký xe",
        BUSINESS_LICENSE: "Giấy phép kinh doanh",
        FOOD_SAFETY_CERT: "Chứng nhận ATTP",
        STORE_PHOTO: "Ảnh mặt tiền quán",
        MOTORBIKE: "Xe máy",
        ELECTRIC_SCOOTER: "Xe máy điện",
        BICYCLE: "Xe đạp",
        CAR: "Ô tô",
        PENDING: "Chờ duyệt",
        APPROVED: "Đã duyệt",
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
    const roleHome = {
      CUSTOMER: "/",
      RESTAURANT_MANAGER: "/restaurant/orders",
      DRIVER: "/driver/order-board",
      ADMIN: "/admin/dashboard",
    };
    const user = App.api.user;
    if (!App.api.token || !user) {
      root.innerHTML = "";
      window.location.replace("/login");
      return false;
    }
    if (role && user.role !== role) {
      root.innerHTML = "";
      window.location.replace(roleHome[user.role] || "/");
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
  static closeIcon() {
    return '<svg width="14" height="14" viewBox="0 0 14 14" fill="none" aria-hidden="true"><path d="M2.5 2.5l9 9m0-9l-9 9" stroke="currentColor" stroke-width="1.9" stroke-linecap="round"/></svg>';
  }
  static statusBadge(status) {
    const tone =
      {
        PENDING_CONFIRMATION: "pending",
        PENDING: "pending",
        CONFIRMED: "cooking",
        PREPARING: "cooking",
        COOKING: "cooking",
        READY_FOR_PICKUP: "delivering",
        WAITING_FOR_DRIVER: "delivering",
        PICKED_UP: "delivering",
        DELIVERING: "delivering",
        OUT_FOR_DELIVERY: "delivering",
        COMPLETED: "done",
        DELIVERED: "done",
        CANCELLED: "cancelled",
        REJECTED: "cancelled",
      }[status] || "";
    return `<span class="app-badge ${tone ? "app-badge--" + tone : ""}">${this.escape(this.label(status))}</span>`;
  }
  static dialog(title, body) {
    const d = document.createElement("dialog");
    d.className = "app-dialog";
    d.innerHTML = `<button type="button" class="app-close" aria-label="Đóng">${this.closeIcon()}</button><h2>${this.escape(title)}</h2>${body}`;
    d.querySelector(".app-close").onclick = () => d.close();
    d.addEventListener("close", () => d.remove(), { once: true });
    document.body.append(d);
    d.showModal();
    return d;
  }
  static confirm(
    title,
    message,
    { confirmText = "Xác nhận", cancelText = "Hủy", danger = false } = {},
  ) {
    return new Promise((resolve) => {
      let settled = false;
      const done = (val) => {
        if (settled) return;
        settled = true;
        resolve(val);
      };
      const dialog = this.dialog(
        title,
        `<p>${this.escape(message)}</p><div class="app-dialog-actions"><button type="button" data-dialog-cancel>${this.escape(cancelText)}</button><button type="button" data-dialog-confirm class="${danger ? "app-danger-soft" : "app-primary"}">${this.escape(confirmText)}</button></div>`,
      );
      dialog.classList.add("app-confirm-dialog");
      dialog.querySelector("[data-dialog-cancel]").onclick = () => {
        done(false);
        dialog.close();
      };
      dialog.querySelector("[data-dialog-confirm]").onclick = () => {
        done(true);
        dialog.close();
      };
      dialog.addEventListener("close", () => done(false), { once: true });
    });
  }
  static prompt(
    title,
    label,
    {
      defaultValue = "",
      placeholder = "",
      confirmText = "Xác nhận",
      cancelText = "Hủy",
      required = true,
      maxlength = 255,
      danger = false,
    } = {},
  ) {
    return new Promise((resolve) => {
      let settled = false;
      const done = (val) => {
        if (settled) return;
        settled = true;
        resolve(val);
      };
      const attrs = [
        required ? "required" : "",
        maxlength ? `maxlength="${Number(maxlength)}"` : "",
        placeholder ? `placeholder="${this.escape(placeholder)}"` : "",
      ]
        .filter(Boolean)
        .join(" ");
      const dialog = this.dialog(
        title,
        `<form><label class="app-field">${this.escape(label)}<input name="prompt_value" type="text" value="${this.escape(defaultValue)}" ${attrs}></label><div class="app-dialog-actions"><button type="button" data-dialog-cancel>${this.escape(cancelText)}</button><button type="submit" class="${danger ? "app-danger-soft" : "app-primary"}">${this.escape(confirmText)}</button></div></form>`,
      );
      dialog.classList.add("app-confirm-dialog");
      const input = dialog.querySelector('[name="prompt_value"]');
      input?.focus();
      dialog.querySelector("[data-dialog-cancel]").onclick = () => {
        done(null);
        dialog.close();
      };
      dialog.querySelector("form").onsubmit = (e) => {
        e.preventDefault();
        const val = (input?.value || "").trim();
        if (required && !val) {
          input?.focus();
          return;
        }
        done(val);
        dialog.close();
      };
      dialog.addEventListener("close", () => done(null), { once: true });
    });
  }
  static image(value) {
    return typeof value === "string" &&
      /^(https?:\/\/|\/static\/|\/api\/v1\/common\/uploads\/)/.test(value)
      ? this.escape(value)
      : "";
  }
  static uploadControl({
    id = "",
    name,
    accept = ".jpg,.jpeg,.png,.pdf",
    required = false,
    disabled = false,
    placeholder = "Chưa chọn tệp",
  } = {}) {
    const idAttr = id ? `id="${this.escape(id)}" ` : "";
    const reqAttr = required ? "required " : "";
    const disAttr = disabled ? "disabled " : "";
    return `<label class="app-upload-control" data-upload-placeholder="${this.escape(placeholder)}"><input ${idAttr}name="${this.escape(name)}" type="file" class="sr-only" accept="${this.escape(accept)}" ${reqAttr}${disAttr}/><span class="app-upload-btn">Chọn tệp</span><span class="app-upload-name">${this.escape(placeholder)}</span><button type="button" class="app-upload-clear" hidden>Bỏ chọn</button></label>`;
  }
  static wireUploadControls(root) {
    if (!root) return;
    const syncControl = (ctrl) => {
      const inp = ctrl.querySelector('input[type="file"]');
      const nameEl = ctrl.querySelector(".app-upload-name");
      const clearBtn = ctrl.querySelector(".app-upload-clear");
      const placeholder = ctrl.dataset.uploadPlaceholder || "Chưa chọn tệp";
      const file = inp?.files?.[0];
      if (file) {
        const sizeLabel =
          file.size >= 1024 * 1024
            ? `${(file.size / (1024 * 1024)).toFixed(2)} MB`
            : `${Math.max(1, Math.round(file.size / 1024))} KB`;
        if (nameEl) nameEl.textContent = `${file.name} (${sizeLabel})`;
        ctrl.classList.add("has-file");
        if (clearBtn) clearBtn.hidden = false;
      } else {
        if (nameEl) nameEl.textContent = placeholder;
        ctrl.classList.remove("has-file");
        if (clearBtn) clearBtn.hidden = true;
      }
    };
    root.querySelectorAll(".app-upload-control").forEach((ctrl) => {
      const inp = ctrl.querySelector('input[type="file"]');
      const clearBtn = ctrl.querySelector(".app-upload-clear");
      inp?.addEventListener("change", () => syncControl(ctrl));
      clearBtn?.addEventListener("click", (ev) => {
        ev.preventDefault();
        ev.stopPropagation();
        if (inp) {
          inp.value = "";
          inp.dispatchEvent(new Event("change", { bubbles: true }));
        } else {
          syncControl(ctrl);
        }
      });
      syncControl(ctrl);
    });
    const form = root.tagName === "FORM" ? root : root.querySelector("form");
    form?.addEventListener("reset", () => {
      setTimeout(() => {
        root.querySelectorAll(".app-upload-control").forEach(syncControl);
      }, 0);
    });
  }
}

function getViValidationMessage(el) {
  const v = el?.validity;
  if (!v) return "Thông tin chưa hợp lệ.";
  if (v.badInput) {
    return el.type === "number"
      ? "Vui lòng nhập số hợp lệ."
      : "Giá trị nhập vào chưa đúng định dạng.";
  }
  if (v.valueMissing) {
    if (el.type === "checkbox" || el.type === "radio") {
      return "Vui lòng chọn mục này để tiếp tục.";
    }
    if (el.type === "file") return "Vui lòng chọn tệp đính kèm.";
    if (el.tagName === "SELECT") return "Vui lòng chọn một giá trị.";
    return "Vui lòng điền thông tin này.";
  }
  if (v.typeMismatch) {
    if (el.type === "email") return "Vui lòng nhập địa chỉ email hợp lệ.";
    if (el.type === "url") return "Vui lòng nhập đường dẫn (URL) hợp lệ.";
    return "Định dạng dữ liệu chưa hợp lệ.";
  }
  if (v.rangeUnderflow) return `Giá trị tối thiểu là ${el.min}.`;
  if (v.rangeOverflow) return `Giá trị tối đa là ${el.max}.`;
  if (v.tooShort) return `Vui lòng nhập tối thiểu ${el.minLength} ký tự.`;
  if (v.tooLong) return `Vui lòng nhập tối đa ${el.maxLength} ký tự.`;
  if (v.stepMismatch) return "Giá trị chưa đúng bước nhảy hợp lệ.";
  if (v.patternMismatch) {
    return el.title || "Định dạng nhập vào chưa đúng yêu cầu.";
  }
  return el.validationMessage || "Thông tin chưa hợp lệ.";
}

function clearFieldValidationError(el) {
  if (!el || typeof el.closest !== "function") return;
  const uploadCtrl = el.closest(".app-upload-control");
  (uploadCtrl || el).classList.remove("is-invalid");
  const container = el.closest(
    ".app-field, .auth-field, .app-field-compact, .app-option",
  );
  if (container) {
    container.querySelectorAll(":scope > .field-error-msg").forEach((n) => n.remove());
  } else {
    const anchor = el.closest(".auth-pass-wrap, .app-upload-control") || el;
    const next = anchor.nextElementSibling;
    if (next?.classList.contains("field-error-msg")) next.remove();
  }
}

function installVietnameseFormValidation() {
  if (window.__labepViValidationInstalled) return;
  window.__labepViValidationInstalled = true;
  let focusPending = false;
  document.addEventListener(
    "invalid",
    (e) => {
      const el = e.target;
      if (!el || !el.validity) return;
      e.preventDefault();
      clearFieldValidationError(el);
      const uploadCtrl = el.closest(".app-upload-control");
      (uploadCtrl || el).classList.add("is-invalid");
      const msgEl = document.createElement("span");
      msgEl.className = "field-error-msg";
      msgEl.setAttribute("role", "alert");
      msgEl.textContent = getViValidationMessage(el);
      const container = el.closest(
        ".app-field, .auth-field, .app-field-compact, .app-option",
      );
      if (container) {
        container.appendChild(msgEl);
      } else {
        const anchor = el.closest(".auth-pass-wrap, .app-upload-control") || el;
        anchor.insertAdjacentElement("afterend", msgEl);
      }
      if (!focusPending) {
        focusPending = true;
        setTimeout(() => {
          focusPending = false;
        }, 0);
        try {
          el.focus({ preventScroll: false });
        } catch {}
      }
    },
    true,
  );
  const clearHandler = (e) => {
    const el = e.target;
    clearFieldValidationError(el);
    if (el?.type === "radio" && el.name && el.form) {
      el.form
        .querySelectorAll(`input[type="radio"][name="${CSS.escape(el.name)}"]`)
        .forEach(clearFieldValidationError);
    }
  };
  document.addEventListener("input", clearHandler, true);
  document.addEventListener("change", clearHandler, true);
  document.addEventListener(
    "reset",
    (e) => {
      const form = e.target;
      if (!form?.querySelectorAll) return;
      form.querySelectorAll(".is-invalid").forEach((n) => n.classList.remove("is-invalid"));
      form.querySelectorAll(".field-error-msg").forEach((n) => n.remove());
    },
    true,
  );
}
installVietnameseFormValidation();
window.App = { api: new ApiClient(), View };
