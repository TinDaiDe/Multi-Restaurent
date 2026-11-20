/**
 * Driver Portal Interactive Module (M1 Frontend - STT 35, 36, 37, 38)
 * - STT 35: Định vị GPS liên tục mỗi 10s (navigator.geolocation + POST /api/v1/driver/location + WS /ws/driver/live).
 * - STT 36: Bản đồ Leaflet + Vòng quét PostGIS 3km/5km + Danh sách Offer thực tế & countdown 30s.
 * - STT 37: Bản đồ OSRM lộ trình thực + Bộ mô phỏng xe chạy Demo + Cập nhật bước (ARRIVED_AT_STORE -> PICKED_UP -> DELIVERED + POD upload).
 * - STT 38: Dashboard Ví tài xế & Cảnh báo khóa nhận cuốc COD khi số dư khả dụng < 100.000đ.
 */
(function () {
    "use strict";

    const MIN_REQUIRED_BALANCE = 100000;
    const GPS_INTERVAL_MS = 10000;
    const OFFER_COUNTDOWN_SECONDS = 30;
    const DEFAULT_RESTAURANT = { lat: 10.778921, lng: 106.691405, name: "Bếp Nhà — Cơm Ngon Mỗi Ngày" };
    const DEFAULT_DROPOFF = { lat: 10.7326, lng: 106.6998, address: "19 Nguyễn Hữu Thọ, Quận 7" };

    let currentLat = 10.7791;
    let currentLng = 106.6928;
    let currentHeading = 0;
    let currentSpeedKmh = 24;
    let currentAccuracyM = 12;
    let activeOrderId = null;
    let currentTrip = null;
    let currentOffers = [];
    let countdownTimer = null;
    let driverSocket = null;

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

    function updateWsStatusBadge(elId, state) {
        const el = document.getElementById(elId);
        if (!el) return;
        if (state === "LIVE") {
            el.className = "bg-emerald-50 text-[#146345] border border-emerald-200 font-bold text-[11px] px-2.5 py-1 rounded-full";
            el.textContent = "● WS LIVE (<1s)";
        } else if (state === "POLLING") {
            el.className = "bg-amber-50 text-amber-800 border border-amber-200 font-bold text-[11px] px-2.5 py-1 rounded-full";
            el.textContent = "↻ POLLING 5s (Dự phòng)";
        } else {
            el.className = "bg-gray-100 text-gray-600 border border-gray-200 font-bold text-[11px] px-2.5 py-1 rounded-full";
            el.textContent = "○ DEMO / OFFLINE";
        }
    }

    // =========================================================================
    // STT 35: ĐỊNH VỊ GPS LIÊN TỤC MỖI 10 GIÂY (+ TELEMETRY HEADING / SPEED)
    // =========================================================================
    async function pushDriverLocation(lat, lng, opts) {
        const gps = window.LaBepGPS;
        if (gps && (lat !== currentLat || lng !== currentLng)) {
            currentHeading = gps.bearingDeg(currentLat, currentLng, lat, lng);
        }
        currentLat = Number(lat);
        currentLng = Number(lng);
        const heading = opts && opts.heading != null ? opts.heading : currentHeading;
        const speedKmh = opts && opts.speedKmh != null ? opts.speedKmh : currentSpeedKmh;
        const accuracyM = opts && opts.accuracyM != null ? opts.accuracyM : currentAccuracyM;

        const readout = document.getElementById("driverGpsReadout");
        if (readout) {
            readout.textContent = `Tọa độ: ${currentLat.toFixed(5)}° N, ${currentLng.toFixed(5)}° E • Hướng: ${Math.round(heading)}° • Sai số: ±${Math.round(accuracyM)}m • Bán kính 3.0 km (mở rộng 5.0 km)`;
        }

        const payload = {
            latitude: currentLat,
            longitude: currentLng,
            heading,
            speed_kmh: speedKmh,
            accuracy_m: accuracyM,
        };

        try {
            const data = await apiFetch("/api/v1/driver/location", {
                method: "POST",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify(payload),
            });
            if (data) {
                if (data.driver) {
                    const avail = (data.driver.wallet_balance || 0) - (data.driver.wallet_locked_balance || 0);
                    checkWalletThreshold(avail, data.driver.is_locked_for_dispatch);
                }
                if (data.gps_telemetry && opts && opts.onTelemetry) {
                    opts.onTelemetry(data.gps_telemetry);
                }
                if (Array.isArray(data.offers) && opts && opts.onOffers) {
                    opts.onOffers(data.offers);
                }
            }
            return data;
        } catch {
            return null;
        }
    }

    function initGpsHeartbeat(onLocationUpdate) {
        const toggle = document.getElementById("driverOnlineToggle");
        if (toggle) {
            toggle.addEventListener("change", async function () {
                const isOnline = toggle.checked;
                try {
                    const data = await apiFetch("/api/v1/driver/status", {
                        method: "PATCH",
                        headers: { "Content-Type": "application/json" },
                        body: JSON.stringify({ is_online: isOnline }),
                    });
                    if (data && Array.isArray(data.offers) && onLocationUpdate) {
                        onLocationUpdate({ offers: data.offers, driver: data.driver });
                    }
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
                    if (pos.coords.heading != null && !Number.isNaN(pos.coords.heading)) {
                        currentHeading = pos.coords.heading;
                    }
                    if (pos.coords.speed != null && !Number.isNaN(pos.coords.speed)) {
                        currentSpeedKmh = Number((pos.coords.speed * 3.6).toFixed(1));
                    }
                    if (pos.coords.accuracy != null) {
                        currentAccuracyM = pos.coords.accuracy;
                    }
                },
                () => {},
                { enableHighAccuracy: true, maximumAge: 5000 }
            );
        }

        setInterval(() => {
            if (!toggle || toggle.checked) {
                pushDriverLocation(currentLat, currentLng, {
                    onOffers: (offers) => onLocationUpdate && onLocationUpdate({ offers }),
                    onTelemetry: (telemetry) => onLocationUpdate && onLocationUpdate({ telemetry }),
                });
            }
        }, GPS_INTERVAL_MS);
    }

    // =========================================================================
    // STT 38: KIỂM TRA HẠN MỨC VÍ TÀI XẾ (< 100.000đ -> KHÓA NHẬN CUỐC COD)
    // =========================================================================
    function checkWalletThreshold(availableBalance, isLockedFlag) {
        const existingBanner = document.getElementById("driverWalletLockBanner");
        const isLocked = Boolean(isLockedFlag) || Number(availableBalance) < MIN_REQUIRED_BALANCE;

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
                        <div class="font-extrabold text-sm">🔒 Ví tài xế dưới hạn mức ký quỹ tối thiểu (${formatVND(MIN_REQUIRED_BALANCE)})</div>
                        <div class="mt-0.5">Số dư khả dụng hiện tại: <b>${formatVND(availableBalance)}</b>. Hệ thống tạm khóa nhận cuốc COD mới cho tới khi bạn nạp thêm ký quỹ.</div>
                    </div>
                    <a href="/driver/earnings" class="shrink-0 rounded-xl bg-red-700 text-white font-bold px-3.5 py-2 no-underline">Xem ví</a>
                `;
                main.prepend(banner);
            }
        }
    }

    // =========================================================================
    // STT 36: BẢN ĐỒ NHẬN CUỐC + RENDER OFFER THỰC TẾ + COUNTDOWN 30 GIÂY
    // =========================================================================
    function initOrderBoardPage() {
        if (window.location.pathname !== "/driver/order-board") return;

        const gps = window.LaBepGPS;
        const map = gps ? gps.createMap("driverBoardMap", currentLat, currentLng, 13) : null;
        let driverMarker = null;
        let circle3km = null;
        let circle5km = null;
        let offerMarkers = [];

        function syncBoardMap(offers) {
            if (!map || typeof window.L === "undefined") return;
            if (!driverMarker) {
                driverMarker = window.L.marker([currentLat, currentLng], {
                    icon: gps.makeIcon("driver", currentHeading),
                })
                    .addTo(map)
                    .bindPopup("<b>Vị trí GPS của bạn</b>");
                circle3km = window.L.circle([currentLat, currentLng], {
                    radius: 3000,
                    color: "#059669",
                    weight: 1.5,
                    fillColor: "#10b981",
                    fillOpacity: 0.08,
                }).addTo(map);
                circle5km = window.L.circle([currentLat, currentLng], {
                    radius: 5000,
                    color: "#d97706",
                    weight: 1.2,
                    dashArray: "6 6",
                    fillOpacity: 0.02,
                }).addTo(map);
            } else {
                driverMarker.setLatLng([currentLat, currentLng]);
                driverMarker.setIcon(gps.makeIcon("driver", currentHeading));
                circle3km.setLatLng([currentLat, currentLng]);
                circle5km.setLatLng([currentLat, currentLng]);
            }

            offerMarkers.forEach((m) => m.remove());
            offerMarkers = [];
            (offers || []).forEach((o) => {
                if (o.pickup_latitude != null && o.pickup_longitude != null) {
                    const marker = window.L.marker([o.pickup_latitude, o.pickup_longitude], {
                        icon: gps.makeIcon("restaurant"),
                    })
                        .addTo(map)
                        .bindPopup(`<b>${o.restaurant_name}</b><br/>#${o.order_code} • Cách ${o.distance_to_pickup_km ?? "?"} km`);
                    offerMarkers.push(marker);
                }
            });
        }

        function startCountdown(seconds) {
            if (countdownTimer) clearInterval(countdownTimer);
            const countdownEl = document.getElementById("driverOfferCountdown");
            let remaining = Math.max(0, Number(seconds ?? OFFER_COUNTDOWN_SECONDS));
            if (!countdownEl) return;
            countdownEl.textContent = `00:${String(remaining).padStart(2, "0")}s`;
            countdownTimer = setInterval(() => {
                remaining -= 1;
                if (remaining <= 0) {
                    clearInterval(countdownTimer);
                    countdownEl.textContent = "00:00s (Hết hạn)";
                    showToast("⏱ Đề xuất cuốc đã hết thời gian 30s, hệ thống chuyển sang tài xế kế cận.", "warning");
                    return;
                }
                countdownEl.textContent = `00:${String(remaining).padStart(2, "0")}s`;
            }, 1000);
        }

        function renderOffers(offers) {
            currentOffers = offers || [];
            const countEl = document.getElementById("driverQueueCount");
            if (countEl) countEl.textContent = String(currentOffers.length);
            syncBoardMap(currentOffers);

            const container = document.getElementById("driverOfferList");
            if (!container || currentOffers.length === 0) {
                if (currentOffers.length === 0 && getToken()) {
                    if (container) {
                        container.innerHTML = `
                            <section class="rounded-2xl border border-dashed border-[#c6d7b3] bg-white p-6 text-center text-xs text-[#819087]">
                                <div class="text-2xl mb-2">📡</div>
                                <div class="font-bold text-sm text-[#243b30]">Đang lắng nghe cuốc xe mới trong bán kính 3.0 km...</div>
                                <div class="mt-1">Bạn có thể click trên bản đồ để di chuyển vị trí GPS hoặc bật/chờ quán hoàn tất món.</div>
                            </section>`;
                    }
                }
                return;
            }

            activeOrderId = currentOffers[0].order_id;
            container.innerHTML = currentOffers
                .map((offer, idx) => {
                    const tierBadge =
                        offer.dispatch_radius_tier === "5km_fallback"
                            ? `<span class="bg-amber-100 text-amber-800 text-[10px] font-bold px-2 py-0.5 rounded ml-1">Mở rộng 5km</span>`
                            : `<span class="bg-emerald-100 text-emerald-800 text-[10px] font-bold px-2 py-0.5 rounded ml-1">Trong 3km</span>`;
                    const cdId = idx === 0 ? 'id="driverOfferCountdown"' : "";
                    return `
                    <section class="rounded-2xl border-2 border-[#146345] bg-white p-5 shadow-md space-y-4" data-offer-order="${offer.order_id}">
                        <div class="flex items-center justify-between">
                            <div>
                                <span class="bg-[#f4c654] text-[#143e31] text-[10px] font-extrabold px-2.5 py-1 rounded uppercase tracking-wider">ĐỀ XUẤT THỰC TẾ</span>
                                ${tierBadge}
                                <h1 class="text-lg font-extrabold text-[#243b30] mt-2 mb-0">Đơn #${offer.order_code}</h1>
                            </div>
                            <div class="text-right">
                                <div class="text-[11px] text-[#819087]">Tự động chuyển sau</div>
                                <div class="text-xl font-extrabold text-amber-600" ${cdId}>00:${String(offer.seconds_remaining).padStart(2, "0")}s</div>
                            </div>
                        </div>
                        <div class="grid grid-cols-3 gap-2 bg-[#f7f8f5] p-3 rounded-xl text-center text-xs border border-[#e3e8df]">
                            <div>
                                <span class="text-[#819087] block">Thu nhập ròng</span>
                                <b class="text-base text-[#146345]">${formatVND(offer.estimated_net_earning)}</b>
                            </div>
                            <div class="border-x border-[#e3e8df]">
                                <span class="text-[#819087] block">Đến quán / Giao</span>
                                <b class="text-base text-[#243b30]">${offer.distance_to_pickup_km ?? "?"} / ${offer.delivery_distance_km ?? "?"} km</b>
                            </div>
                            <div>
                                <span class="text-[#819087] block">Thu hộ COD</span>
                                <b class="text-base text-[#b48a28]">${formatVND(offer.cod_amount)}</b>
                            </div>
                        </div>
                        <div class="space-y-2 text-xs">
                            <div><b class="text-[#146345]">LẤY:</b> ${offer.restaurant_name} — ${offer.pickup_address}</div>
                            <div><b class="text-[#243b30]">GIAO:</b> ${offer.delivery_address}</div>
                        </div>
                        <div class="grid grid-cols-2 gap-3 pt-1">
                            <button type="button" data-action="DECLINE" data-order="${offer.order_id}" class="offer-action-btn rounded-xl border border-red-200 bg-red-50 text-red-700 font-bold py-3 text-xs cursor-pointer">
                                ✕ Từ chối chuyến
                            </button>
                            <button type="button" data-action="ACCEPT" data-order="${offer.order_id}" class="offer-action-btn rounded-xl bg-[#146345] text-white font-bold py-3 text-xs border-0 cursor-pointer">
                                ✓ Chấp nhận giao đơn
                            </button>
                        </div>
                    </section>`;
                })
                .join("");

            startCountdown(currentOffers[0].seconds_remaining);

            container.querySelectorAll(".offer-action-btn").forEach((btn) => {
                btn.addEventListener("click", async () => {
                    const oid = btn.getAttribute("data-order");
                    const action = btn.getAttribute("data-action");
                    try {
                        await apiFetch(`/api/v1/driver/orders/${oid}/response`, {
                            method: "POST",
                            headers: { "Content-Type": "application/json" },
                            body: JSON.stringify({ action }),
                        });
                        if (action === "ACCEPT") {
                            showToast("✓ Đã nhận cuốc thành công!", "success");
                            window.location.href = "/driver/delivery-active";
                        } else {
                            showToast("✕ Đã từ chối cuốc xe.", "warning");
                            renderOffers(currentOffers.filter((o) => String(o.order_id) !== String(oid)));
                        }
                    } catch (err) {
                        showToast(err.message, "danger");
                    }
                });
            });
        }

        // Bind fallback static buttons when in offline preview mode
        const staticDecline = document.querySelector("#driverOfferSection button.border-red-200");
        if (staticDecline) {
            staticDecline.addEventListener("click", () => {
                const sec = document.getElementById("driverOfferSection");
                if (sec) sec.style.opacity = "0.55";
                showToast("✕ Đã từ chối cuốc (Chế độ Preview).", "warning");
            });
        }
        startCountdown(OFFER_COUNTDOWN_SECONDS);
        syncBoardMap([]);

        if (map) {
            map.on("click", async (e) => {
                const clickToggle = document.getElementById("driverClickMoveToggle");
                if (clickToggle && !clickToggle.checked) return;
                await pushDriverLocation(e.latlng.lat, e.latlng.lng, {
                    onOffers: renderOffers,
                });
                syncBoardMap(currentOffers);
                showToast(`📍 Đã cập nhật GPS tới (${e.latlng.lat.toFixed(4)}, ${e.latlng.lng.toFixed(4)})`, "success");
            });
        }

        const btnRealGps = document.getElementById("btnDriverRealGps");
        if (btnRealGps) {
            btnRealGps.addEventListener("click", async () => {
                await pushDriverLocation(currentLat, currentLng, { onOffers: renderOffers });
                syncBoardMap(currentOffers);
                showToast("📡 Đã đồng bộ tọa độ GPS lên hệ thống!", "success");
            });
        }

        function fetchBoardState() {
            apiFetch("/api/v1/driver/orders/current")
                .then((data) => {
                    if (!data) return;
                    if (data.driver) {
                        if (data.driver.latitude != null && data.driver.longitude != null) {
                            currentLat = data.driver.latitude;
                            currentLng = data.driver.longitude;
                        }
                        checkWalletThreshold(data.driver.wallet_available_balance, data.driver.is_locked_for_dispatch);
                    }
                    if (data.trip) {
                        window.location.href = "/driver/delivery-active";
                        return;
                    }
                    if (Array.isArray(data.offers)) {
                        renderOffers(data.offers);
                    }
                })
                .catch(() => {});
        }

        if (getToken() && gps) {
            driverSocket = gps.createResilientSocket({
                wsPath: "/ws/driver/live",
                token: getToken(),
                pollFn: fetchBoardState,
                pollIntervalMs: 5000,
                onStatusChange: (st) => updateWsStatusBadge("driverWsStatus", st),
                onMessage: (msg) => {
                    if (msg.event === "CONNECTED" || msg.event === "NEW_OFFER" || msg.event === "LOCATION_ACK") {
                        if (msg.driver && msg.driver.latitude != null) {
                            currentLat = msg.driver.latitude;
                            currentLng = msg.driver.longitude;
                        }
                        if (Array.isArray(msg.offers)) renderOffers(msg.offers);
                    }
                },
            });
        } else {
            updateWsStatusBadge("driverWsStatus", "DEMO");
        }

        initGpsHeartbeat((update) => {
            if (update.offers) renderOffers(update.offers);
            else syncBoardMap(currentOffers);
        });
    }

    // =========================================================================
    // STT 37: BẢN ĐỒ LỘ TRÌNH THỰC + MÔ PHỎNG XE CHẠY GPS + 3 BƯỚC GIAO HÀNG
    // =========================================================================
    function initDeliveryActivePage() {
        if (window.location.pathname !== "/driver/delivery-active") return;

        const gps = window.LaBepGPS;
        let pickupCoord = { ...DEFAULT_RESTAURANT };
        let dropoffCoord = { ...DEFAULT_DROPOFF };
        let simTimer = null;
        let simPoints = [];
        let simIdx = 0;

        const map = gps ? gps.createMap("driverTripMap", currentLat, currentLng, 14) : null;
        let driverMarker = null;
        let pickupMarker = null;
        let dropoffMarker = null;
        let routeLine = null;
        let trailLine = null;
        const trailCoords = [];

        function renderTripMap() {
            if (!map || typeof window.L === "undefined") return;
            if (!pickupMarker) {
                pickupMarker = window.L.marker([pickupCoord.lat, pickupCoord.lng], {
                    icon: gps.makeIcon("restaurant"),
                })
                    .addTo(map)
                    .bindPopup(`<b>Lấy hàng:</b> ${pickupCoord.name}`);
            } else {
                pickupMarker.setLatLng([pickupCoord.lat, pickupCoord.lng]);
            }
            if (!dropoffMarker) {
                dropoffMarker = window.L.marker([dropoffCoord.lat, dropoffCoord.lng], {
                    icon: gps.makeIcon("customer"),
                })
                    .addTo(map)
                    .bindPopup(`<b>Giao đến:</b> ${dropoffCoord.address}`);
            } else {
                dropoffMarker.setLatLng([dropoffCoord.lat, dropoffCoord.lng]);
            }
            if (!driverMarker) {
                driverMarker = window.L.marker([currentLat, currentLng], {
                    icon: gps.makeIcon("driver", currentHeading),
                })
                    .addTo(map)
                    .bindPopup("<b>Tài xế (Bạn)</b>");
                const group = window.L.featureGroup([driverMarker, pickupMarker, dropoffMarker]);
                map.fitBounds(group.getBounds().pad(0.25));
            } else {
                driverMarker.setLatLng([currentLat, currentLng]);
                driverMarker.setIcon(gps.makeIcon("driver", currentHeading));
            }
            if (!trailLine) {
                trailLine = window.L.polyline(trailCoords, { color: "#146345", weight: 4 }).addTo(map);
            } else {
                trailLine.setLatLngs(trailCoords);
            }
        }

        function updateTelemetryHUD(telemetry) {
            const remEl = document.getElementById("driverTripRemaining");
            const etaEl = document.getElementById("driverTripEta");
            const geoEl = document.getElementById("driverTripGeofence");
            const picked = currentTrip && (currentTrip.step === "PICKED_UP" || currentTrip.internal_status === "DELIVERING");
            const target = picked ? dropoffCoord : pickupCoord;
            const distKm = gps ? gps.haversineKm(currentLat, currentLng, target.lat, target.lng) : 0.7;
            const eta = telemetry && telemetry.eta_minutes != null ? telemetry.eta_minutes : gps ? gps.etaMinutes(distKm, 22) : 3;
            if (remEl) remEl.textContent = `${distKm.toFixed(2)} km`;
            if (etaEl) etaEl.textContent = `~${eta} phút`;
            if (geoEl) {
                const distM = distKm * 1000;
                if (distM <= 250) {
                    geoEl.className = "text-sm text-[#146345] font-extrabold";
                    geoEl.textContent = picked ? "✓ Đã tới điểm giao!" : "✓ Đã tới gần quán!";
                } else {
                    geoEl.className = "text-sm text-amber-700";
                    geoEl.textContent = `Cách ${Math.round(distM)}m`;
                }
            }
        }

        async function drawPlannedRoute() {
            if (!map || !gps || typeof window.L === "undefined") return;
            const picked = currentTrip && (currentTrip.step === "PICKED_UP" || currentTrip.internal_status === "DELIVERING");
            const leg1 = picked
                ? await gps.fetchStreetRoute(currentLat, currentLng, dropoffCoord.lat, dropoffCoord.lng)
                : [
                      ...(await gps.fetchStreetRoute(currentLat, currentLng, pickupCoord.lat, pickupCoord.lng)),
                      ...(await gps.fetchStreetRoute(pickupCoord.lat, pickupCoord.lng, dropoffCoord.lat, dropoffCoord.lng)),
                  ];
            simPoints = leg1;
            if (routeLine) routeLine.remove();
            routeLine = window.L.polyline(simPoints, {
                color: "#2563eb",
                weight: 4,
                dashArray: "8 6",
                opacity: 0.75,
            }).addTo(map);
        }

        function applyTripData(trip) {
            currentTrip = trip;
            activeOrderId = trip.order_id;
            const title = document.getElementById("driverTripTitle");
            const badge = document.getElementById("driverTripStatusBadge");
            if (title) title.textContent = `Đang thực hiện đơn #${trip.order_code}`;
            if (badge) badge.textContent = `${trip.step} (${trip.internal_status})`;

            if (trip.pickup) {
                pickupCoord = {
                    lat: Number(trip.pickup.latitude || DEFAULT_RESTAURANT.lat),
                    lng: Number(trip.pickup.longitude || DEFAULT_RESTAURANT.lng),
                    name: trip.pickup.name,
                };
                const pName = document.getElementById("driverPickupName");
                const pAddr = document.getElementById("driverPickupAddress");
                const pItems = document.getElementById("driverPickupItems");
                if (pName) pName.textContent = trip.pickup.name;
                if (pAddr) pAddr.textContent = trip.pickup.address;
                if (pItems && Array.isArray(trip.items)) {
                    pItems.textContent = trip.items.map((i) => `${i.quantity}x ${i.name}`).join(", ");
                }
            }
            if (trip.dropoff) {
                dropoffCoord = {
                    lat: Number(trip.dropoff.latitude || DEFAULT_DROPOFF.lat),
                    lng: Number(trip.dropoff.longitude || DEFAULT_DROPOFF.lng),
                    address: trip.dropoff.address,
                };
                const dCust = document.getElementById("driverDropoffCustomer");
                const dAddr = document.getElementById("driverDropoffAddress");
                const dCod = document.getElementById("driverDropoffCod");
                if (dCust) dCust.textContent = `Khách: ${trip.dropoff.customer_name || "Khách hàng"}`;
                if (dAddr) dAddr.textContent = trip.dropoff.address;
                if (dCod) dCod.textContent = `Thu hộ (${trip.payment_method}): ${formatVND(trip.cod_amount_due)}`;
            }

            const mOrder = document.getElementById("modalCompleteOrderLine");
            const mCust = document.getElementById("modalCompleteCustomerLine");
            const mCod = document.getElementById("modalCompleteCodLine");
            const codCb = document.getElementById("codCollectedCheckbox");
            if (mOrder) mOrder.textContent = `Đơn #${trip.order_code} • ${trip.payment_method} (${trip.payment_status})`;
            if (mCust && trip.dropoff) mCust.textContent = `Khách hàng: ${trip.dropoff.customer_name || ""} (${trip.dropoff.phone || ""})`;
            if (mCod) mCod.innerHTML = `Số tiền cần thu COD: <b class="text-[#146345]">${formatVND(trip.cod_amount_due)}</b>`;
            if (codCb) codCb.checked = Number(trip.cod_amount_due) > 0;

            renderTripMap();
            updateTelemetryHUD();
            drawPlannedRoute();
        }

        // GPS Route Simulator Controls
        const btnSimStart = document.getElementById("btnSimStart");
        const btnSimPause = document.getElementById("btnSimPause");
        const speedSelect = document.getElementById("simSpeedSelect");
        const simStatusEl = document.getElementById("driverSimStatus");

        function stopSimulator() {
            if (simTimer) {
                clearInterval(simTimer);
                simTimer = null;
            }
            if (simStatusEl) simStatusEl.textContent = "Đã tạm dừng mô phỏng GPS.";
        }

        if (btnSimStart) {
            btnSimStart.addEventListener("click", async () => {
                stopSimulator();
                if (!simPoints.length) await drawPlannedRoute();
                if (!simPoints.length) return;
                if (simIdx >= simPoints.length) simIdx = 0;
                const stepMs = Number(speedSelect ? speedSelect.value : 1500) || 1500;
                if (simStatusEl) simStatusEl.textContent = `Đang mô phỏng xe di chuyển (${simIdx}/${simPoints.length} điểm)...`;

                simTimer = setInterval(async () => {
                    if (simIdx >= simPoints.length) {
                        stopSimulator();
                        if (simStatusEl) simStatusEl.textContent = "✓ Xe mô phỏng đã đến điểm đích!";
                        showToast("✓ Đã chạy tới điểm đích!", "success");
                        return;
                    }
                    const [lat, lng] = simPoints[simIdx];
                    simIdx += 1;
                    trailCoords.push([lat, lng]);
                    const res = await pushDriverLocation(lat, lng, { speedKmh: 28, accuracyM: 8 });
                    renderTripMap();
                    updateTelemetryHUD(res && res.gps_telemetry);
                    if (simStatusEl) simStatusEl.textContent = `Đang chạy mô phỏng: điểm ${simIdx}/${simPoints.length} (${lat.toFixed(4)}, ${lng.toFixed(4)})`;
                }, stepMs);
            });
        }
        if (btnSimPause) btnSimPause.addEventListener("click", stopSimulator);

        // Bind step buttons cleanly
        const btnArrived = document.getElementById("btnStepArrived");
        const btnPickedUp = document.getElementById("btnStepPickedUp");
        const btnConfirmComplete = document.getElementById("btnConfirmComplete");
        const modal = document.getElementById("modal_complete_delivery");

        if (btnArrived) {
            btnArrived.addEventListener("click", async () => {
                if (activeOrderId) {
                    try {
                        const res = await apiFetch(`/api/v1/driver/orders/${activeOrderId}/step`, {
                            method: "PATCH",
                            headers: { "Content-Type": "application/json" },
                            body: JSON.stringify({ step: "ARRIVED_AT_STORE" }),
                        });
                        if (res && res.trip) applyTripData(res.trip);
                    } catch (err) {
                        showToast(err.message, "danger");
                        return;
                    }
                }
                showToast("✓ Đã xác nhận tới quán lấy hàng (ARRIVED_AT_STORE)!", "success");
            });
        }

        if (btnPickedUp) {
            btnPickedUp.addEventListener("click", async () => {
                if (activeOrderId) {
                    try {
                        const res = await apiFetch(`/api/v1/driver/orders/${activeOrderId}/step`, {
                            method: "PATCH",
                            headers: { "Content-Type": "application/json" },
                            body: JSON.stringify({ step: "PICKED_UP" }),
                        });
                        if (res && res.trip) applyTripData(res.trip);
                    } catch (err) {
                        showToast(err.message, "danger");
                        return;
                    }
                }
                showToast("🛵 Đã lấy món — Bắt đầu giao tới khách (DELIVERING)!", "success");
            });
        }

        if (btnConfirmComplete) {
            btnConfirmComplete.removeAttribute("onclick");
            btnConfirmComplete.addEventListener("click", async () => {
                if (activeOrderId) {
                    const codChecked = Boolean(document.getElementById("codCollectedCheckbox")?.checked);
                    const fileInput = document.getElementById("proofImageInput");
                    const proofFile = fileInput && fileInput.files && fileInput.files[0];
                    try {
                        if (proofFile) {
                            const fd = new FormData();
                            fd.append("cod_collected", codChecked ? "true" : "false");
                            fd.append("proof", proofFile);
                            await apiFetch(`/api/v1/driver/orders/${activeOrderId}/complete`, {
                                method: "POST",
                                body: fd,
                            });
                        } else {
                            await apiFetch(`/api/v1/driver/orders/${activeOrderId}/complete`, {
                                method: "POST",
                                headers: { "Content-Type": "application/json" },
                                body: JSON.stringify({ cod_collected: codChecked }),
                            });
                        }
                    } catch (err) {
                        showToast(err.message, "danger");
                        return;
                    }
                }
                stopSimulator();
                if (modal) modal.close();
                showToast("✓ Hoàn tất giao đơn! Đã hạch toán ví & giải phóng R_saved.", "success");
            });
        }

        renderTripMap();
        updateTelemetryHUD();
        drawPlannedRoute();

        if (getToken()) {
            apiFetch("/api/v1/driver/orders/current")
                .then((data) => {
                    if (!data) return;
                    if (data.driver && data.driver.latitude != null) {
                        currentLat = data.driver.latitude;
                        currentLng = data.driver.longitude;
                        trailCoords.push([currentLat, currentLng]);
                    }
                    if (data.trip) applyTripData(data.trip);
                })
                .catch(() => {});
            updateWsStatusBadge("driverTripWsBadge", "LIVE");
        } else {
            updateWsStatusBadge("driverTripWsBadge", "DEMO");
        }
        initGpsHeartbeat((upd) => {
            renderTripMap();
            updateTelemetryHUD(upd.telemetry);
        });
    }

    // =========================================================================
    // STT 38: DASHBOARD VÍ TIỀN TÀI XẾ (/driver/earnings)
    // =========================================================================
    function initEarningsPage() {
        if (window.location.pathname !== "/driver/earnings") return;

        function renderWalletSnapshot(w) {
            if (!w) return;
            checkWalletThreshold(w.available_balance);
            const elLocked = document.getElementById("driverLockedBalanceVal");
            const elAvail = document.getElementById("driverAvailableBalanceVal");
            if (elLocked) elLocked.textContent = formatVND(w.locked_balance);
            if (elAvail) elAvail.textContent = formatVND(w.available_balance);
            const txList = document.getElementById("driverWalletTxList");
            if (txList && Array.isArray(w.transactions)) {
                txList.innerHTML = w.transactions.length
                    ? w.transactions
                          .slice(0, 5)
                          .map(
                              (tx) =>
                                  `<div class="flex justify-between"><span>${tx.description || tx.tx_type}</span><b class="${
                                      tx.amount >= 0 ? "text-[#146345]" : "text-red-700"
                                  }">${tx.amount >= 0 ? "+" : ""}${formatVND(tx.amount)}</b></div>`
                          )
                          .join("")
                    : "<div>Chưa có biến động ví gần đây.</div>";
            }
        }

        async function refreshEarningsAndWallet() {
            try {
                const [earn, wallet] = await Promise.all([
                    apiFetch("/api/v1/driver/earnings"),
                    apiFetch("/api/v1/wallet/me"),
                ]);
                if (earn) {
                    const elNet = document.getElementById("driverNetEarningVal");
                    const elCnt = document.getElementById("driverTripCountText");
                    if (elNet) elNet.textContent = formatVND(earn.net_earnings);
                    if (elCnt) elCnt.textContent = `${earn.trips_count ?? (earn.trips || []).length} chuyến hoàn tất`;
                    const list = document.getElementById("driverEarningsList");
                    if (list && Array.isArray(earn.trips) && earn.trips.length) {
                        list.innerHTML = earn.trips
                            .map(
                                (t) => `
                            <div class="p-4 flex items-center justify-between">
                                <div>
                                    <div class="font-bold text-[#243b30]">#${t.order_code} • Chuyến #${t.order_id}</div>
                                    <div class="text-[#819087] mt-0.5">${t.settled_at || "Đã quyết toán"} • Quãng đường: ${t.distance_km ?? "—"} km • COD thu: ${formatVND(t.cod_collected || 0)}</div>
                                </div>
                                <div class="text-right">
                                    <div class="font-extrabold text-sm text-[#146345]">+${formatVND(t.net_earning)}</div>
                                    <span class="text-[10px] bg-emerald-50 text-[#146345] px-2 py-0.5 rounded font-semibold">DELIVERED</span>
                                </div>
                            </div>`
                            )
                            .join("");
                    }
                }
                if (wallet) renderWalletSnapshot(wallet);
            } catch {
                // ignore offline demo mode
            }
        }

        async function mutateWallet(kind) {
            const amount = Number(document.getElementById("driverWalletAmount")?.value || 0);
            if (!(amount > 0)) {
                showToast("Nhập số tiền hợp lệ.", "warning");
                return;
            }
            if (!getToken()) {
                showToast("Đăng nhập tài xế trước khi thao tác ví.", "warning");
                return;
            }
            try {
                const res = await apiFetch(`/api/v1/wallet/${kind}`, {
                    method: "POST",
                    headers: { "Content-Type": "application/json" },
                    body: JSON.stringify({ amount }),
                });
                if (res && res.wallet) renderWalletSnapshot(res.wallet);
                showToast(kind === "topup" ? `✓ Đã nạp ${formatVND(amount)} vào ví tài xế!` : `✓ Đã rút ${formatVND(amount)}!`, "success");
            } catch (err) {
                showToast(err.message, "danger");
            }
        }

        document.getElementById("driverWalletTopupBtn")?.addEventListener("click", () => mutateWallet("topup"));
        document.getElementById("driverWalletWithdrawBtn")?.addEventListener("click", () => mutateWallet("withdraw"));
        if (getToken()) refreshEarningsAndWallet();
    }

    document.addEventListener("DOMContentLoaded", function () {
        initOrderBoardPage();
        initDeliveryActivePage();
        initEarningsPage();
    });
})();
