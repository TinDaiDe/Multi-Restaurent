class DishPicker {
  constructor(root, dish, item = null, saved = null) {
    root.classList.add("dish-picker");
    root.innerHTML = `<form>${(dish.options_schema?.groups || []).map((g, i) => `<fieldset><legend>${View.escape(g.name)} ${g.required ? "(bắt buộc)" : ""}</legend>${!g.required && (g.max_select ?? g.options.length) === 1 ? `<label class="app-option"><input type="radio" name="option_${i}" value="" ${!item?.selected_toppings?.some((s) => s.group === g.name) ? "checked" : ""}>Không thêm</label>` : ""}${g.options.map((o) => `<label class="app-option"><input type="${(g.max_select ?? (g.required ? 1 : g.options.length)) === 1 ? "radio" : "checkbox"}" name="option_${i}" value="${View.escape(o.title)}" ${(item?.selected_toppings || []).some((s) => s.group === g.name && s.option === o.title) ? "checked" : ""}>${View.escape(o.title)} (+${View.money(o.price)})</label>`).join("")}</fieldset>`).join("")}${View.field("Số lượng", "quantity", item?.quantity || 1, "number", 'min="1" max="99" required')}${View.field("Ghi chú", "note", item?.note || "", "text", 'maxlength="255"')}<button type="submit" class="app-primary">${item ? "Lưu thay đổi" : "Thêm vào giỏ"}</button></form>`;
    const formEl = root.querySelector("form");
    const submit = formEl.querySelector('[type="submit"]');
    const updateTotal = () => {
      const qty = Number(formEl.elements.quantity.value || 1);
      let surcharge = 0;
      (dish.options_schema?.groups || []).forEach((g, i) => {
        formEl
          .querySelectorAll(`[name="option_${i}"]:checked`)
          .forEach((el) => {
            surcharge += Number(
              g.options.find((o) => o.title === el.value)?.price || 0,
            );
          });
      });
      submit.textContent = `${item ? "Lưu thay đổi" : "Thêm vào giỏ"} · ${View.money((Number(dish.price) + surcharge) * qty)}`;
    };
    formEl.addEventListener("input", updateTotal);
    updateTotal();
    root.querySelector("form").onsubmit = (e) => {
      e.preventDefault();
      const form = e.currentTarget;
      View.run(e.submitter, async () => {
        if (!App.api.token) {
          window.location.href = "/login";
          return;
        }
        const v = View.values(form),
          selected_toppings = [];
        (dish.options_schema?.groups || []).forEach((g, i) => {
          const picked = [
            ...form.querySelectorAll(`[name="option_${i}"]:checked`),
          ].filter((x) => x.value !== "");
          const min = g.min_select ?? (g.required ? 1 : 0),
            max = g.max_select ?? (g.required ? 1 : g.options.length);
          if (picked.length < min || picked.length > max)
            throw new Error(`${g.name}: chọn từ ${min} đến ${max} mục.`);
          picked.forEach((x) =>
            selected_toppings.push({ group: g.name, option: x.value }),
          );
        });
        const body = {
          quantity: Number(v.quantity),
          selected_toppings,
          note: v.note,
        };
        if (item)
          await App.api.put("/api/v1/customer/cart/items/" + item.id, body);
        else
          try {
            await App.api.post("/api/v1/customer/cart/items", {
              dish_id: dish.id,
              ...body,
            });
          } catch (err) {
            if (
              err.status === 409 &&
              err.message.includes("quán khác") &&
              (await View.confirm(
                "Đổi quán trong giỏ hàng?",
                "Giỏ hàng hiện có món từ quán khác. Xóa giỏ cũ để thêm món này?",
                { confirmText: "Đổi quán & thêm", danger: true },
              ))
            ) {
              await App.api.delete("/api/v1/customer/cart");
              await App.api.post("/api/v1/customer/cart/items", {
                dish_id: dish.id,
                ...body,
              });
            } else throw err;
          }
        window.dispatchEvent(new Event("cart-changed"));
        View.toast("Đã cập nhật giỏ hàng.");
        saved?.();
      });
    };
  }
}
App.DishPicker = DishPicker;

