"""Provision the factory zone through the product API."""

import requests

from visionguard_ai.demo.scenario import ZONE_NAME, ZONE_POLYGON


def ensure_factory_zones(
    event_url: str, camera_ids: list[int], email: str, password: str, timeout: float = 5.0
) -> None:
    product_base = event_url.rsplit("/", 2)[0]
    with requests.Session() as session:
        login = session.post(
            f"{product_base}/auth/login",
            json={"gmail": email, "password": password},
            timeout=timeout,
        )
        login.raise_for_status()
        session.headers["Authorization"] = f"Bearer {login.json()['access_token']}"
        zones_url = f"{product_base}/zones"
        for camera_id in camera_ids:
            zones = session.get(zones_url, params={"camera_id": camera_id}, timeout=timeout)
            zones.raise_for_status()
            if any(zone["name"] == ZONE_NAME for zone in zones.json()):
                continue
            response = session.post(
                zones_url,
                json={"camera_id": camera_id, "name": ZONE_NAME, "polygon_json": ZONE_POLYGON},
                timeout=timeout,
            )
            response.raise_for_status()
