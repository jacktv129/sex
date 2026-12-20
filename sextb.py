#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
SexTB Python Spider（TVBox / FongMi 格式）
2026-12-20 从 MiraPlay CatPawOpen JS 源 v30（sextb.spider.js）移植，供电视
共存版 FongMi 使用。机制与 JS 版一致：
  列表：div.tray-item 卡片；/new-releases、/genre/{slug}、/search/{wd}，
        分页 /pg-{n}；分类从首页 /genre/ 链接现抓（LTX 破解排首位）。
  详情：/{slug}，服务器按钮 button.btn-player[data-source=filmId][data-id=episodeId]，
        与 /e/{slug} 页 .e-servers 按钮按 episodeId 合并。
  播放：现抓 /e/ 页取临时密钥 pt/pk -> POST /ajax/player {episode, filmId, pt, ts:''}
        -> player_enc（base64 + 逐字节 XOR pk）解密得播放器 HTML -> 直链或 iframe。
        F4 家族 iframe 走自有 Worker {f4worker}/f4?u=<iframe>&r=<详情页>（探针验
        #EXTM3U 后 parse:0）；SW/FL 解 Dean Edwards 打包脚本取 links{hls4,hls3,hls2}
        逐个探针；DD 走 pass_md5 拼链；都失败退旧 ajax（无 pt），再退 parse:1 嗅探 /e/ 页。
        code=E_HUMAN（Turnstile）源内无解，退 parse:1。
  站点有 Cloudflare：无票大概率 403。有票时用 Alook UA + Cookie；无票用桌面
  Chrome 128 全套头。sextb.cc / sextb.net 双域名，403/挑战时换另一个重试一次。

extend 传 JSON：{"cookie": "cf_clearance=...; 其他cookie=...",
                  "ua": "与取票浏览器一致的 UA（不填用内置 Alook UA）",
                  "host": "https://sextb.cc（可选）",
                  "f4worker": "https://sextb-f4.jack0022winxp236.workers.dev（可选）"}