class DishDetailPanel {
  static render(root,dish,{onClose,onRestaurant,panelId='dishPanel'}={}) {
    root.innerHTML=`<div class="detail-heading"><div><span class="eyebrow">MÓN BẠN ĐANG CHỌN</span><b>${View.escape(dish.restaurant.name)}</b></div>${onClose?`<button type="button" class="detail-close" aria-label="Đóng thông tin món ăn">${View.closeIcon()}</button>`:''}</div>${onRestaurant?'<button type="button" data-restaurant-details class="restaurant-details-link"><span>Chi tiết nhà hàng</span><span aria-hidden="true">↗</span></button>':''}<div class="detail-scroll" tabindex="0"><section id="${panelId}" class="dish-panel">${App.ui.foodImage(dish.image_url,dish.name,'detail-food-photo')}<div class="selected-dish"><div class="selected-dish-title"><h2>${View.escape(dish.name)}</h2><b>${View.money(dish.price)}</b></div><p>${View.escape(dish.description||'Được chuẩn bị khi bạn đặt món.')}</p><div class="selected-dish-meta"><span>★ ${dish.restaurant.rating_avg}</span><span>${dish.prep_time_minutes||dish.restaurant.prep_time_minutes} phút chuẩn bị</span></div><div data-picker></div></div></section></div>`;
    new DishPicker(root.querySelector('[data-picker]'),dish);
    const form=root.querySelector('form');form.id='dish-detail-form-'+(++this.counter);
    const submit=form.querySelector('[type=submit]');submit.setAttribute('form',form.id);
    if(dish.is_available===false||dish.restaurant.is_open===false){submit.disabled=true;submit.textContent=dish.restaurant.is_open===false?'Quán đang đóng cửa':'Món đang tạm hết';}
    const action=document.createElement('div');action.className='detail-action';action.append(submit);root.append(action);
    if(onClose)root.querySelector('.detail-close').onclick=onClose;
    if(onRestaurant)root.querySelector('[data-restaurant-details]').onclick=()=>View.run(root.querySelector('[data-restaurant-details]'),onRestaurant);
  }
}
DishDetailPanel.counter=0;
class RestaurantBrowser {
  static async open(restaurantId,initialDishId,onSelect=null) {
    const browser=new RestaurantBrowser(restaurantId,initialDishId,onSelect);await browser.show();return browser;
  }
  constructor(restaurantId,initialDishId,onSelect){this.id=restaurantId;this.initialDishId=initialDishId;this.onSelect=onSelect;this.seq=0;}
  async show() {
    const opener=document.activeElement;
    this.dialog=View.dialog('Chi tiết nhà hàng','<p class="restaurant-loading">Đang tải thông tin quán và thực đơn…</p>');
    this.dialog.classList.add('restaurant-dialog');
    this.dialog.addEventListener('close',()=>{this.seq++;const target=opener?.isConnected?opener:document.querySelector('#detail [data-restaurant-details]');target?.focus();},{once:true});
    try {
      const menu=await App.api.get(`/api/v1/customer/restaurants/${this.id}/menu`);
      if(!this.dialog.open)return;
      this.restaurant=menu.restaurant;
      const r=this.restaurant;this.dialog.querySelector('h2').textContent=r.name;
      const body=document.createElement('div');body.className='restaurant-browser-grid';
      body.innerHTML=`<section class="restaurant-menu-scroll" aria-label="Thông tin và thực đơn nhà hàng"><header class="restaurant-profile">${App.ui.foodImage(r.banner_url||r.avatar_url,r.name,'restaurant-cover')}<div class="restaurant-profile-copy"><span class="eyebrow">TỪ CĂN BẾP NÀY</span><h2>${View.escape(r.name)}</h2><div class="app-row"><span class="status-pill">${r.is_open?'Đang mở cửa':'Đang đóng cửa'}</span><b>★ ${r.rating_avg}</b><span>${r.rating_count} đánh giá</span></div><div class="restaurant-info-grid"><div><span>Địa chỉ</span><p>${View.escape(r.address)}</p></div><div><span>Giờ phục vụ</span><p>${View.escape(r.opening_time?.slice(0,5))} – ${View.escape(r.closing_time?.slice(0,5))}</p></div><div><span>Liên hệ</span><p><a href="tel:${View.escape(r.phone)}">${View.escape(r.phone)}</a></p></div><div><span>Giao hàng</span><p>Trong phạm vi ${r.max_delivery_radius_km} km · chuẩn bị khoảng ${r.prep_time_minutes} phút</p></div></div></div></header><nav class="restaurant-category-nav" aria-label="Danh mục thực đơn">${menu.categories.map(c=>`<button type="button" data-category-jump="${c.id}">${View.escape(c.name)}</button>`).join('')}</nav><div class="restaurant-menu-content">${menu.categories.map(c=>`<section class="restaurant-menu-category" data-menu-category="${c.id}"><h3>${View.escape(c.name)}</h3><div class="restaurant-food-grid">${c.dishes.map(d=>`<button type="button" class="food-card" data-popup-dish="${d.id}" aria-pressed="false" ${!d.is_available||!r.is_open?'disabled':''}>${App.ui.foodImage(d.image_url,d.name)}<div class="food-card-body"><h4>${View.escape(d.name)}</h4><p>${View.escape(d.description||'Món ngon được chuẩn bị khi bạn đặt.')}</p><div class="food-card-bottom"><b>${View.money(d.price)}</b><span>${d.is_available?'Chọn món ↗':'Tạm hết món'}</span></div></div></button>`).join('')}</div></section>`).join('')||'<p>Quán chưa có món để hiển thị.</p>'}</div></section><aside class="restaurant-dish-side" aria-label="Chi tiết món đang chọn"><button type="button" data-browser-back>← Trở lại thực đơn</button><div class="restaurant-side-inner"><div class="detail-empty"><h3>Chọn món bạn thích</h3><p>Tùy chọn và giá món sẽ hiện ở đây.</p></div></div></aside>`;
      this.dialog.querySelector('.restaurant-loading').replaceWith(body);
      body.querySelector('[data-browser-back]').onclick=()=>body.classList.remove('showing-dish');
      body.querySelector('.restaurant-menu-scroll').onclick=e=>{
        const category=e.target.closest('[data-category-jump]');
        if(category){const section=body.querySelector(`[data-menu-category="${category.dataset.categoryJump}"]`);const left=body.querySelector('.restaurant-menu-scroll');left.scrollTo({top:left.scrollTop+section.getBoundingClientRect().top-left.getBoundingClientRect().top-60,behavior:'smooth'});}
        const dish=e.target.closest('[data-popup-dish]');if(dish&&!dish.disabled)View.run(dish,()=>this.select(dish.dataset.popupDish,true));
      };
      const dishes=menu.categories.flatMap(c=>c.dishes);
      const initial=dishes.find(d=>d.id===Number(this.initialDishId))||dishes.find(d=>d.is_available)||dishes[0];
      if(initial)await this.select(initial.id,false);
    }catch(e){if(this.dialog.open)View.error(this.dialog.querySelector('.restaurant-loading')||this.dialog.querySelector('.restaurant-side-inner'),e);}
  }
  async select(id,fromUser) {
    const seq=++this.seq;const d=await App.api.get(`/api/v1/customer/dishes/${id}`);
    if(seq!==this.seq||!this.dialog.open)return;
    const body=this.dialog.querySelector('.restaurant-browser-grid');
    body.querySelectorAll('[data-popup-dish]').forEach(b=>b.setAttribute('aria-pressed',String(Number(b.dataset.popupDish)===d.id)));
    DishDetailPanel.render(body.querySelector('.restaurant-side-inner'),d,{panelId:'restaurantDishPanel'});
    this.dialog.dataset.selectedDish=d.id;
    if(fromUser){body.classList.add('showing-dish');if(this.onSelect)Promise.resolve(this.onSelect(d.id)).catch(e=>View.toast(e.message));}
  }
}
App.DishDetailPanel=DishDetailPanel;App.RestaurantBrowser=RestaurantBrowser;

