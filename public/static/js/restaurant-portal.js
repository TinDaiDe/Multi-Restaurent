class MerchantPortal {
  constructor(root) {
    this.root = root;
    const sp = new URLSearchParams(location.search);
    this.page = Math.max(1, Number(sp.get("page")) || 1);
    this.orderFilters = {
      status: sp.has("status") ? sp.get("status") : "ACTIVE",
      from_date: sp.get("from_date") || "",
      to_date: sp.get("to_date") || "",
    };
    this.path = location.pathname.split("/").pop();
    this.activeStage = null;
    this.lastOrdersData = null;
    this.soundEnabled = this.readSoundPref();
    this.knownPendingIds = null;
    this.lastBellAt = 0;
  }
  readSoundPref() {
    try {
      return localStorage.getItem("labep-kitchen-sound") !== "false";
    } catch {
      return true;
    }
  }
  saveSoundPref(enabled) {
    try {
      localStorage.setItem("labep-kitchen-sound", enabled ? "true" : "false");
    } catch {
      // ignore storage errors
    }
  }
  playKitchenBell(force = false) {
    if (!force && !this.soundEnabled) return;
    const nowMs = Date.now();
    if (!force && nowMs - this.lastBellAt < 1500) return;
    try {
      const AudioCtx = window.AudioContext || window.webkitAudioContext;
      if (!AudioCtx) return;
      if (!this.audioCtx) this.audioCtx = new AudioCtx();
      const ctx = this.audioCtx;
      if (ctx.state === "suspended") ctx.resume().catch(() => {});
      const t0 = ctx.currentTime;
      [
        [880, 0, 0.28],
        [1174.66, 0.14, 0.45],
      ].forEach(([freq, offset, dur]) => {
        const osc = ctx.createOscillator();
        const gain = ctx.createGain();
        osc.type = "triangle";
        osc.frequency.setValueAtTime(freq, t0 + offset);
        gain.gain.setValueAtTime(0.0001, t0 + offset);
        gain.gain.exponentialRampToValueAtTime(0.18, t0 + offset + 0.02);
        gain.gain.exponentialRampToValueAtTime(0.0001, t0 + offset + dur);
        osc.connect(gain);
        gain.connect(ctx.destination);
        osc.start(t0 + offset);
        osc.stop(t0 + offset + dur + 0.02);
      });
      this.lastBellAt = nowMs;
    } catch {
      // AudioContext unavailable in headless/restricted environment
    }
  }
  bellButtonHtml() {
    const label = this.soundEnabled
      ? "Chuông báo đơn: Đang bật"
      : "Chuông báo đơn: Đang tắt";
    const icon = this.soundEnabled
      ? '<svg width="15" height="15" viewBox="0 0 24 24" fill="none" aria-hidden="true"><path d="M18 8a6 6 0 1 0-12 0c0 7-3 9-3 9h18s-3-2-3-9ZM13.73 21a2 2 0 0 1-3.46 0" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/></svg>'
      : '<svg width="15" height="15" viewBox="0 0 24 24" fill="none" aria-hidden="true"><path d="M13.73 21a2 2 0 0 1-3.46 0M8.5 5.3A6 6 0 0 1 18 8c0 3.7.8 6 1.6 7.4M6 8c0 7-3 9-3 9h12M3 3l18 18" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/></svg>';
    return `<button type="button" class="app-bell-btn ${this.soundEnabled ? "" : "is-muted"}" data-toggle-bell aria-pressed="${this.soundEnabled}">${icon}<span>${label}</span></button>`;
  }
  async init() {
    if (!View.requireLogin(this.root, "RESTAURANT_MANAGER")) return;
    try {
      await this[this.path === "store-info" ? "profile" : this.path]();
    } catch (e) {
      View.error(this.root, e);
    }
  }
  async orders() {
    const syncUrl = () => {
      const sp = new URLSearchParams();
      if (this.orderFilters.status && this.orderFilters.status !== "ACTIVE") {
        sp.set("status", this.orderFilters.status);
      } else if (this.orderFilters.status === "") {
        sp.set("status", "");
      }
      if (this.orderFilters.from_date) sp.set("from_date", this.orderFilters.from_date);
      if (this.orderFilters.to_date) sp.set("to_date", this.orderFilters.to_date);
      if (this.page > 1) sp.set("page", String(this.page));
      const next = location.pathname + (sp.toString() ? "?" + sp.toString() : "");
      history.replaceState(null, "", next);
    };
    syncUrl();
    const q = new URLSearchParams({page: this.page, page_size: 20});
    Object.entries(this.orderFilters).forEach(([k,v]) => { if(v) q.set(k,v); });
    const [data, context] = await Promise.all([
      App.api.get("/api/v1/merchant/orders?" + q),
      this.restaurant ? Promise.resolve({profile:this.restaurant}) : App.api.get("/api/v1/merchant/profile")
    ]);
    this.restaurant = context.profile;
    const pendingIds = new Set(
      data.orders
        .filter((o) => o.status === "PENDING_CONFIRMATION")
        .map((o) => o.id),
    );
    if (this.knownPendingIds !== null) {
      const hasNewPending = [...pendingIds].some(
        (id) => !this.knownPendingIds.has(id),
      );
      if (hasNewPending) {
        this.playKitchenBell();
        View.toast("Có đơn hàng mới chờ xác nhận!");
      }
    }
    this.knownPendingIds = pendingIds;
    this.lastOrdersData = data;
    this.renderOrdersView(data);
    this.root.querySelector("[data-order-filters]").onsubmit = (e) => {
      e.preventDefault();
      this.orderFilters = View.values(e.currentTarget);
      this.page = 1;
      const statusToStage = {
        PENDING_CONFIRMATION: "pending",
        PREPARING: "preparing",
        READY_FOR_PICKUP: "ready",
        DELIVERING: "delivering",
        COMPLETED: "done",
        CANCELLED: "done",
        REJECTED: "done",
      };
      this.activeStage = statusToStage[this.orderFilters.status] || null;
      View.run(e.submitter, () => this.orders());
    };
    this.root.onclick = (e) => {
      const stageBtn = e.target.closest("[data-stage]");
      if (stageBtn && this.lastOrdersData) {
        this.activeStage = stageBtn.dataset.stage;
        this.renderOrderStages(this.lastOrdersData);
        return;
      }
      const bellBtn = e.target.closest("[data-toggle-bell]");
      if (bellBtn) {
        this.soundEnabled = !this.soundEnabled;
        this.saveSoundPref(this.soundEnabled);
        bellBtn.outerHTML = this.bellButtonHtml();
        if (this.soundEnabled) {
          this.playKitchenBell(true);
          View.toast("Đã bật chuông báo đơn mới.");
        } else {
          View.toast("Đã tắt chuông báo đơn.");
        }
        return;
      }
      const b = e.target.closest("button");
      if (!b || (!b.dataset.page && !b.dataset.ready && !b.dataset.order)) return;
      View.run(b, async () => {
        if (b.dataset.page) { this.page = Number(b.dataset.page); await this.orders(); return; }
        if (b.dataset.ready)
          await App.api.post(
            `/api/v1/merchant/orders/${b.dataset.ready}/ready`,
          );
        else if (b.dataset.order) {
          const reason =
            b.dataset.status === "REJECTED"
              ? await View.prompt("Từ chối đơn hàng", "Lý do từ chối đơn", {
                  placeholder: "Ví dụ: Quán tạm hết nguyên liệu",
                  confirmText: "Từ chối đơn",
                  danger: true,
                })
              : null;
          if (b.dataset.status === "REJECTED" && !reason) return;
          await App.api.patch(
            `/api/v1/merchant/orders/${b.dataset.order}/status`,
            { status: b.dataset.status, reason },
          );
        }
        await this.orders();
        View.toast("Đã cập nhật đơn.");
      });
    };
    if (!this.timer) {
      this.timer = setInterval(() => this.refreshOrders(), 5000);
      if (window.LaBepGPS)
        this.socket = LaBepGPS.createResilientSocket({
          wsPath: "/ws/restaurant/orders",
          token: () => App.api.token,
          pollFn: () => this.refreshOrders(),
          onMessage: (d) => {
            if (d.event === "NEW_ORDER") this.playKitchenBell();
            if (d.event === "NEW_ORDER" || d.event === "ORDER_UPDATED")
              this.refreshOrders();
          },
        });
      window.addEventListener(
        "pagehide",
        () => {
          clearInterval(this.timer);
          this.socket?.close();
        },
        { once: true },
      );
    }
  }
  getOrderStages() {
    return [
      { key: "pending", states: ["PENDING_CONFIRMATION"], label: "Chờ xác nhận" },
      { key: "preparing", states: ["CONFIRMED", "PREPARING"], label: "Đang chế biến" },
      { key: "ready", states: ["READY_FOR_PICKUP", "WAITING_FOR_DRIVER"], label: "Chờ tài xế" },
      { key: "delivering", states: ["PICKED_UP", "DELIVERING"], label: "Đang giao" },
      { key: "done", states: ["COMPLETED", "CANCELLED", "REJECTED"], label: "Đã kết thúc" },
    ];
  }
  renderOrdersView(data) {
    this.root.innerHTML = `<div class="app-row"><h1>Đơn hàng của quán</h1>${this.bellButtonHtml()}</div><p class="app-panel" data-merchant-identity><strong>${View.escape(this.restaurant.name)}</strong> • Mã quán #${this.restaurant.restaurant_id}<br>${View.escape(this.restaurant.address)}<br><small>Trang này hiển thị đơn thuộc quán đang đăng nhập. Đối chiếu tên quán với chi tiết đơn của khách.</small></p><form data-order-filters class="app-panel"><div class="app-grid"><label class="app-field">Trạng thái<select name="status">${[["ACTIVE","Đang xử lý"],["","Tất cả"],["PENDING_CONFIRMATION","Chờ xác nhận"],["PREPARING","Đang chế biến"],["READY_FOR_PICKUP","Chờ lấy món"],["DELIVERING","Đang giao"],["COMPLETED","Hoàn tất"],["CANCELLED","Đã hủy"],["REJECTED","Bị từ chối"]].map(([v,l]) => `<option value="${v}" ${v===this.orderFilters.status?"selected":""}>${l}</option>`).join("")}</select></label>${View.field("Từ ngày", "from_date", this.orderFilters.from_date, "date")}${View.field("Đến ngày", "to_date", this.orderFilters.to_date, "date")}</div><div class="app-actions"><button type="submit">Lọc đơn hàng</button></div></form><div data-order-stages></div>${View.pager(data)}`;
    this.renderOrderStages(data);
  }
  renderOrderStages(data) {
    const stages = this.getOrderStages().map((s) => ({
      ...s,
      orders: data.orders.filter((o) => s.states.includes(o.status)),
    }));
    if (!this.activeStage || !stages.some((s) => s.key === this.activeStage)) {
      const firstNonEmpty = stages.find((s) => s.orders.length > 0);
      this.activeStage = firstNonEmpty ? firstNonEmpty.key : stages[0].key;
    }
    const current = stages.find((s) => s.key === this.activeStage) || stages[0];
    const box = this.root.querySelector("[data-order-stages]");
    if (!box) return;
    box.innerHTML = `<div class="order-stage-tabs" role="tablist" aria-label="Danh mục trạng thái đơn hàng">${stages
      .map(
        (s) =>
          `<button type="button" role="tab" aria-selected="${s.key === current.key}" class="order-stage-tab ${s.key === current.key ? "is-active" : ""} ${s.key === "pending" && s.orders.length > 0 ? "has-urgent" : ""}" data-stage="${s.key}"><span>${s.label}</span><span class="order-stage-count">${s.orders.length}</span></button>`,
      )
      .join("")}</div><section class="app-panel" role="tabpanel"><div class="app-card-header"><h2>${current.label}</h2><span class="app-muted">${current.orders.length} đơn hàng</span></div>${
      current.orders.length
        ? `<div class="order-list">${current.orders
            .map(
              (o) =>
                `<article class="order-row-card"><div class="order-row-info"><div class="order-row-head"><b>${View.escape(o.order_code)}</b>${View.statusBadge(o.status)}</div><p class="order-card-meta">${View.escape(o.customer_name)} • ${View.money(o.total_amount)}</p></div><div class="order-row-items"><p class="order-card-items">${View.escape(o.items_summary)}</p>${o.note ? `<p class="order-card-note">Ghi chú: ${View.escape(o.note)}</p>` : ""}</div>${o.status === "PENDING_CONFIRMATION" || ["CONFIRMED", "PREPARING"].includes(o.status) ? `<div class="order-row-actions"><div class="app-actions">${o.status === "PENDING_CONFIRMATION" ? `<button type="button" class="app-primary" data-order="${o.id}" data-status="PREPARING">Nhận đơn</button><button type="button" class="app-danger-soft" data-order="${o.id}" data-status="REJECTED">Từ chối</button>` : `<button type="button" class="app-primary" data-ready="${o.id}">Món đã sẵn sàng</button>`}</div></div>` : ""}</article>`,
            )
            .join("")}</div>`
        : '<p class="app-muted">Chưa có đơn hàng nào trong mục này.</p>'
    }</section>`;
  }
  async refreshOrders() {
    if (this.loading || this.root.querySelector("[data-order-filters]")?.contains(document.activeElement)) return;
    this.loading = true;
    try {
      await this.orders();
    } catch (e) {
      View.toast(e.message);
    } finally {
      this.loading = false;
    }
  }
  async menu() {
    const [data, cats] = await Promise.all([
      App.api.get("/api/v1/merchant/dishes"),
      App.api.get("/api/v1/merchant/categories"),
    ]);
    this.root.innerHTML = `<div class="app-row"><h1>Quản lý thực đơn</h1><div class="app-actions" style="margin-top:0"><button class="app-primary" data-add>Thêm món</button><button data-category-add>Thêm danh mục</button></div></div><section class="app-panel"><h2>Danh mục món</h2>${cats.categories.map(c => `<div class="app-row"><div><b>${View.escape(c.name)}</b> <span class="app-muted">(${c.dish_count} món)</span></div><div class="app-actions" style="margin-top:0"><button data-category-edit="${c.id}">Sửa danh mục</button><button class="app-danger-soft" data-category-delete="${c.id}">Xóa danh mục</button></div></div>`).join("")}</section><div class="app-panel app-overflow"><table class="app-table app-table--cards"><thead><tr><th>Món</th><th>Danh mục</th><th>Giá</th><th>Trạng thái</th><th>Thao tác</th></tr></thead><tbody>${data.dishes.map((d) => `<tr><td data-label="Món"><div class="menu-dish-cell">${App.ui.foodImage(d.image_url,d.name,"dish-thumbnail")}<span>${View.escape(d.name)}</span></div></td><td data-label="Danh mục">${View.escape(d.category)}</td><td data-label="Giá">${View.money(d.price)}</td><td data-label="Trạng thái"><span class="app-badge menu-status-badge ${d.is_available ? "app-badge--done" : "app-badge--cancelled"}">${d.is_available ? "Đang bán" : "Tạm hết"}</span></td><td data-label="Thao tác"><div class="menu-actions-grid"><button data-toggle="${d.id}">${d.is_available ? "Khóa món" : "Mở bán"}</button><button data-edit="${d.id}">Sửa</button><button class="app-danger-soft" data-delete="${d.id}">Xóa</button></div></td></tr>`).join("")}</tbody></table></div>`;
    this.root.onclick = (e) => {
      const b = e.target.closest("button");
      if (!b) return;
      View.run(b, async () => {
        if (b.dataset.categoryDelete) {
          if (
            !(await View.confirm(
              "Xóa danh mục trống?",
              "Danh mục này sẽ bị xóa khỏi thực đơn của quán.",
              { confirmText: "Xóa danh mục", danger: true },
            ))
          )
            return;
          await App.api.delete("/api/v1/merchant/categories/" + b.dataset.categoryDelete);
          await this.menu();
        } else if (b.hasAttribute("data-category-add") || b.dataset.categoryEdit) {
          const c = cats.categories.find(x => x.id === Number(b.dataset.categoryEdit)) || {};
          const dialog = View.dialog(c.id ? "Sửa danh mục" : "Thêm danh mục", `<form>${View.field("Tên danh mục","name",c.name || "","text",'required maxlength="150"')}${View.field("Mô tả","description",c.description || "","text",'maxlength="500"')}${View.field("Thứ tự hiển thị","display_order",c.display_order || 0,"number",'min="0" max="1000" required')}<button type="submit">Lưu danh mục</button></form>`);
          dialog.querySelector("form").onsubmit = (ev) => {
            ev.preventDefault(); const body = View.values(ev.currentTarget); body.display_order = Number(body.display_order);
            View.run(ev.submitter, async () => {
              if(c.id) await App.api.put("/api/v1/merchant/categories/" + c.id, body);
              else await App.api.post("/api/v1/merchant/categories", body);
              dialog.close(); await this.menu();
            });
          };
        } else if (b.dataset.toggle) {
          const d = data.dishes.find((x) => x.id === Number(b.dataset.toggle));
          await App.api.patch(`/api/v1/merchant/dishes/${d.id}/availability`, {
            is_available: !d.is_available,
          });
          await this.menu();
        } else if (b.dataset.delete) {
          if (
            !(await View.confirm(
              "Xóa món khỏi thực đơn?",
              "Món ăn sẽ bị ẩn khỏi thực đơn của quán.",
              { confirmText: "Xóa món", danger: true },
            ))
          )
            return;
          await App.api.delete("/api/v1/merchant/dishes/" + b.dataset.delete);
          await this.menu();
        } else if (b.hasAttribute("data-add") || b.dataset.edit) {
          const d =
            data.dishes.find((x) => x.id === Number(b.dataset.edit)) || {};
          const dialog = View.dialog(
            d.id ? "Sửa món" : "Thêm món",
            `<form>${View.field("Tên món", "name", d.name || "", "text", 'required maxlength="200"')}<label class="app-field">Danh mục<select name="menu_id">${cats.categories.map((c) => `<option value="${c.id}" ${c.id === d.menu_id ? "selected" : ""}>${View.escape(c.name)}</option>`).join("")}</select></label>${View.field("Mô tả", "description", d.description || "", "text", 'maxlength="1000"')}${View.field("Giá gốc", "price", d.base_price || "", "number", 'min="1" step="any" required')}<input type="hidden" name="image_url" value="${View.escape(d.image_url||"")}"><div data-dish-upload></div>${View.field("Thời gian chuẩn bị (phút)", "prep_time_minutes", d.prep_time_minutes || 15, "number", 'min="1" max="240" required')}<div data-option-editor></div><textarea name="options_schema" hidden></textarea><label class="app-option"><input type="checkbox" name="is_available" ${d.is_available !== false ? "checked" : ""}> Còn bán</label><div class="app-actions"><button type="submit" class="app-primary">Lưu món</button></div></form>`,
          );
          const uploader=new App.ImageUploader(dialog.querySelector('[data-dish-upload]'),dialog.querySelector('[name=image_url]'),'dish');
          new App.DishOptionsEditor(
            dialog.querySelector("[data-option-editor]"),
            dialog.querySelector("[name=options_schema]"),
            d.options_schema || { groups: [] },
          );
          dialog.querySelector("form").onsubmit = (ev) => {
            ev.preventDefault();
            const form = ev.currentTarget;
            View.run(ev.submitter, async () => {
              await uploader.ensureUploaded();
              const v = View.values(form),
                body = {
                  name: v.name,
                  menu_id: Number(v.menu_id),
                  description: v.description,
                  price: Number(v.price),
                  image_url: v.image_url || null,
                  prep_time_minutes: Number(v.prep_time_minutes),
                  options_schema: JSON.parse(v.options_schema),
                  is_available: form.elements.is_available.checked,
                };
              if (d.id)
                await App.api.put("/api/v1/merchant/dishes/" + d.id, body);
              else await App.api.post("/api/v1/merchant/dishes", body);
              dialog.close();
              await this.menu();
              View.toast("Đã lưu món vào hệ thống.");
            });
          };
        }
      });
    };
  }
  async profile() {
    const { profile: p } = await App.api.get("/api/v1/merchant/profile");
    this.root.innerHTML = `<h1>Thông tin quán</h1><form class="app-panel"><div class="app-grid">${View.field("Tên quán", "name", p.name, "text", "required")}${View.field("Hotline", "phone", p.phone, "tel", "required")}</div>${View.field("Địa chỉ", "address", p.address, "text", 'required minlength="5"')}<input type="hidden" name="latitude" value="${p.latitude}"><input type="hidden" name="longitude" value="${p.longitude}"><div data-store-picker></div><input type="hidden" name="avatar_url" value="${View.escape(p.avatar_url||"")}"><div data-store-upload></div><div class="app-grid-4">${View.field("Mở cửa", "open_time", p.open_time, "time", "required")}${View.field("Đóng cửa", "close_time", p.close_time, "time", "required")}${View.field("Bán kính giao (km)", "max_delivery_radius_km", p.max_delivery_radius_km, "number", 'step="any" min="0.1" max="50" required')}${View.field("Chuẩn bị (phút)", "prep_time_minutes", p.prep_time_minutes, "number", 'min="1" max="240" required')}</div><label class="app-option"><input type="checkbox" name="is_open" ${p.is_open ? "checked" : ""}> Mở nhận đơn</label><div class="app-actions"><button type="submit" class="app-primary">Lưu thông tin quán</button></div></form>`;
    const storeForm=this.root.querySelector('form');
    const storePicker=new App.LocationPicker(this.root.querySelector('[data-store-picker]'),{address:storeForm.elements.address,latitude:storeForm.elements.latitude,longitude:storeForm.elements.longitude});
    const storeImage=new App.ImageUploader(this.root.querySelector('[data-store-upload]'),storeForm.elements.avatar_url,'restaurant');
    this.root.querySelector("form").onsubmit = (e) => {
      e.preventDefault();
      const f = e.currentTarget;
      View.run(e.submitter, async () => {
        storePicker.require();await storeImage.ensureUploaded();
        const v = View.values(f);
        [
          "latitude",
          "longitude",
          "max_delivery_radius_km",
          "prep_time_minutes",
        ].forEach((k) => (v[k] = Number(v[k])));
        v.is_open = f.elements.is_open.checked;
        v.avatar_url=v.avatar_url||null;
        await App.api.put("/api/v1/merchant/profile", v);
        View.toast("Đã lưu thông tin quán.");
      });
    };
  }
  async revenue() {
    this.root.innerHTML = `<h1>Lịch sử & doanh thu</h1><form class="app-panel"><div class="app-grid">${View.field("Từ ngày", "from_date", "", "date")}${View.field("Đến ngày", "to_date", "", "date")}<label class="app-field">Ca<select name="shift"><option value="all">Tất cả</option><option value="morning">Sáng</option><option value="afternoon">Chiều</option><option value="evening">Tối</option></select></label></div><button type="submit">Lọc doanh thu</button></form><div data-results></div>`;
    const form = this.root.querySelector("form");
    const load = async () => {
      const v = View.values(form),
        q = new URLSearchParams();
      Object.entries(v).forEach(([k, x]) => {
        if (x) q.set(k, x);
      });
      const d = await App.api.get("/api/v1/merchant/analytics/revenue?" + q);
      this.root.querySelector("[data-results]").innerHTML =
        `<div class="app-panel"><p>${d.orders_count} đơn • Tổng bán: ${View.money(d.gross_revenue)} • Phí sàn: ${View.money(d.platform_commission)} • Thực nhận: ${View.money(d.net_payout)}</p><p>Ví quán: ${View.money(d.wallet_balance)}</p>${d.orders.map((o) => `<p>${View.escape(o.order_code)} • ${View.escape(o.time)} • ${View.money(o.subtotal)}</p>`).join("")}</div>`;
    };
    form.onsubmit = (e) => {
      e.preventDefault();
      View.run(e.submitter, load);
    };
    await load();
  }
}
document.addEventListener("DOMContentLoaded", () => {
  const root = document.querySelector("[data-merchant-view]");
  if (root) new MerchantPortal(root).init();
});