票绑 IP/UA、约活 30 分钟，过期用 Alook 在同一网络重导后更新 ext 里的 cookie。
注意：电视须走代理全局模式（workers.dev 直连被挡时 F4 Worker 拉不到）。
"""

import base64
import html as _html
import json
import random
import re
import string
import time
import urllib.parse

try:
    import requests as _req
    HAS_REQUESTS = True
except ImportError:
    HAS_REQUESTS = False

try:
    from base.spider import Spider as _Base
except ImportError:
    class _Base:
        def init(self, extend=""):
            pass


# JS 版 v30 实写值
UA_IOS = ("Mozilla/5.0 (iPhone; CPU iPhone OS 27_2_1 like Mac OS X) "
          "AppleWebKit/605.1.15 (KHTML, like Gecko) Version/15.0 "
          "Mobile/15E148 Safari/605.1.15")
UA_DESKTOP128 = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                 "(KHTML, like Gecko) Chrome/128.0.0.0 Safari/537.36")
DESKTOP_UA120 = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                 "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36")
F4WORKER_DEFAULT = "https://sextb-f4.jack0022winxp236.workers.dev"
F4_FAMILY_HOSTS = ("f4scdn.com", "f4splay.vip", "f4stream.com", "f4jav.xyz")
ALT_HOST = {"sextb.cc": "sextb.net", "sextb.net": "sextb.cc"}
REQ_TIMEOUT = 20
PAGE_SIZE = 30

GENRE_NAME_FIX = [
    (re.compile(r"^/genre/ltx-encode-"), "LTX 破解"),
    (re.compile(r"^/genre/censored$"), "有码 Censored"),
    (re.compile(r"^/genre/uncensored-leaked-"), "无码泄漏"),
    (re.compile(r"^/genre/uncensored-"), "无码 Uncensored"),
    (re.compile(r"^/genre/subtitle$"), "字幕 Subtitle"),
    (re.compile(r"^/genre/reducing-mosaic-"), "减码 Reducing Mosaic"),
    (re.compile(r"^/genre/amateur-"), "素人 Amateur"),
]
GENRE_PRIORITY = ["ltx-encode", "censored", "uncensored-", "subtitle",
                  "reducing-mosaic", "amateur"]

PLAYDIAG_ITEM = {"vod_id": "playdiag",
                 "vod_name": "播放诊断（点开看站点/票状态）",
                 "vod_pic": "", "vod_remarks": "诊断·点开看详情"}


def _clean(text):
    text = re.sub(r"<[^>]+>", " ", str(text or ""))
    return _html.unescape(re.sub(r"\s+", " ", text)).strip()


def _attr(tag, name):
    m = re.search(r'%s\s*=\s*["\']([^"\']*)["\']' % re.escape(name), tag or "", re.I)
    return _html.unescape(m.group(1)).strip() if m else ""


def _is_cf_challenge(body):
    t = str(body or "")
    return bool(re.search(r"just a moment", t, re.I) or "challenge-platform" in t
                or "cf-challenge" in t or re.search(r"attention required", t, re.I))


def _extract_stream_url(text):
    if not text:
        return ""
    t = str(text).replace("\\/", "/")
    m = re.search(r"https?://[^\s\"'<>\\]+\.m3u8(?:\?[^\s\"'<>\\]*)?", t)
    if m:
        return m.group(0)
    m = re.search(r"https?://[^\s\"'<>\\]+\.mp4(?:\?[^\s\"'<>\\]*)?", t)
    return m.group(0) if m else ""


class Spider(_Base):
    host = "https://sextb.net"
    cookie = ""
    ua = ""
    f4worker = F4WORKER_DEFAULT
    _jar = {}          # scope -> {name: value}；sextb.cc/.net 共用 'sextb' 作用域
    _last_status = ""
    _last_diag = {"name": "", "content": ""}

    # ---------- 初始化 ----------
    def init(self, extend=""):
        options = {}
        if isinstance(extend, dict):
            options = extend
        elif isinstance(extend, str) and extend.strip():
            try:
                options = json.loads(extend)
            except Exception:
                options = {}
        if not isinstance(options, dict):
            options = {}
        self.cookie = re.sub(r"[\r\n]+", "; ", str(options.get("cookie") or "")).strip()
        self.ua = str(options.get("ua") or "").strip()
        host = str(options.get("host") or "").strip().rstrip("/")
        # 有票默认 sextb.cc（Alook 导票域名），无票默认 sextb.net（JS 版默认）
        self.host = host if host.startswith("http") else (
            "https://sextb.cc" if self.cookie else "https://sextb.net")
        fw = str(options.get("f4worker") or "").strip().rstrip("/")
        self.f4worker = fw if fw.startswith("http") else F4WORKER_DEFAULT
        self._jar = {}
        if self.cookie:
            jar = self._jar.setdefault("sextb", {})
            for pair in self.cookie.split(";"):
                if "=" in pair:
                    k, v = pair.split("=", 1)
                    if k.strip():
                        jar[k.strip()] = v.strip()

    @property
    def _ticketed(self):
        return bool(self.cookie)

    # ---------- 底层请求 ----------
    def _scope(self, url):
        hn = urllib.parse.urlsplit(url or "").netloc.lower()
        return "sextb" if hn in ALT_HOST else hn

    def _headers(self, referer=None, url=None, profile=None):
        """profile: 'ios'（有票/Alook）或 'desktop128'（无票）；缺省按有无票选。"""
        if profile is None:
            profile = "ios" if self._ticketed else "desktop128"
        if profile == "desktop128":
            h = {
                "User-Agent": UA_DESKTOP128,
                "Accept": ("text/html,application/xhtml+xml,application/xml;q=0.9,"
                           "image/avif,image/webp,image/apng,*/*;q=0.8"),
                "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.7",
                "sec-ch-ua": '"Google Chrome";v="128", "Chromium";v="128", "Not;A=Brand";v="24"',
                "sec-ch-ua-mobile": "?0",
                "sec-ch-ua-platform": '"Windows"',
                "Sec-Fetch-Dest": "document",
                "Sec-Fetch-Mode": "navigate",
                "Sec-Fetch-Site": "cross-site",
                "Sec-Fetch-User": "?1",
                "Upgrade-Insecure-Requests": "1",
            }
        else:
            h = {
                "User-Agent": self.ua or UA_IOS,
                "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
                "Accept-Language": "zh-CN,zh;q=0.9",
            }
        h["Referer"] = referer or (self.host + "/")
        jar = self._jar.get(self._scope(url or referer or self.host), {})
        if jar:
            h["Cookie"] = "; ".join("%s=%s" % kv for kv in jar.items())
        return h

    def _store_cookies(self, url, values):
        scope = self._scope(url)
        if not scope:
            return
        jar = self._jar.setdefault(scope, {})
        for raw in values or []:
            first = str(raw or "").split(";", 1)[0].strip()
            if "=" in first:
                k, v = first.split("=", 1)
                if k.strip():
                    jar[k.strip()] = v.strip()

    def _fetch(self, url, referer=None, data=None, profile=None, extra_headers=None):
        """GET（data 非空 POST 表单）。返回 (status, text, final_url)。"""
        headers = self._headers(referer, url=url, profile=profile)
        if data is not None:
            headers["Content-Type"] = "application/x-www-form-urlencoded"
            headers["X-Requested-With"] = "XMLHttpRequest"
        if extra_headers:
            headers.update(extra_headers)
        try:
            if HAS_REQUESTS:
                if data is not None:
                    r = _req.post(url, data=data, headers=headers, timeout=REQ_TIMEOUT)
                else:
                    r = _req.get(url, headers=headers, timeout=REQ_TIMEOUT)
                self._last_status = "%s %s" % (r.status_code, url)
                try:
                    self._store_cookies(url, ["%s=%s" % kv for kv in r.cookies.items()])
                except Exception:
                    pass
                return r.status_code, r.text or "", r.url or url
            import urllib.error
            import urllib.request
            body = urllib.parse.urlencode(data).encode() if data is not None else None
            req = urllib.request.Request(url, data=body, headers=headers)
            try:
                with urllib.request.urlopen(req, timeout=REQ_TIMEOUT) as resp:
                    self._last_status = "%s %s" % (resp.status, url)
                    self._store_cookies(url, resp.headers.get_all("Set-Cookie") or [])
                    return resp.status, resp.read().decode("utf-8", "replace"), resp.geturl()
            except urllib.error.HTTPError as e:
                self._last_status = "%s %s" % (e.code, url)
                self._store_cookies(url, e.headers.get_all("Set-Cookie") or [])
                return e.code, e.read().decode("utf-8", "replace"), url
        except Exception as e:  # noqa: BLE001
            status = getattr(getattr(e, "response", None), "status_code", 0) or getattr(e, "code", 0)
            self._last_status = "%s %s (%s)" % (status or "ERR", url, type(e).__name__)
            return status, "", url

    def _alt_url(self, url):
        parts = urllib.parse.urlsplit(url or "")
        alt = ALT_HOST.get(parts.netloc.lower())
        if not alt:
            return ""
        return urllib.parse.urlunsplit((parts.scheme, alt, parts.path, parts.query, ""))

    def _fetch_page(self, url, referer=None, profile=None):
        """取 sextb 页：403/挑战/异常时换另一个域名重试一次。返回 (status, body)。"""
        status, body, _ = self._fetch(url, referer=referer, profile=profile)
        if status == 200 and body and not _is_cf_challenge(body):
            return status, body
        alt = self._alt_url(url)
        if alt:
            alt_ref = self._alt_url(referer) if referer else None
            s2, b2, _ = self._fetch(alt, referer=alt_ref or referer, profile=profile)
            if s2 == 200 and b2 and not _is_cf_challenge(b2):
                return s2, b2
            if not body:
                return s2, b2
        return status, body

    def _abs(self, url):
        url = str(url or "").strip()
        if not url:
            return ""
        if url.startswith("//"):
            return "https:" + url
        return urllib.parse.urljoin(self.host + "/", url)

    # ---------- 列表解析（JS 版 parseItems 的 tray-item 卡片） ----------
    def _parse_items(self, page_html):
        vods, seen = [], set()
        blocks = re.split(r'<div[^>]+class="[^"]*\btray-item\b[^"]*"[^>]*>', page_html or "")
        for block in blocks[1:]:
            head = block[:4000]
            if "ad-card" in head.split(">", 1)[0]:
                continue
            am = re.search(r'<a\b[^>]*href=["\']([^"\']+)["\'][^>]*>', block, re.I)
            if not am:
                continue
            href = re.sub(r"^/(https?://)", r"\1", _html.unescape(am.group(1)).strip())
            href = re.sub(r"^https?://sextb\.(?:cc|net)", "", href)
            if not href.startswith("/") or "/advertise" in href:
                continue
            vod_id = href.split("?")[0]
            if vod_id in seen:
                continue
            name = _attr(am.group(0), "title")
            if not name:
                tm = re.search(r'class="[^"]*\btray-item-title\b[^"]*"[^>]*>(.*?)</', block, re.S | re.I)
                name = _clean(tm.group(1)) if tm else ""
            if not name:
                continue
            pic = ""
            im = re.search(r'<img\b[^>]*class="[^"]*\btray-item-thumbnail\b[^"]*"[^>]*>', block, re.I) \
                or re.search(r"<img\b[^>]*>", block, re.I)
            if im:
                pic = _attr(im.group(0), "data-src") or _attr(im.group(0), "src")
                if "default-cover" in pic:
                    pic = _attr(im.group(0), "data-src")
            remarks = []
            for cls in ("tray-item-code", "tray-item-runtime", "tray-item-sub"):
                mm = re.search(r'class="[^"]*\b%s\b[^"]*"[^>]*>(.*?)</' % cls, block, re.S | re.I)
                if mm and _clean(mm.group(1)):
                    remarks.append(_clean(mm.group(1)))
            seen.add(vod_id)
            vods.append({"vod_id": vod_id, "vod_name": name,
                         "vod_pic": self._abs(pic),
                         "vod_remarks": " · ".join(remarks)})
        return vods

    def _pagecount(self, page_html, page, item_count):
        mx = 0
        for m in re.finditer(r"/pg-(\d+)", page_html or ""):
            mx = max(mx, int(m.group(1)))
        if mx:
            return mx
        return page + 1 if item_count >= PAGE_SIZE else page

    def _diag_item(self, url, status, body):
        tm = re.search(r"<title[^>]*>([^<]*)</title>", body or "", re.I)
        title = _clean(tm.group(1)) if tm else "(无标题)"
        if status == 200:
            name = "诊断: HTTP 200 但无列表节点 · 标题: %s" % title
        elif status:
            name = "诊断: HTTP %s · 页面标题: %s" % (status, title)
        else:
            name = "诊断: 请求异常 · %s" % self._last_status
        text = _clean(re.sub(r"<(script|style)[\s\S]*?</\1>", " ", body or "", flags=re.I))[:300]
        content = "\n".join([
            "[SexTB 源诊断]", "请求地址: " + url, "状态码: %s" % (status or "无"),
            "页面标题: " + title,
            "票: %s" % ("有（ext cookie）" if self._ticketed else "无（未填 ext cookie）"),
            "正文前300字: " + text,
            "403 多半是没票或票过期：Alook 打开 sextb.cc 过验证后导 cookie 填进 ext。",
        ])
        self._last_diag = {"name": name, "content": content}
        return {"vod_id": "diag", "vod_name": name, "vod_pic": "",
                "vod_remarks": "诊断信息·点开看详情", "vod_content": content}

    def _fetch_list(self, url):
        status, body = self._fetch_page(url)
        items = self._parse_items(body) if body else []
        return status, body, items

    # ---------- 首页 / 分类 ----------
    def homeContent(self, filter=False):
        classes = [{"type_id": "/new-releases", "type_name": "最新发布"},
                   {"type_id": "__home", "type_name": "首页推荐"}]
        status, body = self._fetch_page(self.host + "/")
        genres, seen = [], set()
        for m in re.finditer(r'<a\b[^>]*href=["\'](/genre/[^"\'?#]+)["\'][^>]*>(.*?)</a>',
                             body or "", re.S | re.I):
            path = m.group(1)
            if path in seen:
                continue
            seen.add(path)
            genres.append((path, _clean(m.group(2))))

        def rank(g):
            for i, p in enumerate(GENRE_PRIORITY):
                if ("/" + p) in g[0] or g[0].startswith("/genre/" + p):
                    return i
            return 99

        for path, text in sorted(genres, key=rank):
            name = text
            for rx, fixed in GENRE_NAME_FIX:
                if rx.search(path):
                    name = fixed
                    break
            if not name:
                name = re.sub(r"-[a-z0-9]{8}$", "", path.replace("/genre/", "")).replace("-", " ")
            classes.append({"type_id": path, "type_name": name})
        classes.append({"type_id": "playdiag", "type_name": "播放诊断"})
        return {"class": classes, "filters": {}}

    def homeVideoContent(self):
        _, _, items = self._fetch_list(self.host + "/")
        return {"list": items}

    def categoryContent(self, tid, pg, filter=False, extend=None):
        pg = max(1, int(pg or 1))
        tid = str(tid or "")
        if tid == "playdiag":
            lst = [PLAYDIAG_ITEM] if pg == 1 else []
            return {"list": lst, "page": pg, "pagecount": 1,
                    "limit": PAGE_SIZE, "total": len(lst)}
        if tid == "__home":
            if pg > 1:
                return {"list": [], "page": pg, "pagecount": 1,
                        "limit": PAGE_SIZE, "total": 0}
            url = self.host + "/"
        else:
            url = self.host + tid + ("/pg-%d" % pg if pg > 1 else "")
        status, body, items = self._fetch_list(url)
        if not items:
            return {"list": [self._diag_item(url, status, body)], "page": pg,
                    "pagecount": pg, "limit": PAGE_SIZE, "total": 1}
        return {"list": items, "page": pg,
                "pagecount": self._pagecount(body, pg, len(items)),
                "limit": PAGE_SIZE, "total": 999999}

    # ---------- 搜索（JS 版演员专页探测未移植，只走关键词搜索） ----------
    def searchContent(self, key, quick=False, pg=1):
        pg = max(1, int(pg or 1))
        url = self.host + "/search/" + urllib.parse.quote(str(key or ""))
        if pg > 1:
            url += "/pg-%d" % pg
        status, body, items = self._fetch_list(url)
        if not items:
            return {"list": [self._diag_item(url, status, body)], "page": pg,
                    "pagecount": pg, "limit": PAGE_SIZE, "total": 1}
        return {"list": items, "page": pg,
                "pagecount": self._pagecount(body, pg, len(items)),
                "limit": PAGE_SIZE, "total": 999999}

    # ---------- 详情 ----------
    def _buttons(self, page_html, embed=False):
        out = []
        scope = page_html or ""
        if embed:
            m = re.search(r'class="[^"]*\be-servers\b[^"]*"[^>]*>([\s\S]*?)</div>', scope, re.I)
            if m:
                scope = m.group(1)
        for m in re.finditer(r"<button\b([^>]*\bbtn-player\b[^>]*)>(.*?)</button>",
                             scope, re.S | re.I):
            film_id = _attr(m.group(1), "data-source")
            ep_id = _attr(m.group(1), "data-id")
            if not film_id or not ep_id:
                continue
            name = _clean(m.group(2))
            if not name and "vip" in (_attr(m.group(1), "class") or ""):
                name = "VIP"
            out.append({"filmId": film_id, "epId": ep_id, "name": name})
        return out

    def _parse_embed_page(self, page_html):
        out = {"filmId": "", "startEpisode": "", "pt": "", "pk": "", "buttons": []}
        text = page_html or ""
        m = re.search(r'id=["\']player["\'][^>]*>', text, re.I)
        if m:
            out["filmId"] = _attr(m.group(0), "data-film")
            out["startEpisode"] = _attr(m.group(0), "data-episode")
        if not out["filmId"]:
            m = re.search(r'data-film=["\'](\d+)["\']', text)
            out["filmId"] = m.group(1) if m else ""
        if not out["startEpisode"]:
            m = re.search(r'data-episode=["\'](\d+)["\']', text)
            out["startEpisode"] = m.group(1) if m else ""
        pm = re.search(r'var\s+pt\s*=\s*"([^"]+)"\s*,\s*pk\s*=\s*"([^"]+)"', text) \
            or re.search(r'window\.__pt\s*=\s*"([^"]+)"[\s\S]{0,80}?window\.__pk\s*=\s*"([^"]+)"', text)
        if pm:
            out["pt"], out["pk"] = pm.group(1), pm.group(2)
        else:
            m = re.search(r'\bpt\s*=\s*"([0-9a-f]{16,})"', text)
            out["pt"] = m.group(1) if m else ""
            m = re.search(r'\bpk\s*=\s*"([0-9a-f]{16,})"', text)
            out["pk"] = m.group(1) if m else ""
        out["buttons"] = self._buttons(text, embed=True) or self._buttons(text)
        return out

    def detailContent(self, ids):
        if not isinstance(ids, (list, tuple)):
            ids = [ids]
        videos = []
        for raw_id in ids:
            rid = str(raw_id or "")
            if rid == "playdiag":
                videos.append(self._playdiag_detail())
                continue
            if rid == "diag":
                videos.append({"vod_id": "diag",
                               "vod_name": self._last_diag["name"] or "诊断: 无信息",
                               "vod_pic": "",
                               "vod_content": self._last_diag["content"] or "（先刷新首页或分类后再点开）",
                               "vod_play_from": "", "vod_play_url": ""})
                continue
            path = urllib.parse.urlsplit(rid).path if rid.startswith("http") else rid
            if not path.startswith("/"):
                path = "/" + path
            slug = path.lstrip("/")
            status, body = self._fetch_page(self.host + path)
            tm = re.search(r"<title[^>]*>([^<]*)</title>", body or "", re.I)
            title = _clean(tm.group(1)) if tm else path
            dm = re.search(r'<meta[^>]+name=["\']description["\'][^>]*>', body or "", re.I)
            desc = _attr(dm.group(0), "content") if dm else ""
            pic = ""
            for m in re.finditer(r"<img\b[^>]*>", body or "", re.I):
                src = _attr(m.group(0), "data-src") or _attr(m.group(0), "src")
                if src and "default-cover" not in src and re.search(r"poster|cover|thumb", m.group(0), re.I):
                    pic = src
                    break
            if not pic:
                om = re.search(r'<meta[^>]+property=["\']og:image["\'][^>]*>', body or "", re.I)
                pic = _attr(om.group(0), "content") if om else ""
            info = {}
            for m in re.finditer(r'class="[^"]*\bdescription\b[^"]*"[^>]*>(.*?)</div>',
                                 body or "", re.S | re.I):
                text = _clean(m.group(1))
                mm = re.match(r"^([^:]{2,20}):\s*(.*)$", text)
                if mm:
                    info[mm.group(1).strip().lower()] = mm.group(2).strip()
            ym = re.search(r"release date\s+\w+\.?\s+\d{1,2},\s*(\d{4})", desc, re.I) \
                or re.search(r"\b(20\d{2})\b", desc)
            # 服务器按钮：详情页 + /e/ 页按 episodeId 合并
            ep_map = {}

            def add_btn(b):
                cur = ep_map.get(b["epId"])
                if not cur:
                    ep_map[b["epId"]] = dict(b)
                elif not cur["name"] and b["name"]:
                    cur["name"] = b["name"]

            for b in self._buttons(body):
                add_btn(b)
            e_status, e_body = self._fetch_page(self.host + "/e/" + slug)
            e_info = self._parse_embed_page(e_body)
            for b in e_info["buttons"]:
                add_btn(b)
            playlist = {}
            for ep_id, v in ep_map.items():
                playlist.setdefault(v["name"] or "SexTB", []).append(
                    "正片$%s:%s:%s" % (v["filmId"], ep_id, slug))
            if not playlist:
                inline = _extract_stream_url(body)
                if inline:
                    playlist["直连"] = ["播放$direct:" + inline]
            trailer_m = re.search(r'id=["\']trailer["\'][\s\S]{0,600}?<(?:source|video)\b[^>]*src=["\']([^"\']+)["\']',
                                  body or "", re.I)
            if trailer_m:
                playlist["预告片"] = ["预告$trailer:" + _html.unescape(trailer_m.group(1))]
            if not playlist:
                playlist["网页播放"] = ["播放$page:" + slug]
            # F4 线排首位，其余保持站方顺序
            play_from = sorted(playlist.keys(),
                               key=lambda n: 0 if n.upper().startswith("F4") else 1)
            diag = ("[诊断] 票:%s 详情:%s /e/:%s pt/pk:%s 服务器:%d条"
                    % ("有" if self._ticketed else "无", status or "ERR",
                       e_status or "ERR",
                       "有" if e_info["pt"] and e_info["pk"] else "无",
                       len(ep_map)))
            videos.append({
                "vod_id": path,
                "vod_name": title,
                "vod_pic": self._abs(pic),
                "type_name": info.get("genre(s)") or info.get("genres") or info.get("genre") or "",
                "vod_year": ym.group(1) if ym else "",
                "vod_area": "",
                "vod_remarks": info.get("runtimes") or "",
                "vod_actor": info.get("cast(s)") or info.get("cast") or info.get("actress") or "",
                "vod_director": info.get("director") or "",
                "vod_content": diag + ("\n" + desc if desc else ""),
                "vod_play_from": "$$$".join(play_from),
                "vod_play_url": "$$$".join("#".join(playlist[f]) for f in play_from),
            })
        return {"list": videos}

    def _playdiag_detail(self):
        status, body, items = self._fetch_list(self.host + "/")
        tm = re.search(r"<title[^>]*>([^<]*)</title>", body or "", re.I)
        lines = [
            "[SexTB 播放诊断]",
            "站点: " + self.host,
            "票: %s" % ("有（ext cookie）" if self._ticketed else "无（未填 ext cookie，403 属正常）"),
            "UA: %s" % ("Alook/自定义" if self._ticketed else "桌面 Chrome 128"),
            "首页: HTTP %s · 标题: %s · 解析条目: %d" % (
                status or "ERR", _clean(tm.group(1)) if tm else "(无)", len(items)),
            "F4 Worker: " + self.f4worker,
            "提醒: 电视须 ClashMeta 全局模式；票绑 IP/UA 约活 30 分钟，过期重导。",
        ]
        return {"vod_id": "playdiag", "vod_name": PLAYDIAG_ITEM["vod_name"],
                "vod_pic": "", "vod_content": "\n".join(lines),
                "vod_play_from": "", "vod_play_url": ""}

    # ---------- 播放 ----------
    @staticmethod
    def _xor_decrypt(enc, pk):
        if not enc or not pk:
            return ""
        try:
            raw = base64.b64decode(str(enc))
        except Exception:
            return ""
        return bytes(b ^ ord(pk[i % len(pk)]) for i, b in enumerate(raw)).decode(
            "utf-8", "replace")

    def _probe_m3u8(self, url, headers):
        status, body, _ = self._fetch(url, extra_headers=headers, profile="desktop128")
        return status == 200 and (body or "").lstrip().startswith("#EXTM3U")

    @staticmethod
    def _desktop_headers(referer):
        h = {"User-Agent": DESKTOP_UA120, "Referer": referer or ""}
        parts = urllib.parse.urlsplit(referer or "")
        if parts.netloc:
            h["Origin"] = "%s://%s" % (parts.scheme or "https", parts.netloc)
        return h

    # Dean Edwards 解包（SW/FL 打包脚本）
    @staticmethod
    def _packer_encode(c, a):
        prefix = Spider._packer_encode(c // a, a) if c >= a else ""
        r = c % a
        return prefix + (chr(r + 29) if r > 35 else "0123456789abcdefghijklmnopqrstuvwxyz"[r])

    @classmethod
    def _unpack_packed(cls, page_html):
        texts = []
        rx = re.compile(
            r"eval\(function\(p,a,c,k,e,d\)\{[\s\S]*?\}\('((?:[^'\\]|\\.)*)',\s*(\d+),\s*(\d+),\s*'((?:[^'\\]|\\.)*)'\.split\('\|'\)")
        for m in rx.finditer(page_html or ""):
            try:
                payload = cls._js_unescape(m.group(1))
                radix, count = int(m.group(2)), int(m.group(3))
                keywords = cls._js_unescape(m.group(4)).split("|")
                for c in range(count - 1, -1, -1):
                    if c < len(keywords) and keywords[c]:
                        token = cls._packer_encode(c, radix)
                        payload = re.sub(r"\b%s\b" % re.escape(token),
                                         lambda _m, kw=keywords[c]: kw, payload)
                texts.append(payload)
            except Exception:
                pass
        return texts

    @staticmethod
    def _js_unescape(s):
        def repl(m):
            g = m.group(1)
            if g[0] in "xu":
                try:
                    return chr(int(g[1:], 16))
                except Exception:
                    return g
            return {"n": "\n", "r": "\r", "t": "\t", "b": "\b", "f": "\f",
                    "v": "\v", "0": "\0"}.get(g, g)
        return re.sub(r"\\(x[0-9a-fA-F]{2}|u[0-9a-fA-F]{4}|.)", repl, str(s or ""))

    def _packed_links(self, page_html):
        for text in self._unpack_packed(page_html):
            lm = re.search(r"var\s+links\s*=\s*\{([^}]*)\}", text)
            if not lm:
                continue
            pairs = dict(re.findall(r"[\"'](hls\d)[\"']\s*:\s*[\"']([^\"']+)[\"']", lm.group(1)))
            out = [pairs[k] for k in ("hls4", "hls3", "hls2") if pairs.get(k)]
            if out:
                return out
        return []

    def _resolve_pass_md5(self, body, page_url):
        pm = re.search(r"(/pass_md5/[^\s'\"<>]+)", body or "")
        if not pm:
            return ""
        token = ""
        fm = re.search(r"function\s+makePlay\s*\([^)]*\)\s*\{([\s\S]{0,900}?)\}", body or "")
        if fm:
            tm = re.search(r"\?token=([^\"&\s]+)&expiry=", fm.group(1))
            if tm:
                token = tm.group(1)
        if not token:
            segs = [s for s in pm.group(1).split("/") if s]
            token = segs[-1] if segs else ""
        parts = urllib.parse.urlsplit(page_url or "")
        if not token or not parts.netloc:
            return ""
        origin = "%s://%s" % (parts.scheme or "https", parts.netloc)
        _, data, _ = self._fetch(origin + pm.group(1), referer=page_url, profile="desktop128")
        data = (data or "").strip()
        if not data or data == "RELOAD" or not re.match(r"https?://", data, re.I):
            return ""
        rand = "".join(random.choice(string.ascii_letters + string.digits) for _ in range(10))
        return "%s%s?token=%s&expiry=%d" % (data, rand, token, int(time.time() * 1000))

    def _resolve_iframe(self, iframe_url, referer, detail_url, depth=0):
        """跟进 iframe 嵌入页。返回 (stream, header, stage)；stream 空表示没拿到。"""
        hostname = urllib.parse.urlsplit(iframe_url or "").netloc.lower()
        # F4 家族：自有 Worker 代理优先（u 传跳转前原始地址）
        if any(hostname == d or hostname.endswith("." + d) for d in F4_FAMILY_HOSTS):
            worker_url = "%s/f4?u=%s&r=%s" % (
                self.f4worker,
                urllib.parse.quote(iframe_url, safe=""),
                urllib.parse.quote(detail_url or referer or "", safe=""))
            if self._probe_m3u8(worker_url, {"User-Agent": UA_DESKTOP128}):
                return worker_url, {"User-Agent": UA_DESKTOP128}, "ok-worker"
            # 探针不过也先记下，data-api/通用都失败时仍回 Worker（电视全局模式下可能通）
            fallback = (worker_url, {"User-Agent": UA_DESKTOP128}, "worker-unprobed")
        else:
            fallback = ("", {}, "")
        status, body, final_url = self._fetch(iframe_url, referer=referer, profile="desktop128")
        if not body or _is_cf_challenge(body):
            return fallback
        # F4 data-api 二段提取
        dm = re.search(r'data-api=["\']([^"\']+)["\']', body)
        if dm:
            api_url = urllib.parse.urljoin(final_url, _html.unescape(dm.group(1)))
            if "?" not in api_url:
                api_url += "?ab=0&sb=1"
            _, api_body, _ = self._fetch(api_url, referer=final_url, profile="desktop128")
            try:
                j = json.loads(api_body or "{}")
            except Exception:
                j = {}
            cand = str(j.get("src") or j.get("url") or "")
            if cand and self._probe_m3u8(cand, {"User-Agent": self.ua or UA_IOS,
                                                 "Referer": final_url}):
                return cand, {"User-Agent": self.ua or UA_IOS, "Referer": final_url}, "ok-f4api"
        # SW/FL 打包脚本 links
        for cand in self._packed_links(body):
            if self._probe_m3u8(cand, self._desktop_headers(final_url)):
                return cand, self._desktop_headers(final_url), "ok-unpack"
        # DD pass_md5
        if "/pass_md5/" in body:
            dd = self._resolve_pass_md5(body, final_url)
            if dd:
                return dd, self._desktop_headers(final_url), "ok-passmd5"
        # 空壳页：只有一个 .js script，抓脚本找跳转地址（无 JS 沙箱，靠正则）
        if depth == 0 and len(body) <= 2500 and not _extract_stream_url(body):
            srcs = re.findall(r"<script[^>]+src=[\"']([^\"']+)[\"']", body, re.I)
            js_srcs = [s for s in srcs if re.search(r"\.js(\?|#|$)", s, re.I)]
            if len(js_srcs) == 1:
                script_url = urllib.parse.urljoin(final_url, js_srcs[0])
                _, code, _ = self._fetch(script_url, referer=final_url, profile="desktop128")
                tm = re.search(r"https?://[^\s\"'<>\\]+/(?:e|v)/[A-Za-z0-9_-]+[^\s\"'<>\\]*", code or "")
                if tm and tm.group(0) != iframe_url:
                    got = self._resolve_iframe(tm.group(0), final_url, detail_url, depth=1)
                    if got[0]:
                        return got
        stream = _extract_stream_url(body)
        if stream:
            return stream, {"User-Agent": self.ua or UA_IOS, "Referer": final_url}, "ok-iframe"
        if depth == 0:
            im = re.search(r"<iframe[^>]+src=[\"']([^\"']+)[\"']", body, re.I)
            if im:
                nested = urllib.parse.urljoin(final_url, _html.unescape(im.group(1)))
                if nested != iframe_url:
                    got = self._resolve_iframe(nested, final_url, detail_url, depth=1)
                    if got[0]:
                        return got
        return fallback

    def _ajax(self, form, referer):
        """POST /ajax/player；403/挑战时换另一个域名重试一次。返回 (status, dict|None)。"""
        origin = self.host
        for attempt in range(2):
            status, body, _ = self._fetch(
                origin + "/ajax/player", referer=referer, data=form,
                extra_headers={"Origin": origin})
            item = None
            try:
                item = json.loads(body or "")
            except Exception:
                item = None
            if isinstance(item, dict):
                return status, item
            if attempt == 0 and (status in (0, 403) or _is_cf_challenge(body)):
                alt = self._alt_url(origin + "/")
                if alt:
                    origin = alt.rstrip("/")
                    referer = self._alt_url(referer) or referer
                    continue
            return status, None
        return 0, None

    def _play_via_token(self, slug, ep_id):
        """令牌流程。返回 (stream, header) 或 ('', {})。"""
        e_url = self.host + "/e/" + slug
        detail_url = self.host + "/" + slug
        _, e_body = self._fetch_page(e_url)
        info = self._parse_embed_page(e_body)
        if not info["pt"] or not info["pk"] or not info["filmId"]:
            return "", {}
        if not ep_id:
            ep_id = info["startEpisode"] if info["startEpisode"] not in ("", "0") else \
                (info["buttons"][0]["epId"] if info["buttons"] else "")
        if not ep_id:
            return "", {}
        _, item = self._ajax(
            {"episode": ep_id, "filmId": info["filmId"], "pt": info["pt"], "ts": ""},
            e_url)
        if not item or item.get("code") == "E_HUMAN" or item.get("error"):
            return "", {}
        player_html = self._xor_decrypt(item.get("player_enc") or "", info["pk"])
        if not player_html:
            # 旧形回包 player 字段
            player_html = str(item.get("player") or "")
        if not player_html:
            return "", {}
        stream = _extract_stream_url(player_html)
        if stream:
            return stream, {"User-Agent": self.ua or UA_IOS, "Referer": e_url}
        im = re.search(r"<iframe[^>]+src=[\"']([^\"']+)[\"']", player_html, re.I)
        if im:
            iframe_url = self._abs(_html.unescape(im.group(1)))
            stream, header, _stage = self._resolve_iframe(iframe_url, e_url, detail_url)
            if stream:
                return stream, header
        return "", {}

    def _play_old_ajax(self, slug, film_id, ep_id):
        """旧流程（无 pt）：POST {episode, filmId}，Referer 用详情页。"""
        if not film_id or not ep_id:
            return "", {}
        detail_url = self.host + "/" + slug
        _, item = self._ajax({"episode": ep_id, "filmId": film_id}, detail_url)
        if not item:
            return "", {}
        player_html = str(item.get("player") or "")
        if not player_html:
            return "", {}
        stream = _extract_stream_url(player_html)
        if stream:
            return stream, {"User-Agent": self.ua or UA_IOS, "Referer": detail_url}
        im = re.search(r"<iframe[^>]+src=[\"']([^\"']+)[\"']", player_html, re.I)
        if im:
            iframe_url = self._abs(_html.unescape(im.group(1)))
            stream, header, _stage = self._resolve_iframe(
                iframe_url, detail_url, detail_url)
            if stream:
                return stream, header
        return "", {}

    def playerContent(self, flag, id, vipFlags=None):
        pid = str(id or "")
        header = {"User-Agent": self.ua or UA_IOS, "Referer": self.host + "/"}
        if pid.startswith(("direct:", "trailer:")):
            return {"parse": 0, "jx": 0, "url": pid.split(":", 1)[1], "header": header}
        slug, film_id, ep_id = "", "", ""
        if pid.startswith("page:"):
            slug = pid.split(":", 1)[1]
        else:
            parts = pid.split(":", 2)
            if len(parts) == 3:
                film_id, ep_id, slug = parts
        if slug:
            stream, play_header = self._play_via_token(slug, ep_id or None)
            if not stream:
                stream, play_header = self._play_old_ajax(slug, film_id, ep_id)
            if stream:
                return {"parse": 0, "jx": 0, "url": stream,
                        "header": play_header or header}
            # 兜底嗅探 /e/ 页（带票头，播放器嗅探可能抓到正片）
            e_url = self.host + "/e/" + slug
            sniff_header = dict(header)
            jar = self._jar.get("sextb", {})
            if jar:
                sniff_header["Cookie"] = "; ".join("%s=%s" % kv for kv in jar.items())
            return {"parse": 1, "jx": 1, "url": e_url, "header": sniff_header}
        if re.search(r"\.(m3u8|mp4)($|\?)", pid, re.I):
            return {"parse": 0, "jx": 0, "url": pid, "header": header}
        return {"parse": 1, "jx": 1, "url": pid, "header": header}

    def localProxy(self, param):
        return [200, "text/plain", ""]

    def isVideoFormat(self, url):
        return bool(re.search(r"\.(m3u8|mp4|mkv|avi|mov|ts|webm|flv)($|\?)",
                              str(url or ""), re.I))

    def manualVideoCheck(self):
        return False