class CustomerPortal {
  constructor(root) {
    this.root = root;
    const sp = new URLSearchParams(location.search);
    this.page = Math.max(1, Number(sp.get("page")) || 1);
    this.status = sp.get("status") || "";
  }
  async init() {
    try {
      const v = this.root.dataset.customerView;
      if (v !== "menu" && !View.requireLogin(this.root, "CUSTOMER")) return;
      await this[v]();
    } catch (e) {
      View.error(this.root, e);
    }
  }
  async menu() {
    const id = location.pathname.split("/").pop(),
      m = await App.api.get(`/api/v1/customer/restaurants/${id}/menu`),
      r = m.restaurant;
    this.root.innerHTML = `<h1>${View.escape(r.name)}</h1><p>${View.escape(r.address)} • ★ ${r.rating_avg} • ${r.is_open ? "Mở cửa" : "Đóng cửa"}</p><p class="delivery-policy">Quán nhận giao trong phạm vi ${r.max_delivery_radius_km} km.</p><nav class="app-row">${m.categories.map((c) => `<a href="#category-${c.id}">${View.escape(c.name)}</a>`).join("")}</nav>${m.categories.map((c) => `<h2 id="category-${c.id}">${View.escape(c.name)}</h2><div class="app-grid">${c.dishes.map((d) => `<article class="app-card restaurant-dish-card">${App.ui.foodImage(d.image_url,d.name,"menu-food-photo")}<div class="restaurant-dish-body"><h3>${View.escape(d.name)}</h3><p class="restaurant-dish-desc">${View.escape(d.description||"Món ngon được chuẩn bị khi bạn đặt.")}</p><div class="restaurant-dish-footer"><b class="restaurant-dish-price">${View.money(d.price)}</b><button type="button" class="restaurant-dish-btn" data-dish="${d.id}" ${!r.is_open || !d.is_available ? "disabled" : ""}>${!r.is_open ? "Đóng cửa" : !d.is_available ? "Tạm hết" : "+ Tùy biến & thêm"}</button></div></div></article>`).join("")}</div>`).join("")}`;
    this.root.onclick = (e) => {
      const b = e.target.closest("[data-dish]");
      if (b)
        View.run(b, async () => {
          await App.RestaurantBrowser.open(id,Number(b.dataset.dish));
        });
    };
  }
  async cart() {
    const q = await App.api.get("/api/v1/customer/cart");
    const cartRestName = q.restaurant_name ? `<p class="app-muted" style="margin:0 0 12px;">Quán: <strong>${View.escape(q.restaurant_name)}</strong></p>` : "";
    this.root.innerHTML = `<h1>Giỏ hàng</h1><div class="app-panel">${cartRestName}${q.items.map((i) => {
      const itemRest = i.restaurant_name || q.restaurant_name;
      return `<article class="app-row cart-item-row"><div class="cart-item-main">${App.ui.foodImage(i.image_url, i.name, "cart-item-thumb")}<div><b>${View.escape(i.name)}</b>${itemRest ? `<div class="app-muted" style="font-size:12px;">${View.escape(itemRest)}</div>` : ""}<p>${View.escape((i.selected_toppings || []).map((t) => t.option).join(", "))}${i.note ? ` • ${View.escape(i.note)}` : ""}</p><p>${View.money(i.line_total)}</p>${i.issues?.length ? `<p class="app-error">${View.escape(i.issues.join("; "))}</p>` : ""}</div></div><div class="app-actions" style="margin-top:0"><button aria-label="Giảm số lượng ${View.escape(i.name)}" data-qty="${i.id}" data-next="${i.quantity - 1}" ${i.quantity <= 1 ? "disabled" : ""}>−</button> <span>${i.quantity}</span> <button aria-label="Tăng số lượng ${View.escape(i.name)}" data-qty="${i.id}" data-next="${i.quantity + 1}" ${i.quantity >= 99 ? "disabled" : ""}>+</button> <button data-edit="${i.id}">Tùy chọn</button> <button class="app-danger-soft" data-remove="${i.id}">Xóa</button></div></article>`;
    }).join("") || "<p>Giỏ đang trống.</p>"}<hr><p>Tạm tính: ${View.money(q.subtotal)}</p><p>Phí giao dự kiến: ${View.money(q.estimated_delivery_fee)}; chốt theo địa chỉ khi thanh toán.</p>${q.items.length ? '<div class="app-actions"><button class="app-danger-soft" data-clear>Xóa giỏ</button><a href="/checkout" class="app-button app-primary">Tiến hành đặt hàng →</a></div>' : ""}</div>`;
    this.root.onclick = (e) => {
      const b = e.target.closest("button");
      if (!b) return;
      View.run(b, async () => {
        if (b.dataset.qty)
          await App.api.put("/api/v1/customer/cart/items/" + b.dataset.qty, {
            quantity: Number(b.dataset.next),
          });
        else if (b.dataset.remove)
          await App.api.delete(
            "/api/v1/customer/cart/items/" + b.dataset.remove,
          );
        else if (b.hasAttribute("data-clear")) {
          if (
            !(await View.confirm(
              "Xóa toàn bộ giỏ hàng?",
              "Tất cả món đang chọn trong giỏ sẽ bị xóa.",
              { confirmText: "Xóa giỏ", danger: true },
            ))
          )
            return;
          await App.api.delete("/api/v1/customer/cart");
        } else if (b.dataset.edit) {
          const i = q.items.find((x) => x.id === Number(b.dataset.edit)),
            d = await App.api.get("/api/v1/customer/dishes/" + i.dish_id),
            dialog = View.dialog("Chỉnh sửa món", "<div data-picker></div>");
          new DishPicker(dialog.querySelector("[data-picker]"), d, i, () => {
            dialog.close();
            this.cart();
            window.dispatchEvent(new Event("cart-changed"));
          });
          return;
        }
        window.dispatchEvent(new Event("cart-changed"));
        await this.cart();
      });
    };
  }
  async checkout() {
    const [cart, profile, vouchers] = await Promise.all([
        App.api.get("/api/v1/customer/cart"),
        App.api.get("/api/v1/customer/profile"),
        App.api.get("/api/v1/customer/vouchers"),
      ]);
    if (!cart?.items?.length) {
      this.root.innerHTML = `<h1>Xác nhận đặt hàng</h1><div class="app-panel" style="text-align:center;padding:36px 20px;"><h2>Giỏ hàng đang trống</h2><p class="app-muted">Hãy thêm món ăn yêu thích vào giỏ trước khi tiến hành thanh toán.</p><div class="app-actions" style="justify-content:center;margin-top:16px;"><a href="/" class="app-button app-primary">Khám phá món ngon</a></div></div>`;
      return;
    }
    const addresses = profile.addresses || [],
      first = addresses.find((a) => a.is_default) || addresses[0];
    this.root.innerHTML = `<h1>Xác nhận đặt hàng</h1><form class="app-panel"><div class="app-grid">${View.field("Tên người nhận", "recipient_name", profile.full_name, "text", "required")}${View.field("SĐT người nhận", "recipient_phone", profile.phone, "tel", 'pattern="[+]?[0-9]{9,15}" required')}</div><label class="app-field">Địa chỉ đã lưu<select name="saved_address"><option value="">Nhập địa chỉ mới</option>${addresses.map((a) => `<option value="${View.escape(a.id)}" ${a === first ? "selected" : ""}>${View.escape(a.label)} • ${View.escape(a.address)}</option>`).join("")}</select></label>${View.field("Địa chỉ giao hàng", "address", first?.address || "", "text", 'minlength="5" required')}<input type="hidden" name="latitude" value="${first?.latitude ?? ""}"><input type="hidden" name="longitude" value="${first?.longitude ?? ""}"><div data-location-picker></div><p class="app-muted">Chọn địa chỉ hoặc ghim trên bản đồ; thêm số nhà, tầng/phòng vào ghi chú giao hàng.</p><label class="app-field">Thanh toán<select name="payment_method"><option value="COD">Tiền mặt khi nhận (COD)</option><option value="WALLET">Ví nội bộ</option></select></label><label class="app-field">Voucher<input name="voucher_code" list="vouchers"><datalist id="vouchers">${vouchers.items.map((v) => `<option value="${View.escape(v.code)}"></option>`).join("")}</datalist></label>${View.field("Ghi chú giao hàng", "note", "", "text", 'maxlength="1000"')}<button type="button" data-quote>Xem lại tổng tiền</button><div data-summary></div><button type="submit" class="app-primary">Xác nhận đặt hàng</button></form>`;
    const form = this.root.querySelector("form");
    const picker=new App.LocationPicker(form.querySelector('[data-location-picker]'),{address:form.elements.address,latitude:form.elements.latitude,longitude:form.elements.longitude});
    let generation = 0,
      key = null,
      quote = null;
    const payload = () => {
      const v = View.values(form);
      if (v.latitude === "" || v.longitude === "")
        throw new Error("Hãy tìm địa chỉ, chọn trên bản đồ hoặc dùng vị trí hiện tại.");
      return {
        recipient_name: v.recipient_name,
        recipient_phone: v.recipient_phone,
        delivery_address: {
          address: v.address,
          latitude: Number(v.latitude),
          longitude: Number(v.longitude),
        },
        payment_method: v.payment_method,
        voucher_code: v.voucher_code.trim() || null,
        note: v.note,
      };
    };
    const recalc = async () => {
      const g = ++generation,
        body = payload();
      key = null;
      quote = null;
      const q = await App.api.post("/api/v1/customer/checkout/quote", body);
      if (g !== generation) return;
      quote = q;
      key = JSON.stringify(body);
      form.querySelector("[data-summary]").innerHTML =
        `<div class="app-panel">${q.items.map((i) => `<p>${i.quantity} × ${View.escape(i.name)}: ${View.money(i.line_total)}</p>`).join("")}<p>Phí giao: ${View.money(q.estimated_delivery_fee)} • ${q.distance_km ?? "—"} km</p><p>Giảm: ${View.money(q.discount_amount)}</p><h3>Tổng: ${View.money(q.total_amount)}</h3><p>Phạm vi giao của quán: ${q.max_delivery_radius_km ?? "—"} km</p>${q.can_checkout ? "" : `<p class="app-error">${View.escape(q.delivery_restriction_reason || "Giỏ hàng cần được kiểm tra lại.")}</p>`}</div>`;
    };
    form.oninput = () => {
      generation++;
      key = null;
      quote = null;
      form.querySelector("[data-summary]").textContent =
        "Thông tin đã thay đổi. Bấm xem lại tổng tiền trước khi đặt.";
    };
    form.elements.saved_address.onchange = (e) => {
      const a = addresses.find((x) => x.id === e.target.value);
      if (a) {
        ["address", "latitude", "longitude"].forEach(
          (k) => (form.elements[k].value = a[k]),
        );
        picker.set({latitude:a.latitude,longitude:a.longitude},a.address);
        View.run(null, recalc);
      } else {
        form.elements.address.value='';form.elements.latitude.value=form.elements.longitude.value='';picker.acceptedAddress='';picker.status();form.dispatchEvent(new Event('input'));
      }
    };
    form.querySelector("[data-quote]").onclick = (e) =>
      View.run(e.currentTarget, recalc);
    form.onsubmit = (e) => {
      e.preventDefault();
      View.run(e.submitter, async () => {
        const body = payload();
        if (!quote || key !== JSON.stringify(body)) {
          await recalc();
          throw new Error(
            "Đã cập nhật tổng tiền. Kiểm tra rồi bấm xác nhận lần nữa.",
          );
        }
        if (!quote.can_checkout) throw new Error("Giỏ chưa đủ điều kiện đặt.");
        const o = await App.api.post("/api/v1/customer/orders", body);
        location.href = "/tracking/" + o.id;
      });
    };
    if (first) await recalc();
  }
  async cancelOrder(id, refresh) {
    const dialog = View.dialog("Hủy đơn chờ xác nhận",
      `<form>${View.field("Lý do hủy", "reason", "Đặt nhầm món hoặc địa chỉ", "text", 'required maxlength="255"')}<p>Chỉ hủy được khi quán chưa xác nhận. Khoản đã trả sẽ hoàn vào ví.</p><button type="submit">Xác nhận hủy đơn</button></form>`);
    dialog.querySelector("form").onsubmit = (e) => {
      e.preventDefault();
      const values = View.values(e.currentTarget);
      View.run(e.submitter, async () => {
        await App.api.post(`/api/v1/customer/orders/${id}/cancel`, values);
        dialog.close();
        await refresh();
        View.toast("Đã hủy đơn và cập nhật thanh toán.");
      });
    };
  }
  async tracking() {
    const id = location.pathname.split("/").pop();
    if (!/^\d+$/.test(id))
      throw new Error("Mở đơn từ lịch sử đơn hàng để theo dõi.");
    this.root.innerHTML =
      '<h1>Theo dõi đơn hàng</h1><div data-snapshot class="app-panel"></div><div id="customerTrackingMap" style="height:360px"></div>';
    let map,
      marker,
      socket,
      terminal = false;
    const draw = (d) => {
      this.root.querySelector("[data-snapshot]").innerHTML =
        `<div class="app-card-header"><h2>${View.escape(d.order_code)}</h2>${View.statusBadge(d.internal_status)}</div><p>Lấy tại: ${View.escape(d.pickup?.name)} • ${View.escape(d.pickup?.address)}</p><p>Giao đến: ${View.escape(d.dropoff?.address)}</p><p>${d.is_terminal ? "Đơn đã kết thúc" : `Còn ${d.remaining_distance_km ?? "—"} km • ${d.eta_minutes ?? "—"} phút`}</p>${d.driver ? `<p>${View.escape(d.driver.name)} • ${View.escape(d.driver.license_plate)} <a href="tel:${View.escape(d.driver.phone)}">Gọi tài xế</a></p>` : ""}<div class="app-actions"><a class="app-button" href="/order-history">Chi tiết & lịch sử đơn →</a>${d.internal_status === "PENDING_CONFIRMATION" ? `<button type="button" class="app-danger-soft" data-cancel="${id}">Hủy đơn</button>` : ""}</div>`;
      if (d.is_terminal) {
        terminal = true;
        document.getElementById("customerTrackingMap").hidden = true;
        marker?.remove();
        marker = null;
        socket?.close();
        return;
      }
      if (window.L && d.driver?.latitude != null) {
        if (!map) {
          map = L.map("customerTrackingMap").setView(
            [d.driver.latitude, d.driver.longitude],
            14,
          );
          L.tileLayer("https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png", {
            attribution: "© OpenStreetMap",
          }).addTo(map);
        }
        if (!marker)
          marker = L.marker([d.driver.latitude, d.driver.longitude]).addTo(map);
        else marker.setLatLng([d.driver.latitude, d.driver.longitude]);
      }
    };
    const poll = async () => {
      if (!terminal)
        try {
          draw(await App.api.get(`/api/v1/customer/orders/${id}/tracking`));
        } catch (e) {
          View.toast(e.message);
        }
    };
    this.root.onclick = (e) => {
      if (e.target.closest("[data-cancel]")) this.cancelOrder(id, poll);
    };
    draw(await App.api.get(`/api/v1/customer/orders/${id}/tracking`));
    if (!terminal && window.LaBepGPS)
      socket = LaBepGPS.createResilientSocket({
        wsPath: `/ws/orders/${id}/tracking`,
        token: () => App.api.token,
        pollFn: poll,
        onMessage: draw,
      });
    window.addEventListener("pagehide", () => socket?.close(), { once: true });
  }
  static receipt(o) {
    return `<p>${View.escape(o.restaurant_name)} • ${View.escape(View.label(o.internal_status))}</p><p>${View.escape(o.recipient_name)} • ${View.escape(o.recipient_phone)}</p><p>${View.escape(o.delivery_address)}</p>${o.items.map((i) => `<p>${i.quantity} × ${View.escape(i.name)} • ${View.money(i.line_total)}<br><small>${View.escape((i.selected_toppings || []).map((x) => x.option).join(", "))} ${View.escape(i.note)}</small></p>`).join("")}<hr><p>Tạm tính: ${View.money(o.subtotal)} • Phí giao: ${View.money(o.delivery_fee)} • Giảm: ${View.money(o.discount_amount)}</p><h3>Tổng: ${View.money(o.total_amount)}</h3><p>${View.escape(View.label(o.payment_method))} • ${View.escape(View.label(o.payment_status))}</p>${(o.payments || []).map((p) => `<p>${View.escape(p.transaction_ref)} • ${View.money(p.amount)} • ${View.escape(View.label(p.status))}</p>`).join("")}${o.cancel_reason ? `<p>Lý do hủy: ${View.escape(o.cancel_reason)}</p>` : ""}`;
  }
  async history() {
    const syncUrl = () => {
      const sp = new URLSearchParams();
      if (this.status) sp.set("status", this.status);
      if (this.page > 1) sp.set("page", String(this.page));
      const next = location.pathname + (sp.toString() ? "?" + sp.toString() : "");
      history.replaceState(null, "", next);
    };
    syncUrl();
    const q = new URLSearchParams({ page: this.page, page_size: 10 });
    if (this.status) q.set("status", this.status);
    const d = await App.api.get("/api/v1/customer/orders?" + q);
    this.root.innerHTML = `<h1>Lịch sử đơn hàng</h1><div class="app-filter-bar"><label class="app-field-compact">Trạng thái<select data-filter>${[
      ["", "Tất cả"],
      ["PENDING", "Chờ xác nhận"],
      ["COOKING", "Đang chế biến"],
      ["DELIVERING", "Đang giao"],
      ["DELIVERED", "Đã giao"],
      ["CANCELLED", "Đã hủy"],
    ]
      .map(
        ([v, l]) =>
          `<option value="${v}" ${v === this.status ? "selected" : ""}>${l}</option>`,
      )
      .join(
        "",
      )}</select></label></div>${d.items.map((o) => `<article class="app-panel"><div class="app-card-header"><b>${View.escape(o.order_code)} · ${View.escape(o.restaurant_name)}</b>${View.statusBadge(o.internal_status)}</div><p class="app-muted">${View.money(o.total_amount)} • ${View.date(o.created_at)}</p><div class="app-actions"><button type="button" data-detail="${o.id}">Chi tiết & hóa đơn</button>${!["COMPLETED", "CANCELLED", "REJECTED"].includes(o.internal_status) ? `<a class="app-button" href="/tracking/${o.id}">Theo dõi</a>` : ""}${o.internal_status === "PENDING_CONFIRMATION" ? `<button type="button" class="app-danger-soft" data-cancel="${o.id}">Hủy đơn</button>` : ""}${o.internal_status === "COMPLETED" ? `<button type="button" class="app-primary" data-reorder="${o.id}">Đặt lại món</button>${o.reviewed ? '<span class="app-badge app-badge--done">Đã đánh giá</span>' : `<button type="button" data-review="${o.id}">Đánh giá</button>`}` : ""}</div></article>`).join("") || "<p>Chưa có đơn.</p>"}${View.pager(d)}`;
    this.root.querySelector("[data-filter]").onchange = (e) => {
      this.status = e.target.value;
      this.page = 1;
      View.run(null, () => this.history());
    };
    this.root.onclick = (e) => {
      const b = e.target.closest("button");
      if (!b) return;
      View.run(b, async () => {
        if (b.dataset.page) {
          this.page = Number(b.dataset.page);
          await this.history();
        }
        if (b.dataset.cancel) await this.cancelOrder(b.dataset.cancel, () => this.history());
        if (b.dataset.detail) {
          const o = await App.api.get(
            "/api/v1/customer/orders/" + b.dataset.detail,
          );
          View.dialog(o.order_code, CustomerPortal.receipt(o));
        }
        if (b.dataset.reorder) {
          const o = await App.api.get(
              "/api/v1/customer/orders/" + b.dataset.reorder,
            ),
            cart = await App.api.get("/api/v1/customer/cart");
          if (cart.items.length) {
            if (
              !(await View.confirm(
                "Thay thế giỏ hàng hiện tại?",
                "Giỏ hàng đang có món chưa đặt. Xóa giỏ hiện tại để đặt lại đơn này?",
                { confirmText: "Đặt lại món", danger: true },
              ))
            )
              return;
            await App.api.delete("/api/v1/customer/cart");
          }
          for (const i of o.items)
            await App.api.post("/api/v1/customer/cart/items", {
              dish_id: i.dish_id,
              quantity: i.quantity,
              note: i.note || "",
              selected_toppings: (i.selected_toppings || []).map((t) => ({
                group: t.group,
                option: t.option,
              })),
            });
          location.href = "/cart";
        }
        if (b.dataset.review) {
          const dialog = View.dialog(
            "Đánh giá đơn",
            `<form>${View.field("Điểm nhà hàng (1–5)", "restaurant_rating", 5, "number", 'min="1" max="5" required')}${View.field("Điểm tài xế (1–5)", "driver_rating", 5, "number", 'min="1" max="5" required')}${View.field("Nhận xét", "comment", "", "text", 'maxlength="500"')}<button type="submit">Gửi</button></form>`,
          );
          dialog.querySelector("form").onsubmit = (ev) => {
            ev.preventDefault();
            const form = ev.currentTarget;
            View.run(ev.submitter, async () => {
              const v = View.values(form);
              await App.api.post(
                `/api/v1/customer/orders/${b.dataset.review}/review`,
                {
                  restaurant_rating: Number(v.restaurant_rating),
                  driver_rating: Number(v.driver_rating),
                  comment: v.comment,
                },
              );
              dialog.close();
              await this.history();
            });
          };
        }
      });
    };
  }
  async profile() {
    const [p, w] = await Promise.all([
      App.api.get("/api/v1/customer/profile"),
      App.api.get("/api/v1/wallet/me"),
    ]);
    this.addresses = p.addresses || [];
    this.root.innerHTML = `<h1>Hồ sơ cá nhân</h1><form class="app-panel" data-profile><div class="app-grid">${View.field("Họ tên", "full_name", p.full_name, "text", "required")}${View.field("Email", "email", p.email, "email", "disabled")}${View.field("SĐT", "phone", p.phone, "tel", "readonly disabled")}</div><p class="app-muted" style="margin:6px 0 12px;">Số điện thoại dùng để đăng nhập và xác thực. Muốn đổi SĐT? <a href="/account/security" style="color:#146345;font-weight:700;">Mở trang Bảo mật SĐT →</a></p><input type="hidden" name="avatar_url" value="${View.escape(p.avatar_url||"")}"><div data-avatar-upload></div><h2>Sổ địa chỉ</h2><div data-addresses></div><div class="app-actions"><button type="button" data-add-address>Thêm địa chỉ</button><button type="submit" class="app-primary">Lưu hồ sơ</button></div></form><section class="app-panel"><h2>Ví nội bộ</h2><p>Số dư: ${View.money(w.balance)} • Khả dụng: ${View.money(w.available_balance)}</p><p class="app-muted">Nạp/rút sandbox khi máy chủ bật; không chuyển tiền ngân hàng.</p><form data-wallet><div class="app-field-narrow">${View.field("Số tiền", "amount", 100000, "number", 'min="1" required')}</div><div class="app-actions"><button name="kind" value="topup">Nạp sandbox</button><button name="kind" value="withdraw">Rút sandbox</button></div></form>${(w.transactions || []).map((t) => `<p>${View.date(t.created_at)} • ${View.escape(t.description)} • ${View.money(t.amount)}</p>`).join("")}</section><section class="app-panel"><div class="app-row"><div><h2 style="margin:0;">Phiên đăng nhập</h2><p class="app-muted" style="margin:4px 0 0;">Đăng xuất khỏi thiết bị hiện tại hoặc chuyển sang tài khoản khác.</p></div><button type="button" class="app-danger-soft" data-profile-logout>Đăng xuất</button></div></section>`;
    this.root.querySelector("[data-profile-logout]")?.addEventListener("click", () => {
      window.LaBepAuth?.logout();
    });
    const profileForm=this.root.querySelector('[data-profile]');
    const avatar=new App.ImageUploader(this.root.querySelector('[data-avatar-upload]'),profileForm.elements.avatar_url,'avatar');
    const wrap = this.root.querySelector("[data-addresses]");
    this.addressPickers=[];
    const render = () => {
      wrap.innerHTML = this.addresses
        .map(
          (a, i) =>
            `<div class="app-address">${View.field("Nhãn", `label_${i}`, a.label)}${View.field("Địa chỉ", `address_${i}`, a.address, "text", 'minlength="5" required')}<input type="hidden" name="latitude_${i}" value="${a.latitude??""}"><input type="hidden" name="longitude_${i}" value="${a.longitude??""}"><div data-address-picker="${i}"></div><label><input type="radio" name="default_address" value="${i}" ${a.is_default ? "checked" : ""}> Mặc định</label><button type="button" data-remove-address="${i}">Xóa địa chỉ</button></div>`,
        )
        .join("");
      this.addressPickers=this.addresses.map((a,i)=>new App.LocationPicker(wrap.querySelector(`[data-address-picker="${i}"]`),{address:profileForm.elements[`address_${i}`],latitude:profileForm.elements[`latitude_${i}`],longitude:profileForm.elements[`longitude_${i}`]}));
    };
    const collect = (strict=false) => {
      if(strict)this.addressPickers.forEach(p=>p.require());
      const v = View.values(this.root.querySelector("[data-profile]"));
      this.addresses = this.addresses.map((a, i) => ({
        ...a,
        label: v[`label_${i}`],
        address: v[`address_${i}`],
        latitude: v[`latitude_${i}`]===""?null:Number(v[`latitude_${i}`]),
        longitude: v[`longitude_${i}`]===""?null:Number(v[`longitude_${i}`]),
        is_default: v.default_address === String(i),
      }));
    };
    render();
    this.root.querySelector("[data-add-address]").onclick = () => {
      collect();
      this.addresses.push({
        id: crypto.randomUUID(),
        label: "Nhà",
        address: "",
        latitude: null,
        longitude: null,
        is_default: !this.addresses.length,
      });
      render();
    };
    wrap.onclick = (e) => {
      const b = e.target.closest("[data-remove-address]");
      if (b) {
        collect();
        this.addresses.splice(Number(b.dataset.removeAddress), 1);
        render();
      }
    };
    this.root.querySelector("[data-profile]").onsubmit = (e) => {
      e.preventDefault();
      const form = e.currentTarget;
      View.run(e.submitter, async () => {
        collect(true);
        await avatar.ensureUploaded();
        const v = View.values(form);
        await App.api.put("/api/v1/customer/profile", {
          full_name: v.full_name,
          phone: p.phone,
          addresses: this.addresses,
          avatar_url:v.avatar_url||null,
        });
        View.toast("Đã lưu hồ sơ.");
      });
    };
    this.root.querySelector("[data-wallet]").onsubmit = (e) => {
      e.preventDefault();
      const form = e.currentTarget,
        b = e.submitter;
      View.run(b, async () => {
        await App.api.post("/api/v1/wallet/" + b.value, {
          amount: Number(form.elements.amount.value),
        });
        await this.profile();
        View.toast("Đã cập nhật ví sandbox.");
      });
    };
  }
}
document.addEventListener("DOMContentLoaded", () => {
  const root = document.querySelector("[data-customer-view]");
  if (root) new CustomerPortal(root).init();
  const modal = document.getElementById("cartModal");
  const refresh = async () => {
    if (!App.api.token || App.api.user?.role !== "CUSTOMER") return;
    try {
      const q = await App.api.get("/api/v1/customer/cart");
      const c = document.getElementById("cartCount");
      if (c) c.textContent = q.items.reduce((s, i) => s + i.quantity, 0);
      if (modal) {
        const restHead = q.restaurant_name && q.items.length
          ? `<p class="app-muted" style="margin:0 0 10px;font-size:12px;">Quán: <strong>${View.escape(q.restaurant_name)}</strong></p>`
          : "";
        document.getElementById("cartItems").innerHTML =
          restHead +
          (q.items
            .map(
              (i) =>
                `<div class="cart-drawer-item">${App.ui.foodImage(i.image_url, i.name, "cart-drawer-thumb")}<div><p style="margin:0;font-weight:600;">${i.quantity} × ${View.escape(i.name)}</p>${i.restaurant_name || q.restaurant_name ? `<small class="app-muted">${View.escape(i.restaurant_name || q.restaurant_name)}</small><br>` : ""}<small>${View.money(i.line_total)}</small></div></div>`,
            )
            .join("") || "<p>Giỏ đang trống.</p>");
        document.getElementById("cartTotal").textContent = View.money(
          q.subtotal,
        );
      }
    } catch (e) {
      View.toast(e.message);
    }
  };
  document.getElementById("cartOpen")?.addEventListener("click", async () => {
    if (!App.api.token) {
      window.location.href = "/login";
      return;
    }
    await refresh();
    modal.hidden = false;
    document.getElementById("cartOpen").setAttribute("aria-expanded", "true");
    document.getElementById("cartClose").focus();
  });
  document.getElementById("cartClose")?.addEventListener("click", () => {
    modal.hidden = true;
    document.getElementById("cartOpen")?.setAttribute("aria-expanded", "false");
    document.getElementById("cartOpen")?.focus();
  });
  modal?.addEventListener("click", (e) => {
    if (e.target === modal) modal.hidden = true;
  });
  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape" && modal) modal.hidden = true;
  });
  window.addEventListener("cart-changed", refresh);
  refresh();
});
