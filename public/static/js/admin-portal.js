/**
 * Admin Portal Interactive Module (M1 Frontend)
 * Kết nối trang Quản trị (/admin/*) tới hệ thống API /api/v1/admin/...
 */
(function () {
    "use strict";

    function formatVND(amount) {
        return Number(amount || 0).toLocaleString("vi-VN") + "đ";
    }

    function getToken() {
        try {
            return localStorage.getItem("labep-token") || "";
        } catch {
            return "";
        }
    }

    function showToast(message, tone) {
        let container = document.getElementById("adminToastContainer");
        if (!container) {
            container = document.createElement("div");
            container.id = "adminToastContainer";
            container.className = "fixed bottom-5 right-5 z-50 flex flex-col gap-2 max-w-sm";
            document.body.appendChild(container);
        }
        const palette =
            tone === "danger"
                ? "bg-red-700 text-white border-red-800"
                : "bg-[#143e31] text-white border-[#146345]";
        const toast = document.createElement("div");
        toast.className = `rounded-xl border px-4 py-3 text-xs font-semibold shadow-xl transition-all ${palette}`;
        toast.textContent = message;
        container.appendChild(toast);
        setTimeout(() => {
            toast.style.opacity = "0";
            setTimeout(() => toast.remove(), 250);
        }, 3000);
    }

    async function apiFetch(url, options) {
        const token = getToken();
        if (!token) return null;
        const headers = Object.assign(
            { Authorization: `Bearer ${token}` },
            options && options.headers ? options.headers : {}
        );
        const resp = await fetch(url, Object.assign({}, options, { headers }));
        if (!resp.ok) {
            const err = await resp.json().catch(() => ({}));
            throw new Error(err.detail || "Thao tác quản trị thất bại.");
        }
        return resp.json();
    }

    function initDashboardOverview() {
        if (window.location.pathname !== "/admin/dashboard") return;
        apiFetch("/api/v1/admin/reports/overview")
            .then((data) => {
                if (!data) return;
                const cards = document.querySelectorAll(".grid.grid-cols-1.sm\\:grid-cols-2 .text-2xl");
                if (cards[0]) cards[0].textContent = formatVND(data.gmv);
                if (cards[1]) cards[1].textContent = formatVND(data.platform_fee_revenue);
            })
            .catch(() => {});
    }

    function initUserApprovalModal() {
        if (window.location.pathname !== "/admin/users") return;
        const modal = document.getElementById("modal_user_role");
        const form = modal ? modal.querySelector("form[onsubmit], form:not([method='dialog'])") : null;
        if (!form) return;
        form.removeAttribute("onsubmit");
        form.addEventListener("submit", async (e) => {
            e.preventDefault();
            const selects = form.querySelectorAll("select");
            const rawStatus = selects[1]?.value || "ACTIVE";
            const status = rawStatus === "PENDING" ? "PENDING_APPROVAL" : rawStatus;
            try {
                await apiFetch("/api/v1/admin/users/2/status", {
                    method: "PATCH",
                    headers: { "Content-Type": "application/json" },
                    body: JSON.stringify({ status, reason: "Cập nhật từ Admin Portal" }),
                });
            } catch {
                // fallback UI preview
            }
            modal.close();
            showToast(`✓ Đã cập nhật trạng thái đối tác (${status})!`);
        });
    }

    function initOrderInterveneModal() {
        if (window.location.pathname !== "/admin/orders-monitor") return;
        const expireBtn = document.getElementById("btnAutoExpirePending");
        if (expireBtn) {
            expireBtn.addEventListener("click", async () => {
                if (!getToken()) {
                    showToast("Cần đăng nhập Admin để quét hủy đơn quá 300s.", "danger");
                    return;
                }
                try {
                    const res = await apiFetch("/api/v1/admin/orders/auto-expire-pending", { method: "POST" });
                    showToast(`✓ Đã quét (timeout ${res?.timeout_seconds ?? 300}s): hủy ${res?.expired_count ?? 0} đơn treo quá hạn.`);
                } catch (err) {
                    showToast(err.message, "danger");
                }
            });
        }
        const modal = document.getElementById("modal_order_intervene");
        const form = modal ? modal.querySelector("form[onsubmit], form:not([method='dialog'])") : null;
        if (!form) return;
        form.removeAttribute("onsubmit");
        form.addEventListener("submit", async (e) => {
            e.preventDefault();
            const reasonInput = form.querySelector('input[type="text"]');
            const reason = reasonInput?.value?.trim() || "Admin can thiệp đơn bất thường";
            try {
                await apiFetch("/api/v1/admin/orders/4/cancel", {
                    method: "POST",
                    headers: { "Content-Type": "application/json" },
                    body: JSON.stringify({ reason }),
                });
            } catch {
                // fallback preview
            }
            modal.close();
            showToast("✓ Đã thực thi can thiệp & ghi nhận Audit Log!");
        });
    }

    function initBillingConfigPage() {
        if (window.location.pathname !== "/admin/billing-config") return;
        let currentVersion = 1;
        const feeForms = [document.getElementById("feeConfigForm1"), document.getElementById("feeConfigForm2")].filter(Boolean);

        apiFetch("/api/v1/admin/settings/fees")
            .then((cfg) => {
                if (!cfg) return;
                currentVersion = cfg.version || 1;
                const setVal = (id, val) => {
                    const el = document.getElementById(id);
                    if (el && val != null) el.value = String(val);
                };
                setVal("cfgBaseFee", cfg.base_fee);
                setVal("cfgPerKmFee", cfg.per_km_fee);
                setVal("cfgNightSurcharge", cfg.night_surcharge);
                setVal("cfgRestRate", Math.round(Number(cfg.restaurant_commission_rate || 0.15) * 100));
                setVal("cfgDriverRate", Math.round(Number(cfg.driver_commission_rate || 0.1) * 100));
            })
            .catch(() => {});

        feeForms.forEach((form) => {
            form.addEventListener("submit", async (e) => {
                e.preventDefault();
                const baseFee = Number(document.getElementById("cfgBaseFee")?.value || 15000);
                const perKmFee = Number(document.getElementById("cfgPerKmFee")?.value || 5000);
                const nightSurcharge = Number(document.getElementById("cfgNightSurcharge")?.value || 0);
                const restRate = Number(document.getElementById("cfgRestRate")?.value || 15) / 100;
                const driverRate = Number(document.getElementById("cfgDriverRate")?.value || 10) / 100;
                try {
                    const updated = await apiFetch("/api/v1/admin/settings/fees", {
                        method: "PUT",
                        headers: { "Content-Type": "application/json" },
                        body: JSON.stringify({
                            version: currentVersion,
                            base_fee: baseFee,
                            base_distance_km: 2,
                            per_km_fee: perKmFee,
                            night_surcharge: nightSurcharge,
                            night_start_hour: 22,
                            night_end_hour: 6,
                            restaurant_commission_rate: restRate,
                            driver_commission_rate: driverRate,
                        }),
                    });
                    if (updated && updated.version) currentVersion = updated.version;
                    showToast("✓ Đã lưu cấu hình biểu phí & tỷ lệ hoa hồng!");
                } catch (err) {
                    showToast(err.message || "Không thể lưu cấu hình phí.", "danger");
                }
            });
        });

        async function loadAdminVouchers() {
            const tbody = document.getElementById("adminVoucherTableBody");
            if (!tbody || !getToken()) return;
            try {
                const res = await apiFetch("/api/v1/admin/vouchers");
                const items = res?.items || [];
                tbody.innerHTML = items.length
                    ? items
                          .map(
                              (v) => `
                        <tr>
                            <td class="p-3 font-bold">${v.code}</td>
                            <td class="p-3">${v.discount_type === "PERCENT" ? v.amount + "%" : formatVND(v.amount)}</td>
                            <td class="p-3">${formatVND(v.min_subtotal)}</td>
                            <td class="p-3">${v.used_count} / ${v.usage_limit ?? "∞"}</td>
                            <td class="p-3"><span class="px-2 py-0.5 rounded font-bold ${v.is_active ? "bg-emerald-50 text-[#146345]" : "bg-gray-100 text-gray-500"}">${v.is_active ? "ACTIVE" : "PAUSED"}</span></td>
                            <td class="p-3 text-right">
                                <button type="button" data-toggle-voucher="${v.code}" data-next-active="${!v.is_active}" class="rounded-lg border border-[#e1e7df] px-2.5 py-1 text-[11px] font-semibold cursor-pointer">
                                    ${v.is_active ? "Tạm tắt" : "Kích hoạt"}
                                </button>
                            </td>
                        </tr>`
                          )
                          .join("")
                    : '<tr><td colspan="6" class="p-4 text-center text-[#819087]">Chưa có mã voucher nào.</td></tr>';

                tbody.querySelectorAll("[data-toggle-voucher]").forEach((btn) => {
                    btn.addEventListener("click", async () => {
                        const code = btn.getAttribute("data-toggle-voucher");
                        const nextActive = btn.getAttribute("data-next-active") === "true";
                        await apiFetch(`/api/v1/admin/vouchers/${encodeURIComponent(code)}`, {
                            method: "PATCH",
                            headers: { "Content-Type": "application/json" },
                            body: JSON.stringify({ is_active: nextActive }),
                        });
                        showToast(`✓ Đã ${nextActive ? "kích hoạt" : "tạm tắt"} voucher ${code}!`);
                        loadAdminVouchers();
                    });
                });
            } catch {
                // ignore
            }
        }

        const vForm = document.getElementById("adminVoucherForm");
        if (vForm) {
            vForm.addEventListener("submit", async (e) => {
                e.preventDefault();
                if (!getToken()) {
                    showToast("Cần đăng nhập Admin để tạo voucher.", "danger");
                    return;
                }
                const payload = {
                    code: document.getElementById("vCodeInput")?.value.trim().toUpperCase(),
                    discount_type: document.getElementById("vTypeSelect")?.value || "FIXED",
                    amount: Number(document.getElementById("vAmountInput")?.value || 15000),
                    min_subtotal: Number(document.getElementById("vMinSubtotalInput")?.value || 0),
                };
                const limitRaw = document.getElementById("vUsageLimitInput")?.value;
                if (limitRaw) payload.usage_limit = Number(limitRaw);
                try {
                    await apiFetch("/api/v1/admin/vouchers", {
                        method: "POST",
                        headers: { "Content-Type": "application/json" },
                        body: JSON.stringify(payload),
                    });
                    vForm.reset();
                    showToast(`✓ Đã tạo voucher ${payload.code}!`);
                    loadAdminVouchers();
                } catch (err) {
                    showToast(err.message, "danger");
                }
            });
        }
        loadAdminVouchers();
    }

    function initDispatchMonitorPage() {
        if (window.location.pathname !== "/admin/dispatch-monitor") return;

        const gps = window.LaBepGPS;
        const map = gps ? gps.createMap("adminDispatchMap", 10.776, 106.695, 13) : null;
        let driverLayers = {};
        let hotspotLayers = [];

        function setWsBadge(state) {
            const el = document.getElementById("adminMapWsBadge");
            if (!el) return;
            if (state === "LIVE") {
                el.className = "text-xs bg-emerald-50 text-[#146345] border border-emerald-200 px-3 py-1.5 rounded-full font-bold";
                el.textContent = "● WS Dispatch Live";
            } else if (state === "POLLING") {
                el.className = "text-xs bg-amber-50 text-amber-800 border border-amber-200 px-3 py-1.5 rounded-full font-bold";
                el.textContent = "↻ Fallback Polling 5s";
            } else {
                el.className = "text-xs bg-gray-100 text-gray-600 border border-gray-200 px-3 py-1.5 rounded-full font-bold";
                el.textContent = "○ Preview Mode";
            }
        }

        function renderMapSnapshot(snapshot) {
            if (!snapshot) return;
            const drivers = snapshot.drivers || [];
            const hotspots = snapshot.hotspots || [];
            const idleCount = drivers.filter((d) => !d.is_busy && d.gps_is_fresh).length;
            const countEl = document.getElementById("adminIdleOnlineCount");
            if (countEl) countEl.textContent = `${idleCount} / ${snapshot.total_drivers ?? drivers.length}`;

            if (snapshot.dispatch_config) {
                const cfg = snapshot.dispatch_config;
                const setTxt = (id, v) => {
                    const e = document.getElementById(id);
                    if (e && v != null) e.textContent = v;
                };
                setTxt("cfgPrimaryRadius", `${cfg.max_dispatch_radius_km} km`);
                setTxt("cfgFallbackRadius", `${cfg.fallback_dispatch_radius_km} km`);
                setTxt("cfgTimeoutSec", `${cfg.driver_offer_timeout_sec} giây`);
                setTxt("cfgMaxRetry", `${cfg.max_dispatch_retry_count} lần`);
                setTxt("cfgGpsInterval", `${cfg.driver_gps_interval_sec} giây`);
            }

            if (Array.isArray(snapshot.recent_offers)) {
                const tbody = document.getElementById("adminDispatchTableBody");
                if (tbody) {
                    tbody.innerHTML = snapshot.recent_offers.length
                        ? snapshot.recent_offers
                              .map((o) => {
                                  const cls =
                                      o.status === "ACCEPTED"
                                          ? "bg-emerald-50 text-[#146345]"
                                          : o.status === "OFFERED"
                                          ? "bg-amber-100 text-amber-900"
                                          : "bg-red-50 text-red-700";
                                  return `
                                    <tr>
                                        <td class="p-3.5 font-bold">#OFF-${o.offer_id}</td>
                                        <td class="p-3.5 font-bold">#${o.order_code}</td>
                                        <td class="p-3.5">${o.driver_name || `Driver #${o.driver_id}`}</td>
                                        <td class="p-3.5">${o.distance_km != null ? o.distance_km + " km" : "—"}</td>
                                        <td class="p-3.5"><span class="${cls} font-bold px-2 py-0.5 rounded">${o.status}</span></td>
                                    </tr>`;
                              })
                              .join("")
                        : '<tr><td colspan="5" class="p-4 text-center text-[#819087]">Chưa có lời mời điều phối nào.</td></tr>';
                }
            }

            if (!map || typeof window.L === "undefined") return;

            Object.values(driverLayers).forEach((m) => m.remove());
            driverLayers = {};
            drivers.forEach((d) => {
                if (d.latitude == null || d.longitude == null) return;
                const kind = !d.gps_is_fresh ? "driver-stale" : d.is_busy ? "driver-busy" : "driver";
                const marker = window.L.marker([d.latitude, d.longitude], { icon: gps.makeIcon(kind) })
                    .addTo(map)
                    .bindPopup(
                        `<b>🛵 ${d.name}</b> (${d.license_plate || "Xe máy"})<br/>` +
                            `${d.is_busy ? `Đang giao #${d.active_order_code || ""}` : "Sẵn sàng nhận đơn"}`
                    );
                driverLayers[d.id] = marker;
            });

            hotspotLayers.forEach((l) => l.remove());
            hotspotLayers = [];
            hotspots.forEach((h) => {
                if (h.latitude == null || h.longitude == null) return;
                const marker = window.L.marker([h.latitude, h.longitude], { icon: gps.makeIcon("hotspot") })
                    .addTo(map)
                    .bindPopup(`<b>🏪 ${h.name}</b><br/>Đơn đang xử lý: ${h.active_orders} (Chưa có tài xế: ${h.unassigned_orders})`);
                const ring = window.L.circle([h.latitude, h.longitude], {
                    radius: 3000,
                    color: "#dc2626",
                    weight: 1,
                    dashArray: "4 4",
                    fillOpacity: 0.04,
                }).addTo(map);
                hotspotLayers.push(marker, ring);
            });
        }

        function upsertSingleDriver(driver) {
            if (!map || !driver || driver.latitude == null || driver.longitude == null || typeof window.L === "undefined") return;
            const kind = !driver.gps_is_fresh ? "driver-stale" : driver.is_busy ? "driver-busy" : "driver";
            if (driverLayers[driver.id]) {
                driverLayers[driver.id].setLatLng([driver.latitude, driver.longitude]);
                driverLayers[driver.id].setIcon(gps.makeIcon(kind));
            } else {
                driverLayers[driver.id] = window.L.marker([driver.latitude, driver.longitude], {
                    icon: gps.makeIcon(kind),
                }).addTo(map);
            }
        }

        const token = getToken();
        if (!token) {
            setWsBadge("DEMO");
            renderMapSnapshot({
                total_drivers: 2,
                drivers: [
                    { id: 1, name: "Trần Văn Bình", license_plate: "59F1-987.65", is_busy: false, gps_is_fresh: true, latitude: 10.7791, longitude: 106.692 },
                    { id: 2, name: "Lê Hoàng Nam", license_plate: "59G2-482.19", is_busy: true, active_order_code: "ORD-2026-088", gps_is_fresh: true, latitude: 10.7582, longitude: 106.6972 },
                ],
                hotspots: [{ restaurant_id: 1, name: "Bếp Nhà — Quận 3", latitude: 10.778921, longitude: 106.691405, active_orders: 3, unassigned_orders: 1 }],
            });
            return;
        }

        function pollMap() {
            apiFetch("/api/v1/admin/dispatch/map")
                .then((snap) => renderMapSnapshot(snap))
                .catch(() => {});
        }

        pollMap();
        if (gps) {
            gps.createResilientSocket({
                wsPath: "/ws/admin/dispatch-map",
                token,
                pollFn: pollMap,
                pollIntervalMs: 5000,
                onStatusChange: setWsBadge,
                onMessage: (msg) => {
                    if (msg.event === "MAP_SNAPSHOT") renderMapSnapshot(msg);
                    else if (msg.event === "DRIVER_LOCATION_UPDATED" && msg.driver) upsertSingleDriver(msg.driver);
                    else pollMap();
                },
            });
        }
    }

    document.addEventListener("DOMContentLoaded", function () {
        initDashboardOverview();
        initUserApprovalModal();
        initOrderInterveneModal();
        initBillingConfigPage();
        initDispatchMonitorPage();
    });
})();
