const KYC_PLACEHOLDER_BY_TYPE = {
  CCCD_FRONT: "/static/images/kyc/cccd-front.svg",
  CCCD_BACK: "/static/images/kyc/cccd-back.svg",
  DRIVER_LICENSE: "/static/images/kyc/driver-license.svg",
  BUSINESS_LICENSE: "/static/images/kyc/business-license.svg",
  FOOD_SAFETY_CERT: "/static/images/kyc/food-safety-cert.svg",
  STORE_PHOTO: "/static/images/kyc/store-photo.svg",
};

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
          .map(([k, v]) => `<p>${View.escape(View.label(k))}: ${v}</p>`)
          .join("")}</div>`;
    };
    form.onsubmit = (e) => {
      e.preventDefault();
      View.run(e.submitter, load);
    };
    await load();
  }
  async users() {
    if (this.userStatus === undefined) this.userStatus = "";
    const q = new URLSearchParams({
      page: this.page,
      page_size: 15,
      q: this.query,
    });
    if (this.filter) q.set("role", this.filter);
    if (this.userStatus) q.set("status", this.userStatus);
    const d = await App.api.get("/api/v1/admin/users?" + q);

    const roleTabs = [
      { key: "", label: "Tất cả" },
      { key: "driver", label: "Tài xế" },
      { key: "merchant", label: "Chủ quán" },
      { key: "customer", label: "Khách hàng" },
      { key: "admin", label: "Quản trị" },
    ];
    const statusChips = [
      { key: "", label: "Mọi trạng thái" },
      { key: "ACTIVE", label: "Đang hoạt động" },
      { key: "PENDING_APPROVAL", label: "Chờ duyệt" },
      { key: "REJECTED", label: "Bị từ chối" },
      { key: "SUSPENDED", label: "Tạm khóa" },
    ];
    const roleVariant = (role) =>
      ({
        DRIVER: "driver",
        RESTAURANT_MANAGER: "merchant",
        CUSTOMER: "customer",
        ADMIN: "admin",
      })[role] || "customer";
    const statusBadgeClass = (status) =>
      ({
        ACTIVE: "app-badge app-badge--done",
        PENDING_APPROVAL: "app-badge app-badge--pending",
        REJECTED: "app-badge app-badge--cancelled",
        SUSPENDED: "app-badge app-badge--cancelled",
        UNVERIFIED: "app-badge app-badge--neutral",
      })[status] || "app-badge app-badge--neutral";
    const rowStateClass = (status) =>
      ({
        PENDING_APPROVAL: "user-row--pending",
        REJECTED: "user-row--rejected",
        SUSPENDED: "user-row--suspended",
      })[status] || "";
    const initialsOf = (name) => {
      const parts = String(name || "?").trim().split(/\s+/).filter(Boolean);
      if (parts.length === 1) return parts[0].slice(0, 2).toUpperCase();
      return (parts[0][0] + parts[parts.length - 1][0]).toUpperCase();
    };

    this.root.innerHTML = `
      <div class="app-row" style="margin-top:0;">
        <div>
          <h1 style="margin:0;">Quản lý người dùng</h1>
          <p class="app-muted" style="margin:4px 0 0;">Phân loại nhanh theo vai trò, trạng thái duyệt và tìm kiếm thông tin tài khoản.</p>
        </div>
        <a href="/admin/partners/create-offline" class="app-button app-primary">+ Tạo đối tác trực tiếp</a>
      </div>

      <div class="order-stage-tabs" role="tablist" aria-label="Danh mục vai trò">
        ${roleTabs
          .map(
            (t) => `<button type="button" class="order-stage-tab${this.filter === t.key ? " is-active" : ""}" data-role-tab="${t.key}">${View.escape(t.label)}</button>`,
          )
          .join("")}
      </div>

      <form class="app-panel">
        <div class="user-toolbar">
          <div class="user-search-group">
            <input name="q" class="app-input" value="${View.escape(this.query)}" placeholder="Tìm tên, email hoặc SĐT..." />
            <button type="submit">Tìm kiếm</button>
          </div>
          <div class="status-chip-bar" aria-label="Lọc trạng thái tài khoản">
            ${statusChips
              .map(
                (s) => `<button type="button" class="status-chip${this.userStatus === s.key ? " is-active" : ""}" data-status-chip="${s.key}">${View.escape(s.label)}</button>`,
              )
              .join("")}
          </div>
        </div>
      </form>

      <div class="app-panel app-overflow">
        <table class="app-table app-table--cards">
          <thead>
            <tr>
              <th>ID</th>
              <th>Người dùng</th>
              <th>Vai trò</th>
              <th>Trạng thái</th>
              <th>Thao tác</th>
            </tr>
          </thead>
          <tbody>
            ${
              d.items
                .map((u) => {
                  const rv = roleVariant(u.role);
                  return `<tr class="${rowStateClass(u.status)}">
                    <td data-label="ID"><span class="app-muted">#${u.id}</span></td>
                    <td data-label="Người dùng">
                      <div class="user-cell">
                        <span class="user-avatar user-avatar--${rv}" aria-hidden="true">${View.escape(initialsOf(u.full_name))}</span>
                        <div class="user-meta">
                          <span class="user-meta-name">${View.escape(u.full_name)}</span>
                          <span class="user-meta-sub">${View.escape(u.email)} · ${View.escape(u.phone)}</span>
                        </div>
                      </div>
                    </td>
                    <td data-label="Vai trò"><span class="role-badge role-badge--${rv}">${View.escape(View.label(u.role))}</span></td>
                    <td data-label="Trạng thái"><span class="${statusBadgeClass(u.status)}"><span class="status-dot" aria-hidden="true"></span>${View.escape(View.label(u.status))}</span></td>
                    <td data-label="Thao tác">${u.role !== "ADMIN" ? `<button data-user="${u.id}">Duyệt / khóa / vai trò</button>` : '<span class="app-muted">Quản trị viên</span>'}</td>
                  </tr>`;
                })
                .join("") ||
              `<tr><td colspan="5" style="text-align:center;padding:28px;color:#637468;">Không tìm thấy tài khoản nào phù hợp bộ lọc.</td></tr>`
            }
          </tbody>
        </table>
        ${View.pager(d)}
      </div>
    `;

    this.root.querySelector("form").onsubmit = (e) => {
      e.preventDefault();
      const v = View.values(e.currentTarget);
      this.query = v.q;
      this.page = 1;
      View.run(e.submitter, () => this.users());
    };
    this.root.querySelectorAll("[data-role-tab]").forEach((btn) => {
      btn.addEventListener("click", () => {
        this.filter = btn.dataset.roleTab || "";
        this.page = 1;
        View.run(btn, () => this.users());
      });
    });
    this.root.querySelectorAll("[data-status-chip]").forEach((btn) => {
      btn.addEventListener("click", () => {
        this.userStatus = btn.dataset.statusChip || "";
        this.page = 1;
        View.run(btn, () => this.users());
      });
    });
    this.bindPager(() => this.users());
    this.root.querySelectorAll("[data-user]").forEach(
      (b) =>
        (b.onclick = () => {
          const u = d.items.find((x) => x.id === Number(b.dataset.user));
          const statusOpts = ["ACTIVE", "PENDING_APPROVAL", "SUSPENDED"];
          if (u.status === "REJECTED" && !statusOpts.includes("REJECTED")) {
            statusOpts.push("REJECTED");
          }
          const dialog = View.dialog(
            `Tài khoản #${u.id} — ${u.full_name}`,
            `<form><label class="app-field">Vai trò<select name="role">${["CUSTOMER", "RESTAURANT_MANAGER", "DRIVER"].map((r) => `<option value="${r}" ${r === u.role ? "selected" : ""}>${View.escape(View.label(r))}</option>`).join("")}</select></label><label class="app-field">Trạng thái<select name="status">${statusOpts.map((r) => `<option value="${r}" ${r === u.status ? "selected" : ""}>${View.escape(View.label(r))}</option>`).join("")}</select></label>${View.field("Lý do", "reason", "", "text", 'minlength="3" maxlength="255" required')}<p class="app-muted">Đổi vai trò chỉ dành cho tài khoản chưa phát sinh giao dịch.</p><button type="submit">Lưu</button></form>`,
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
    this.root.innerHTML = `<div class="app-row"><h1>Giám sát đơn bất thường</h1><button data-expire>Quét đơn chờ xác nhận quá hạn</button></div><div class="app-filter-bar"><label class="app-field-compact">Loại sự cố<select data-kind><option value="">Tất cả</option>${["CANCELLED", "UNASSIGNED", "DELAYED", "NO_DRIVER_ACCEPTED"].map((k) => `<option value="${k}" ${k === this.filter ? "selected" : ""}>${View.escape(View.label(k))}</option>`).join("")}</select></label></div><div class="app-panel">${d.items.map((o) => `<article class="app-row"><div><div class="app-card-header"><b>${View.escape(o.order_code)}</b>${View.statusBadge(o.internal_status)}</div><p class="app-muted">${View.escape(o.reasons.map((r) => View.label(r)).join(", "))}</p></div><button data-order="${o.order_id}">Chi tiết & can thiệp</button></article>`).join("") || "<p>Không có đơn bất thường.</p>"}${View.pager(d)}</div>`;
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
      )}</div><button type="submit">Lưu cấu hình</button><p class="app-muted">Ví được hạch toán ngay khi hoàn tất đơn. Bản này chưa có lịch chuyển khoản ngân hàng T+1/hằng tuần.</p></form><section class="app-panel"><h2>Mã giảm giá</h2><form data-voucher><div class="app-grid">${View.field("Mã", "code", "", "text", 'required minlength="3" maxlength="50"')}<label class="app-field">Loại<select name="discount_type"><option value="FIXED">Số tiền</option><option value="PERCENT">Phần trăm</option></select></label>${View.field("Mức giảm", "amount", 15000, "number", 'min="0.01" step="any" required')}${View.field("Đơn tối thiểu", "min_subtotal", 0, "number", 'min="0" step="any" required')}${View.field("Giới hạn lượt (để trống không giới hạn)", "usage_limit", "", "number", 'min="1"')}</div><button type="submit">Tạo mã giảm giá</button></form><div data-vouchers></div></section>`;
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
            `<div class="app-row"><span>${View.escape(v.code)} • ${View.escape(View.label(v.discount_type))} ${v.amount} • ${v.used_count}/${v.usage_limit ?? "∞"} lượt • ${v.is_active ? "Đang bật" : "Đã tắt"}</span><button data-code="${View.escape(v.code)}" data-active="${v.is_active}">${v.is_active ? "Tắt" : "Bật"}</button></div>`,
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
            .forEach((x) => {
              const icon = window.LaBepGPS?.makeIcon?.(
                !x.gps_is_fresh
                  ? "driver-stale"
                  : x.is_busy
                    ? "driver-busy"
                    : "driver",
                x.heading,
              );
              if (icon?.options?.html) {
                icon.options.html = icon.options.html.replace(
                  "<div ",
                  '<div aria-hidden="true" ',
                );
              }
              const titleText = `${x.name} • ${x.is_busy ? "Đang giao" : "Rảnh"} • ${x.gps_is_fresh ? "GPS mới" : "GPS cũ"}`;
              markers.push(
                L.marker([x.latitude, x.longitude], {
                  ...(icon ? { icon } : {}),
                  title: titleText,
                })
                  .addTo(map)
                  .bindPopup(View.escape(titleText)),
              );
            });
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

  _clearKycObjectUrls() {
    if (!this._kycObjectUrls) return;
    this._kycObjectUrls.forEach((url) => URL.revokeObjectURL(url));
    this._kycObjectUrls = [];
  }

  _renderKycThumb(containerEl, src, docType) {
    const fallback =
      KYC_PLACEHOLDER_BY_TYPE[docType] || "/static/images/kyc/cccd-front.svg";
    const img = document.createElement("img");
    const chosenSrc = src || fallback;
    img.className = chosenSrc.startsWith("/static/images/kyc/")
      ? "kyc-doc-thumb is-placeholder"
      : "kyc-doc-thumb";
    img.alt = View.label(docType || "CHỨNG TỪ");
    img.addEventListener(
      "error",
      () => {
        img.classList.add("is-placeholder");
        if (img.getAttribute("src") !== fallback) img.src = fallback;
      },
      { once: true },
    );
    img.src = chosenSrc;
    containerEl.replaceChildren(img);
  }
  async _loadProtectedDocPreview(doc, containerEl) {
    if (!containerEl) return;
    if (!doc?.preview_url) {
      this._renderKycThumb(containerEl, "", doc?.doc_type);
      return;
    }
    if (doc.preview_url.startsWith("/static/")) {
      if ((doc.mime_type || "").toLowerCase() === "application/pdf") {
        containerEl.innerHTML = `<div class="kyc-pdf-box"><span>Tài liệu PDF</span><a class="auth-secondary-btn" href="${View.escape(doc.preview_url)}" target="_blank" rel="noopener">Mở PDF</a></div>`;
      } else {
        this._renderKycThumb(containerEl, doc.preview_url, doc.doc_type);
      }
      return;
    }

    try {
      const resp = await fetch(doc.preview_url, {
        headers: App.api.token ? { Authorization: `Bearer ${App.api.token}` } : {},
      });
      if (!resp.ok) throw new Error(`HTTP ${resp.status}`);
      const blob = await resp.blob();
      const objUrl = URL.createObjectURL(blob);
      this._kycObjectUrls = this._kycObjectUrls || [];
      this._kycObjectUrls.push(objUrl);

      if ((doc.mime_type || blob.type || "").toLowerCase().includes("pdf")) {
        containerEl.innerHTML = `<div class="kyc-pdf-box"><span>Hồ sơ PDF (${Math.max(1, Math.round((doc.size_bytes || blob.size) / 1024))} KB)</span><a class="auth-secondary-btn" href="${objUrl}" target="_blank" rel="noopener">Xem tài liệu</a></div>`;
      } else {
        this._renderKycThumb(containerEl, objUrl, doc.doc_type);
      }
    } catch {
      this._renderKycThumb(containerEl, "", doc.doc_type);
    }
  }

  async verifications() {
    this._clearKycObjectUrls();
    if (this.kycRole === undefined) this.kycRole = "";
    if (this.kycStatus === undefined) this.kycStatus = "PENDING_APPROVAL";

    const params = new URLSearchParams();
    if (this.kycRole) params.set("role", this.kycRole);
    if (this.kycStatus !== "") params.set("status", this.kycStatus);
    else params.set("status", "");

    const data = await App.api.get(
      `/api/v1/admin/verifications?${params.toString()}`,
    );
    const items = data.items || [];
    if (!items.some((p) => p.user_id === this.selectedPartnerId)) {
      this.selectedPartnerId = items[0]?.user_id ?? null;
    }
    const selected = items.find((p) => p.user_id === this.selectedPartnerId) || null;

    const statusBadgeClass = (st) => {
      if (st === "ACTIVE" || st === "APPROVED") return "app-badge app-badge--done";
      if (st === "REJECTED") return "app-badge app-badge--cancelled";
      return "app-badge app-badge--pending";
    };

    const profileSummary = (p) => {
      if (p.role === "DRIVER" && p.profile) {
        return `${View.label(p.profile.vehicle_type || "MOTORBIKE")} · ${p.profile.license_plate || "Chưa có biển số"}`;
      }
      if (p.role === "RESTAURANT_MANAGER" && p.profile) {
        return `${p.profile.restaurant_name || p.full_name} · ${p.profile.address || ""}`;
      }
      return p.phone || "";
    };

    this.root.innerHTML = `
      <div class="app-row" style="margin-bottom:14px;">
        <div>
          <h1 style="margin:0;">Duyệt đối tác KYC</h1>
          <p class="app-muted" style="margin:4px 0 0;">Kiểm tra giấy tờ xác minh của tài xế và nhà hàng trước khi kích hoạt hoạt động.</p>
        </div>
        <a class="auth-submit-btn" style="width:auto;text-decoration:none;display:inline-flex;align-items:center;" href="/admin/partners/create-offline">+ Tạo đối tác trực tiếp</a>
      </div>

      <form class="app-panel" data-kyc-filter>
        <div class="app-grid">
          <label class="app-field">
            Vai trò đối tác
            <select name="role">
              <option value="" ${this.kycRole === "" ? "selected" : ""}>Tất cả vai trò</option>
              <option value="DRIVER" ${this.kycRole === "DRIVER" ? "selected" : ""}>Tài xế</option>
              <option value="RESTAURANT" ${this.kycRole === "RESTAURANT" ? "selected" : ""}>Nhà hàng</option>
            </select>
          </label>
          <label class="app-field">
            Trạng thái hồ sơ
            <select name="status">
              <option value="PENDING_APPROVAL" ${this.kycStatus === "PENDING_APPROVAL" ? "selected" : ""}>Chờ duyệt</option>
              <option value="REJECTED" ${this.kycStatus === "REJECTED" ? "selected" : ""}>Đã từ chối</option>
              <option value="ACTIVE" ${this.kycStatus === "ACTIVE" ? "selected" : ""}>Đang hoạt động</option>
              <option value="" ${this.kycStatus === "" ? "selected" : ""}>Tất cả trạng thái</option>
            </select>
          </label>
        </div>
        <button type="submit">Lọc danh sách (${items.length})</button>
      </form>

      ${
        items.length === 0
          ? `<div class="app-panel"><p class="app-muted" style="margin:0;">Không có hồ sơ đối tác nào phù hợp với bộ lọc hiện tại.</p></div>`
          : `<div class="kyc-review-layout">
              <div class="kyc-queue-list">
                ${items
                  .map(
                    (p) => `
                  <button type="button" class="kyc-queue-item ${p.user_id === selected?.user_id ? "is-selected" : ""}" data-select-partner="${p.user_id}">
                    <div class="app-row" style="width:100%;margin:0;">
                      <b>${View.escape(p.full_name)}</b>
                      <span class="${statusBadgeClass(p.status)}">${View.escape(View.label(p.status))}</span>
                    </div>
                    <div class="app-muted" style="font-size:12.5px;">${View.escape(View.label(p.role))} · ${View.escape(p.phone)}</div>
                    <div class="app-muted" style="font-size:12px;">${View.escape(profileSummary(p))} · ${(p.documents || []).length} chứng từ</div>
                  </button>`,
                  )
                  .join("")}
              </div>

              ${
                selected
                  ? `<section class="app-panel" data-partner-detail="${selected.user_id}">
                      <div class="app-row" style="margin-bottom:10px;">
                        <div>
                          <h2 style="margin:0;">${View.escape(selected.full_name)}</h2>
                          <div class="app-muted" style="font-size:13px;">${View.escape(View.label(selected.role))} · SĐT: <b>${View.escape(selected.phone)}</b>${selected.email ? ` · ${View.escape(selected.email)}` : ""}</div>
                        </div>
                        <span class="${statusBadgeClass(selected.status)}">${View.escape(View.label(selected.status))}</span>
                      </div>

                      <div style="padding:12px 14px;border-radius:11px;background:#f8faf6;border:1px solid #e1e8dd;font-size:13.5px;margin-bottom:14px;">
                        ${
                          selected.role === "DRIVER"
                            ? `<div><b>Loại xe:</b> ${View.escape(View.label(selected.profile?.vehicle_type || "MOTORBIKE"))} &nbsp;|&nbsp; <b>Biển số:</b> ${View.escape(selected.profile?.license_plate || "—")}</div>`
                            : `<div><b>Tên quán:</b> ${View.escape(selected.profile?.restaurant_name || "—")}<br><b>Địa chỉ:</b> ${View.escape(selected.profile?.address || "—")}<br><b>Giờ mở cửa:</b> ${View.escape(selected.profile?.opening_time || "07:00")} – ${View.escape(selected.profile?.closing_time || "21:30")}</div>`
                        }
                        ${
                          selected.created_by_admin_id
                            ? `<div style="margin-top:6px;color:#146345;"><b>Tiếp nhận trực tiếp</b> (Admin #${selected.created_by_admin_id})</div>`
                            : ""
                        }
                      </div>

                      ${
                        selected.reject_reason
                          ? `<div class="auth-alert auth-alert--error"><b>Lý do từ chối gần nhất:</b> ${View.escape(selected.reject_reason)}</div>`
                          : ""
                      }

                      <h3 style="margin:8px 0 6px;font-size:15px;">Giấy tờ đính kèm (${(selected.documents || []).length})</h3>
                      ${
                        (selected.documents || []).length === 0
                          ? `<p class="app-muted">Đối tác chưa tải lên chứng từ nào.</p>`
                          : `<div class="kyc-doc-grid">
                              ${selected.documents
                                .map(
                                  (d) => `
                                <div class="kyc-doc-card">
                                  <div data-doc-preview="${d.doc_id}"><div class="kyc-pdf-box">Đang tải…</div></div>
                                  <div class="app-row" style="margin:0;">
                                    <div style="font-size:13px;font-weight:700;color:#1d362b;">${View.escape(View.label(d.doc_type))}</div>
                                    <span class="${statusBadgeClass(d.review_status)}" style="font-size:11px;">${View.escape(View.label(d.review_status))}</span>
                                  </div>
                                </div>`,
                                )
                                .join("")}
                            </div>`
                      }

                      <div class="app-actions" style="margin-top:16px;">
                        ${
                          selected.status !== "ACTIVE"
                            ? `<button type="button" class="app-primary" data-kyc-approve="${selected.user_id}">Phê duyệt & kích hoạt</button>`
                            : ""
                        }
                        ${
                          selected.status !== "REJECTED"
                            ? `<button type="button" class="app-danger-soft" data-kyc-reject="${selected.user_id}">Từ chối hồ sơ</button>`
                            : ""
                        }
                      </div>
                    </section>`
                  : ""
              }
            </div>`
      }
    `;

    // Bind filter form
    const filterForm = this.root.querySelector("[data-kyc-filter]");
    filterForm?.addEventListener("submit", (e) => {
      e.preventDefault();
      const v = View.values(filterForm);
      this.kycRole = v.role;
      this.kycStatus = v.status;
      View.run(e.submitter, () => this.verifications());
    });

    // Bind master queue selection
    this.root.querySelectorAll("[data-select-partner]").forEach((btn) => {
      btn.addEventListener("click", () => {
        this.selectedPartnerId = Number(btn.dataset.selectPartner);
        this.verifications();
      });
    });

    // Load protected previews with Admin Bearer token
    if (selected?.documents?.length) {
      selected.documents.forEach((doc) => {
        const box = this.root.querySelector(`[data-doc-preview="${doc.doc_id}"]`);
        this._loadProtectedDocPreview(doc, box);
      });
    }

    // Bind Approve
    this.root.querySelector("[data-kyc-approve]")?.addEventListener("click", async (e) => {
      const uid = Number(e.currentTarget.dataset.kycApprove);
      if (
        !(await View.confirm(
          "Phê duyệt đối tác?",
          "Tài khoản đối tác sẽ được kích hoạt ngay để nhận đơn / vận hành quán.",
        ))
      ) {
        return;
      }
      await View.run(e.currentTarget, async () => {
        await App.api.post(`/api/v1/admin/verifications/${uid}/approve`, {
          note: "Đã kiểm tra đầy đủ hồ sơ hợp lệ",
        });
        View.toast("Đã phê duyệt đối tác thành công.");
        await this.verifications();
      });
    });

    // Bind Reject
    this.root.querySelector("[data-kyc-reject]")?.addEventListener("click", async (e) => {
      const uid = Number(e.currentTarget.dataset.kycReject);
      const reason = await View.prompt(
        "Từ chối hồ sơ đối tác",
        "Lý do từ chối (bắt buộc — hiển thị cho đối tác để bổ sung)",
        {
          placeholder: "Ví dụ: Ảnh CCCD bị lóa hoặc giấy ATTP hết hạn",
          required: true,
          minlength: 3,
          danger: true,
        },
      );
      if (!reason) return;
      await View.run(e.currentTarget, async () => {
        await App.api.post(`/api/v1/admin/verifications/${uid}/reject`, {
          reject_reason: reason,
        });
        View.toast("Đã từ chối hồ sơ đối tác.");
        await this.verifications();
      });
    });
  }

  async createOfflinePartner() {
    this.root.innerHTML = `
      <div class="app-row" style="margin-bottom:14px;">
        <div>
          <h1 style="margin:0;">Tạo đối tác trực tiếp tại văn phòng</h1>
          <p class="app-muted" style="margin:4px 0 0;">Tiếp nhận và kích hoạt ngay tài khoản Tài xế hoặc Nhà hàng đăng ký trực tiếp (bỏ qua bước OTP và hàng đợi chờ duyệt).</p>
        </div>
        <a class="auth-secondary-btn" style="text-decoration:none;" href="/admin/verifications">← Quay lại hàng đợi KYC</a>
      </div>

      <div id="offlinePartnerAlert" class="auth-alert hidden" role="alert"></div>

      <form id="offlinePartnerForm" class="app-panel">
        <div class="auth-form-grid">
          <div class="auth-field is-full">
            <label for="offRole">Loại đối tác</label>
            <select id="offRole" name="role">
              <option value="DRIVER">Tài xế giao hàng</option>
              <option value="RESTAURANT_MANAGER">Nhà hàng / Quán ăn</option>
            </select>
          </div>
          <div class="auth-field">
            <label for="offName">Họ và tên người đại diện / tài xế</label>
            <input id="offName" name="full_name" type="text" placeholder="Lê Quốc Bảo" required />
          </div>
          <div class="auth-field">
            <label for="offPhone">Số điện thoại</label>
            <input id="offPhone" name="phone_number" type="tel" placeholder="0988776655" pattern="^\\+?[0-9]{9,15}$" required />
          </div>
          <div class="auth-field">
            <label for="offEmail">Email (tùy chọn)</label>
            <input id="offEmail" name="email" type="email" placeholder="doitac@example.com" />
          </div>
          <div class="auth-field">
            <label for="offPass">Mật khẩu khởi tạo</label>
            <input id="offPass" name="password" type="password" minlength="8" placeholder="Tối thiểu 8 ký tự" required />
          </div>
        </div>

        <div data-off-section="DRIVER" class="auth-form-grid" style="margin-top:14px;">
          <div class="auth-field">
            <label for="offVehicle">Loại xe</label>
            <select id="offVehicle" name="vehicle_type">
              <option value="MOTORBIKE">Xe máy</option>
              <option value="ELECTRIC_SCOOTER">Xe máy điện</option>
              <option value="BICYCLE">Xe đạp</option>
              <option value="CAR">Ô tô</option>
            </select>
          </div>
          <div class="auth-field">
            <label for="offPlate">Biển số xe</label>
            <input id="offPlate" name="license_plate" type="text" placeholder="59D2-998.81" required />
          </div>
        </div>

        <div data-off-section="RESTAURANT_MANAGER" class="auth-form-grid hidden" style="margin-top:14px;">
          <div class="auth-field is-full">
            <label for="offRestName">Tên nhà hàng / quán ăn</label>
            <input id="offRestName" name="restaurant_name" type="text" placeholder="Cơm Tấm Ba Ghiền" disabled />
          </div>
          <div class="auth-field is-full">
            <label for="offRestAddr">Địa chỉ quán</label>
            <input id="offRestAddr" name="restaurant_address" type="text" placeholder="84 Đặng Văn Ngữ, Phú Nhuận, TP.HCM" disabled />
            <input type="hidden" name="latitude" value="" disabled />
            <input type="hidden" name="longitude" value="" disabled />
          </div>
          <div class="auth-field is-full" data-off-location-picker></div>
          <div class="auth-field">
            <label for="offOpen">Giờ mở cửa</label>
            <input id="offOpen" name="opening_time" type="time" value="07:00" disabled />
          </div>
          <div class="auth-field">
            <label for="offClose">Giờ đóng cửa</label>
            <input id="offClose" name="closing_time" type="time" value="21:30" disabled />
          </div>
        </div>

        <div style="margin-top:18px;padding-top:14px;border-top:1px solid #e4ebe0;">
          <h3 style="margin:0 0 6px;font-size:14.5px;">Bản scan chứng từ đính kèm (tùy chọn — JPG, PNG hoặc PDF ≤ 5 MB)</h3>
          <div data-off-docs="DRIVER" class="auth-form-grid" style="margin-top:10px;">
            <div class="auth-field">
              <label for="docCccdFront">CCCD mặt trước</label>
              ${View.uploadControl({ id: "docCccdFront", name: "CCCD_FRONT" })}
            </div>
            <div class="auth-field">
              <label for="docCccdBack">CCCD mặt sau</label>
              ${View.uploadControl({ id: "docCccdBack", name: "CCCD_BACK" })}
            </div>
            <div class="auth-field is-full">
              <label for="docDriverLicense">Giấy phép lái xe</label>
              ${View.uploadControl({ id: "docDriverLicense", name: "DRIVER_LICENSE" })}
            </div>
          </div>
          <div data-off-docs="RESTAURANT_MANAGER" class="auth-form-grid hidden" style="margin-top:10px;">
            <div class="auth-field">
              <label for="docBiz">Giấy phép kinh doanh</label>
              ${View.uploadControl({ id: "docBiz", name: "BUSINESS_LICENSE", disabled: true })}
            </div>
            <div class="auth-field">
              <label for="docAttp">Chứng nhận ATTP</label>
              ${View.uploadControl({ id: "docAttp", name: "FOOD_SAFETY_CERT", disabled: true })}
            </div>
            <div class="auth-field is-full">
              <label for="docStorePhoto">Ảnh mặt tiền quán</label>
              ${View.uploadControl({ id: "docStorePhoto", name: "STORE_PHOTO", disabled: true })}
            </div>
          </div>
        </div>

        <div class="app-actions" style="margin-top:18px;">
          <button type="submit" class="app-primary">Tạo & kích hoạt đối tác ngay</button>
        </div>
      </form>
    `;

    const roleSelect = document.getElementById("offRole");
    const alertBox = document.getElementById("offlinePartnerAlert");
    const form = document.getElementById("offlinePartnerForm");
    View.wireUploadControls(form);
    const picker = new App.LocationPicker(
      form.querySelector("[data-off-location-picker]"),
      {
        address: form.elements.restaurant_address,
        latitude: form.elements.latitude,
        longitude: form.elements.longitude,
      },
    );

    const toggleRoleSections = () => {
      const isDriver = roleSelect.value === "DRIVER";
      form.querySelectorAll("[data-off-section], [data-off-docs]").forEach((el) => {
        const match =
          (el.dataset.offSection || el.dataset.offDocs) === roleSelect.value;
        el.classList.toggle("hidden", !match);
        el.querySelectorAll("input, select").forEach((inp) => {
          inp.disabled = !match;
          if (inp.name === "license_plate") inp.required = isDriver;
          if (
            inp.name === "restaurant_name" ||
            inp.name === "restaurant_address"
          ) {
            inp.required = !isDriver;
          }
        });
      });
    };

    roleSelect.addEventListener("change", toggleRoleSections);
    toggleRoleSections();

    form.addEventListener("submit", async (e) => {
      e.preventDefault();
      alertBox.className = "auth-alert hidden";
      const fd = new FormData(form);
      await View.run(e.submitter, async () => {
        try {
          const created = await App.api.post(
            "/api/v1/admin/partners/create-offline",
            fd,
          );
          alertBox.className = "auth-alert auth-alert--success";
          alertBox.innerHTML = `<b>Đã tạo & kích hoạt thành công!</b> ${View.escape(created.full_name)} (${View.escape(View.label(created.role))}) — Trạng thái: <b>${View.escape(View.label(created.status))}</b> (Admin #${created.created_by_admin_id}).`;
          alertBox.classList.remove("hidden");
          View.toast("Đã tạo đối tác trực tiếp và kích hoạt ngay.");
          form.reset();
          form.elements.latitude.value = "";
          form.elements.longitude.value = "";
          picker.status();
          toggleRoleSections();
        } catch (err) {
          alertBox.className = "auth-alert auth-alert--error";
          alertBox.textContent = err.message || "Không thể tạo đối tác.";
          alertBox.classList.remove("hidden");
        }
      });
    });
  }
}
document.addEventListener("DOMContentLoaded", () => {
  const root = document.querySelector("[data-admin-view]");
  if (root) new AdminPortal(root).init();
});
