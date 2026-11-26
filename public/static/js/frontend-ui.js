/* Shared presentation helpers; domain operations remain in each portal controller. */
class FrontendUI {
  foodImage(url, name, extra = "") {
    const safe = View.image(url);
    return `<div class="food-photo ${extra} ${safe ? "has-image" : "is-placeholder"}"><div class="food-photo-placeholder" aria-hidden="true"><svg viewBox="0 0 100 76" fill="none"><path d="M17 36h66c-2 21-15 32-33 32S19 57 17 36Z"/><path d="M11 36h78M35 18c-6-7 6-8 0-15M50 18c-6-7 6-8 0-15M65 18c-6-7 6-8 0-15M36 71h28"/></svg><span>từ căn bếp đến trái tim</span></div>${safe ? `<img data-food-image src="${safe}" alt="${View.escape(name)}" loading="lazy">` : ""}</div>`;
  }
  trapFocus(e, root) {
    const all = [
      ...root.querySelectorAll(
        'button:not([disabled]),a[href],input:not([disabled]),select:not([disabled]),textarea:not([disabled]),[tabindex="0"]',
      ),
    ].filter((x) => x.getClientRects().length);
    if (!all.length) return;
    const first = all[0],
      last = all[all.length - 1];
    if (
      e.shiftKey &&
      (document.activeElement === first ||
        !root.contains(document.activeElement))
    ) {
      e.preventDefault();
      last.focus();
    } else if (
      !e.shiftKey &&
      (document.activeElement === last ||
        !root.contains(document.activeElement))
    ) {
      e.preventDefault();
      first.focus();
    }
  }
  syncAccount() {
    const user = App.api.user;
    const isLoggedIn = Boolean(user && App.api.token);
    document.querySelectorAll("[data-user-avatar]").forEach((el) => {
      el.hidden = !isLoggedIn;
      el.classList.toggle("hidden", !isLoggedIn);
      if (isLoggedIn) {
        const display = (
          user.full_name ||
          user.username ||
          user.email ||
          "U"
        ).trim();
        const parts = display.split(/\s+/).filter(Boolean);
        const initials =
          parts.length >= 2
            ? parts[0].charAt(0) + parts[parts.length - 1].charAt(0)
            : display.slice(0, 1);
        el.textContent = initials.toUpperCase();
        el.title = `Hồ sơ cá nhân (${display})`;
      } else {
        el.textContent = "";
      }
    });
    document.querySelectorAll("[data-auth-trigger]").forEach((btn) => {
      btn.hidden = isLoggedIn;
      btn.classList.toggle("hidden", isLoggedIn);
      if (!isLoggedIn) btn.textContent = "Đăng nhập";
    });
    document.querySelectorAll("[data-auth-logout]").forEach((btn) => {
      btn.hidden = !isLoggedIn;
      btn.classList.toggle("hidden", !isLoggedIn);
    });
    document
      .querySelectorAll("[data-nav-link],.sidebar-link,.driver-nav-link")
      .forEach((link) => {
        const active =
          new URL(link.href, location.origin).pathname === location.pathname;
        link.classList.toggle("is-active", active);
        if (active) link.setAttribute("aria-current", "page");
        else link.removeAttribute("aria-current");
      });
  }
  init() {
    this.syncAccount();
    document.addEventListener(
      "error",
      (e) => {
        if (e.target.matches?.("[data-food-image]")) {
          e.target.hidden = true;
          const box = e.target.closest(".food-photo");
          box?.classList.remove("has-image");
          box?.classList.add("is-placeholder");
        }
      },
      true,
    );
    document.addEventListener("keydown", (e) => {
      const modal = document.getElementById("cartModal");
      if (e.key === "Tab" && modal && !modal.hidden) this.trapFocus(e, modal);
    });
    document.querySelectorAll("dialog").forEach((d) =>
      d.addEventListener("click", (e) => {
        if (e.target === d) {
          const r = d.getBoundingClientRect();
          if (
            e.clientX < r.left ||
            e.clientX > r.right ||
            e.clientY < r.top ||
            e.clientY > r.bottom
          )
            d.close();
        }
      }),
    );
  }
}
App.ui = new FrontendUI();

