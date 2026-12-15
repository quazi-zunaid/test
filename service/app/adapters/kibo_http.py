"""Kibo OAuth and tenant discovery. Only read operations use this transport."""

import asyncio
import ipaddress
import json
import re
import socket
import time

import httpx

from .base import NotConfigured

HOME = "home.mozu.com"
AUTH = "/api/platform/applications/authtickets/oauth"


class ProviderError(RuntimeError):
    def __init__(self):
        super().__init__("Kibo read unavailable")


def validate_host(host, tenant, site):
    if not isinstance(host, str) or not re.fullmatch(
        rf"t{int(tenant)}(?:-s{int(site)})?\.(?:(?:sandbox|tp[0-9]+)\.mozu|(?:sb\.)?[a-z0-9]+\.(?:gcp\.)?kibocommerce)\.com",
        host,
    ):
        raise ProviderError


async def address(host):
    records = await asyncio.wait_for(
        asyncio.get_running_loop().getaddrinfo(host, 443, type=socket.SOCK_STREAM), 5
    )
    addresses = [ipaddress.ip_address(row[4][0]) for row in records]
    if not addresses or any(
        not ip.is_global
        or ip.is_multicast
        or ip.is_reserved
        or (
            ip.version == 6
            and (
                ip.ipv4_mapped
                or ip.sixtofour
                or ip.teredo
                or ip in ipaddress.ip_network("64:ff9b::/96")
            )
        )
        for ip in addresses
    ):
        raise ProviderError
    return str(min(addresses, key=lambda ip: ip.version))


class KiboHTTP:
    def __init__(self, config, credentials):
        self.config = config
        self.secret = credentials.get("sharedSecret")
        self.token = None
        self.expires = 0
        self.domain = None

    async def send(self, host, path, *, params=None, body=None, headers=None):
        # Pin the validated address. TLS still checks the original DNS name.
        if host != HOME:
            validate_host(host, self.config["tenantId"], self.config["siteId"])
        for attempt in range(3):
            delay = 0.25 * 2**attempt
            try:
                ip = await address(host)
                url = httpx.URL("https://" + host + path).copy_with(host=ip)
                async with (
                    httpx.AsyncClient(
                        timeout=10, trust_env=False, follow_redirects=False
                    ) as client,
                    client.stream(
                        "GET" if body is None else "POST",
                        url,
                        params=params,
                        json=body,
                        headers={"Host": host, **(headers or {})},
                        extensions={"sni_hostname": host},
                    ) as res,
                ):
                    if res.status_code == 200:
                        data = bytearray()
                        async for chunk in res.aiter_bytes():
                            data.extend(chunk)
                            if len(data) > 12_000_000:
                                raise ProviderError

                        return json.loads(data)
                    if res.status_code == 401 and path != AUTH:
                        raise PermissionError
                    if res.status_code not in {429, 500, 502, 503, 504}:
                        raise ProviderError
                    retry = res.headers.get("retry-after", "")
                    if retry.isdigit():
                        if int(retry) > 5:
                            raise ProviderError
                        delay = max(delay, int(retry))
            except PermissionError:
                raise
            except (httpx.TransportError, socket.gaierror, TimeoutError):
                pass
            except (ValueError, httpx.HTTPError):
                raise ProviderError from None
            if attempt < 2:
                await asyncio.sleep(delay)
        raise ProviderError

    async def authenticate(self):
        if not self.secret:
            raise NotConfigured("Credentials required")
        if self.token and time.monotonic() < self.expires:
            return
        payload = await self.send(
            HOME,
            AUTH,
            body={
                "client_id": self.config["clientId"],
                "client_secret": self.secret,
                "grant_type": "client_credentials",
            },
        )
        if (
            not isinstance(payload, dict)
            or not isinstance(payload.get("access_token"), str)
            or not payload["access_token"]
        ):
            raise ProviderError
        if not re.fullmatch(r"[!-~]+", payload["access_token"]):
            raise ProviderError
        lifetime = payload.get("expires_in")
        if type(lifetime) not in (float, int) or lifetime <= 0:
            raise ProviderError
        self.token = payload["access_token"]
        self.expires = time.monotonic() + lifetime - min(30, lifetime * 0.1)

    async def authorized(self, host, path, headers=None, **kwargs):
        for _ in range(2):
            await self.authenticate()
            try:
                return await self.send(
                    host,
                    path,
                    headers={
                        "Authorization": "Bearer " + self.token,
                        **(headers or {}),
                    },
                    **kwargs,
                )
            except PermissionError:
                self.token = None
        raise ProviderError

    async def connect(self):
        if self.domain:
            return
        tenant = self.config.get("tenantId")
        site = self.config.get("siteId")
        if not tenant or not site:
            raise NotConfigured("Tenant configuration required")
        info = await self.authorized(HOME, f"/api/platform/tenants/{tenant}")
        if not isinstance(info, dict) or not any(
            x.get("siteId") == site for x in info.get("sites") or []
        ):
            raise ProviderError
        validate_host(info.get("domain"), tenant, site)
        self.domain = info["domain"]

    async def read(self, path, **kwargs):
        await self.connect()
        headers = {
            name: str(self.config[field])
            for field, name in (
                ("tenantId", "x-vol-tenant"),
                ("siteId", "x-vol-site"),
                ("catalogId", "x-vol-catalog"),
                ("masterCatalogId", "x-vol-master-catalog"),
            )
            if field in self.config
        }
        return await self.authorized(
            self.domain, "/api/commerce/" + path, headers=headers, **kwargs
        )
