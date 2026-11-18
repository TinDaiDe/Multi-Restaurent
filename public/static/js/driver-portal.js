/**
 * Driver Portal Interactive Module (M1 Frontend - STT 35, 36, 37, 38)
 * - STT 35: Định vị GPS liên tục mỗi 10s (navigator.geolocation + POST /api/v1/driver/location).
 * - STT 36: Bật/Tắt trạng thái sẵn sàng & Popup/Card nhận cuốc mới với đồng hồ đếm ngược 60 giây.
 * - STT 37: Giao diện Lộ trình giao hàng & Cập nhật trạng thái tuần tự (ARRIVED_AT_STORE -> PICKED_UP -> DELIVERED).
 * - STT 38: Dashboard Ví tài xế & Cảnh báo khóa nhận cuốc khi số dư khả dụng < 100.000đ.
 */
(function () {
    "use strict";

    const MIN_REQUIRED_BALANCE = 100000;
    const GPS_INTERVAL_MS = 10000;
    const OFFER_COUNTDOWN_SECONDS = 60;

    let currentLat = 10.7791;
    let currentLng = 106.6928;
    let activeOrderId = null;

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
        let container = document.getElementById("driverToastContainer");
        if (!container) {
            container = document.createElement("div");
            container.id = "driverToastContainer";
            container.className = "fixed bottom-20 right-4 z-50 flex flex-col gap-2 max-w-sm";
            document.body.appendChild(container);
        }
        const palette =
            tone === "danger"
                ? "bg-red-700 text-white border-red-800"
                : tone === "warning"
                ? "bg-amber-600 text-white border-amber-700"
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
            throw new Error(err.detail || "Yêu cầu thất bại.");
        }
        return resp.json();
    }

    // =========================================================================
    // STT 35: ĐỊNH VỊ GPS LIÊN TỤC MỖI 10 GIÂY
    // =========================================================================
    async function pushDriverLocation(lat, lng) {
        currentLat = lat;
        currentLng = lng;
        const gpsText = document.querySelector(".text-\\[\\#819087\\]");
        if (gpsText && gpsText.textContent.includes("Tọa độ:")) {
            gpsText.textContent = `Tọa độ: ${lat.toFixed(4)}° N, ${lng.toFixed(4)}° E • Đồng bộ mỗi 10s`;
        }
        try {
            const data = await apiFetch("/api/v1/driver/location", {
                method: "POST",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify({ latitude: lat, longitude: lng }),
            });
            if (data && data.driver) {
                checkWalletThreshold(data.driver.wallet_balance - (data.driver.wallet_locked_balance || 0));
            }
        } catch {
            // Chạy tiếp ở chế độ offline preview
        }
    }

    function initGpsHeartbeat() {
        const toggle = document.getElementById("driverOnlineToggle");
        if (toggle) {
            toggle.addEventListener("change", async function () {
                const isOnline = toggle.checked;
                try {
                    await apiFetch("/api/v1/driver/status", {
                        method: "PATCH",
                        headers: { "Content-Type": "application/json" },
                        body: JSON.stringify({ is_online: isOnline }),
                    });
                } catch {
                    // ignore offline preview
                }
                showToast(
                    isOnline ? "● Đã bật trạng thái Sẵn sàng nhận đơn!" : "○ Đã tạm tắt nhận cuốc mới.",
                    isOnline ? "success" : "warning"
                );
            });
        }

        if (navigator.geolocation) {
            navigator.geolocation.watchPosition(
                (pos) => {
                    currentLat = pos.coords.latitude;
                    currentLng = pos.coords.longitude;
                },
                () => {},
                { enableHighAccuracy: true, maximumAge: 5000 }
            );
        }

        setInterval(() => {
            if (!toggle || toggle.checked) {
                pushDriverLocation(currentLat, currentLng);
            }
        }, GPS_INTERVAL_MS);
    }

    // =========================================================================
    // STT 38: KIỂM TRA HẠN MỨC VÍ TÀI XẾ (< 100.000đ -> KHÓA NHẬN CUỐC)
    // =========================================================================
    function checkWalletThreshold(availableBalance) {
        const existingBanner = document.getElementById("driverWalletLockBanner");
        const isLocked = Number(availableBalance) < MIN_REQUIRED_BALANCE;

        if (!isLocked) {
            if (existingBanner) existingBanner.remove();
            return;
        }

        if (!existingBanner) {
            const main = document.querySelector("main");
            if (main) {
                const banner = document.createElement("div");
                banner.id = "driverWalletLockBanner";
                banner.className =
                    "rounded-2xl bg-red-50 border-2 border-red-300 text-red-800 p-4 mb-4 text-xs flex items-center justify-between gap-3";
                banner.innerHTML = `
                    <div>
                        <div class="font-extrabold text-sm">🔒 Ví tài xế dưới hạn mức tối thiểu (${formatVND(MIN_REQUIRED_BALANCE)})</div>
                        <div class="mt-0.5">Số dư khả dụng hiện tại: <b>${formatVND(availableBalance)}</b>. Hệ thống tạm khóa nhận cuốc COD mới cho tới khi bạn nạp thêm ký quỹ.</div>
                    </div>
                    <a href="/driver/earnings" class="shrink-0 rounded-xl bg-red-700 text-white font-bold px-3.5 py-2 no-underline">Xem ví</a>
                `;
                main.prepend(banner);
            }
        }

        const acceptBtn = document.querySelector('a[href="/driver/delivery-active"]');
        if (acceptBtn) {
            acceptBtn.classList.add("opacity-50", "pointer-events-none");
            acceptBtn.textContent = "🔒 Cần nạp ví ≥ 100.000đ để nhận cuốc";
        }
    }

    // =========================================================================
    // STT 36: BẢNG NHẬN CUỐC & ĐỒNG HỒ ĐẾM NGƯỢC 60 GIÂY
    // =========================================================================
    function initOrderBoardPage() {
        if (window.location.pathname !== "/driver/order-board") return;

        const countdownEl = document.querySelector(".text-xl.font-extrabold.text-amber-600");
        let remaining = OFFER_COUNTDOWN_SECONDS;
        if (countdownEl) {
            countdownEl.textContent = `00:${String(remaining).padStart(2, "0")}s`;
            const timer = setInterval(() => {
                remaining -= 1;
                if (remaining <= 0) {
                    clearInterval(timer);
                    countdownEl.textContent = "00:00s (Hết hạn)";
                    showToast("⏱ Đề xuất cuốc đã hết thời gian 60s, hệ thống chuyển sang tài xế kế cận.", "warning");
                    return;
                }
                countdownEl.textContent = `00:${String(remaining).padStart(2, "0")}s`;
            }, 1000);
        }

        const declineBtn = document.querySelector("section button.border-red-200");
        const acceptLink = document.querySelector('section a[href="/driver/delivery-active"]');

        if (declineBtn) {
            declineBtn.addEventListener("click", async () => {
                if (activeOrderId) {
                    try {
                        await apiFetch(`/api/v1/driver/orders/${activeOrderId}/response`, {
                            method: "POST",
                            headers: { "Content-Type": "application/json" },
                            body: JSON.stringify({ action: "DECLINE" }),
                        });
                    } catch {}
                }
                const offerSection = declineBtn.closest("section");
                if (offerSection) offerSection.style.opacity = "0.55";
                showToast("✕ Đã từ chối cuốc xe.", "warning");
            });
        }

        if (acceptLink) {
            acceptLink.addEventListener("click", async (e) => {
                if (!activeOrderId || !getToken()) return;
                e.preventDefault();
                try {
                    await apiFetch(`/api/v1/driver/orders/${activeOrderId}/response`, {
                        method: "POST",
                        headers: { "Content-Type": "application/json" },
                        body: JSON.stringify({ action: "ACCEPT" }),
                    });
                    showToast("✓ Đã nhận cuốc thành công!", "success");
                    window.location.href = "/driver/delivery-active";
                } catch (err) {
                    showToast(err.message, "danger");
                }
            });
        }

        apiFetch("/api/v1/driver/orders/current")
            .then((data) => {
                if (!data) return;
                if (data.driver) {
                    checkWalletThreshold(data.driver.wallet_balance - (data.driver.wallet_locked_balance || 0));
                }
                if (data.offers && data.offers.length > 0) {
                    activeOrderId = data.offers[0].order_id;
                }
            })
            .catch(() => {});
    }

    // =========================================================================
    // STT 37: LỘ TRÌNH GIAO HÀNG & NÚT GẠT CHUYỂN TRẠNG THÁI
    // =========================================================================
    function initDeliveryActivePage() {
        if (window.location.pathname !== "/driver/delivery-active") return;

        const stepButtons = document.querySelectorAll(".grid.grid-cols-3.gap-2 button");
        const modal = document.getElementById("modal_complete_delivery");
        const modalCompleteBtn = modal ? modal.querySelector("button.bg-\\[\\#146345\\]") : null;

        apiFetch("/api/v1/driver/orders/current")
            .then((data) => {
                if (!data) return;
                if (data.trip) {
                    activeOrderId = data.trip.order_id;
                    const title = document.querySelector("h1");
                    if (title) title.textContent = `Đang thực hiện đơn #${data.trip.order_code}`;
                }
            })
            .catch(() => {});

        if (stepButtons[0]) {
            stepButtons[0].disabled = false;
            stepButtons[0].addEventListener("click", async () => {
                if (activeOrderId) {
                    try {
                        await apiFetch(`/api/v1/driver/orders/${activeOrderId}/step`, {
                            method: "PATCH",
                            headers: { "Content-Type": "application/json" },
                            body: JSON.stringify({ step: "ARRIVED_AT_STORE" }),
                        });
                    } catch (err) {
                        showToast(err.message, "danger");
                        return;
                    }
                }
                showToast("✓ Đã xác nhận tới quán lấy hàng!", "success");
            });
        }

        if (stepButtons[1]) {
            stepButtons[1].addEventListener("click", async () => {
                if (activeOrderId) {
                    try {
                        await apiFetch(`/api/v1/driver/orders/${activeOrderId}/step`, {
                            method: "PATCH",
                            headers: { "Content-Type": "application/json" },
                            body: JSON.stringify({ step: "PICKED_UP" }),
                        });
                    } catch (err) {
                        showToast(err.message, "danger");
                        return;
                    }
                }
                showToast("🛵 Đã lấy món — Bắt đầu giao hàng tới khách!", "success");
            });
        }

        if (modalCompleteBtn) {
            modalCompleteBtn.removeAttribute("onclick");
            modalCompleteBtn.addEventListener("click", async () => {
                if (activeOrderId) {
                    try {
                        await apiFetch(`/api/v1/driver/orders/${activeOrderId}/complete`, {
                            method: "POST",
                            headers: { "Content-Type": "application/json" },
                            body: JSON.stringify({ cod_collected: true }),
                        });
                    } catch (err) {
                        showToast(err.message, "danger");
                        return;
                    }
                }
                modal.close();
                showToast("✓ Hoàn tất giao đơn! Thu nhập đã cộng vào ví.", "success");
            });
        }
    }

    // =========================================================================
    // STT 38: DASHBOARD VÍ TIỀN TÀI XẾ (/driver/earnings)
    // =========================================================================
    function initEarningsPage() {
        if (window.location.pathname !== "/driver/earnings") return;

        apiFetch("/api/v1/driver/earnings")
            .then((data) => {
                if (!data) return;
                checkWalletThreshold(data.wallet_available_balance);
                const cards = document.querySelectorAll(".grid.grid-cols-3 .text-lg");
                if (cards[0]) cards[0].textContent = formatVND(data.net_earnings);
                if (cards[2]) cards[2].textContent = formatVND(data.wallet_available_balance);
            })
            .catch(() => {});
    }

    document.addEventListener("DOMContentLoaded", function () {
        initGpsHeartbeat();
        initOrderBoardPage();
        initDeliveryActivePage();
        initEarningsPage();
    });
})();
