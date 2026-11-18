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

    // =========================================================================
    // AUTHENTICATION MODALS (STT 17, 18, 19)
    // =========================================================================
    function initAuthModals() {
        const loginModal = document.getElementById("modal_login");
        const registerModal = document.getElementById("modal_register");

        if (loginModal) {
            const loginForm = loginModal.querySelector("form[onsubmit], form:not([method='dialog'])");
            if (loginForm) {
                loginForm.removeAttribute("onsubmit");
                loginForm.addEventListener("submit", async function (e) {
                    e.preventDefault();
                    const userInput = loginForm.querySelector('input[type="text"]');
                    const passInput = loginForm.querySelector('input[type="password"]');
                    const roleSelect = document.getElementById("loginRoleSelect");

                    const username = (userInput?.value || "").trim();
                    const password = passInput?.value === "••••••••" ? "12345678" : (passInput?.value || "");

                    try {
                        const resp = await fetch("/api/v1/auth/login", {
                            method: "POST",
                            headers: { "Content-Type": "application/json" },
                            body: JSON.stringify({ username, password }),
                        });
                        if (resp.ok) {
                            const data = await resp.json();
                            saveSession(data);
                            loginModal.close();
                            showToast(`✓ Xin chào ${data.user?.full_name || username}!`);
                            const roleRedirect = {
                                CUSTOMER: "/",
                                RESTAURANT_MANAGER: "/restaurant/orders",
                                DRIVER: "/driver/order-board",
                                ADMIN: "/admin/dashboard",
                            };
                            const targetUrl = roleRedirect[data.user?.role] || roleSelect?.value;
                            if (targetUrl && targetUrl !== window.location.pathname) {
                                window.location.href = targetUrl;
                            }
                            return;
                        }
                        const err = await resp.json().catch(() => ({}));
                        showToast(err.detail || "Đăng nhập không thành công.");
                    } catch {
                        loginModal.close();
                        if (roleSelect?.value) window.location.href = roleSelect.value;
                    }
                });
            }
        }

        if (registerModal) {
            const regForm = registerModal.querySelector("form[onsubmit], form:not([method='dialog'])");
            if (regForm) {
                regForm.removeAttribute("onsubmit");
                regForm.addEventListener("submit", async function (e) {
                    e.preventDefault();
                    const fullName = regForm.querySelector('input[type="text"]')?.value.trim();
                    const phone = regForm.querySelector('input[type="tel"]')?.value.trim();
                    const role = regForm.querySelector("select")?.value || "CUSTOMER";
                    const email = regForm.querySelector('input[type="email"]')?.value.trim();
                    const password = regForm.querySelector('input[type="password"]')?.value;

                    try {
                        const resp = await fetch("/api/v1/auth/register", {
                            method: "POST",
                            headers: { "Content-Type": "application/json" },
                            body: JSON.stringify({ full_name: fullName, phone, role, email, password }),
                        });
                        const data = await resp.json().catch(() => ({}));
                        if (resp.ok) {
                            saveSession(data);
                            registerModal.close();
                            showToast("✓ Tạo tài khoản & đăng nhập thành công!");
                            return;
                        }
                        showToast(data.detail || "Không thể tạo tài khoản.");
                    } catch {
                        registerModal.close();
                        showToast("Không thể kết nối máy chủ.");
                    }
                });
            }
        }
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
    // CHECKOUT PAGE (STT 29)
    // =========================================================================
    function initCheckoutPage() {
        if (window.location.pathname !== "/checkout") return;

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
            const labelText = checkedRadio?.closest("label")?.textContent?.toUpperCase() || "COD";
            let method = "COD";
            if (labelText.includes("VNPAY")) method = "VNPAY";
            else if (labelText.includes("MOMO")) method = "MOMO";
            else if (labelText.includes("VÍ")) method = "WALLET";

            const inputs = document.querySelectorAll("section input");
            const addressText = inputs[2]?.value?.trim() || "19 Nguyễn Hữu Thọ, Quận 7, TP.HCM";
            const noteText = inputs[3]?.value?.trim() || "";

            try {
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
                        payment_token: method === "COD" ? null : "WEB_CHECKOUT_TOKEN",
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
                showToast(err.detail || "Chuyển sang chế độ xem trước theo dõi đơn.");
                window.location.href = checkoutBtn.getAttribute("href");
            } catch {
                window.location.href = checkoutBtn.getAttribute("href");
            }
        });
    }

    // =========================================================================
    // LIVE ORDER TRACKING + WEBSOCKET (STT 30)
    // =========================================================================
    function initTrackingPage() {
        const match = window.location.pathname.match(/^\/tracking\/([^/]+)$/);
        if (!match) return;

        const orderId = match[1];
        const token = getToken();
        if (!token || !/^\d+$/.test(orderId)) return;

        function updateTrackingUI(data) {
            const statusBadge = document.querySelector("span.rounded-full.bg-emerald-50");
            if (statusBadge && data.internal_status) {
                statusBadge.innerHTML = `<span class="h-2.5 w-2.5 rounded-full bg-emerald-500 animate-ping"></span> ${data.status} (${data.internal_status})`;
            }
            if (data.driver && data.driver.latitude != null && data.driver.longitude != null) {
                const driverBox = document.querySelector(".bg-\\[\\#143e31\\] .text-emerald-100");
                if (driverBox) {
                    driverBox.textContent = `Tọa độ: ${Number(data.driver.latitude).toFixed(4)}° N, ${Number(
                        data.driver.longitude
                    ).toFixed(4)}° E`;
                }
            }
        }

        fetch(`/api/v1/customer/orders/${orderId}/tracking`, {
            headers: { Authorization: `Bearer ${token}` },
        })
            .then((r) => (r.ok ? r.json() : null))
            .then((data) => {
                if (data) updateTrackingUI(data);
            })
            .catch(() => {});

        try {
            const proto = window.location.protocol === "https:" ? "wss:" : "ws:";
            const ws = new WebSocket(`${proto}//${window.location.host}/ws/orders/${orderId}/tracking`);
            ws.addEventListener("open", () => {
                ws.send(JSON.stringify({ token }));
            });
            ws.addEventListener("message", (evt) => {
                const payload = JSON.parse(evt.data || "{}");
                if (payload.event === "TRACKING_UPDATED") {
                    updateTrackingUI(payload);
                }
            });
        } catch {
            // ignore WebSocket fallback
        }
    }

    // =========================================================================
    // PROFILE & ORDER HISTORY (STT 27)
    // =========================================================================
    function initProfileAndHistoryPages() {
        if (window.location.pathname === "/profile") {
            const form = document.querySelector("section form");
            if (form) {
                form.removeAttribute("onsubmit");
                form.addEventListener("submit", async function (e) {
                    e.preventDefault();
                    const inputs = form.querySelectorAll("input");
                    const fullName = inputs[0]?.value.trim();
                    const phone = inputs[1]?.value.trim();
                    const address = inputs[2]?.value.trim();
                    const token = getToken();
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
            const cards = document.querySelectorAll("section article");
            filterBtns.forEach((btn, idx) => {
                btn.addEventListener("click", () => {
                    filterBtns.forEach((b) => {
                        b.className = "bg-white text-[#243b30] px-4 py-2 rounded-lg border border-[#e3e8df]";
                    });
                    btn.className = "bg-[#146345] text-white font-semibold px-4 py-2 rounded-lg border-0";
                    cards.forEach((card) => {
                        const txt = card.textContent || "";
                        if (idx === 0) card.style.display = "";
                        else if (idx === 1) card.style.display = txt.includes("Đang giao") ? "" : "none";
                        else card.style.display = txt.includes("Đã hoàn tất") ? "" : "none";
                    });
                });
            });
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
