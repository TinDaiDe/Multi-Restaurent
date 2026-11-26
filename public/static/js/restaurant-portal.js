class MerchantPortal {
  constructor(root) {
    this.root = root;
    this.page = 1;
    this.orderFilters = {status: "ACTIVE", from_date: "", to_date: ""};
    this.path = location.pathname.split("/").pop();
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
    const q = new URLSearchParams({page: this.page, page_size: 20});
    Object.entries(this.orderFilters).forEach(([k,v]) => { if(v) q.set(k,v); });
    const [data, context] = await Promise.all([
      App.api.get("/api/v1/merchant/orders?" + q),
      this.restaurant ? Promise.resolve({profile:this.restaurant}) : App.api.get("/api/v1/merchant/profile")
    ]);
    this.restaurant = context.profile;
    this.root.innerHTML = `<h1>Đơn hàng của quán</h1><p class="app-panel" data-merchant-identity><strong>${View.escape(this.restaurant.name)}</strong> • Mã quán #${this.restaurant.restaurant_id}<br>${View.escape(this.restaurant.address)}<br><small>Trang này hiển thị đơn thuộc quán đang đăng nhập. Đối chiếu tên quán với chi tiết đơn của khách.</small></p><form data-order-filters class="app-panel"><div class="app-grid"><label class="app-field">Trạng thái<select name="status">${[["ACTIVE","Đang xử lý"],["","Tất cả"],["PENDING_CONFIRMATION","Chờ xác nhận"],["PREPARING","Đang chế biến"],["READY_FOR_PICKUP","Chờ lấy món"],["DELIVERING","Đang giao"],["COMPLETED","Hoàn tất"],["CANCELLED","Đã hủy"],["REJECTED","Bị từ chối"]].map(([v,l]) => `<option value="${v}" ${v===this.orderFilters.status?"selected":""}>${l}</option>`).join("")}</select></label>${View.field("Từ ngày", "from_date", this.orderFilters.from_date, "date")}${View.field("Đến ngày", "to_date", this.orderFilters.to_date, "date")}</div><button type="submit">Lọc đơn hàng</button></form><div class="app-grid">${[
      ["PENDING_CONFIRMATION", "Chờ xác nhận"],
      ["CONFIRMED,PREPARING", "Đang chế biến"],
      ["READY_FOR_PICKUP,WAITING_FOR_DRIVER", "Chờ tài xế"],
      ["PICKED_UP,DELIVERING", "Đang giao"],
      ["COMPLETED,CANCELLED,REJECTED", "Đã kết thúc"],
    ]
      .map(
        ([states, label]) =>
          `<section class="app-card"><h2>${label}</h2>${
            data.orders
              .filter((o) => states.split(",").includes(o.status))
              .map(
                (o) =>
                  `<article class="app-panel"><b>${View.escape(o.order_code)}</b><p>${View.escape(o.customer_name)} • ${View.money(o.total_amount)}</p><p>${View.escape(o.items_summary)}</p><p>${View.escape(o.note)}</p><div class="app-row">${o.status === "PENDING_CONFIRMATION" ? `<button data-order="${o.id}" data-status="PREPARING">Nhận đơn</button><button data-order="${o.id}" data-status="REJECTED">Từ chối</button>` : ["CONFIRMED", "PREPARING"].includes(o.status) ? `<button data-ready="${o.id}">Món đã sẵn sàng</button>` : ""}</div></article>`,
              )
              .join("") || "<p>Chưa có đơn.</p>"
          }</section>`,
      )
      .join("")}</div>${View.pager(data)}`;
    this.root.querySelector("[data-order-filters]").onsubmit = (e) => {
      e.preventDefault(); this.orderFilters = View.values(e.currentTarget); this.page = 1;
      View.run(e.submitter, () => this.orders());
    };
    this.root.onclick = (e) => {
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
              ? prompt("Lý do từ chối đơn?")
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
    this.root.innerHTML = `<div class="app-row"><h1>Quản lý thực đơn</h1><button data-add>Thêm món</button><button data-category-add>Thêm danh mục</button></div><section class="app-panel"><h2>Danh mục món</h2>${cats.categories.map(c => `<div class="app-row"><b>${View.escape(c.name)}</b><span>${c.dish_count} món</span><button data-category-edit="${c.id}">Sửa danh mục</button><button data-category-delete="${c.id}">Xóa danh mục</button></div>`).join("")}</section><div class="app-panel app-overflow"><table class="app-table"><thead><tr><th>Món</th><th>Danh mục</th><th>Giá</th><th>Trạng thái</th><th>Thao tác</th></tr></thead><tbody>${data.dishes.map((d) => `<tr><td>${App.ui.foodImage(d.image_url,d.name,"dish-thumbnail")}${View.escape(d.name)}</td><td>${View.escape(d.category)}</td><td>${View.money(d.price)}</td><td>${d.is_available ? "Đang bán" : "Tạm hết"}</td><td><button data-toggle="${d.id}">${d.is_available ? "Khóa món" : "Mở bán"}</button> <button data-edit="${d.id}">Sửa</button> <button data-delete="${d.id}">Xóa</button></td></tr>`).join("")}</tbody></table></div>`;
    this.root.onclick = (e) => {
      const b = e.target.closest("button");
      if (!b) return;
      View.run(b, async () => {
        if (b.dataset.categoryDelete) {
          if (!confirm("Xóa danh mục trống này?")) return;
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
          if (!confirm("Xóa món khỏi thực đơn?")) return;
          await App.api.delete("/api/v1/merchant/dishes/" + b.dataset.delete);
          await this.menu();
        } else if (b.hasAttribute("data-add") || b.dataset.edit) {
          const d =
            data.dishes.find((x) => x.id === Number(b.dataset.edit)) || {};
          const dialog = View.dialog(
            d.id ? "Sửa món" : "Thêm món",
            `<form>${View.field("Tên món", "name", d.name || "", "text", 'required maxlength="200"')}<label class="app-field">Danh mục<select name="menu_id">${cats.categories.map((c) => `<option value="${c.id}" ${c.id === d.menu_id ? "selected" : ""}>${View.escape(c.name)}</option>`).join("")}</select></label>${View.field("Mô tả", "description", d.description || "", "text", 'maxlength="1000"')}${View.field("Giá gốc", "price", d.base_price || "", "number", 'min="1" step="any" required')}<input type="hidden" name="image_url" value="${View.escape(d.image_url||"")}"><div data-dish-upload></div>${View.field("Thời gian chuẩn bị (phút)", "prep_time_minutes", d.prep_time_minutes || 15, "number", 'min="1" max="240" required')}<div data-option-editor></div><textarea name="options_schema" hidden></textarea><label><input type="checkbox" name="is_available" ${d.is_available !== false ? "checked" : ""}> Còn bán</label><button type="submit">Lưu món</button></form>`,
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
    this.root.innerHTML = `<h1>Thông tin quán</h1><form class="app-panel">${View.field("Tên quán", "name", p.name, "text", "required")}${View.field("Hotline", "phone", p.phone, "tel", "required")}${View.field("Địa chỉ", "address", p.address, "text", 'required minlength="5"')}<input type="hidden" name="latitude" value="${p.latitude}"><input type="hidden" name="longitude" value="${p.longitude}"><div data-store-picker></div><input type="hidden" name="avatar_url" value="${View.escape(p.avatar_url||"")}"><div data-store-upload></div><div class="app-grid">${View.field("Mở cửa", "open_time", p.open_time, "time", "required")}${View.field("Đóng cửa", "close_time", p.close_time, "time", "required")}${View.field("Bán kính giao (km)", "max_delivery_radius_km", p.max_delivery_radius_km, "number", 'step="any" min="0.1" max="50" required')}${View.field("Chuẩn bị (phút)", "prep_time_minutes", p.prep_time_minutes, "number", 'min="1" max="240" required')}</div><label><input type="checkbox" name="is_open" ${p.is_open ? "checked" : ""}> Mở nhận đơn</label><button type="submit" class="app-primary">Lưu thông tin quán</button></form>`;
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
