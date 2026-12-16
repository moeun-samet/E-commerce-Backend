import ipaddress
import math
import threading
from typing import Dict, Optional, Tuple
import requests

from app.core.database import SessionLocal
from app.models.activity_log import LoginActivityLog
from app.services.telegram_security_service import send_security_alert_sync


def is_public_ip(raw_ip: Optional[str]) -> bool:
    if not raw_ip:
        return False
    try:
        addr = ipaddress.ip_address(raw_ip.strip())
        return not (
            addr.is_private
            or addr.is_loopback
            or addr.is_link_local
            or addr.is_reserved
            or addr.is_multicast
        )
    except ValueError:
        return False


def sanitize_coordinates(
    latitude: Optional[float],
    longitude: Optional[float],
    accuracy_m: Optional[float] = None,
) -> Tuple[Optional[float], Optional[float], Optional[float]]:
    if latitude is None or longitude is None:
        return None, None, None
    try:
        lat = float(latitude)
        lng = float(longitude)
    except (TypeError, ValueError):
        return None, None, None
    if not (math.isfinite(lat) and math.isfinite(lng)):
        return None, None, None
    if not (-90.0 <= lat <= 90.0 and -180.0 <= lng <= 180.0):
        return None, None, None
    if lat == 0.0 and lng == 0.0:
        return None, None, None
    acc = None
    if accuracy_m is not None:
        try:
            a = float(accuracy_m)
            if math.isfinite(a) and a >= 0:
                acc = round(a, 1)
        except (TypeError, ValueError):
            pass
    return round(lat, 6), round(lng, 6), acc


def build_maps_url(lat: Optional[float], lng: Optional[float]) -> Optional[str]:
    if lat is None or lng is None:
        return None
    return f"https://www.google.com/maps?q={lat:.6f},{lng:.6f}"


def _haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    r = 6371.0
    p1 = math.radians(lat1)
    p2 = math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.atan2(math.sqrt(a), math.sqrt(max(0.0, 1.0 - a)))


def lookup_ip_geo(ip: Optional[str]) -> Optional[Dict[str, object]]:
    if not is_public_ip(ip):
        return None
    clean_ip = ip.strip()
    try:
        resp = requests.get(
            f"http://ip-api.com/json/{clean_ip}",
            params={
                "fields": "status,country,countryCode,regionName,city,isp,org,lat,lon,timezone,proxy,hosting"
            },
            timeout=4,
        )
        if resp.ok:
            data = resp.json()
            if data.get("status") == "success":
                return {
                    "city": (data.get("city") or "").strip(),
                    "region": (data.get("regionName") or "").strip(),
                    "country": (data.get("country") or "").strip(),
                    "country_code": (data.get("countryCode") or "").strip(),
                    "isp": (data.get("isp") or data.get("org") or "").strip(),
                    "lat": data.get("lat"),
                    "lon": data.get("lon"),
                    "timezone": (data.get("timezone") or "").strip(),
                    "is_proxy_or_hosting": bool(data.get("proxy") or data.get("hosting")),
                }
    except Exception:
        pass

    try:
        resp = requests.get(f"https://ipwho.is/{clean_ip}", timeout=4)
        if resp.ok:
            data = resp.json()
            if data.get("success"):
                conn = data.get("connection") or {}
                tz = data.get("timezone") or {}
                sec = data.get("security") or {}
                return {
                    "city": (data.get("city") or "").strip(),
                    "region": (data.get("region") or "").strip(),
                    "country": (data.get("country") or "").strip(),
                    "country_code": (data.get("country_code") or "").strip(),
                    "isp": (conn.get("isp") or conn.get("org") or "").strip(),
                    "lat": data.get("latitude"),
                    "lon": data.get("longitude"),
                    "timezone": (tz.get("id") or "").strip(),
                    "is_proxy_or_hosting": bool(
                        sec.get("vpn") or sec.get("proxy") or sec.get("tor") or sec.get("hosting")
                    ),
                }
    except Exception:
        pass
    return None


