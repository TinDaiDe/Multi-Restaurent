/**
 * Customer App Interactive Module (M1 - STT 27, 28, 29, 30)
 * - Kết nối Auth Modals (/api/v1/auth/login, /register, /logout)
 * - Đồng bộ Bottom Navigation active state (Mobile-First)
 * - Quản lý Giỏ hàng (/cart), Đặt hàng & Thanh toán (/checkout -> POST /api/v1/customer/orders)
 * - Theo dõi đơn hàng trực tiếp qua WebSocket (/ws/orders/{order_id}/tracking)
 * - Cập nhật Hồ sơ (/profile) & Lọc Lịch sử đơn (/order-history)
 */
(function () {
    "use strict";

    let toastTimer = null;

    function formatVND(amount) {
        return Number(amount || 0).toLocaleString("vi-VN") + "đ";
    }

    function showToast(message) {
        let toast = document.getElementById("toast");
        if (!toast) {
            toast = document.createElement("div");
            toast.id = "toast";
            toast.className = "toast";
            toast.setAttribute("role", "status");
            document.body.appendChild(toast);
        }
        toast.textContent = message;
        toast.hidden = false;
        clearTimeout(toastTimer);
        toastTimer = setTimeout(() => {
            toast.hidden = true;
        }, 3000);
    }

    function getToken() {
        try {
            return localStorage.getItem("labep-token") || "";
        } catch {
            return "";
        }
    }

    function saveSession(authData) {
        try {
            if (authData.access_token) localStorage.setItem("labep-token", authData.access_token);
            if (authData.refresh_token) localStorage.setItem("labep-refresh-token", authData.refresh_token);
            if (authData.user) localStorage.setItem("labep-user", JSON.stringify(authData.user));
        } catch {
            // ignore storage errors
        }
    }

    function clearSession() {
        try {
            localStorage.removeItem("labep-token");
            localStorage.removeItem("labep-refresh-token");
            localStorage.removeItem("labep-user");
        } catch {
            // ignore
        }
    }

    function initBottomNavAndCartOpen() {
        const path = window.location.pathname;
        document.querySelectorAll("#customerBottomNav .customer-bottom-link").forEach((link) => {
            if (link.getAttribute("href") === path) {
                link.classList.remove("text-[#243b30]", "font-medium");
                link.classList.add("text-[#146345]", "font-bold", "bg-[#f0f6ec]");
            }
        });

        if (!document.querySelector("#grid")) {
            document.querySelector("#cartOpen")?.addEventListener("click", () => {
                window.location.href = "/cart";
            });
        }
    }

    // Auth modals are handled globally by public/static/js/auth-portal.js
    function initAuthModals() {
        // Kept for backward compatibility; window.LaBepAuth handles login/register/logout.
    }

    // =========================================================================
    // CART PAGE (STT 28)
    // =========================================================================
    function initCartPage() {
        if (window.location.pathname !== "/cart") return;

        const qtyWrappers = document.querySelectorAll(".inline-flex.items-center.gap-2");
        if (!qtyWrappers.length) return;

        function parsePrice(text) {
            const digits = String(text || "").replace(/[^\d]/g, "");
            return Number(digits || 0);
        }

        function recalcCartPageTotals() {
            let subtotal = 0;
            let totalQty = 0;
            document.querySelectorAll(".divide-y > div").forEach((row) => {
                const qtyEl = row.querySelector("b");
                const priceEl = row.querySelector(".price");
                if (!qtyEl || !priceEl) return;
                if (!priceEl.dataset.unitPrice) {
                    const initialQty = Math.max(1, Number(qtyEl.textContent || 1));
                    priceEl.dataset.unitPrice = String(Math.round(parsePrice(priceEl.textContent) / initialQty));
                }
                const unitPrice = Number(priceEl.dataset.unitPrice || 0);
                const qty = Math.max(0, Number(qtyEl.textContent || 0));
                const lineTotal = unitPrice * qty;
                priceEl.textContent = formatVND(lineTotal);
                subtotal += lineTotal;
                totalQty += qty;
            });

            const summaryAside = document.querySelector("aside");
            if (summaryAside) {
                const summaryLines = summaryAside.querySelectorAll(".space-y-2\\.5 > div");
                if (summaryLines[0]) {
                    const label = summaryLines[0].querySelector("span");
                    const val = summaryLines[0].querySelector("b");
                    if (label) label.textContent = `Tạm tính (${totalQty} phần)`;
                    if (val) val.textContent = formatVND(subtotal);
                }
                const shipping = subtotal > 0 ? 15000 : 0;
                const discount = subtotal >= 120000 ? 15000 : 0;
                if (summaryLines[2]) {
                    const discVal = summaryLines[2].querySelector("b");
                    if (discVal) discVal.textContent = discount > 0 ? `−${formatVND(discount)}` : "0đ";
                }
                const totalEl = summaryAside.querySelector("span.price");
                if (totalEl) totalEl.textContent = formatVND(Math.max(0, subtotal + shipping - discount));
            }
            const countBadge = document.getElementById("cartCount");
            if (countBadge) countBadge.textContent = String(totalQty);
        }

        qtyWrappers.forEach((wrapper) => {
            const buttons = wrapper.querySelectorAll("button");
            const qtyEl = wrapper.querySelector("b");
            if (buttons.length < 2 || !qtyEl) return;

            buttons[0].addEventListener("click", () => {
                const cur = Number(qtyEl.textContent || 1);
                if (cur > 1) {
                    qtyEl.textContent = String(cur - 1);
                    recalcCartPageTotals();
                    showToast("Đã cập nhật số lượng món.");
                }
            });
            buttons[1].addEventListener("click", () => {
                const cur = Number(qtyEl.textContent || 1);
                qtyEl.textContent = String(Math.min(99, cur + 1));
                recalcCartPageTotals();
                showToast("Đã cập nhật số lượng món.");
            });
        });
    }

    // =========================================================================
    // CHECKOUT PAGE (STT 29 + Voucher Picker + Sandbox Payment Token)
    // =========================================================================
    function initCheckoutPage() {
        if (window.location.pathname !== "/checkout") return;

        let estimatedCheckoutTotal = 203000;
        const labels = Array.from(document.querySelectorAll('input[name="payment_method"]')).map((r) =>
            r.closest("label")
        );
        labels.forEach((lbl) => {
            if (!lbl) return;
            lbl.addEventListener("click", () => {
                labels.forEach((other) => {
                    if (!other) return;
                    other.className = "flex items-start gap-3 border border-[#e1e7df] p-4 rounded-xl cursor-pointer";
                });
                lbl.className =
                    "flex items-start gap-3 border-2 border-[#146345] bg-[#f0f6ec] p-4 rounded-xl cursor-pointer";
            });
        });

        // Load public active vouchers for quick selection
        fetch("/api/v1/customer/vouchers")
            .then((r) => (r.ok ? r.json() : null))
            .then((res) => {
                const wrap = document.getElementById("checkoutVoucherList");
                const vInput = document.getElementById("checkoutVoucherInput");
                if (!wrap || !res || !Array.isArray(res.items)) return;
                wrap.innerHTML = res.items
                    .map(
                        (v) =>
                            `<button type="button" data-pick-voucher="${v.code}" class="rounded-lg border border-[#d6e5d2] bg-[#f4f8f2] px-2.5 py-1 text-[11px] font-semibold text-[#146345] cursor-pointer">${v.code} (${
                                v.discount_type === "PERCENT" ? "-" + v.amount + "%" : "-" + formatVND(v.amount)
                            })</button>`
                    )
                    .join("");
                wrap.querySelectorAll("[data-pick-voucher]").forEach((btn) => {
                    btn.addEventListener("click", () => {
                        if (vInput) vInput.value = btn.getAttribute("data-pick-voucher") || "";
                    });
                });
            })
            .catch(() => {});

        const tokenOnLoad = getToken();
        if (tokenOnLoad) {
            fetch("/api/v1/customer/cart?latitude=10.7326&longitude=106.6998", {
                headers: { Authorization: `Bearer ${tokenOnLoad}` },
            })
                .then((r) => (r.ok ? r.json() : null))
                .then((quote) => {
                    if (!quote || !Array.isArray(quote.items) || !quote.items.length) return;
                    const box = document.getElementById("checkoutItemsSummary");
                    const totalEl = document.getElementById("checkoutTotalAmount");
                    if (box) {
                        const rows = quote.items
                            .map((it) => `<div class="flex justify-between"><span>${it.quantity}x ${it.name}</span><b>${formatVND(it.line_total)}</b></div>`)
                            .join("");
                        const ship = `<div class="flex justify-between text-[#819087]"><span>Phí giao hàng (${quote.distance_km ?? 1.5} km)</span><span>${formatVND(quote.estimated_delivery_fee || 0)}</span></div>`;
                        box.innerHTML = rows + ship;
                    }
                    if (quote.estimated_total != null) {
                        estimatedCheckoutTotal = Number(quote.estimated_total);
                        if (totalEl) totalEl.textContent = formatVND(estimatedCheckoutTotal);
                    }
                })
                .catch(() => {});
        }

        const checkoutBtn = document.querySelector('aside a[href^="/tracking"]');
        if (!checkoutBtn) return;

        checkoutBtn.addEventListener("click", async function (e) {
            const token = getToken();
            if (!token) {
                try {
                    localStorage.removeItem("labep-cart");
                } catch {}
                return;
            }
            e.preventDefault();
            const checkedRadio = document.querySelector('input[name="payment_method"]:checked');
            let method = checkedRadio?.value || "COD";
            if (!["COD", "WALLET", "VNPAY", "MOMO"].includes(method)) {
                const labelText = checkedRadio?.closest("label")?.textContent?.toUpperCase() || "COD";
                if (labelText.includes("VNPAY")) method = "VNPAY";
                else if (labelText.includes("MOMO")) method = "MOMO";
                else if (labelText.includes("VÍ")) method = "WALLET";
                else method = "COD";
            }

            const addressText = document.getElementById("checkoutAddressInput")?.value?.trim() || "19 Nguyễn Hữu Thọ, Quận 7, TP.HCM";
            const noteText = document.getElementById("checkoutNoteInput")?.value?.trim() || "";
            const voucherCode = document.getElementById("checkoutVoucherInput")?.value?.trim().toUpperCase() || null;

            try {
                let paymentToken = null;
                if (method !== "COD") {
                    const sbxResp = await fetch("/api/v1/payments/sandbox/token", {
                        method: "POST",
                        headers: {
                            "Content-Type": "application/json",
                            Authorization: `Bearer ${token}`,
                        },
                        body: JSON.stringify({ payment_method: method, amount: Math.max(1000, estimatedCheckoutTotal) }),
                    });
                    const sbxData = await sbxResp.json().catch(() => ({}));
                    if (!sbxResp.ok) {
                        showToast(sbxData.detail || "Không thể tạo token thanh toán.");
                        return;
                    }
                    paymentToken = sbxData.payment_token;
                }

                const resp = await fetch("/api/v1/customer/orders", {
                    method: "POST",
                    headers: {
                        "Content-Type": "application/json",
                        Authorization: `Bearer ${token}`,
                    },
                    body: JSON.stringify({
                        delivery_address: {
                            address: addressText,
                            latitude: 10.7326,
                            longitude: 106.6998,
                        },
                        payment_method: method,
                        payment_token: paymentToken,
                        voucher_code: voucherCode || null,
                        note: noteText,
                    }),
                });
                if (resp.ok) {
                    const order = await resp.json();
                    try {
                        localStorage.removeItem("labep-cart");
                    } catch {}
                    showToast(`✓ Tạo đơn #${order.order_code} thành công!`);
                    window.location.href = `/tracking/${order.id}`;
                    return;
                }
                const err = await resp.json().catch(() => ({}));
                showToast(err.detail || "Không thể đặt đơn hàng.");
            } catch {
                showToast("Lỗi kết nối máy chủ khi đặt hàng.");
            }
        });
    }

    // =========================================================================
    // LIVE ORDER TRACKING + LEAFLET MAP + RESILIENT WEBSOCKET (STT 30)
    // =========================================================================
    function initTrackingPage() {
        const match = window.location.pathname.match(/^\/tracking\/([^/]+)$/);
        if (!match) return;

        const orderId = match[1];
        const token = getToken();
        const gps = window.LaBepGPS;
        const map = gps ? gps.createMap("customerTrackingMap", 10.7582, 106.696, 13) : null;

        let pickupMarker = null;
        let dropoffMarker = null;
        let driverMarker = null;
        let trailPolyline = null;
        let routePolyline = null;
        let lastDriverLatLng = null;

        function setWsBadge(state) {
            const badge = document.getElementById("trackingWsBadge");
            if (!badge) return;
            if (state === "LIVE") {
                badge.className = "inline-flex items-center gap-1.5 bg-emerald-50 border border-emerald-200 text-[#146345] px-3 py-1.5 rounded-full text-[11px] font-bold";
                badge.textContent = "● WebSocket Live (<1s)";
            } else if (state === "POLLING") {
                badge.className = "inline-flex items-center gap-1.5 bg-amber-50 border border-amber-200 text-amber-800 px-3 py-1.5 rounded-full text-[11px] font-bold";
                badge.textContent = "↻ Fallback Polling 5s";
            } else {
                badge.className = "inline-flex items-center gap-1.5 bg-gray-100 border border-gray-200 text-gray-600 px-3 py-1.5 rounded-full text-[11px] font-bold";
                badge.textContent = "○ Preview Mode";
            }
        }

        function updateTimelineSteps(data) {
            const internal = data.internal_status || "";
            const step = data.step || "";
            let activeIdx = 1;
            if (internal === "COMPLETED") activeIdx = 5;
            else if (internal === "DELIVERING" || step === "PICKED_UP") activeIdx = 4;
            else if (data.driver) activeIdx = 3;
            else if (["CONFIRMED", "PREPARING", "READY_FOR_PICKUP", "WAITING_FOR_DRIVER"].includes(internal)) activeIdx = 2;

            document.querySelectorAll("#trackingTimeline [data-step]").forEach((card) => {
                const idx = Number(card.getAttribute("data-step"));
                if (idx < activeIdx) {
                    card.className = "p-3.5 rounded-xl bg-[#f0f6ec] border border-[#146345] text-[#146345]";
                } else if (idx === activeIdx) {
                    card.className = "p-3.5 rounded-xl bg-[#146345] text-white shadow-md";
                } else {
                    card.className = "p-3.5 rounded-xl bg-[#f7f8f5] border border-[#e3e8df] text-[#819087]";
                }
            });
        }

        async function renderMapFromSnapshot(data) {
            if (!map || typeof window.L === "undefined") return;
            const pickup = data.pickup;
            const dropoff = data.dropoff;
            const driver = data.driver;

            if (pickup && pickup.latitude != null && pickup.longitude != null) {
                if (!pickupMarker) {
                    pickupMarker = window.L.marker([pickup.latitude, pickup.longitude], { icon: gps.makeIcon("restaurant") })
                        .addTo(map)
                        .bindPopup(`<b>🏪 ${pickup.name}</b><br/>${pickup.address}`);
                } else {
                    pickupMarker.setLatLng([pickup.latitude, pickup.longitude]);
                }
            }
            if (dropoff && dropoff.latitude != null && dropoff.longitude != null) {
                if (!dropoffMarker) {
                    dropoffMarker = window.L.marker([dropoff.latitude, dropoff.longitude], { icon: gps.makeIcon("customer") })
                        .addTo(map)
                        .bindPopup(`<b>📍 Điểm giao:</b><br/>${dropoff.address}`);
                } else {
                    dropoffMarker.setLatLng([dropoff.latitude, dropoff.longitude]);
                }
            }

            if (driver && driver.latitude != null && driver.longitude != null) {
                let heading = 0;
                if (lastDriverLatLng && gps) {
                    heading = gps.bearingDeg(lastDriverLatLng[0], lastDriverLatLng[1], driver.latitude, driver.longitude);
                }
                lastDriverLatLng = [driver.latitude, driver.longitude];
                if (!driverMarker) {
                    driverMarker = window.L.marker([driver.latitude, driver.longitude], {
                        icon: gps.makeIcon("driver", heading),
                    })
                        .addTo(map)
                        .bindPopup(`<b>🛵 ${driver.name}</b><br/>${driver.license_plate || ""}`);
                } else {
                    driverMarker.setLatLng([driver.latitude, driver.longitude]);
                    driverMarker.setIcon(gps.makeIcon("driver", heading));
                }
            }

            if (Array.isArray(data.breadcrumbs) && data.breadcrumbs.length > 0) {
                const pts = data.breadcrumbs.map((p) => [p.latitude, p.longitude]);
                if (!trailPolyline) {
                    trailPolyline = window.L.polyline(pts, { color: "#146345", weight: 4 }).addTo(map);
                } else {
                    trailPolyline.setLatLngs(pts);
                }
            }

            if (pickup && dropoff && pickup.latitude != null && dropoff.latitude != null && !routePolyline && gps) {
                const fromLat = driver && driver.latitude != null ? driver.latitude : pickup.latitude;
                const fromLng = driver && driver.longitude != null ? driver.longitude : pickup.longitude;
                const routePts = await gps.fetchStreetRoute(fromLat, fromLng, dropoff.latitude, dropoff.longitude);
                routePolyline = window.L.polyline(routePts, {
                    color: "#2563eb",
                    weight: 3.5,
                    dashArray: "8 6",
                    opacity: 0.7,
                }).addTo(map);
                const boundsGroup = window.L.featureGroup(
                    [pickupMarker, dropoffMarker, driverMarker].filter(Boolean)
                );
                if (boundsGroup.getLayers().length > 0) {
                    map.fitBounds(boundsGroup.getBounds().pad(0.25));
                }
            }
        }

        function updateTrackingUI(data) {
            const statusBadge = document.getElementById("trackingStatusBadge");
            if (statusBadge && data.internal_status) {
                statusBadge.innerHTML = `<span class="h-2.5 w-2.5 rounded-full bg-emerald-500 animate-ping"></span> ${data.status} (${data.internal_status})`;
            }
            const distEta = document.getElementById("trackingDistanceEta");
            if (distEta) {
                if (data.is_terminal) {
                    distEta.textContent = data.internal_status === "COMPLETED" ? "✓ Đã giao thành công" : `Đơn ${data.internal_status}`;
                } else if (data.remaining_distance_km != null) {
                    distEta.textContent = `Còn lại: ${data.remaining_distance_km} km (~${data.eta_minutes || 1} phút)`;
                }
            }
            const coordsEl = document.getElementById("trackingDriverCoords");
            if (coordsEl) {
                if (data.driver && data.driver.latitude != null && data.driver.longitude != null) {
                    coordsEl.textContent = `📍 Tọa độ tài xế: ${Number(data.driver.latitude).toFixed(5)}° N, ${Number(data.driver.longitude).toFixed(5)}° E`;
                } else if (data.is_terminal) {
                    coordsEl.textContent = "🔒 Đã ẩn tọa độ GPS trực tiếp sau khi đơn kết thúc (Geospatial Privacy)";
                }
            }
            if (data.driver) {
                const nameEl = document.getElementById("trackingDriverName");
                const metaEl = document.getElementById("trackingDriverMeta");
                const callEl = document.getElementById("trackingCallDriver");
                if (nameEl) nameEl.textContent = data.driver.name || "Tài xế đối tác";
                if (metaEl) metaEl.textContent = `${data.driver.license_plate || "Xe máy"} • ★ ${data.driver.rating_avg || "4.9"}`;
                if (callEl && data.driver.phone) callEl.href = `tel:${data.driver.phone}`;
            }
            if (data.pickup) {
                const pEl = document.getElementById("trackingPickupAddr");
                if (pEl) pEl.textContent = `${data.pickup.name} — ${data.pickup.address}`;
            }
            if (data.dropoff) {
                const dEl = document.getElementById("trackingDropoffAddr");
                if (dEl) dEl.textContent = data.dropoff.address;
            }
            updateTimelineSteps(data);
            renderMapFromSnapshot(data);
        }

        if (!token || !/^\d+$/.test(orderId)) {
            setWsBadge("DEMO");
            renderMapFromSnapshot({
                pickup: { name: "Bếp Nhà", address: "124 Nguyễn Thị Minh Khai, Q.3", latitude: 10.778921, longitude: 106.691405 },
                dropoff: { address: "19 Nguyễn Hữu Thọ, Quận 7", latitude: 10.7326, longitude: 106.6998 },
                driver: { name: "Lê Hoàng Nam", license_plate: "59-G2 482.19", latitude: 10.7582, longitude: 106.6972 },
                breadcrumbs: [[10.778921, 106.691405], [10.768, 106.695], [10.7582, 106.6972]].map(([lat, lng]) => ({ latitude: lat, longitude: lng })),
            });
            return;
        }

        function pollTracking() {
            fetch(`/api/v1/customer/orders/${orderId}/tracking`, {
                headers: { Authorization: `Bearer ${token}` },
            })
                .then((r) => (r.ok ? r.json() : null))
                .then((data) => {
                    if (data) updateTrackingUI(data);
                })
                .catch(() => {});
        }

        pollTracking();
        if (gps) {
            gps.createResilientSocket({
                wsPath: `/ws/orders/${orderId}/tracking`,
                token,
                pollFn: pollTracking,
                pollIntervalMs: 5000,
                onStatusChange: setWsBadge,
                onMessage: (payload) => {
                    if (payload.event === "TRACKING_UPDATED") {
                        updateTrackingUI(payload);
                    }
                },
            });
        }
    }

    // =========================================================================
    // PROFILE, WALLET, ORDER HISTORY & ORDER REVIEW (STT 27)
    // =========================================================================
    function initProfileAndHistoryPages() {
        if (window.location.pathname === "/profile") {
            const token = getToken();
            const form = document.getElementById("customerProfileForm") || document.querySelector("section form");

            function renderCustomerWallet(w) {
                if (!w) return;
                const bal = document.getElementById("customerWalletBalance");
                if (bal) bal.textContent = formatVND(w.available_balance);
                const list = document.getElementById("customerWalletTxList");
                if (list && Array.isArray(w.transactions)) {
                    list.innerHTML = w.transactions.length
                        ? w.transactions
                              .slice(0, 5)
                              .map(
                                  (tx) =>
                                      `<div class="flex justify-between"><span>${tx.description || tx.tx_type}</span><b class="${
                                          tx.amount >= 0 ? "text-[#146345]" : "text-red-700"
                                      }">${tx.amount >= 0 ? "+" : ""}${formatVND(tx.amount)}</b></div>`
                              )
                              .join("")
                        : "<div>Chưa có giao dịch ví.</div>";
                }
            }

            if (token) {
                fetch("/api/v1/customer/profile", { headers: { Authorization: `Bearer ${token}` } })
                    .then((r) => (r.ok ? r.json() : null))
                    .then((p) => {
                        if (!p) return;
                        const setTxt = (id, v) => {
                            const e = document.getElementById(id);
                            if (e && v) e.textContent = v;
                        };
                        const setVal = (id, v) => {
                            const e = document.getElementById(id);
                            if (e && v) e.value = v;
                        };
                        setTxt("profileCardName", p.full_name);
                        setTxt("profileCardEmail", p.email);
                        setTxt("profileCardPhone", p.phone);
                        const init = String(p.full_name || "KH").trim().slice(0, 2).toUpperCase();
                        setTxt("profileCardInitials", init);
                        setVal("profileFullNameInput", p.full_name);
                        setVal("profilePhoneInput", p.phone);
                        if (Array.isArray(p.addresses) && p.addresses[0]?.address) {
                            setVal("profileAddressInput", p.addresses[0].address);
                        }
                    })
                    .catch(() => {});

                fetch("/api/v1/wallet/me", { headers: { Authorization: `Bearer ${token}` } })
                    .then((r) => (r.ok ? r.json() : null))
                    .then((w) => renderCustomerWallet(w))
                    .catch(() => {});
            }

            async function mutateCustomerWallet(kind) {
                if (!token) {
                    showToast("Vui lòng đăng nhập để sử dụng Ví.");
                    return;
                }
                const amount = Number(document.getElementById("customerWalletAmount")?.value || 0);
                if (!(amount > 0)) {
                    showToast("Số tiền phải lớn hơn 0.");
                    return;
                }
                const resp = await fetch(`/api/v1/wallet/${kind}`, {
                    method: "POST",
                    headers: { "Content-Type": "application/json", Authorization: `Bearer ${token}` },
                    body: JSON.stringify({ amount }),
                });
                const data = await resp.json().catch(() => ({}));
                if (!resp.ok) {
                    showToast(data.detail || "Thao tác ví thất bại.");
                    return;
                }
                if (data.wallet) renderCustomerWallet(data.wallet);
                showToast(kind === "topup" ? `✓ Đã nạp ${formatVND(amount)} vào ví!` : `✓ Đã rút ${formatVND(amount)}!`);
            }

            document.getElementById("customerWalletTopupBtn")?.addEventListener("click", () => mutateCustomerWallet("topup"));
            document.getElementById("customerWalletWithdrawBtn")?.addEventListener("click", () => mutateCustomerWallet("withdraw"));

            if (form) {
                form.removeAttribute("onsubmit");
                form.addEventListener("submit", async function (e) {
                    e.preventDefault();
                    const fullName = document.getElementById("profileFullNameInput")?.value.trim();
                    const phone = document.getElementById("profilePhoneInput")?.value.trim();
                    const address = document.getElementById("profileAddressInput")?.value.trim();
                    if (!token) {
                        showToast("✓ Đã lưu hồ sơ (chế độ demo local).");
                        return;
                    }
                    try {
                        const resp = await fetch("/api/v1/customer/profile", {
                            method: "PUT",
                            headers: {
                                "Content-Type": "application/json",
                                Authorization: `Bearer ${token}`,
                            },
                            body: JSON.stringify({
                                full_name: fullName,
                                phone,
                                addresses: address
                                    ? [{ label: "Mặc định", address, latitude: 10.7326, longitude: 106.6998, is_default: true }]
                                    : undefined,
                            }),
                        });
                        if (resp.ok) showToast("✓ Đã cập nhật hồ sơ lên hệ thống!");
                        else showToast("Không thể cập nhật hồ sơ.");
                    } catch {
                        showToast("Lỗi kết nối máy chủ.");
                    }
                });
            }
        }

        if (window.location.pathname === "/order-history") {
            const filterBtns = document.querySelectorAll(".flex.gap-2.mb-5 button");
            const listWrap = document.getElementById("customerOrderHistoryList");
            let currentFilterIdx = 0;

            function applyOrderFilter() {
                document.querySelectorAll("#customerOrderHistoryList article").forEach((card) => {
                    const txt = card.textContent || "";
                    const isDone = txt.includes("Đã hoàn tất") || txt.includes("DELIVERED") || txt.includes("COMPLETED");
                    if (currentFilterIdx === 0) card.style.display = "";
                    else if (currentFilterIdx === 1) card.style.display = !isDone && !txt.includes("CANCELLED") ? "" : "none";
                    else card.style.display = isDone ? "" : "none";
                });
            }

            filterBtns.forEach((btn, idx) => {
                btn.addEventListener("click", () => {
                    currentFilterIdx = idx;
                    filterBtns.forEach((b) => {
                        b.className = "bg-white text-[#243b30] px-4 py-2 rounded-lg border border-[#e3e8df]";
                    });
                    btn.className = "bg-[#146345] text-white font-semibold px-4 py-2 rounded-lg border-0";
                    applyOrderFilter();
                });
            });

            const token = getToken();
            const reviewModal = document.getElementById("modal_order_review");
            const reviewForm = document.getElementById("orderReviewForm");

            async function loadRealOrders() {
                if (!token || !listWrap) return;
                try {
                    const resp = await fetch("/api/v1/customer/orders", {
                        headers: { Authorization: `Bearer ${token}` },
                    });
                    if (!resp.ok) return;
                    const res = await resp.json();
                    const items = res.items || [];
                    if (!items.length) {
                        listWrap.innerHTML = '<div class="rounded-2xl border border-[#e3e8df] bg-white p-6 text-center text-xs text-[#819087]">Bạn chưa có đơn hàng nào.</div>';
                        return;
                    }
                    listWrap.innerHTML = items
                        .map((o) => {
                            const done = o.internal_status === "COMPLETED" || o.status === "DELIVERED";
                            const reviewBtn = done
                                ? o.reviewed
                                    ? '<span class="text-[11px] font-semibold text-[#146345] bg-emerald-50 px-3 py-1.5 rounded-lg">✓ Đã đánh giá</span>'
                                    : `<button type="button" data-review-order="${o.id}" class="rounded-xl border border-[#146345] text-[#146345] text-xs font-semibold px-3.5 py-2 bg-white cursor-pointer">⭐ Đánh giá</button>`
                                : "";
                            return `
                            <article class="rounded-2xl border ${done ? "border-[#e3e8df]" : "border-[#146345]"} bg-white p-5 flex flex-col md:flex-row justify-between gap-4 items-start md:items-center">
                                <div class="space-y-1 text-xs">
                                    <div class="flex items-center gap-2">
                                        <span class="font-bold text-sm text-[#243b30]">#${o.order_code}</span>
                                        <span class="bg-emerald-50 text-[#146345] font-bold px-2.5 py-0.5 rounded-full border border-emerald-200">${o.status}</span>
                                    </div>
                                    <div class="font-semibold text-[#243b30]">🏪 ${o.restaurant_name}</div>
                                    <div class="text-[#819087]">${o.payment_method} (${o.payment_status}) • ${o.created_at || ""}</div>
                                </div>
                                <div class="flex items-center gap-3 w-full md:w-auto justify-between">
                                    <div class="text-right">
                                        <div class="text-[11px] text-[#819087]">Tổng tiền</div>
                                        <div class="price text-base">${formatVND(o.total_amount)}</div>
                                    </div>
                                    <div class="flex items-center gap-2">
                                        ${reviewBtn}
                                        <a href="/tracking/${o.id}" class="rounded-xl bg-[#146345] text-white text-xs font-semibold px-4 py-2 no-underline">Theo dõi →</a>
                                    </div>
                                </div>
                            </article>`;
                        })
                        .join("");

                    listWrap.querySelectorAll("[data-review-order]").forEach((btn) => {
                        btn.addEventListener("click", () => {
                            const oid = btn.getAttribute("data-review-order");
                            const hidden = document.getElementById("reviewOrderIdInput");
                            if (hidden) hidden.value = oid || "";
                            reviewModal?.showModal();
                        });
                    });
                    applyOrderFilter();
                } catch {
                    // keep static fallback
                }
            }

            if (reviewForm) {
                reviewForm.addEventListener("submit", async (e) => {
                    e.preventDefault();
                    const oid = document.getElementById("reviewOrderIdInput")?.value;
                    if (!oid || !token) return;
                    const resp = await fetch(`/api/v1/customer/orders/${encodeURIComponent(oid)}/review`, {
                        method: "POST",
                        headers: { "Content-Type": "application/json", Authorization: `Bearer ${token}` },
                        body: JSON.stringify({
                            restaurant_rating: Number(document.getElementById("reviewRestRating")?.value || 5),
                            driver_rating: Number(document.getElementById("reviewDriverRating")?.value || 5),
                            comment: document.getElementById("reviewCommentInput")?.value.trim() || null,
                        }),
                    });
                    const data = await resp.json().catch(() => ({}));
                    if (!resp.ok) {
                        showToast(data.detail || "Không thể gửi đánh giá.");
                        return;
                    }
                    reviewModal?.close();
                    showToast("✓ Cảm ơn bạn đã đánh giá đơn hàng!");
                    loadRealOrders();
                });
            }
            loadRealOrders();
        }
    }

    document.addEventListener("DOMContentLoaded", function () {
        initBottomNavAndCartOpen();
        initAuthModals();
        initCartPage();
        initCheckoutPage();
        initTrackingPage();
        initProfileAndHistoryPages();
    });
})();
