class AdminPortal {
  constructor(root) {
    this.root = root;
    this.page = 1;
    this.filter = "";
    this.query = "";
  }
  async init() {
    if (!View.requireLogin(this.root, "ADMIN")) return;
    try {
      await this[this.root.dataset.adminView]();
    } catch (e) {
      View.error(this.root, e);
    }
  }
  bindPager(load) {
    this.root.querySelectorAll("[data-page]").forEach(
      (b) =>
        (b.onclick = () => {
          this.page = Number(b.dataset.page);
          View.run(b, load);
        }),
    );
  }
  async dashboard() {
    this.root.innerHTML = `<h1>Báo cáo toàn sàn</h1><form class="app-panel"><div class="app-grid">${View.field("Từ ngày", "from_date", "", "date")}${View.field("Đến ngày", "to_date", "", "date")}</div><button type="submit">Xem báo cáo</button></form><div data-report></div>`;
    const form = this.root.querySelector("form");
    const load = async () => {
      const q = new URLSearchParams();
      Object.entries(View.values(form)).forEach(([k, v]) => {
        if (v) q.set(k, v);
      });
      const d = await App.api.get("/api/v1/admin/reports/overview?" + q);
      this.root.querySelector("[data-report]").innerHTML =
        `<p>${View.escape(d.from_date)} → ${View.escape(d.to_date)}</p><section class="app-grid">${[
          ["GMV", View.money(d.gmv)],
          ["Phí sàn", View.money(d.platform_fee_revenue)],
          ["Hoàn tất", `${d.completed_orders}/${d.total_orders}`],
          ["Tỷ lệ hoàn tất", `${(d.completion_rate * 100).toFixed(1)}%`],
          ["Đã hủy", d.cancelled_orders],
          ["Trợ giá voucher", View.money(d.voucher_subsidy)],
          ["Thưởng tài xế do sàn chi", View.money(d.driver_bonus_subsidy)],
          ["Phí sàn sau trợ giá & thưởng", View.money(d.net_fee_after_subsidies)],
        ]
          .map(
            ([l, v]) =>
              `<article class="app-card"><p>${l}</p><b class="app-stat">${v}</b></article>`,
          )
          .join(
            "",
          )}</section><div class="app-panel"><h2>Phân bổ trạng thái</h2>${Object.entries(
          d.status_counts || {},
        )
          .map(([k, v]) => `<p>${View.escape(k)}: ${v}</p>`)
          .join("")}</div>`;
    };
    form.onsubmit = (e) => {
      e.preventDefault();
      View.run(e.submitter, load);
    };
    await load();
  }
  async users() {
    const q = new URLSearchParams({
      page: this.page,
      page_size: 15,
      q: this.query,
    });
    if (this.filter) q.set("role", this.filter);
    const d = await App.api.get("/api/v1/admin/users?" + q);
    this.root.innerHTML = `<h1>Quản lý người dùng</h1><form class="app-panel"><div class="app-row"><input name="q" class="app-input" value="${View.escape(this.query)}" placeholder="Tên, email hoặc SĐT"><select name="role"><option value="">Tất cả vai trò</option>${["customer", "merchant", "driver", "admin"].map((r) => `<option value="${r}" ${r === this.filter ? "selected" : ""}>${View.escape(View.label(r))}</option>`).join("")}</select><button type="submit">Tìm kiếm</button></div></form><div class="app-panel app-overflow"><table class="app-table"><thead><tr><th>ID</th><th>Người dùng</th><th>Vai trò</th><th>Trạng thái</th><th>Thao tác</th></tr></thead><tbody>${d.items.map((u) => `<tr><td>${u.id}</td><td>${View.escape(u.full_name)}<br>${View.escape(u.email)}<br>${View.escape(u.phone)}</td><td>${View.escape(View.label(u.role))}</td><td>${View.escape(View.label(u.status))}</td><td>${u.role !== "ADMIN" ? `<button data-user="${u.id}">Duyệt / khóa / vai trò</button>` : "Quản trị viên"}</td></tr>`).join("")}</tbody></table>${View.pager(d)}</div>`;
    this.root.querySelector("form").onsubmit = (e) => {
      e.preventDefault();
      const v = View.values(e.currentTarget);
      this.query = v.q;
      this.filter = v.role;
      this.page = 1;
      View.run(e.submitter, () => this.users());
    };
    this.bindPager(() => this.users());
    this.root.querySelectorAll("[data-user]").forEach(
      (b) =>
        (b.onclick = () => {
          const u = d.items.find((x) => x.id === Number(b.dataset.user));
          const dialog = View.dialog(
            `Tài khoản #${u.id} — ${u.full_name}`,
            `<form><label class="app-field">Vai trò<select name="role">${["CUSTOMER", "RESTAURANT_MANAGER", "DRIVER"].map((r) => `<option value="${r}" ${r === u.role ? "selected" : ""}>${View.escape(View.label(r))}</option>`).join("")}</select></label><label class="app-field">Trạng thái<select name="status">${["ACTIVE", "PENDING_APPROVAL", "SUSPENDED"].map((r) => `<option value="${r}" ${r === u.status ? "selected" : ""}>${View.escape(View.label(r))}</option>`).join("")}</select></label>${View.field("Lý do", "reason", "", "text", 'minlength="3" maxlength="255" required')}<p class="app-muted">Đổi vai trò chỉ dành cho tài khoản chưa phát sinh giao dịch.</p><button type="submit">Lưu</button></form>`,
          );
          dialog.querySelector("form").onsubmit = (e) => {
            e.preventDefault();
            const f = e.currentTarget;
            View.run(e.submitter, async () => {
              const v = View.values(f);
              if (v.role !== u.role) {
                await App.api.patch(`/api/v1/admin/users/${u.id}/role`, {
                  role: v.role,
                  reason: v.reason,
                });
                u.role = v.role;
                View.toast("Đã đổi vai trò. Đang cập nhật trạng thái…");
              }
              await App.api.patch(`/api/v1/admin/users/${u.id}/status`, {
                status: v.status,
                reason: v.reason,
              });
              dialog.close();
              await this.users();
              View.toast("Đã cập nhật đúng tài khoản.");
            });
          };
        }),
    );
  }
  async orders() {
    const q = new URLSearchParams({ page: this.page, page_size: 15 });
    if (this.filter) q.set("kind", this.filter);
    const d = await App.api.get("/api/v1/admin/orders/incidents?" + q);
    this.root.innerHTML = `<div class="app-row"><h1>Giám sát đơn bất thường</h1><button data-expire>Quét đơn chờ xác nhận quá hạn</button></div><div class="app-filter-bar"><label class="app-field-compact">Loại sự cố<select data-kind><option value="">Tất cả</option>${["CANCELLED", "UNASSIGNED", "DELAYED", "NO_DRIVER_ACCEPTED"].map((k) => `<option value="${k}" ${k === this.filter ? "selected" : ""}>${View.escape(View.label(k))}</option>`).join("")}</select></label></div><div class="app-panel">${d.items.map((o) => `<article class="app-row"><div><div class="app-card-header"><b>${View.escape(o.order_code)}</b>${View.statusBadge(o.internal_status)}</div><p class="app-muted">${View.escape(o.reasons.join(", "))}</p></div><button data-order="${o.order_id}">Chi tiết & can thiệp</button></article>`).join("") || "<p>Không có đơn bất thường.</p>"}${View.pager(d)}</div>`;
    this.bindPager(() => this.orders());
    this.root.querySelector("[data-kind]").onchange = (e) => {
      this.filter = e.target.value;
      this.page = 1;
      View.run(null, () => this.orders());
    };
    this.root.querySelector("[data-expire]").onclick = (e) =>
      View.run(e.currentTarget, async () => {
        const r = await App.api.post(
          "/api/v1/admin/orders/auto-expire-pending",
        );
        View.toast(`Đã hủy ${r.expired_count} đơn quá hạn.`);
        await this.orders();
      });
    this.root
      .querySelectorAll("[data-order]")
      .forEach(
        (b) =>
          (b.onclick = () =>
            View.run(b, () => this.intervene(Number(b.dataset.order)))),
      );
  }
  async intervene(id) {
    const [o, c] = await Promise.all([
      App.api.get(`/api/v1/admin/orders/${id}`),
      App.api.get(`/api/v1/admin/orders/${id}/eligible-drivers`),
    ]);
    const dialog = View.dialog(
      o.order_code,
      `<p>${View.escape(o.restaurant_name)} • ${View.escape(View.label(o.internal_status))} • ${View.money(o.total_amount)}</p><p>${View.escape(o.recipient_name)} • ${View.escape(o.recipient_phone)} • ${View.escape(o.delivery_address)}</p>${o.items.map((i) => `<p>${i.quantity} × ${View.escape(i.name)} • ${View.money(i.line_total)}</p>`).join("")}<p>${View.escape(View.label(o.payment_method))} • ${View.escape(View.label(o.payment_status))}</p><form><label class="app-field">Hành động<select name="action"><option value="assign-driver">Gán tài xế thủ công</option><option value="redispatch">Điều phối lại với bán kính / thưởng mới</option><option value="cancel">Hủy đơn (hoàn về ví khách nếu đã trả)</option></select></label><label class="app-field">Tài xế đủ điều kiện<select name="driver_id"><option value="">Chọn tài xế</option>${c.items.map((d) => `<option value="${d.driver_id}">${View.escape(d.name)} • ${d.distance_km} km • Giữ chỗ ${View.money(d.required_reserve)}</option>`).join("")}</select></label>${View.field("Bán kính điều phối lại (km)", "radius_km", 8, "number", 'min="0.1" max="20" step="any"')}${View.field("Thưởng chuyến từ sàn (đ)", "bonus", 15000, "number", 'min="0" step="any"')}${View.field("Lý do", "reason", "", "text", 'minlength="3" maxlength="255" required')}<button type="submit" class="app-primary">Thực thi & ghi nhật ký</button></form>`,
    );
    if (["COMPLETED", "CANCELLED", "REJECTED"].includes(o.internal_status)) {
      dialog.querySelector("form").remove();
      const note = document.createElement("p");
      note.className = "app-muted";
      note.textContent = o.cancel_reason
        ? "Lý do hủy: " + o.cancel_reason
        : "Đơn đã kết thúc; thông tin chỉ để tra cứu.";
      dialog.append(note);
      return;
    }
    const actionForm = dialog.querySelector("form");
    const actionSelect = actionForm.elements.action;
    if (
      o.driver_id ||
      ![
        "CONFIRMED",
        "PREPARING",
        "READY_FOR_PICKUP",
        "WAITING_FOR_DRIVER",
      ].includes(o.internal_status)
    ) {
      actionSelect.querySelectorAll("option").forEach((opt) => {
        if (opt.value !== "cancel") opt.remove();
      });
    } else if (!c.items.length) {
      actionSelect.querySelector('option[value="assign-driver"]').disabled =
        true;
      actionSelect.value = "redispatch";
    }
    const adjustControls = () => {
      const action = actionSelect.value;
      actionForm.elements.driver_id.closest("label").hidden =
        action !== "assign-driver";
      actionForm.elements.radius_km.closest("label").hidden =
        action !== "redispatch";
      actionForm.elements.bonus.closest("label").hidden =
        action !== "redispatch";
    };
    actionSelect.onchange = adjustControls;
    adjustControls();
    dialog.querySelector("form").onsubmit = (e) => {
      e.preventDefault();
      const f = e.currentTarget;
      View.run(e.submitter, async () => {
        const v = View.values(f);
        let body = { reason: v.reason };
        if (v.action === "assign-driver") {
          if (!v.driver_id) throw new Error("Chọn tài xế đủ điều kiện.");
          body.driver_id = Number(v.driver_id);
        }
        if (v.action === "redispatch") {
          body.radius_km = Number(v.radius_km);
          body.bonus = Number(v.bonus);
        }
        if (
          v.action === "cancel" &&
          !(await View.confirm(
            "Xác nhận hủy đơn?",
            "Xác nhận hủy đúng đơn " +
              o.order_code +
              "? Hệ thống sẽ hoàn về ví khách nếu đã thanh toán.",
            { confirmText: "Xác nhận hủy", danger: true },
          ))
        )
          return;
        await App.api.post(`/api/v1/admin/orders/${id}/${v.action}`, body);
        dialog.close();
        await this.orders();
        View.toast("Đã thực hiện thao tác trên " + o.order_code);
      });
    };
  }
  async logs() {
    const q = new URLSearchParams({ page: this.page, page_size: 20 });
    if (this.query) q.set("action", this.query);
    const d = await App.api.get("/api/v1/admin/audit-logs?" + q);
    this.root.innerHTML = `<h1>Nhật ký can thiệp</h1><form class="app-panel">${View.field("Lọc action (để trống xem tất cả)", "action", this.query)}<button type="submit">Lọc</button></form><div class="app-panel app-overflow"><table class="app-table"><thead><tr><th>Thời gian</th><th>Người thao tác</th><th>Hành động</th><th>Đối tượng</th><th>Lý do</th></tr></thead><tbody>${d.items.map((l) => `<tr><td>${View.date(l.created_at)}</td><td>${l.actor_id}</td><td>${View.escape(l.action)}</td><td>${View.escape(l.entity_type)} #${View.escape(l.entity_id)}</td><td>${View.escape(l.reason)}<details><summary>Dữ liệu thay đổi</summary><pre>${View.escape(JSON.stringify({ before: l.before, after: l.after }, null, 2))}</pre></details></td></tr>`).join("")}</tbody></table>${View.pager(d)}</div>`;
    this.bindPager(() => this.logs());
    this.root.querySelector("form").onsubmit = (e) => {
      e.preventDefault();
      this.query = View.values(e.currentTarget).action;
      this.page = 1;
      View.run(e.submitter, () => this.logs());
    };
  }
  async fees() {
    const cfg = await App.api.get("/api/v1/admin/settings/fees");
    this.root.innerHTML = `<h1>Biểu phí & hoa hồng</h1><form class="app-panel" data-fees><div class="app-grid">${[
      ["Phí cơ bản", "base_fee", 0, 50000000],
      ["Km cơ bản", "base_distance_km", 0.1, 100],
      ["Phí mỗi km thêm", "per_km_fee", 0, 50000000],
      ["Phụ phí đêm", "night_surcharge", 0, 50000000],
      ["Giờ bắt đầu đêm", "night_start_hour", 0, 23],
      ["Giờ kết thúc đêm", "night_end_hour", 0, 23],
      ["Hoa hồng quán (0–1)", "restaurant_commission_rate", 0, 1],
      ["Hoa hồng tài xế (0–1)", "driver_commission_rate", 0, 1],
    ]
      .map(([l, k, min, max]) =>
        View.field(
          l,
          k,
          cfg[k],
          "number",
          `min="${min}" max="${max}" step="any" required`,
        ),
      )
      .join(
        "",
      )}</div><button type="submit">Lưu cấu hình</button><p class="app-muted">Ví được hạch toán ngay khi hoàn tất đơn. Bản này chưa có lịch chuyển khoản ngân hàng T+1/hằng tuần.</p></form><section class="app-panel"><h2>Voucher</h2><form data-voucher><div class="app-grid">${View.field("Mã", "code", "", "text", 'required minlength="3" maxlength="50"')}<label class="app-field">Loại<select name="discount_type"><option value="FIXED">Số tiền</option><option value="PERCENT">Phần trăm</option></select></label>${View.field("Mức giảm", "amount", 15000, "number", 'min="0.01" step="any" required')}${View.field("Đơn tối thiểu", "min_subtotal", 0, "number", 'min="0" step="any" required')}${View.field("Giới hạn lượt (để trống không giới hạn)", "usage_limit", "", "number", 'min="1"')}</div><button type="submit">Tạo voucher</button></form><div data-vouchers></div></section>`;
    const ff = this.root.querySelector("[data-fees]");
    ff.onsubmit = (e) => {
      e.preventDefault();
      View.run(e.submitter, async () => {
        const v = View.values(ff);
        Object.keys(v).forEach((k) => (v[k] = Number(v[k])));
        try {
          const r = await App.api.put("/api/v1/admin/settings/fees", {
            version: cfg.version,
            ...v,
          });
          cfg.version = r.version;
          View.toast("Đã lưu biểu phí.");
        } catch (err) {
          if (err.status === 409) {
            await this.fees();
            View.toast(
              "Cấu hình đã thay đổi. Đã tải bản mới; kiểm tra rồi lưu lại.",
            );
          } else throw err;
        }
      });
    };
    const load = async () => {
      const d = await App.api.get("/api/v1/admin/vouchers");
      const box = this.root.querySelector("[data-vouchers]");
      box.innerHTML = d.items
        .map(
          (v) =>
            `<div class="app-row"><span>${View.escape(v.code)} • ${v.discount_type} ${v.amount} • ${v.used_count}/${v.usage_limit ?? "∞"} lượt • ${v.is_active ? "Đang bật" : "Đã tắt"}</span><button data-code="${View.escape(v.code)}" data-active="${v.is_active}">${v.is_active ? "Tắt" : "Bật"}</button></div>`,
        )
        .join("");
      box.querySelectorAll("button").forEach(
        (b) =>
          (b.onclick = () =>
            View.run(b, async () => {
              await App.api.patch(
                "/api/v1/admin/vouchers/" + encodeURIComponent(b.dataset.code),
                { is_active: b.dataset.active !== "true" },
              );
              await load();
            })),
      );
    };
    const vf = this.root.querySelector("[data-voucher]");
    vf.onsubmit = (e) => {
      e.preventDefault();
      View.run(e.submitter, async () => {
        const v = View.values(vf);
        await App.api.post("/api/v1/admin/vouchers", {
          code: v.code,
          discount_type: v.discount_type,
          amount: Number(v.amount),
          min_subtotal: Number(v.min_subtotal),
          usage_limit: v.usage_limit ? Number(v.usage_limit) : null,
        });
        vf.reset();
        await load();
        View.toast("Đã tạo voucher.");
      });
    };
    await load();
  }
  async map() {
    this.root.innerHTML =
      '<h1>Giám sát điều phối</h1><p data-map-status>Đang tải…</p><div id="adminDispatchMap" style="height:480px"></div><div data-map-list class="app-panel"></div>';
    let map = null,
      markers = [];
    if (window.LaBepGPS)
      map = LaBepGPS.createMap("adminDispatchMap", 10.77, 106.69, 12);
    const load = async () => {
      if (this.loading) return;
      this.loading = true;
      try {
        let d = await App.api.get("/api/v1/admin/dispatch/map?page_size=500");
        const drivers = [...d.drivers];
        for (let page = 2; page <= d.total_pages; page++) {
          const more = await App.api.get(
            "/api/v1/admin/dispatch/map?page_size=500&page=" + page,
          );
          drivers.push(...more.drivers);
        }
        this.root.querySelector("[data-map-status]").textContent =
          `${drivers.length} tài xế online • Bán kính ${d.dispatch_config.max_dispatch_radius_km}/${d.dispatch_config.fallback_dispatch_radius_km} km • Thời gian nhận cuốc ${d.dispatch_config.driver_offer_timeout_sec} giây`;
        markers.forEach((m) => m.remove());
        markers = [];
        if (map && window.L) {
          drivers
            .filter((x) => x.latitude != null && x.longitude != null)
            .forEach((x) =>
              markers.push(
                L.marker([x.latitude, x.longitude])
                  .addTo(map)
                  .bindPopup(
                    `${View.escape(x.name)} • ${x.is_busy ? "Đang giao" : "Rảnh"} • ${x.gps_is_fresh ? "GPS mới" : "GPS cũ"}`,
                  ),
              ),
            );
          d.hotspots.forEach((h) =>
            markers.push(
              L.circleMarker([h.latitude, h.longitude], {
                radius: 8,
                color: "#b48a28",
              })
                .addTo(map)
                .bindPopup(
                  `${View.escape(h.name)}: ${h.unassigned_orders} đơn chờ`,
                ),
            ),
          );
        }
        this.root.querySelector("[data-map-list]").innerHTML =
          d.hotspots
            .map(
              (h) =>
                `<p>${View.escape(h.name)}: ${h.active_orders} đơn hoạt động, ${h.unassigned_orders} chờ tài xế</p>`,
            )
            .join("") || "<p>Chưa có điểm nóng.</p>";
      } catch (e) {
        View.toast(e.message);
      } finally {
        this.loading = false;
      }
    };
    await load();
    let timer;
    this.socket = window.LaBepGPS?.createResilientSocket({
      wsPath: "/ws/admin/dispatch-map",
      token: () => App.api.token,
      pollFn: load,
      onMessage: () => {
        clearTimeout(timer);
        timer = setTimeout(load, 400);
      },
    });
    window.addEventListener(
      "pagehide",
      () => {
        this.socket?.close();
        clearTimeout(timer);
      },
      { once: true },
    );
  }
}
document.addEventListener("DOMContentLoaded", () => {
  const root = document.querySelector("[data-admin-view]");
  if (root) new AdminPortal(root).init();
});
