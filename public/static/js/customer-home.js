class CustomerHome {
  constructor() {
    this.page = 1;
    this.category = "";
    this.generation = 0;
    this.selection = 0;
    this.selectedId = null;
    this.detail = document.getElementById("detail");
    this.mobile = matchMedia("(max-width: 959px)");
  }
  async init() {
    let timer;
    document.getElementById("search").oninput = () => {
      clearTimeout(timer);
      timer = setTimeout(() => {
        this.page = 1;
        this.load();
      }, 250);
    };
    document.getElementById("sort").onchange = () => {
      this.page = 1;
      this.load();
    };
    document.getElementById("categories").onclick = (e) => {
      const b = e.target.closest("[data-category]");
      if (b) {
        this.category = b.dataset.category;
        this.page = 1;
        this.load();
      }
    };
    document.getElementById("grid").onclick = (e) => {
      const b = e.target.closest("[data-dish]");
      if (b) this.select(b.dataset.dish, true);
    };
    document.getElementById("homePager").onclick = (e) => {
      const p = e.target.closest("[data-page]");
      if (p && !p.disabled) {
        this.page = Number(p.dataset.page);
        this.load();
      }
    };
    document.getElementById("detailBackdrop").onclick = () => this.close();
    document.addEventListener("keydown", (e) => {
      if (
        e.key === "/" &&
        !e.ctrlKey &&
        !e.metaKey &&
        !["INPUT", "TEXTAREA", "SELECT"].includes(
          document.activeElement.tagName,
        )
      ) {
        e.preventDefault();
        document.getElementById("search").focus();
      }
      if (e.key === "Escape" && !document.querySelector("dialog[open]")) this.close();
      if (
        e.key === "Tab" && !document.querySelector("dialog[open]") &&
        this.mobile.matches &&
        this.detail.classList.contains("is-open")
      )
        App.ui.trapFocus(e, this.detail);
    });
    this.mobile.addEventListener("change", () => this.close());
    this.featured();
    await this.load();
  }
  async featured() {
    const root = document.getElementById("featuredRestaurants");
    try {
      const data = await App.api.get(
        "/api/v1/customer/restaurants/featured?limit=6",
      );
      root.innerHTML = data.items
        .map(
          (r) =>
            `<a href="/restaurant/${r.id}" title="Xem thực đơn ${View.escape(r.name)}">${View.escape(r.name)} <span>★ ${r.rating_avg}</span></a>`,
        )
        .join("");
      root.parentElement.hidden = !data.items.length;
    } catch {
      root.parentElement.hidden = true;
    }
  }
  async load() {
    const gen = ++this.generation;
    const results = document.getElementById("foodResults");
    results.setAttribute("aria-busy", "true");
    try {
      const q = new URLSearchParams({
        q: document.getElementById("search").value,
        sort: document.getElementById("sort").value,
        page: this.page,
        limit: 12,
      });
      if (this.category) q.set("category", this.category);
      const data = await App.api.get(
        "/api/v1/customer/dishes/recommended?" + q,
      );
      if (gen !== this.generation) return;
      document.getElementById("categories").innerHTML = ["", ...data.categories]
        .map(
          (c) =>
            `<button type="button" data-category="${View.escape(c)}" aria-pressed="${c === this.category}" class="${c === this.category ? "active" : ""}">${View.escape(c || "Tất cả")}</button>`,
        )
        .join("");
      document.getElementById("resultCount").textContent =
        `${data.total} món để bạn lựa chọn`;
      document.getElementById("grid").innerHTML =
        data.items
          .map(
            (d) =>
              `<button type="button" class="food-card" data-dish="${d.id}" aria-pressed="${Number(d.id) === Number(this.selectedId)}" aria-label="Xem ${View.escape(d.name)}">${App.ui.foodImage(d.image_url, d.name)}<div class="food-card-body"><span class="food-shop">${View.escape(d.restaurant.name)}</span><h3>${View.escape(d.name)}</h3><div class="food-meta"><span>★ ${d.restaurant.rating_avg}</span><span>${d.prep_time_minutes || d.restaurant.prep_time_minutes} phút chuẩn bị</span></div><div class="food-card-bottom"><b>${View.money(d.price)}</b><span aria-hidden="true">↗</span></div></div></button>`,
          )
          .join("") ||
        '<div class="empty-state"><h3>Chưa tìm thấy món phù hợp</h3><p>Thử một từ khóa hoặc danh mục khác nhé.</p></div>';
      const pager = document.getElementById("homePager");
      pager.innerHTML = data.total_pages > 1 ? View.pager(data) : "";
      pager.hidden = data.total_pages <= 1;
      results.scrollTop = 0;
      if (data.items.length) this.select(data.items[0].id, false);
      else this.clearSelection();
    } catch (e) {
      if (gen === this.generation) {
        View.error(document.getElementById("grid"), e);
        this.clearSelection();
      }
    } finally {
      if (gen === this.generation) results.setAttribute("aria-busy", "false");
    }
  }
  clearSelection() {
    this.selection++;
    this.selectedId = null;
    this.detail.innerHTML =
      '<div class="detail-empty"><span aria-hidden="true">♧</span><h2>Chọn một món ngon</h2><p>Thông tin món và thực đơn quán sẽ hiện ở đây.</p></div>';
  }
  async select(id, reveal = false) {
    const gen = ++this.selection;
    try {
      const d = await App.api.get("/api/v1/customer/dishes/" + id);
      if (gen !== this.selection) return;
      this.selectedId = d.id;
      document
        .querySelectorAll("[data-dish]")
        .forEach((b) =>
          b.setAttribute(
            "aria-pressed",
            String(Number(b.dataset.dish) === Number(d.id)),
          ),
        );
      App.DishDetailPanel.render(this.detail,d,{onClose:()=>this.close(),onRestaurant:()=>App.RestaurantBrowser.open(d.restaurant_id,d.id,id=>this.select(id,false))});
      if (reveal && this.mobile.matches) {
        this.returnFocus = document.activeElement;
        this.detail.classList.add("is-open");
        this.detail.setAttribute("role", "dialog");
        this.detail.setAttribute("aria-modal", "true");
        document.getElementById("detailBackdrop").hidden = false;
        document.body.classList.add("detail-open");
        this.detail.querySelector(".detail-close").focus();
      }

    } catch (e) {
      if (gen === this.selection) View.toast(e.message);
    }
  }
  close() {
    const wasOpen = this.detail.classList.contains("is-open");
    this.detail.classList.remove("is-open");
    this.detail.removeAttribute("role");
    this.detail.removeAttribute("aria-modal");
    document.getElementById("detailBackdrop").hidden = true;
    document.body.classList.remove("detail-open");
    if (wasOpen && this.mobile.matches && this.returnFocus?.isConnected)
      this.returnFocus.focus();
  }
}
document.addEventListener("DOMContentLoaded", () => {
  if (document.getElementById("foodResults")) new CustomerHome().init();
});