class DishOptionsEditor {
  constructor(root, textarea, initial = { groups: [] }) {
    this.root = root;
    this.textarea = textarea;
    this.groups = structuredClone(initial?.groups || []);
    this.root.addEventListener("input", () => this.collect());
    this.root.addEventListener("click", (e) => {
      const b = e.target.closest("[data-option-action]");
      if (!b) return;
      this.collect();
      const i = Number(b.dataset.group),
        action = b.dataset.optionAction;
      if (action === "add-group")
        this.groups.push({
          name: "",
          required: false,
          min_select: 0,
          max_select: 1,
          options: [{ title: "", price: 0 }],
        });
      if (action === "remove-group") this.groups.splice(i, 1);
      if (action === "add-option")
        this.groups[i].options.push({ title: "", price: 0 });
      if (action === "remove-option" && this.groups[i].options.length > 1)
        this.groups[i].options.splice(Number(b.dataset.option), 1);
      this.render();
    });
    this.render();
  }
  collect() {
    this.groups = this.groups.map((g, i) => {
      const el = this.root.querySelector(`[data-option-group="${i}"]`);
      const min = Number(el.querySelector("[data-group-min]").value);
      return {
        name: el.querySelector("[data-group-name]").value,
        required: min > 0,
        min_select: min,
        max_select: Number(el.querySelector("[data-group-max]").value),
        options: g.options.map((o, j) => {
          const row = el.querySelector(`[data-option-row="${j}"]`);
          return {
            title: row.querySelector("[data-option-title]").value,
            price: Number(row.querySelector("[data-option-price]").value),
          };
        }),
      };
    });
    this.textarea.value = JSON.stringify({ groups: this.groups });
  }
  render() {
    this.root.innerHTML = `<h3>Tùy chọn của món</h3><p class="app-muted">Thêm khẩu phần, mức cay hoặc món ăn kèm. Để trống nếu món không có tùy chọn.</p>${this.groups.map((g, i) => `<fieldset data-option-group="${i}" class="option-editor-group"><div class="app-row"><label class="app-field">Tên nhóm<input data-group-name value="${View.escape(g.name)}" placeholder="Ví dụ: Khẩu phần" maxlength="150" required></label><button type="button" data-option-action="remove-group" data-group="${i}">Xóa nhóm</button></div><div class="app-grid"><label class="app-field">Ít nhất bao nhiêu lựa chọn?<input data-group-min type="number" value="${g.min_select ?? (g.required ? 1 : 0)}" min="0" max="50" required></label><label class="app-field">Nhiều nhất bao nhiêu lựa chọn?<input data-group-max type="number" value="${g.max_select ?? (g.required ? 1 : g.options.length)}" min="1" max="50" required></label></div>${g.options.map((o, j) => `<div class="option-editor-row" data-option-row="${j}"><label class="app-field">Tên lựa chọn<input data-option-title value="${View.escape(o.title)}" placeholder="Ví dụ: Lớn" maxlength="150" required></label><label class="app-field">Giá thêm (đ)<input data-option-price type="number" value="${Number(o.price || 0)}" min="0" step="0.01" required></label><button type="button" aria-label="Xóa lựa chọn ${View.escape(o.title || String(j + 1))}" data-option-action="remove-option" data-group="${i}" data-option="${j}" ${g.options.length <= 1 ? "disabled" : ""}>${View.closeIcon()}</button></div>`).join("")}<button type="button" data-option-action="add-option" data-group="${i}">+ Thêm lựa chọn</button></fieldset>`).join("")}<button type="button" data-option-action="add-group">+ Thêm nhóm tùy chọn</button>`;
    this.textarea.value = JSON.stringify({ groups: this.groups });
  }
}
App.DishOptionsEditor = DishOptionsEditor;
document.addEventListener("DOMContentLoaded", () => App.ui.init());
