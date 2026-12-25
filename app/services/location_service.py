from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
import ipaddress
import math
import threading
import time
from typing import Dict, Optional, Tuple
import requests
from requests.adapters import HTTPAdapter

from app.core.database import SessionLocal
from app.models.activity_log import LoginActivityLog
import app.services.telegram_security_service as tg_svc

_CAMBODIA_TZ = timezone(timedelta(hours=7))
_GEO_SESSION = requests.Session()
_GEO_ADAPTER = HTTPAdapter(pool_connections=6, pool_maxsize=12)
_GEO_SESSION.mount("https://", _GEO_ADAPTER)
_GEO_SESSION.mount("http://", _GEO_ADAPTER)

_GEO_CACHE_LOCK = threading.Lock()
_IP_GEO_CACHE: Dict[str, Tuple[float, Optional[Dict[str, object]]]] = {}
_GEOCODE_CACHE: Dict[str, Tuple[float, Optional[str]]] = {}
_IP_GEO_TTL = 1800.0
_GEOCODE_TTL = 3600.0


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


_VPN_ISP_KEYWORDS = (
    "vpn",
    "proxy",
    "nordvpn",
    "proton",
    "mullvad",
    "surfshark",
    "expressvpn",
    "cyberghost",
    "private internet",
    "windscribe",
    "tunnelbear",
    "hide.me",
    "cloudflare",
    "warp",
    "m247",
    "datacamp",
    "digitalocean",
    "amazon",
    "aws",
    "google cloud",
    "microsoft",
    "azure",
    "linode",
    "akamai",
    "vultr",
    "ovh",
    "hetzner",
    "choopa",
    "leaseweb",
    "oracle",
    "alibaba",
    "contabo",
)


def _isp_looks_like_vpn(isp: str) -> bool:
    low = (isp or "").lower()
    if not low:
        return False
    return any(k in low for k in _VPN_ISP_KEYWORDS)


def _get_cached_ip_geo(ip: str) -> Tuple[bool, Optional[Dict[str, object]]]:
    now = time.time()
    with _GEO_CACHE_LOCK:
        item = _IP_GEO_CACHE.get(ip)
        if item and (now - item[0]) < _IP_GEO_TTL:
            return True, item[1]
    return False, None


def _set_cached_ip_geo(ip: str, val: Optional[Dict[str, object]]) -> None:
    now = time.time()
    with _GEO_CACHE_LOCK:
        if len(_IP_GEO_CACHE) > 1000:
            _IP_GEO_CACHE.clear()
        _IP_GEO_CACHE[ip] = (now, val)


def _geocode_cache_key(lat: float, lng: float) -> str:
    return f"{lat:.4f},{lng:.4f}"


def _get_cached_geocode(lat: float, lng: float) -> Tuple[bool, Optional[str]]:
    now = time.time()
    key = _geocode_cache_key(lat, lng)
    with _GEO_CACHE_LOCK:
        item = _GEOCODE_CACHE.get(key)
        if item and (now - item[0]) < _GEOCODE_TTL:
            return True, item[1]
    return False, None


def _set_cached_geocode(lat: float, lng: float, val: Optional[str]) -> None:
    now = time.time()
    key = _geocode_cache_key(lat, lng)
    with _GEO_CACHE_LOCK:
        if len(_GEOCODE_CACHE) > 1000:
            _GEOCODE_CACHE.clear()
        _GEOCODE_CACHE[key] = (now, val)