def reverse_geocode_gps(lat: float, lng: float) -> Optional[str]:
    try:
        resp = requests.get(
            "https://nominatim.openstreetmap.org/reverse",
            params={
                "format": "jsonv2",
                "lat": f"{lat:.6f}",
                "lon": f"{lng:.6f}",
                "zoom": 18,
                "addressdetails": 1,
            },
            headers={
                "User-Agent": "OmniDeliveryPOS-Security/1.0",
                "Accept-Language": "en",
            },
            timeout=4,
        )
        if resp.ok:
            data = resp.json()
            addr = data.get("address") or {}
            parts = []
            for key in (
                "road",
                "neighbourhood",
                "quarter",
                "suburb",
                "village",
                "town",
                "city_district",
                "city",
                "state",
                "country",
            ):
                val = (addr.get(key) or "").strip()
                if val and val not in parts:
                    parts.append(val)
                if len(parts) >= 4:
                    break
            if parts:
                return ", ".join(parts)
            display_name = (data.get("display_name") or "").strip()
            if display_name:
                return display_name[:140]
    except Exception:
        pass

    # Fallback reverse-geocoder if Nominatim rate-limits cloud IPs
    try:
        resp = requests.get(
            "https://api.bigdatacloud.net/data/reverse-geocode-client",
            params={
                "latitude": f"{lat:.6f}",
                "longitude": f"{lng:.6f}",
                "localityLanguage": "en",
            },
            timeout=4,
        )
        if resp.ok:
            data = resp.json()
            parts = []
            for key in ("locality", "city", "principalSubdivision", "countryName"):
                val = (data.get(key) or "").strip()
                if val and val not in parts:
                    parts.append(val)
            if parts:
                return ", ".join(parts)
    except Exception:
        pass
    return None


def _timezone_mismatch(device_tz: Optional[str], ip_tz: Optional[str]) -> bool:
    dtz = (device_tz or "").strip()
    itz = (ip_tz or "").strip()
    if not dtz or not itz:
        return False
    # Handle explicit IANA timezone names like "Asia/Phnom_Penh" vs "America/Los_Angeles"
    if "/" in dtz and "/" in itz:
        # Compare region prefix and city; UTC+7 neighbors like Bangkok/Phnom_Penh share region "Asia/"
        d_reg, d_city = dtz.split("/", 1)
        i_reg, i_city = itz.split("/", 1)
        if d_reg != i_reg:
            return True
        if d_city != i_city and d_city == "Phnom_Penh" and i_city not in ("Phnom_Penh", "Bangkok", "Ho_Chi_Minh", "Vientiane"):
            return True
    elif "UTC+07" in dtz and itz and not itz.startswith("Asia/"):
        return True
    return False


def resolve_location_and_vpn(
    ip: Optional[str],
    lat: Optional[float],
    lng: Optional[float],
    accuracy_m: Optional[float],
    device_timezone: Optional[str],
) -> Dict[str, object]:
    gps_lat, gps_lng, gps_acc = sanitize_coordinates(lat, lng, accuracy_m)
    tz_clean = (device_timezone or "").strip()[:80] or None
    ip_geo = lookup_ip_geo(ip)

    ip_loc_parts = []
    if ip_geo:
        for k in ("city", "region", "country"):
            if ip_geo.get(k):
                ip_loc_parts.append(str(ip_geo[k]))
    ip_location = ", ".join(ip_loc_parts) if ip_loc_parts else None
    if ip_geo and ip_geo.get("isp"):
        isp = str(ip_geo["isp"])
        ip_location = f"{ip_location} ({isp})" if ip_location else isp

    vpn_detected = bool(ip_geo and ip_geo.get("is_proxy_or_hosting"))
    vpn_reason = "VPN / Hosting IP" if vpn_detected else None

    if ip_geo and _timezone_mismatch(tz_clean, str(ip_geo.get("timezone") or "")):
        vpn_detected = True
        vpn_reason = f"Timezone mismatch ({tz_clean} vs IP {ip_geo.get('timezone')})"

    if gps_lat is not None and gps_lng is not None:
        place = reverse_geocode_gps(gps_lat, gps_lng)
        acc_note = f" (±{int(gps_acc)}m)" if gps_acc is not None and gps_acc > 0 else ""
        location_label = f"{place or f'{gps_lat:.5f}, {gps_lng:.5f}'}{acc_note}"
        is_coarse_browser = gps_acc is not None and gps_acc > 1500.0
        location_source = "Browser Coarse" if is_coarse_browser else "GPS"
        final_lat, final_lng = gps_lat, gps_lng
        if ip_geo and ip_geo.get("lat") is not None and ip_geo.get("lon") is not None:
            try:
                dist = _haversine_km(gps_lat, gps_lng, float(ip_geo["lat"]), float(ip_geo["lon"]))
                if dist > 120.0:
                    vpn_detected = True
                    vpn_reason = f"GPS is {int(dist)} km away from IP"
            except (TypeError, ValueError):
                pass
    elif ip_geo and ip_geo.get("lat") is not None and ip_geo.get("lon") is not None:
        final_lat = round(float(ip_geo["lat"]), 6)
        final_lng = round(float(ip_geo["lon"]), 6)
        location_label = ", ".join(ip_loc_parts) or f"{final_lat:.5f}, {final_lng:.5f}"
        location_source = "IP"
    else:
        final_lat, final_lng = None, None
        location_label = ip_location or ("Local / Private Network" if ip in ("127.0.0.1", "::1") else None)
        location_source = "IP" if ip_location else None

    return {
        "latitude": final_lat,
        "longitude": final_lng,
        "location_accuracy_m": gps_acc,
        "location_label": (location_label or "")[:220] or None,
        "location_source": location_source,
        "ip_location": (ip_location or "")[:220] or None,
        "vpn_detected": vpn_detected,
        "vpn_reason": vpn_reason,
        "device_timezone": tz_clean,
        "maps_url": build_maps_url(final_lat, final_lng),
    }


