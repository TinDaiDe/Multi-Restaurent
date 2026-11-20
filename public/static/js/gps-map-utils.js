/**
 * Shared GPS, Leaflet Map, OSRM Street Routing & Resilient WebSocket Utilities (Lá Bếp).
 * - Implements NFR-03 (< 1s WS), NFR-11 & E05 (Exponential Backoff + 5s HTTP Polling fallback).
 * - Uses OpenStreetMap + OSRM public driving route with automatic straight-line interpolation fallback.
 */
(function (global) {
    "use strict";

    function haversineKm(lat1, lng1, lat2, lng2) {
        const toRad = (deg) => (Number(deg) * Math.PI) / 180;
        const a = toRad(lat1);
        const b = toRad(lng1);
        const c = toRad(lat2);
        const d = toRad(lng2);
        const h =
            Math.pow(Math.sin((c - a) / 2), 2) +
            Math.cos(a) * Math.cos(c) * Math.pow(Math.sin((d - b) / 2), 2);
        return Number((6371.0088 * 2 * Math.asin(Math.sqrt(Math.min(1, Math.max(0, h))))).toFixed(3));
    }

    function bearingDeg(lat1, lng1, lat2, lng2) {
        const toRad = (deg) => (Number(deg) * Math.PI) / 180;
        const p1 = toRad(lat1);
        const p2 = toRad(lat2);
        const dl = toRad(Number(lng2) - Number(lng1));
        const y = Math.sin(dl) * Math.cos(p2);
        const x = Math.cos(p1) * Math.sin(p2) - Math.sin(p1) * Math.cos(p2) * Math.cos(dl);
        return Number((((Math.atan2(y, x) * 180) / Math.PI + 360) % 360).toFixed(1));
    }

    function etaMinutes(distanceKm, avgSpeedKmh) {
        if (distanceKm == null || Number.isNaN(Number(distanceKm))) return null;
        if (Number(distanceKm) <= 0.03) return 0;
        return Math.max(1, Math.ceil((Number(distanceKm) / (avgSpeedKmh || 22)) * 60));
    }

    function createMap(elementId, centerLat, centerLng, zoom) {
        const container = document.getElementById(elementId);
        if (!container) return null;
        if (typeof global.L === "undefined") {
            container.innerHTML =
                '<div class="h-full w-full flex items-center justify-center text-xs text-[#243b30] bg-[#e8efdf] p-4 text-center">' +
                "<div><b>Bản đồ GPS (Offline Fallback)</b><br/>Tọa độ hiện tại: " +
                Number(centerLat).toFixed(5) +
                ", " +
                Number(centerLng).toFixed(5) +
                "</div></div>";
            return null;
        }
        const map = global.L.map(container, { zoomControl: true, scrollWheelZoom: false }).setView(
            [Number(centerLat), Number(centerLng)],
            zoom || 14
        );
        global.L.tileLayer("https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png", {
            maxZoom: 19,
            attribution: "&copy; OpenStreetMap",
        }).addTo(map);
        return map;
    }

    function makeIcon(kind, heading) {
        if (typeof global.L === "undefined") return undefined;
        const angle = Number.isFinite(Number(heading)) ? Number(heading) : 0;
        const styles = {
            restaurant: { bg: "#146345", border: "#ffffff", label: "🏪", size: 32 },
            customer: { bg: "#143e31", border: "#f4c654", label: "📍", size: 32 },
            driver: { bg: "#059669", border: "#ffffff", label: "🛵", size: 36, rotate: true },
            "driver-busy": { bg: "#d97706", border: "#ffffff", label: "🛵", size: 34, rotate: true },
            "driver-stale": { bg: "#64748b", border: "#ffffff", label: "🛵", size: 30 },
            hotspot: { bg: "#dc2626", border: "#ffffff", label: "🔥", size: 30 },
        };
        const cfg = styles[kind] || styles.driver;
        const arrow = cfg.rotate
            ? `<span style="position:absolute;top:-5px;right:-4px;font-size:10px;transform:rotate(${angle}deg);">▲</span>`
            : "";
        return global.L.divIcon({
            className: "labep-map-pin",
            html:
                `<div style="position:relative;width:${cfg.size}px;height:${cfg.size}px;border-radius:9999px;` +
                `background:${cfg.bg};border:2.5px solid ${cfg.border};display:flex;align-items:center;` +
                `justify-content:center;font-size:15px;box-shadow:0 3px 10px rgba(0,0,0,.28);">` +
                `${cfg.label}${arrow}</div>`,
            iconSize: [cfg.size, cfg.size],
            iconAnchor: [cfg.size / 2, cfg.size / 2],
        });
    }

    function interpolateRoute(fromLat, fromLng, toLat, toLng, steps) {
        const n = steps || 20;
        const pts = [];
        for (let i = 0; i <= n; i++) {
            const t = i / n;
            pts.push([
                Number((Number(fromLat) + (Number(toLat) - Number(fromLat)) * t).toFixed(6)),
                Number((Number(fromLng) + (Number(toLng) - Number(fromLng)) * t).toFixed(6)),
            ]);
        }
        return pts;
    }

    async function fetchStreetRoute(fromLat, fromLng, toLat, toLng) {
        const fallback = interpolateRoute(fromLat, fromLng, toLat, toLng, 20);
        const controller = typeof AbortController !== "undefined" ? new AbortController() : null;
        const timer = controller ? setTimeout(() => controller.abort(), 3200) : null;
        try {
            const url =
                `https://router.project-osrm.org/route/v1/driving/` +
                `${Number(fromLng)},${Number(fromLat)};${Number(toLng)},${Number(toLat)}` +
                `?overview=full&geometries=geojson`;
            const resp = await fetch(url, controller ? { signal: controller.signal } : {});
            if (!resp.ok) return fallback;
            const data = await resp.json();
            const coords = data?.routes?.[0]?.geometry?.coordinates;
            if (!Array.isArray(coords) || coords.length < 2) return fallback;
            return coords.map(([lng, lat]) => [Number(lat), Number(lng)]);
        } catch {
            return fallback;
        } finally {
            if (timer) clearTimeout(timer);
        }
    }

    /**
     * Resilient WebSocket wrapper:
     * - Sends first-frame auth {"token": token}
     * - Exponential Backoff reconnect: 1s -> 2s -> 4s -> 8s -> 15s
     * - Automatic HTTP Polling fallback every 5s while socket is disconnected (NFR-11, E05)
     */
    function createResilientSocket(opts) {
        const wsPath = opts.wsPath;
        const token = opts.token;
        const onMessage = opts.onMessage || function () {};
        const onStatusChange = opts.onStatusChange || function () {};
        const pollFn = opts.pollFn || null;
        const pollIntervalMs = opts.pollIntervalMs || 5000;

        let ws = null;
        let closedManually = false;
        let backoffMs = 1000;
        let pollTimer = null;
        let reconnectTimer = null;

        function startPolling() {
            if (!pollFn || pollTimer) return;
            pollFn();
            pollTimer = setInterval(pollFn, pollIntervalMs);
        }

        function stopPolling() {
            if (pollTimer) {
                clearInterval(pollTimer);
                pollTimer = null;
            }
        }

        function connect() {
            if (closedManually) return;
            const proto = global.location.protocol === "https:" ? "wss:" : "ws:";
            try {
                ws = new WebSocket(`${proto}//${global.location.host}${wsPath}`);
            } catch {
                onStatusChange("POLLING");
                startPolling();
                scheduleReconnect();
                return;
            }

            ws.addEventListener("open", () => {
                backoffMs = 1000;
                stopPolling();
                if (token) ws.send(JSON.stringify({ token }));
                onStatusChange("LIVE");
            });

            ws.addEventListener("message", (evt) => {
                try {
                    const data = JSON.parse(evt.data || "{}");
                    onMessage(data);
                } catch {
                    // ignore malformed json
                }
            });

            ws.addEventListener("close", (evt) => {
                if (closedManually || evt.code === 1000) {
                    stopPolling();
                    onStatusChange("CLOSED");
                    return;
                }
                onStatusChange("POLLING");
                startPolling();
                scheduleReconnect();
            });

            ws.addEventListener("error", () => {
                onStatusChange("POLLING");
                startPolling();
            });
        }

        function scheduleReconnect() {
            if (closedManually || reconnectTimer) return;
            const delay = backoffMs;
            backoffMs = Math.min(15000, backoffMs * 2);
            reconnectTimer = setTimeout(() => {
                reconnectTimer = null;
                connect();
            }, delay);
        }

        connect();

        return {
            send(obj) {
                if (ws && ws.readyState === WebSocket.OPEN) {
                    ws.send(JSON.stringify(obj));
                    return true;
                }
                return false;
            },
            close() {
                closedManually = true;
                stopPolling();
                if (reconnectTimer) clearTimeout(reconnectTimer);
                if (ws) ws.close(1000);
            },
        };
    }

    global.LaBepGPS = {
        haversineKm,
        bearingDeg,
        etaMinutes,
        createMap,
        makeIcon,
        interpolateRoute,
        fetchStreetRoute,
        createResilientSocket,
    };
})(window);