def lookup_ip_geo(ip: Optional[str]) -> Optional[Dict[str, object]]:
    if not is_public_ip(ip):
        return None
    clean_ip = ip.strip()
    hit, cached = _get_cached_ip_geo(clean_ip)
    if hit:
        return cached

    result = None
    try:
        resp = _GEO_SESSION.get(
            f"http://ip-api.com/json/{clean_ip}",
            params={
                "fields": "status,country,countryCode,regionName,city,isp,org,as,lat,lon,timezone,offset,proxy,hosting"
            },
            timeout=2.2,
        )
        if resp.ok:
            data = resp.json()
            if data.get("status") == "success":
                isp_str = " / ".join(
                    p for p in ((data.get("isp") or "").strip(), (data.get("org") or "").strip()) if p
                )
                raw_offset_sec = data.get("offset")
                offset_mins = int(raw_offset_sec // 60) if isinstance(raw_offset_sec, (int, float)) else None
                result = {
                    "city": (data.get("city") or "").strip(),
                    "region": (data.get("regionName") or "").strip(),
                    "country": (data.get("country") or "").strip(),
                    "country_code": (data.get("countryCode") or "").strip(),
                    "isp": isp_str[:120],
                    "lat": data.get("lat"),
                    "lon": data.get("lon"),
                    "timezone": (data.get("timezone") or "").strip(),
                    "offset_mins": offset_mins,
                    "is_proxy_or_hosting": bool(
                        data.get("proxy") or data.get("hosting") or _isp_looks_like_vpn(isp_str)
                    ),
                }
    except Exception:
        pass

    if result is None:
        try:
            resp = _GEO_SESSION.get(f"https://ipwho.is/{clean_ip}", timeout=2.2)
            if resp.ok:
                data = resp.json()
                if data.get("success"):
                    conn = data.get("connection") or {}
                    tz = data.get("timezone") or {}
                    sec = data.get("security") or {}
                    isp_str = (conn.get("isp") or conn.get("org") or "").strip()
                    raw_offset_sec = tz.get("offset")
                    offset_mins = int(raw_offset_sec // 60) if isinstance(raw_offset_sec, (int, float)) else None
                    result = {
                        "city": (data.get("city") or "").strip(),
                        "region": (data.get("region") or "").strip(),
                        "country": (data.get("country") or "").strip(),
                        "country_code": (data.get("country_code") or "").strip(),
                        "isp": isp_str[:120],
                        "lat": data.get("latitude"),
                        "lon": data.get("longitude"),
                        "timezone": (tz.get("id") or "").strip(),
                        "offset_mins": offset_mins,
                        "is_proxy_or_hosting": bool(
                            sec.get("vpn")
                            or sec.get("proxy")
                            or sec.get("tor")
                            or sec.get("hosting")
                            or _isp_looks_like_vpn(isp_str)
                        ),
                    }
        except Exception:
            pass

    if result is not None:
        _set_cached_ip_geo(clean_ip, result)
    return result


def check_vpn_or_hosting_ip(ip: Optional[str]) -> Tuple[bool, str, str]:
    """Return (is_vpn_or_hosting, isp, location_label) for a public IP.

    Fails open (returns False) on private IPs or transient geo-lookup errors
    so legitimate users are never blocked by upstream lookup outages.
    """
    geo = lookup_ip_geo(ip)
    if not geo:
        return False, "", ""
    is_vpn = bool(geo.get("is_proxy_or_hosting"))
    isp = str(geo.get("isp") or "")
    loc = ", ".join(p for p in (geo.get("city"), geo.get("region"), geo.get("country")) if p)
    return is_vpn, isp, loc


def reverse_geocode_gps(lat: float, lng: float) -> Optional[str]:
    hit, cached = _get_cached_geocode(lat, lng)
    if hit:
        return cached

    result = None
    try:
        resp = _GEO_SESSION.get(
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
            timeout=2.2,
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
                result = ", ".join(parts)
            else:
                display_name = (data.get("display_name") or "").strip()
                if display_name:
                    result = display_name[:140]
    except Exception:
        pass

    # Fallback reverse-geocoder if Nominatim rate-limits cloud IPs
    if result is None:
        try:
            resp = _GEO_SESSION.get(
                "https://api.bigdatacloud.net/data/reverse-geocode-client",
                params={
                    "latitude": f"{lat:.6f}",
                    "longitude": f"{lng:.6f}",
                    "localityLanguage": "en",
                },
                timeout=2.2,
            )
            if resp.ok:
                data = resp.json()
                parts = []
                for key in ("locality", "city", "principalSubdivision", "countryName"):
                    val = (data.get(key) or "").strip()
                    if val and val not in parts:
                        parts.append(val)
                if parts:
                    result = ", ".join(parts)
        except Exception:
            pass

    if result is not None:
        _set_cached_geocode(lat, lng, result)
    return result


def _timezone_mismatch(
    device_tz: Optional[str],
    device_offset_mins: Optional[int],
    ip_tz: Optional[str],
    ip_offset_mins: Optional[int],
) -> Optional[str]:
    if device_offset_mins is not None and ip_offset_mins is not None:
        if abs(int(device_offset_mins) - int(ip_offset_mins)) >= 30:
            d_hr = device_offset_mins / 60.0
            i_hr = ip_offset_mins / 60.0
            return f"UTC offset mismatch (device UTC{d_hr:+.1f} vs IP UTC{i_hr:+.1f})"
    dtz = (device_tz or "").strip()
    itz = (ip_tz or "").strip()
    if not dtz or not itz:
        return None
    if "/" in dtz and "/" in itz:
        d_reg, d_city = dtz.split("/", 1)
        i_reg, i_city = itz.split("/", 1)
        if d_reg != i_reg:
            return f"Timezone mismatch ({dtz} vs IP {itz})"
        if d_city != i_city and d_city == "Phnom_Penh" and i_city not in ("Phnom_Penh", "Bangkok", "Ho_Chi_Minh", "Vientiane"):
            return f"Timezone mismatch ({dtz} vs IP {itz})"
    elif "UTC+07" in dtz and itz and not itz.startswith("Asia/"):
        return f"Timezone mismatch ({dtz} vs IP {itz})"
    return None


def resolve_location_and_vpn(
    ip: Optional[str],
    lat: Optional[float],
    lng: Optional[float],
    accuracy_m: Optional[float],
    device_timezone: Optional[str],
    device_utc_offset_mins: Optional[int] = None,
) -> Dict[str, object]:
    gps_lat, gps_lng, gps_acc = sanitize_coordinates(lat, lng, accuracy_m)
    tz_clean = (device_timezone or "").strip()[:80] or None

    # Fetch IP Geo + GPS Reverse-Geocode in parallel to cut latency in half
    ip_geo = None
    place = None
    if gps_lat is not None and gps_lng is not None and is_public_ip(ip):
        with ThreadPoolExecutor(max_workers=2) as pool:
            f_ip = pool.submit(lookup_ip_geo, ip)
            f_geo = pool.submit(reverse_geocode_gps, gps_lat, gps_lng)
            ip_geo = f_ip.result()
            place = f_geo.result()
    else:
        ip_geo = lookup_ip_geo(ip)
        if gps_lat is not None and gps_lng is not None:
            place = reverse_geocode_gps(gps_lat, gps_lng)

    ip_loc_parts = []
    if ip_geo:
        for k in ("city", "region", "country"):
            if ip_geo.get(k):
                ip_loc_parts.append(str(ip_geo[k]))
    ip_location = ", ".join(ip_loc_parts) if ip_loc_parts else None
    isp_name = str(ip_geo.get("isp") or "") if ip_geo else ""
    if isp_name:
        ip_location = f"{ip_location} ({isp_name})" if ip_location else isp_name

    vpn_detected = bool(ip_geo and ip_geo.get("is_proxy_or_hosting"))
    vpn_reason = f"VPN / Hosting IP ({isp_name or 'Proxy'})" if vpn_detected else None

    if ip_geo:
        tz_reason = _timezone_mismatch(
            tz_clean,
            device_utc_offset_mins,
            str(ip_geo.get("timezone") or ""),
            ip_geo.get("offset_mins") if isinstance(ip_geo.get("offset_mins"), int) else None,
        )
        if tz_reason:
            vpn_detected = True
            vpn_reason = tz_reason

    if gps_lat is not None and gps_lng is not None:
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
        "isp": isp_name[:120] or None,
        "vpn_detected": vpn_detected,
        "vpn_reason": vpn_reason,
        "device_timezone": tz_clean,
        "maps_url": build_maps_url(final_lat, final_lng),
    }


def _has_fast_geo_cache(
    ip: Optional[str],
    lat: Optional[float],
    lng: Optional[float],
) -> bool:
    clean_ip = (ip or "").strip()
    if is_public_ip(clean_ip):
        hit, _ = _get_cached_ip_geo(clean_ip)
        if not hit:
            return False
    gps_lat, gps_lng, _ = sanitize_coordinates(lat, lng, None)
    if gps_lat is not None and gps_lng is not None:
        hit, _ = _get_cached_geocode(gps_lat, gps_lng)
        if not hit:
            return False
    return True


def _build_enriched_details(
    base_details: Optional[Dict[str, object]],
    resolved: Dict[str, object],
) -> Dict[str, object]:
    details = dict(base_details or {})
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
    return details


def enrich_activity_log_async(
    log_id: Optional[int],
    ip: Optional[str],
    lat: Optional[float],
    lng: Optional[float],
    accuracy_m: Optional[float],
    device_timezone: Optional[str],
    device_utc_offset_mins: Optional[int] = None,
    telegram_title: Optional[str] = None,
    telegram_details: Optional[Dict[str, object]] = None,
    notify_if_vpn_title: Optional[str] = None,
) -> None:
    captured_at = datetime.now(_CAMBODIA_TZ)

    def _worker() -> None:
        sent_ref = None
        fast_cached = _has_fast_geo_cache(ip, lat, lng)

        # Fire Telegram immediately (<300ms) if Geo lookup is not cached yet, then edit in-place once Geo completes!
        if telegram_title and not fast_cached:
            init_details = dict(telegram_details or {})
            gps_lat, gps_lng, _ = sanitize_coordinates(lat, lng, None)
            if gps_lat is not None and gps_lng is not None:
                init_details["GPS Coordinates"] = f"{gps_lat:.5f}, {gps_lng:.5f}"
                init_details["Google Maps"] = build_maps_url(gps_lat, gps_lng)
            else:
                init_details["Location"] = "Resolving IP / Geo..."
            sent_ref = tg_svc.send_security_alert_immediate(
                telegram_title, init_details, event_time=captured_at
            )

        resolved = resolve_location_and_vpn(
            ip, lat, lng, accuracy_m, device_timezone, device_utc_offset_mins
        )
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

        effective_title = telegram_title
        if not effective_title and notify_if_vpn_title and resolved.get("vpn_detected"):
            effective_title = notify_if_vpn_title

        if effective_title:
            enriched = _build_enriched_details(telegram_details, resolved)
            if sent_ref is not None:
                tg_svc.edit_security_alert(
                    sent_ref, effective_title, enriched, event_time=captured_at
                )
            else:
                try:
                    tg_svc.send_security_alert_sync(effective_title, enriched, event_time=captured_at)
                except TypeError:
                    tg_svc.send_security_alert_sync(effective_title, enriched)

    threading.Thread(target=_worker, daemon=True).start()


def enrich_blocked_ip_async(
    ip: str,
    reason: str,
    path: str,
    user_agent: str,
    duration_seconds: int,
    notify_telegram: bool = True,
) -> None:
    captured_at = datetime.now(_CAMBODIA_TZ)

    def _worker() -> None:
        from app.models.blocked_ip import BlockedIP

        hours = max(1, duration_seconds // 3600)
        ban_title = f"🚫 ATTACKER IP AUTO-BANNED ({hours}h)"
        base_details: Dict[str, object] = {
            "IP Address": ip,
            "Reason": reason,
            "Path Probed": (path or "")[:160],
            "User-Agent": (user_agent or "")[:120],
            "Defense": f"All requests rejected with 403 for {hours}h",
        }
        sent_ref = None
        if notify_telegram and not _has_fast_geo_cache(ip, None, None):
            init_details = {**base_details, "Attacker Location": "Resolving IP / VPN..."}
            sent_ref = tg_svc.send_security_alert_immediate(
                ban_title, init_details, event_time=captured_at
            )

        resolved = resolve_location_and_vpn(ip, None, None, None, None, None)
        try:
            with SessionLocal() as db:
                row = db.query(BlockedIP).filter(BlockedIP.ip_address == ip).first()
                if row:
                    row.ip_location = resolved.get("location_label") or resolved.get("ip_location")
                    row.latitude = resolved.get("latitude")
                    row.longitude = resolved.get("longitude")
                    row.vpn_detected = bool(resolved.get("vpn_detected"))
                    row.isp = resolved.get("isp")
                    db.commit()
        except Exception:
            pass

        if notify_telegram:
            details = dict(base_details)
            if resolved.get("ip_location") or resolved.get("location_label"):
                details["Attacker Location"] = resolved.get("ip_location") or resolved.get("location_label")
            if resolved.get("maps_url"):
                details["Google Maps"] = resolved["maps_url"]
            details["VPN / Proxy"] = (
                f"⚠️ YES ({resolved.get('vpn_reason') or 'Suspected'})"
                if resolved.get("vpn_detected")
                else "No (Direct)"
            )
            if sent_ref is not None:
                tg_svc.edit_security_alert(sent_ref, ban_title, details, event_time=captured_at)
            else:
                try:
                    tg_svc.send_security_alert_sync(ban_title, details, event_time=captured_at)
                except TypeError:
                    tg_svc.send_security_alert_sync(ban_title, details)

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
    device_utc_offset_mins: Optional[int] = None,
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
        device_utc_offset_mins=device_utc_offset_mins,
        telegram_title="👀 Server Opened / First Request After Wake",
        telegram_details=details,
    )