def enrich_activity_log_async(
    log_id: Optional[int],
    ip: Optional[str],
    lat: Optional[float],
    lng: Optional[float],
    accuracy_m: Optional[float],
    device_timezone: Optional[str],
    telegram_title: Optional[str] = None,
    telegram_details: Optional[Dict[str, object]] = None,
) -> None:
    def _worker() -> None:
        resolved = resolve_location_and_vpn(ip, lat, lng, accuracy_m, device_timezone)
        if log_id is not None:
            try:
                with SessionLocal() as db:
                    row = db.query(LoginActivityLog).filter(LoginActivityLog.id == log_id).first()
                    if row:
                        row.latitude = resolved["latitude"]
                        row.longitude = resolved["longitude"]
                        row.location_accuracy_m = resolved["location_accuracy_m"]
                        row.location_label = resolved["location_label"]
                        row.location_source = resolved["location_source"]
                        row.ip_location = resolved["ip_location"]
                        row.vpn_detected = bool(resolved["vpn_detected"])
                        row.device_timezone = resolved["device_timezone"]
                        db.commit()
            except Exception:
                pass

        if telegram_title:
            details = dict(telegram_details or {})
            src = resolved.get("location_source") or "IP"
            if resolved.get("location_label"):
                details[f"Current Location ({src})"] = resolved["location_label"]
            if resolved.get("maps_url"):
                details["Google Maps"] = resolved["maps_url"]
            if resolved.get("ip_location") and src in ("GPS", "Browser Coarse"):
                details["IP Location"] = resolved["ip_location"]
            if resolved.get("device_timezone"):
                details["Device Timezone"] = resolved["device_timezone"]
            if resolved.get("vpn_detected"):
                details["VPN / Proxy"] = f"⚠️ YES ({resolved.get('vpn_reason') or 'Suspected'})"
            else:
                details["VPN / Proxy"] = "No (Direct)"
            send_security_alert_sync(telegram_title, details)

    threading.Thread(target=_worker, daemon=True).start()


def notify_wake_opener_async(
    ip: Optional[str],
    method: str,
    path: str,
    source: str,
    user_agent: str,
    opener_label: str,
    lat: Optional[float] = None,
    lng: Optional[float] = None,
    accuracy_m: Optional[float] = None,
    device_timezone: Optional[str] = None,
) -> None:
    details: Dict[str, object] = {
        "Opened By": opener_label,
        "Request": f"{method} {path}",
        "App / Origin": source,
        "IP Address": ip or "unknown",
        "Device": (user_agent or "")[:140],
    }
    enrich_activity_log_async(
        log_id=None,
        ip=ip,
        lat=lat,
        lng=lng,
        accuracy_m=accuracy_m,
        device_timezone=device_timezone,
        telegram_title="👀 Server Opened / First Request After Wake",
        telegram_details=details,
    )
