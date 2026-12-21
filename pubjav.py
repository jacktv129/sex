#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
pubjav.com Python Spider（TVBox / CatVod 格式）
2026-12-17 11:45 首次编写；12:00 修搜索；12:05 播放仍是短片再修；12:12 截图实证详情只有 PubJAV 兜底线+预告线被默认选中；12:28 jack 说短片看着像广告：取流加广告域名/关键词过滤，ajax 全失败时
  不再回退详情页嗅探（嗅到的就是广告/预告），改回 /v/ 播放页。
  12:27 三种画像 ajax 仍短（疑全 403）：加跨站兜底——pubjav ajax 拿不到时
  去 javct.net / javplayer.org 同番号页取同名服务器线（sextb 跨站同款候选页），
  那边 ajax 若不拦就能播全片。12:22 诊断请求太密把详情 GET 也打到被拦（filmId/服务器全无）：详情诊断撤掉、
  详情页缓存+桌面 UA 重试，请求量降下来。12:19 诊断实证 ajax=403 len=0（GET 列表/详情正常，POST /ajax/player 被拦，
  回退嗅探才播到预告）：ajax 改桌面 Chrome 全套头（Sec-Fetch/Sec-CH-UA，
  sextb 跨站同款）+ iPhone 头 + GET 形式逐个试，诊断行报每次状态。12:17 服务器已解析
  （F4/SW/DD/ST，VIP 负 ep）但播出来多是短片，加播放诊断进简介：详情加载时
  实走前两条线的 ajax+嵌入页，每步状态/主机/流类型写进诊断行；VIP 线过滤。
  服务器按钮解析放宽（任意标签的 data-episode/data-id+data-source），
  详情页没按钮时再抓 /v/ 与 /e/ 播放页找按钮和令牌；预告线直接删掉防误点；
  诊断行移到简介最前面。
  播放时现抓详情页拿 pt/pk 令牌 + 会话 cookie 罐（浏览器有、旧版没有），
  ajax 带 pt 并解密 player_enc；iframe 嵌入页自己解包取正片直链
  （SW 打包脚本 hls4/3/2、DD pass_md5、空壳跳转、data-api、嵌套 iframe），
  不再把嵌入页丢给播放器嗅探（嗅探先抓到的常是预告/广告短片）；
  一条线只回预告时自动换其它服务器线再试。
  服务器列表首个按钮的 episode 在 data-id 里（不是 data-episode，存档实页
  同构，sextb 跨站逻辑同此），之前误传 episode=0；取流改为 m3u8 > iframe
  嵌入（正片服务器）> mp4，并排除 sample/trailer 预告直链，避免预告抢播。
  搜索加通用卡片解析、番号直达详情页、演员页三条兜底。

站点结构（2026-10-10 首页存档 + genre 页存档 + theme.script.min.js 实证；
本机服务器 IP 直连 pubjav.com 被 Cloudflare 403 "Your request was blocked"，
列表/分类解析已用存档页面离线验证，详情/播放待手机网络实测）：
  首页/列表卡片：div.ml-item > a.ml-mask[href=/play/{slug}]
                 span.mli-code 番号、span.mli-runtimes 时长(分钟)、
                 img[data-original] 封面、h2 标题、a.mli-trailer 预告
  最新：/movies?pg={n}；/movies?genre=censored|uncensored|amateur&pg={n}
  分类：/genre/{slug}/pg-{n}（第 1 页 /genre/{slug}）
        /studio/{slug}、/actor/{slug}、/director/{slug}、/label/{slug} 同理
  搜索：/search/{关键词}（theme JS: window.location.href = '/search/'+kw）
  详情：/play/{slug}，页内 filmId 变量 + li.switch-source 服务器列表
        （data-episode / data-source）
  播放：POST /ajax/player {episode, filmId} -> JSON {"player": "<html>"}
        html 里取 m3u8/mp4 直链（parse:0），只有 iframe 时走嗅探（parse:1），
        都拿不到时退回详情页 / /v/{slug} 网页嗅探。

extend 可传 JSON：{"host": "https://pubjav.com",
                   "cookie": "cf_clearance=...",
                   "ua": "与取票浏览器一致的 UA"}
手机上若列表为空（Cloudflare 挡非浏览器请求），用 Alook 打开 pubjav.com
过验证后导出 cookie，把 cf_clearance 按上面格式填进 extend 再试，
UA 必须和 Alook 里的一致。票绑 IP、寿命短，过期要重导。
"""

import html as _html
import json
import re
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


SITE = "https://pubjav.com"
DEFAULT_UA = ("Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) "
              "AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.0 "
              "Mobile/15E148 Safari/604.1")
REQ_TIMEOUT = 15
PAGE_SIZE = 24

# 分类：(type_id, 显示名)。type_id 以 genre/ studio/ 开头时拼 /{tid}/pg-{n}，
# movies 开头时拼 /movies?...&pg={n}。
CATEGORIES = [
    ("movies", "最新更新"),
    ("movies:censored", "Censored 有码"),
    ("movies:uncensored", "Uncensored 无码"),
    ("movies:amateur", "Amateur 素人"),
    ("genre/reducing-mosaic", "Reducing Mosaic 破解"),
    ("genre/uncensored-leaked", "Uncensored Leaked 无码流出"),
    ("genre/featured-actress", "Featured Actress"),
    ("genre/married-woman", "Married Woman 人妻"),
    ("genre/mature-woman", "Mature Woman 熟女"),
    ("genre/beautiful-girl", "Beautiful Girl 美少女"),
    ("genre/slender", "Slender 苗条"),
    ("genre/big-tits", "Big Tits 巨乳"),
    ("genre/creampie", "Creampie 中出"),
    ("genre/blowjob", "Blowjob"),
    ("genre/cosplay", "Cosplay"),
    ("genre/pov", "POV"),
    ("genre/school-girls", "School Girls"),
    ("genre/handjob", "Handjob"),
    ("genre/masturbation", "Masturbation"),
    ("genre/threesome--foursome", "Threesome / Foursome"),
    ("genre/squirting", "Squirting 潮吹"),
    ("genre/cuckold", "Cuckold NTR"),
    ("genre/digital-mosaic", "Digital Mosaic"),
    ("genre/drama", "Drama 剧情"),
    ("genre/documentary", "Documentary 纪录"),
    ("genre/anal", "Anal"),
    ("genre/av-idol", "AV Idol"),
    ("genre/amateur", "Amateur (Genre)"),
    ("genre/uncensored", "Uncensored (Genre)"),
    ("studio/fc2ppv", "FC2PPV"),
    ("studio/madonna", "MADONNA"),
    ("studio/moodyz", "MOODYZ"),
    ("studio/s1-no-1-style", "S1 NO.1 STYLE"),
    ("studio/sod-create", "SOD Create"),
    ("studio/prestige", "Prestige"),
    ("studio/idea-pocket", "Idea Pocket"),
    ("studio/attackers", "Attackers"),
    ("__diag__", "站点诊断"),
]


def _clean(text):
    text = re.sub(r"<[^>]+>", " ", str(text or ""))
    return _html.unescape(re.sub(r"\s+", " ", text)).strip()


def _attr(tag, name):
    m = re.search(r'%s\s*=\s*["\']([^"\']*)["\']' % re.escape(name), tag or "", re.I)
    return _html.unescape(m.group(1)).strip() if m else ""


class Spider(_Base):
    host = SITE
    cookie = ""
    ua = DEFAULT_UA
    _last_status = ""
    _jar = {}  # host -> {name: value}，会话 cookie 罐（详情页下发、ajax 要带）
    _detail_cache = {}  # slug -> (status, page)，少打请求免得被限流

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
        host = str(options.get("host") or "").strip()
        self.host = host.rstrip("/") if host.startswith("http") else SITE
        self.cookie = re.sub(r"[\r\n]+", "; ", str(options.get("cookie") or "")).strip()
        self.ua = str(options.get("ua") or "").strip() or DEFAULT_UA

    # ---------- 底层请求 ----------
    def _headers(self, referer=None, ajax=False, url=None, ua=None):
        headers = {
            "User-Agent": ua or self.ua,
            "Referer": referer or (self.host + "/"),
            "Accept": "text/html,application/xhtml+xml,application/json,*/*",
            "Accept-Language": "en-US,en;q=0.9,ja;q=0.8",
        }
        jar = {}
        host_name = urllib.parse.urlsplit(url or self.host).netloc.lower()
        jar.update(self._jar.get(host_name, {}))
        # extend 里的票只发给本站，不外泄到嵌入页域名
        if self.cookie and host_name == urllib.parse.urlsplit(self.host).netloc.lower():
            for pair in self.cookie.split(";"):
                if "=" in pair:
                    k, v = pair.split("=", 1)
                    jar[k.strip()] = v.strip()
        if jar:
            headers["Cookie"] = "; ".join("%s=%s" % kv for kv in jar.items())
        if ajax:
            headers["X-Requested-With"] = "XMLHttpRequest"
            headers["Origin"] = "%s://%s" % (
                urllib.parse.urlsplit(self.host).scheme or "https",
                urllib.parse.urlsplit(self.host).netloc)
        return headers

    def _store_cookies(self, url, set_cookie_values):
        host_name = urllib.parse.urlsplit(url or "").netloc.lower()
        if not host_name:
            return
        jar = self._jar.setdefault(host_name, {})
        for raw in set_cookie_values or []:
            first = str(raw or "").split(";", 1)[0].strip()
            if "=" in first:
                k, v = first.split("=", 1)
                if k.strip():
                    jar[k.strip()] = v.strip()

    def _fetch(self, url, referer=None, data=None, ua=None, extra_headers=None, timeout=None):
        """GET（data 非空时 POST 表单）。返回 (status, text)，顺带收 Set-Cookie 进罐。"""
        headers = self._headers(referer, ajax=data is not None, url=url, ua=ua)
        if extra_headers:
            headers.update(extra_headers)
        try:
            if HAS_REQUESTS:
                if data is not None:
                    r = _req.post(url, data=data, headers=headers, timeout=timeout or REQ_TIMEOUT)
                else:
                    r = _req.get(url, headers=headers, timeout=timeout or REQ_TIMEOUT)
                self._last_status = "%s %s" % (r.status_code, url)
                try:
                    self._store_cookies(url, ["%s=%s" % kv for kv in r.cookies.items()])
                except Exception:
                    pass
                return r.status_code, r.text or ""
            import urllib.request
            body = urllib.parse.urlencode(data).encode() if data is not None else None
            req = urllib.request.Request(url, data=body, headers=headers)
            with urllib.request.urlopen(req, timeout=timeout or REQ_TIMEOUT) as resp:
                self._last_status = "%s %s" % (resp.status, url)
                try:
                    self._store_cookies(url, resp.headers.get_all("Set-Cookie") or [])
                except Exception:
                    pass
                return resp.status, resp.read().decode("utf-8", "replace")
        except Exception as e:  # noqa: BLE001 - 状态记下来给诊断分类看
            status = getattr(getattr(e, "response", None), "status_code", 0) or getattr(e, "code", 0)
            self._last_status = "%s %s (%s)" % (status or "ERR", url, type(e).__name__)
            return status, ""

    def _abs(self, url):
        url = str(url or "").strip()
        if not url:
            return ""
        if url.startswith("//"):
            return "https:" + url
        return urllib.parse.urljoin(self.host + "/", url)

    # ---------- 列表解析（存档首页/genre 页实证的 ml-item 卡片） ----------
    def _parse_list(self, page_html):
        vods = []
        seen = set()
        # 以 ml-item 切块；首页有 Featured/Most Viewed 等多个 tab，靠 slug 去重
        blocks = re.split(r'<div[^>]+class="[^"]*\bml-item\b[^"]*"[^>]*>', page_html or "")
        for block in blocks[1:]:
            m = re.search(r'<a[^>]+href=["\'](?:https?://[^"\']*?)?/play/([^"\'/?#]+)["\'][^>]*>',
                          block, re.I)
            if not m:
                continue
            slug = urllib.parse.unquote(m.group(1)).strip("/")
            if not slug or slug in seen:
                continue
            seen.add(slug)
            title = _attr(m.group(0), "title")
            h2 = re.search(r"<h2[^>]*>(.*?)</h2>", block, re.S | re.I)
            if h2 and _clean(h2.group(1)):
                title = _clean(h2.group(1))
            code_m = re.search(r'class="[^"]*\bmli-code\b[^"]*"[^>]*>([^<]+)<', block, re.I)
            code = _clean(code_m.group(1)) if code_m else slug.upper()
            run_m = re.search(r'class="[^"]*\bmli-runtimes\b[^"]*"[^>]*>([^<]+)<', block, re.I)
            runtime = _clean(run_m.group(1)) if run_m else ""
            pic = ""
            img_m = re.search(r"<img[^>]+>", block, re.I)
            if img_m:
                pic = _attr(img_m.group(0), "data-original") or _attr(img_m.group(0), "src")
                if "default-cover" in pic:
                    pic = _attr(img_m.group(0), "data-original")
            name = title or code
            if code and code.lower() not in name.lower():
                name = "[%s] %s" % (code, name)
            remarks = code
            if runtime:
                remarks = ("%s %s分钟" % (code, runtime)).strip()
            vods.append({
                "vod_id": slug,
                "vod_name": name,
                "vod_pic": self._abs(pic),
                "vod_remarks": remarks,
            })
        if vods:
            return vods
        # 通用兜底：搜索页等若不是 ml-item 卡片，抓所有 /play/{slug} 链接，
        # 用链接 title/文本和附近 img 拼条目（同 slug 去重，跳过导航类短文本）
        for m in re.finditer(
                r'(<a[^>]+href=["\'](?:https?://[^"\']*?)?/play/([^"\'/?#]+)["\'][^>]*>)(.*?)</a>',
                page_html or "", re.S | re.I):
            slug = urllib.parse.unquote(m.group(2)).strip("/")
            if not slug or slug in seen:
                continue
            title = _attr(m.group(1), "title") or _clean(m.group(3))
            if len(title) < 4:
                continue
            seen.add(slug)
            window = (page_html or "")[m.start():m.start() + 1200]
            img_m = re.search(r"<img[^>]+>", window, re.I)
            pic = ""
            if img_m:
                pic = _attr(img_m.group(0), "data-original") or _attr(img_m.group(0), "src")
            code = slug.upper()
            name = title if code.lower() in title.lower() else "[%s] %s" % (code, title)
            vods.append({
                "vod_id": slug,
                "vod_name": name,
                "vod_pic": self._abs(pic),
                "vod_remarks": code,
            })
        return vods

    def _list_url(self, tid, pg):
        pg = max(1, int(pg or 1))
        tid = str(tid or "movies")
        if tid == "movies":
            return "%s/movies?pg=%d" % (self.host, pg) if pg > 1 else self.host + "/movies"
        if tid.startswith("movies:"):
            genre = tid.split(":", 1)[1]
            return "%s/movies?genre=%s&pg=%d" % (self.host, urllib.parse.quote(genre), pg)
        # genre/{slug}、studio/{slug}、actor/{slug} 等：/pg-{n} 分页（genre 页实证）
        base = "%s/%s" % (self.host, tid.strip("/"))
        return base if pg == 1 else "%s/pg-%d" % (base, pg)

    # ---------- 首页 / 分类 ----------
    def homeContent(self, filter=False):
        return {
            "class": [{"type_id": tid, "type_name": name} for tid, name in CATEGORIES],
            "filters": {},
        }

    def homeVideoContent(self):
        _, page = self._fetch(self.host + "/movies")
        return {"list": self._parse_list(page)}

    def categoryContent(self, tid, pg, filter=False, extend=None):
        pg = max(1, int(pg or 1))
        if str(tid) == "__diag__":
            status, page = self._fetch(self.host + "/movies")
            count = len(self._parse_list(page))
            return {
                "list": [{
                    "vod_id": "__diag__",
                    "vod_name": "诊断：%s，列表解析到 %d 条" % (self._last_status, count),
                    "vod_pic": "",
                    "vod_remarks": "点开看说明",
                }],
                "page": 1, "pagecount": 1, "limit": PAGE_SIZE, "total": 1,
            }
        _, page = self._fetch(self._list_url(tid, pg))
        vods = self._parse_list(page)
        return {
            "list": vods,
            "page": pg,
            "pagecount": 9999,
            "limit": PAGE_SIZE,
            "total": 999999,
        }

    # ---------- 搜索 ----------
    def _code_slugs(self, kw):
        """番号 -> 可能的详情 slug 变体（pred-899 / pred-899-rm / fc2ppv-123）。"""
        raw = str(kw or "").strip().lower().replace(" ", "")
        slugs = []
        m = re.fullmatch(r"([a-z]{2,})-?(\d{2,})(?:-rm)?", raw)
        if m:
            base = "%s-%s" % (m.group(1), m.group(2))
            slugs += [base, base + "-rm"]
            if m.group(1) in ("fc2", "fc2ppv"):
                slugs.insert(0, "fc2ppv-%s" % m.group(2))
        elif re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)+", raw):
            slugs += [raw, raw + "-rm"]
        return list(dict.fromkeys(slugs))

    def _parse_live_search(self, body):
        """解析实时搜索下拉的 JSON（结构未知，递归找带 slug/code 的条目）。"""
        try:
            data = json.loads(body)
        except Exception:
            return []
        vods, seen = [], set()

        def walk(node):
            if isinstance(node, dict):
                slug = ""
                for field in ("url", "link", "href", "slug"):
                    val = str(node.get(field) or "")
                    m = re.search(r"/play/([^/?#]+)", val)
                    if m:
                        slug = m.group(1)
                        break
                    if field == "slug" and re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)+", val):
                        slug = val
                        break
                if not slug:
                    code = str(node.get("code") or "")
                    if re.fullmatch(r"[A-Za-z]{2,}-?\d{2,}(?:-RM)?", code):
                        slug = code.lower()
                if slug and slug not in seen:
                    title = str(node.get("title") or node.get("name") or slug.upper())
                    pic = str(node.get("pic") or node.get("cover") or node.get("image")
                              or node.get("thumb") or node.get("poster") or "")
                    seen.add(slug)
                    vods.append({
                        "vod_id": slug,
                        "vod_name": title,
                        "vod_pic": self._abs(pic),
                        "vod_remarks": slug.upper(),
                    })
                for val in node.values():
                    walk(val)
            elif isinstance(node, list):
                for item in node:
                    walk(item)

        walk(data)
        return vods

    def searchContent(self, key, quick=False, pg=1):
        pg = max(1, int(pg or 1))
        kw = str(key or "").strip()
        # 演员搜索：fan:/actor: 前缀，或纯英文名（带空格）先走演员页，支持翻页
        actor_kw = ""
        m_actor = re.match(r"^(?:fan|actor)[:：]\s*(.+)$", kw, re.I)
        if m_actor:
            actor_kw = m_actor.group(1).strip()
        elif re.fullmatch(r"[A-Za-z]+(?: [A-Za-z]+)+", kw):
            actor_kw = kw
        if actor_kw:
            actor = re.sub(r"[^a-z0-9]+", "-", actor_kw.lower()).strip("-")
            if actor:
                # 演员页 slug 有正序/倒序两种（mitsuri-nagahama / nagahama-mitsuri）
                parts = actor.split("-")
                slugs = [actor]
                if len(parts) == 2:
                    slugs.append(parts[1] + "-" + parts[0])
                urls = []
                for seg in ("actor", "actress"):
                    for s in slugs:
                        base = "%s/%s/%s" % (self.host, seg, s)
                        urls += [base] if pg == 1 else [base + "/pg-%d" % pg]
                for url in urls:
                    _, page = self._fetch(url, timeout=6)
                    vods = self._parse_list(page)
                    if vods:
                        return {"list": vods, "page": pg, "pagecount": 9999,
                                "limit": PAGE_SIZE, "total": 999999}
                if m_actor:
                    kw = actor_kw
        candidates = [kw]
        if " " in kw:
            candidates += [kw.replace(" ", "-"), kw.lower().replace(" ", "-"),
                           kw.replace(" ", "+")]
            words = kw.split()
            if len(words) == 2:
                candidates += [" ".join(reversed(words)),
                               "-".join(reversed(words)).lower(),
                               words[0], words[1]]
        slugs = self._code_slugs(kw)
        if slugs:
            candidates.append(slugs[0])
        vods = []
        # 1) 站内搜索页 /search/{kw}（theme JS 实证）
        for cand in candidates:
            q = urllib.parse.quote(cand)
            if pg == 1:
                urls = ["%s/search/%s" % (self.host, q)]
            else:
                urls = ["%s/search/%s/pg-%d" % (self.host, q, pg),
                        "%s/search/%s?pg=%d" % (self.host, q, pg)]
            for url in urls:
                _, page = self._fetch(url)
                vods = self._parse_list(page)
                if vods:
                    break
            if vods:
                break
        # 1b) 实时搜索接口（官网搜索框下拉就是它；端点逐个试，JSON 才采信，
        #     避免 404 页里的相关推荐冒充结果）
        if not vods and pg == 1:
            q = urllib.parse.quote(kw)
            for url in ("%s/ajax/search?keyword=%s" % (self.host, q),
                        "%s/ajax/search?q=%s" % (self.host, q),
                        "%s/ajax/live-search?keyword=%s" % (self.host, q),
                        "%s/search/ajax?keyword=%s" % (self.host, q)):
                status, body = self._fetch(url)
                if status != 200 or not body:
                    continue
                vods = self._parse_live_search(body)
                if vods:
                    break
        # 2) 番号直达：逐个试详情 slug，页里有服务器按钮/filmId 才算命中
        if not vods and pg == 1 and slugs:
            for slug in slugs:
                status, page = self._fetch("%s/play/%s" % (self.host, slug))
                if status == 200 and page and ("switch-source" in page or "filmId" in page):
                    title = self._meta(page, "og:title")
                    title = re.sub(r"\s*\|\s*PUBJAV\.COM\s*$", "", title, flags=re.I)
                    vods = [{
                        "vod_id": slug,
                        "vod_name": title or slug.upper(),
                        "vod_pic": self._abs(self._meta(page, "og:image")),
                        "vod_remarks": slug.upper(),
                    }]
                    break
        # 3) 演员名：/actor/{name-slug}
        if not vods and pg == 1:
            actor = re.sub(r"[^a-z0-9]+", "-", kw.lower()).strip("-")
            if actor and "-" in actor:
                _, page = self._fetch("%s/actor/%s" % (self.host, actor))
                vods = self._parse_list(page)
        # 跨站演员搜索兜底：javct/javplayer 搜人名，番号 slug 映射回 pubjav 详情
        if not vods and pg == 1 and actor_kw:
            actor = re.sub(r"[^a-z0-9]+", "-", actor_kw.lower()).strip("-")
            parts = actor.split("-")
            slugs = [actor] + ([parts[1] + "-" + parts[0]] if len(parts) == 2 else [])
            urls = []
            for origin in ("https://javct.net", "https://javplayer.org"):
                for s in slugs:
                    urls += ["%s/actor/%s" % (origin, s),
                             "%s/search/%s" % (origin, s)]
                urls.append("%s/search/%s" % (origin, urllib.parse.quote(actor_kw)))
            seen = set()
            for url in urls:
                _, page = self._fetch(url, timeout=6)
                for slug in re.findall(r'/v/([a-z0-9]+(?:-[a-z0-9]+)+)', page or "", re.I):
                    slug = slug.lower()
                    if slug in seen or slug in ("search", "actor"):
                        continue
                    seen.add(slug)
                    vods.append({
                        "vod_id": slug,
                        "vod_name": slug.upper(),
                        "vod_pic": "",
                        "vod_remarks": slug.upper(),
                    })
                if vods:
                    break
        if not vods and pg == 1:
            vods = [{
                "vod_id": "__diag__",
                "vod_name": "%s 搜索无结果 %s" % (self._last_status, kw),
                "vod_pic": "",
                "vod_remarks": "诊断",
            }]
        return {
            "list": vods,
            "page": pg,
            "pagecount": 9999,
            "limit": PAGE_SIZE,
            "total": 999999,
        }

    # ---------- 详情 ----------
    def _meta(self, page_html, prop):
        m = re.search(r'<meta[^>]+(?:property|name)=["\']%s["\'][^>]+content=["\']([^"\']*)["\']'
                      % re.escape(prop), page_html or "", re.I)
        if not m:
            m = re.search(r'<meta[^>]+content=["\']([^"\']*)["\'][^>]+(?:property|name)=["\']%s["\']'
                          % re.escape(prop), page_html or "", re.I)
        return _html.unescape(m.group(1)).strip() if m else ""

    def _links(self, page_html, segment):
        names = []
        seen = set()
        for href, text in re.findall(
                r'<a[^>]+href=["\'](?:https?://[^"\']*?)?/%s/([^"\'/?#]+)["\'][^>]*>(.*?)</a>'
                % segment, page_html or "", re.S | re.I):
            name = _clean(text)
            if name and href not in seen and len(name) < 60:
                seen.add(href)
                names.append(name)
        return names

    def detailContent(self, ids):
        slug = str(ids[0]) if ids else ""
        if slug == "__diag__":
            return {"list": [{
                "vod_id": "__diag__",
                "vod_name": "PubJAV 站点诊断",
                "vod_pic": "",
                "vod_content": (
                    "最近一次请求：%s。列表为空多半是 Cloudflare 挡了非浏览器请求："
                    "先换 Clash 节点再试；还不行就用 Alook 打开 pubjav.com 过验证，"
                    "导出 cookie 后把 cf_clearance 和 Alook 的 UA 填进本源 extend "
                    "（{\"cookie\":\"cf_clearance=...\",\"ua\":\"...\"}），票绑 IP、约半小时过期。"
                    % self._last_status),
                "vod_play_from": "诊断",
                "vod_play_url": "打开官网$%s/" % self.host,
            }]}
        if not slug:
            return {"list": []}
        detail_url = "%s/play/%s" % (self.host, urllib.parse.quote(slug))
        # 详情只发一次短超时请求：电视端点开不能等太久，取流时再补抓
        detail_status, page = self._detail_cache.get(slug, (0, ""))
        if not page:
            detail_status, page = self._fetch(detail_url, timeout=8)
            if page:
                self._detail_cache[slug] = (detail_status, page)

        title = self._meta(page, "og:title")
        h1 = re.search(r"<h1[^>]*>(.*?)</h1>", page or "", re.S | re.I)
        if h1 and _clean(h1.group(1)):
            title = _clean(h1.group(1))
        title = re.sub(r"\s*\|\s*PUBJAV\.COM\s*$", "", title, flags=re.I) or slug.upper()
        pic = self._meta(page, "og:image")
        content = self._meta(page, "og:description") or self._meta(page, "description")
        actors = self._links(page, "actor")
        genres = list(dict.fromkeys(self._links(page, "genre")))
        studios = self._links(page, "studio")
        directors = self._links(page, "director")

        film_id, servers = self._servers_of(page)
        pt, pk = self._token(page)
        if not servers:
            # 不在详情阶段补抓播放页（慢），先给正片线，取流时再解析服务器
            servers.append(("正片", "0"))

        # VIP 负 ep 是付费线，过滤；预告类排最后
        servers = [s for s in servers
                   if not str(s[1]).startswith("-") and "VIP" not in s[0].upper()]
        servers.sort(key=lambda s: bool(re.search(
            r"trailer|sample|preview|预告", s[0], re.I)))

        play_from, play_url = [], []

        def add_source(name, entries):
            entries = [(n, u) for n, u in entries if u]
            if entries:
                play_from.append(name)
                play_url.append("#".join("%s$%s" % (n, u) for n, u in entries))

        if film_id:
            for label, episode in servers:
                add_source(label, [(label, "ajax:%s:%s:%s" % (film_id, episode, slug))])
        # 网页嗅探兜底（映匣这类嗅探播放器可播）
        add_source("网页嗅探", [("详情页", detail_url),
                                ("播放页", "%s/v/%s" % (self.host, urllib.parse.quote(slug)))])
        vod = {
            "vod_id": slug,
            "vod_name": title,
            "vod_pic": self._abs(pic),
            "vod_actor": ",".join(actors),
            "vod_director": ",".join(directors or studios),
            "vod_remarks": slug.upper(),
            "vod_content": ("[诊断] 详情=%s filmId=%s 服务器: %s；pt/pk: %s\n%s" % (
                detail_status,
                film_id or "无",
                ", ".join("%s(ep=%s)" % s for s in servers) or "无",
                "有" if pt else "无",
                content)).strip(),
            "vod_tag": ",".join(genres),
            "type_name": ",".join(genres),
            "vod_play_from": "$$$".join(play_from),
            "vod_play_url": "$$$".join(play_url),
        }
        return {"list": [vod]}

    # ---------- 播放 ----------
    def _extract_stream(self, player_html):
        """从 /ajax/player 返回的 player html 里取直链或 iframe。"""
        text = _html.unescape(str(player_html or "")).replace("\\/", "/")
        # JWPlayer file: / sources: [{file:"..."}]、video/source src
        urls = re.findall(r'https?://[^\s"\'<>\\]+?\.(?:m3u8|mp4)(?:\?[^\s"\'<>\\]*)?', text, re.I)

        def is_preview(u):
            return bool(re.search(r"sample|trailer|preview|_sm_|/sm_|_sample|ps\.mp4",
                                  u.lower()))

        def is_ad(u):
            return bool(re.search(
                r"doubleclick|googlesyndication|exoclick|trafficjunky|adsterra|"
                r"popads|juicyads|clickadu|hilltopads|propeller|monetag|"
                r"/ads?/|banner|promo|vast|preroll|adserver|adservice",
                u.lower()))

        urls = [u for u in urls if not is_ad(u)]

        # 优先级：正片 m3u8 > iframe 嵌入（SW/DD 等正片服务器）> 正片 mp4。
        # 预告 mp4 常和正片 iframe 同页出现，之前 mp4 抢在 iframe 前面，
        # 播出来就是 1 分钟短片，所以 mp4 降到 iframe 之后且排除预告特征。
        m3u8 = [u for u in urls if ".m3u8" in u.lower() and not is_preview(u)]
        if m3u8:
            return m3u8[0], False
        for iframe in re.finditer(r'<iframe[^>]+src=["\']([^"\']+)["\']', text, re.I):
            src = _html.unescape(iframe.group(1))
            if not is_ad(src):
                return self._abs(src), True
        mp4 = [u for u in urls if ".mp4" in u.lower() and not is_preview(u)]
        if mp4:
            return mp4[0], False
        # atob 混淆兜底
        import base64
        for blob in re.findall(r'atob\(["\']([A-Za-z0-9+/=]{40,})["\']\)', text):
            try:
                decoded = base64.b64decode(blob).decode("utf-8", "ignore")
            except Exception:
                continue
            found = re.findall(r'https?://[^\s"\'<>]+?\.(?:m3u8|mp4)(?:\?[^\s"\'<>]*)?', decoded, re.I)
            if found:
                return found[0], False
        return "", True

    # ---------- 播放令牌 / 嵌入页解包 ----------
    @staticmethod
    def _token(page_html):
        text = page_html or ""
        pt_m = re.search(r'window\.__pt\s*=\s*"([^"]+)"', text)
        pk_m = re.search(r'window\.__pk\s*=\s*"([^"]+)"', text)
        if pt_m and pk_m:
            return pt_m.group(1), pk_m.group(1)
        m = re.search(r'var\s+pt\s*=\s*"([^"]+)"\s*,\s*pk\s*=\s*"([^"]+)"', text)
        if m:
            return m.group(1), m.group(2)
        pt = re.search(r'\bpt\s*=\s*"([^"]{8,})"', text)
        pk = re.search(r'\bpk\s*=\s*"([0-9a-fA-F]{16,})"', text)
        return (pt.group(1) if pt else ""), (pk.group(1) if pk else "")

    @staticmethod
    def _xor_decrypt(enc, pk):
        import base64
        try:
            buf = base64.b64decode(enc)
        except Exception:
            return ""
        if not pk:
            return ""
        return bytes(b ^ ord(pk[i % len(pk)]) for i, b in enumerate(buf)).decode(
            "utf-8", "replace")

    def _servers_of(self, page_html):
        """服务器按钮：li.switch-source 是存档形态，现站可能换标签/类名，
        放宽到任意带 data-episode|data-id 且带 data-source|data-film 的元素。"""
        page = page_html or ""
        film_id = ""
        m = re.search(r"\bfilmId\s*=\s*[\"']?(\d+)", page)
        if m:
            film_id = m.group(1)
        servers, seen = [], set()
        for tag, text in re.findall(
                r'(<(?:li|a|button|div|span)[^>]*\bdata-(?:episode|id)\s*=[^>]*>)(.*?)</(?:li|a|button|div|span)>',
                page, re.S | re.I):
            episode = _attr(tag, "data-episode") or _attr(tag, "data-id")
            source = _attr(tag, "data-source") or _attr(tag, "data-film")
            if not episode or episode == "0" or episode in seen:
                continue
            if not source and "switch-source" not in tag and "server" not in tag.lower():
                continue
            label = (_attr(tag, "data-server") or _attr(tag, "data-name")
                     or _clean(text) or ("服务器%s" % (len(servers) + 1)))
            if source and not film_id:
                film_id = source
            seen.add(episode)
            servers.append((label[:30], episode))
        return film_id, servers

    def _player_pages(self, slug):
        """详情页没服务器按钮时，抓 /v/ 与 /e/ 播放页补按钮+令牌。
        返回 (film_id, servers, pt, pk)。"""
        film_id, servers, pt, pk = "", [], "", ""
        for path in ("/v/", "/e/"):
            _, page = self._fetch(self.host + path + urllib.parse.quote(slug))
            if not page:
                continue
            f, sv = self._servers_of(page)
            film_id = film_id or f
            for item in sv:
                if item[1] not in [s[1] for s in servers]:
                    servers.append(item)
            t, k = self._token(page)
            pt, pk = pt or t, pk or k
            if servers and pt:
                break
        return film_id, servers, pt, pk

    @staticmethod
    def _unpack_packed(html_text):
        """Dean Edwards 打包脚本解包（SW/hglink 的 JWPlayer links 在里面）。"""
        out = []
        for m in re.finditer(
                r"eval\(function\(p,a,c,k,e,d\).*?\}\('(.*?)',(\d+),(\d+),'([^']*)'\.split\('\|'\)",
                html_text or "", re.S):
            payload, radix, count = m.group(1), int(m.group(2)), int(m.group(3))
            keywords = m.group(4).split("|")

            def repl(match):
                word = match.group(0)
                try:
                    idx = int(word, radix)
                except Exception:
                    return word
                return keywords[idx] if idx < len(keywords) and keywords[idx] else word

            try:
                out.append(re.sub(r"\b\w+\b", repl, payload.replace("\\'", "'")))
            except Exception:
                pass
        return out

    def _resolve_embed(self, url, referer, depth=0):
        """自己打开嵌入页取正片直链，返回 (stream_url, referer)；拿不到回 ('', url)。"""
        if depth > 2 or not url:
            return "", url
        desktop = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                   "(KHTML, like Gecko) Chrome/128.0.0.0 Safari/537.36")
        host_name = urllib.parse.urlsplit(url).netloc.lower()
        uas = [desktop, self.ua] if re.search(r"dood|playmogo|dsvplay", host_name) else [self.ua, desktop]
        body = ""
        for ua in uas:
            status, body = self._fetch(url, referer=referer, ua=ua)
            if status == 200 and body and "just a moment" not in body.lower():
                break
        if not body:
            return "", url
        texts = [body] + self._unpack_packed(body)
        joined = "\n".join(texts).replace("\\/", "/")
        # SW: links{hls4/hls3/hls2}，按官方顺序
        pairs = {}
        for key, val in re.findall(r"(hls[234])\s*[:=]\s*[\"']([^\"']+)[\"']", joined):
            pairs.setdefault(key, _html.unescape(val))
        for key in ("hls4", "hls3", "hls2"):
            if pairs.get(key):
                return self._abs(pairs[key]) if pairs[key].startswith("/") else pairs[key], url
        # DD: pass_md5 拼链
        pm = re.search(r"(/pass_md5/[^\s'\"<>]+)", body)
        if pm:
            origin = "%s://%s" % (urllib.parse.urlsplit(url).scheme,
                                   urllib.parse.urlsplit(url).netloc)
            _, base = self._fetch(origin + pm.group(1), referer=url, ua=desktop)
            base = (base or "").strip()
            if base.startswith("http"):
                if re.search(r"\.(m3u8|mp4)($|\?)", base, re.I):
                    return base, url
                token_m = re.search(r"makePlay\(\)[^}]*?[\"']([^\"']+)[\"']", body)
                token = token_m.group(1) if token_m else pm.group(1).rstrip("/").split("/")[-1]
                return base + token, url
        # data-api 型播放器
        api_m = re.search(r'data-api=["\']([^"\']+)["\']', body, re.I)
        if api_m:
            api_url = urllib.parse.urljoin(url, _html.unescape(api_m.group(1)))
            _, api_body = self._fetch(api_url, referer=url, ua=desktop)
            stream, is_iframe = self._extract_stream(api_body)
            if stream and not is_iframe:
                return stream, url
        # 通用直链 / 嵌套 iframe
        stream, is_iframe = self._extract_stream(joined)
        if stream and not is_iframe:
            return stream, url
        if stream and is_iframe and stream != url:
            return self._resolve_embed(stream, url, depth + 1)
        # 空壳页：只有一个 script 做跳转
        if len(body) < 4000:
            script_m = re.search(r'<script[^>]+src=["\']([^"\']+\.js[^"\']*)["\']', body, re.I)
            if script_m:
                script_url = urllib.parse.urljoin(url, _html.unescape(script_m.group(1)))
                _, script = self._fetch(script_url, referer=url, ua=desktop)
                jump = re.search(r"(?:location(?:\.href)?|window\.location)\s*=\s*[\"']([^\"']+)[\"']",
                                 script or "")
                if jump:
                    return self._resolve_embed(
                        urllib.parse.urljoin(url, jump.group(1)), url, depth + 1)
                stream, is_iframe = self._extract_stream(script)
                if stream and not is_iframe:
                    return stream, url
        return "", url

    def _ajax_attempts(self, detail_url, film_id, episode, pt, pk, origin=None, max_attempts=3):
        """POST /ajax/player 被 WAF 拦（403）时逐个换请求画像试。
        返回 (player_html, 诊断串)。"""
        desktop_ua = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                      "(KHTML, like Gecko) Chrome/128.0.0.0 Safari/537.36")
        origin = origin or "%s://%s" % (
            urllib.parse.urlsplit(detail_url).scheme or "https",
            urllib.parse.urlsplit(detail_url).netloc)
        data = {"episode": episode, "filmId": film_id}
        if pt:
            data["pt"] = pt
            data["ts"] = ""
        attempts = [
            ("桌面头POST", dict(
                ua=desktop_ua,
                extra_headers={
                    "Accept": "application/json, text/javascript, */*; q=0.01",
                    "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.7",
                    "Content-Type": "application/x-www-form-urlencoded; charset=UTF-8",
                    "Origin": origin,
                    "X-Requested-With": "XMLHttpRequest",
                    "Sec-CH-UA": '"Google Chrome";v="128", "Chromium";v="128", "Not;A=Brand";v="24"',
                    "Sec-CH-UA-Mobile": "?0",
                    "Sec-CH-UA-Platform": '"Windows"',
                    "Sec-Fetch-Site": "same-origin",
                    "Sec-Fetch-Mode": "cors",
                    "Sec-Fetch-Dest": "empty",
                })),
            ("iPhone头POST", dict(
                extra_headers={
                    "Accept": "application/json, text/javascript, */*; q=0.01",
                    "Content-Type": "application/x-www-form-urlencoded; charset=UTF-8",
                    "Origin": origin,
                    "X-Requested-With": "XMLHttpRequest",
                    "Sec-Fetch-Site": "same-origin",
                    "Sec-Fetch-Mode": "cors",
                    "Sec-Fetch-Dest": "empty",
                })),
        ]
        diag = []
        for name, kwargs in attempts[:max_attempts]:
            status, body = self._fetch(origin + "/ajax/player",
                                       referer=detail_url, data=data, **kwargs)
            diag.append("%s=%s" % (name, status))
            html_text = self._player_html_of(body, pk)
            if status == 200 and html_text:
                return html_text, " ".join(diag)
        if max_attempts < 3:
            return "", " ".join(diag)
        # GET 形式兜底
        query = urllib.parse.urlencode(data)
        status, body = self._fetch(origin + "/ajax/player?" + query,
                                   referer=detail_url, ua=desktop_ua,
                                   extra_headers={"X-Requested-With": "XMLHttpRequest",
                                                  "Accept": "application/json, */*"})
        diag.append("GET=%s" % status)
        html_text = self._player_html_of(body, pk)
        if status == 200 and html_text:
            return html_text, " ".join(diag)
        return "", " ".join(diag)

    def _player_html_of(self, body, pk):
        try:
            obj = json.loads(body)
        except Exception:
            return body or ""
        if isinstance(obj, dict):
            if obj.get("player_enc"):
                return self._xor_decrypt(str(obj["player_enc"]), pk)
            return str(obj.get("player") or obj.get("data") or "")
        return body or ""

    def _ajax_player_html(self, detail_url, film_id, episode, pt, pk):
        html_text, _diag = self._ajax_attempts(detail_url, film_id, episode, pt, pk)
        return html_text

    def _classify_player(self, html_text):
        text = _html.unescape(str(html_text or "")).replace("\\/", "/")
        iframes = re.findall(r'<iframe[^>]+src=["\']([^"\']+)["\']', text, re.I)
        urls = re.findall(r'https?://[^\s"\'<>\\]+?\.(?:m3u8|mp4)(?:\?[^\s"\'<>\\]*)?', text, re.I)
        parts = ["len=%d" % len(text)]
        for src in iframes[:2]:
            parts.append("iframe=" + urllib.parse.urlsplit(src).netloc)
        for u in urls[:4]:
            parts.append("%s@%s%s" % (
                "m3u8" if ".m3u8" in u.lower() else "mp4",
                urllib.parse.urlsplit(u).netloc,
                "(预告特征)" if re.search(r"sample|trailer|preview", u, re.I) else ""))
        if "player_enc" in text:
            parts.append("player_enc")
        return " ".join(parts)

    def _play_diag(self, slug, film_id, servers, pt, pk):
        """详情加载时实走前两条线，把 ajax/嵌入页每步状态写进简介诊断。"""
        lines = []
        detail_url = "%s/play/%s" % (self.host, urllib.parse.quote(slug))
        for label, ep in servers[:2]:
            try:
                html_text, attempt_diag = self._ajax_attempts(
                    detail_url, film_id, ep, pt, pk)
                lines.append("%s ajax尝试[%s] %s" % (
                    label, attempt_diag, self._classify_player(html_text)))
                url, is_iframe = self._extract_stream(html_text)
                if url and is_iframe:
                    est, ebody = self._fetch(url, referer=detail_url)
                    packed = len(self._unpack_packed(ebody))
                    lines.append("%s 嵌入页=%s %s 打包脚本=%d pass_md5=%s data-api=%s" % (
                        label, est, self._classify_player(ebody), packed,
                        "有" if "/pass_md5/" in (ebody or "") else "无",
                        "有" if "data-api" in (ebody or "") else "无"))
                    stream, _ref = self._resolve_embed(url, detail_url)
                    lines.append("%s 解包结果=%s" % (
                        label,
                        ("%s@%s" % ("m3u8" if ".m3u8" in stream.lower() else "mp4",
                                    urllib.parse.urlsplit(stream).netloc))
                        if stream else "无(回退嗅探)"))
                elif url:
                    lines.append("%s 直链=%s@%s" % (
                        label, "m3u8" if ".m3u8" in url.lower() else "mp4",
                        urllib.parse.urlsplit(url).netloc))
                else:
                    lines.append("%s 无流提取" % label)
            except Exception as e:  # noqa: BLE001
                lines.append("%s 诊断异常 %s" % (label, type(e).__name__))
        return lines

    def _cross_site_play(self, slug, preferred_label=""):
        """pubjav ajax 被拦时，去 javct/javplayer 同番号页取同名服务器线。
        返回 (stream, referer) 或 ('', '')。"""
        if not slug:
            return "", ""
        base = re.sub(r"-rm$", "", slug)
        variants = list(dict.fromkeys([slug, base, base + "-rm"]))
        pages = ["https://javct.net/v/" + v for v in variants]
        pages += ["https://javplayer.org/v/" + base,
                  "https://javplayer.org/v/" + base + "-rm"]
        desktop_ua = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                      "(KHTML, like Gecko) Chrome/128.0.0.0 Safari/537.36")
        order = list(dict.fromkeys(
            [preferred_label.upper()] + ["F4", "SW", "DD", "ST"]))
        for page_url in pages[:5]:
            status, page = self._fetch(page_url, ua=desktop_ua)
            if status != 200 or not page:
                continue
            film_id, servers = self._servers_of(page)
            if not film_id or not servers:
                continue
            pt, pk = self._token(page)
            by_label = {label.upper(): ep for label, ep in servers
                        if not str(ep).startswith("-")}
            for label in order:
                ep = by_label.get(label)
                if not ep:
                    continue
                html_text, _diag = self._ajax_attempts(
                    page_url, film_id, ep, pt, pk, max_attempts=1)
                url, is_iframe = self._extract_stream(html_text)
                if url and not is_iframe:
                    return url, page_url
                if url and is_iframe:
                    stream, ref = self._resolve_embed(url, page_url)
                    if stream:
                        return stream, ref
        return "", ""

    def _widget_chain(self, slug, flag):
        """WeBox widget 同款播放链（2026-12-20 jack 实测能播后移植）：
        f4-sess 会话服务拿 embed -> sextb-hls Worker 全链代理出 master。
        sess 不行再同会话 cookie 回显 POST /ajax/player 解 player_enc。
        只返回 Worker 地址，绝不直出 m3u8。成功返回 master URL，失败回 ""。"""
        if not slug:
            return ""
        line = "SW" if str(flag or "").upper().startswith("SW") else "F4"
        durl = "%s/play/%s" % (self.host, urllib.parse.quote(slug))
        worker = "https://sextb-hls.li768435813.workers.dev"
        sess = "https://f4-sess-acme-a76e1.vercel.app/api/sess"
        embed = ""
        status, text = self._fetch(
            "%s?u=%s&line=%s" % (sess, urllib.parse.quote(durl, safe=""), line),
            extra_headers={"Accept": "application/json"})
        if status == 200 and text:
            try:
                j = json.loads(text)
                if j.get("ok") and j.get("embed"):
                    embed = str(j["embed"])
            except Exception:
                pass
        if not embed:
            desktop = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                       "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36")
            _, page = self._fetch(durl, ua=desktop)
            film_id, servers = self._servers_of(page)
            pt, pk = self._token(page)
            episode = ""
            for label, ep in servers:
                if label.upper() == line and not str(ep).startswith("-"):
                    episode = ep
                    break
            if film_id and episode and pt and pk:
                _, resp = self._fetch(
                    self.host + "/ajax/player", referer=durl, ua=desktop,
                    data={"episode": episode, "filmId": film_id, "pt": pt},
                    extra_headers={
                        "Content-Type": "application/x-www-form-urlencoded; charset=UTF-8",
                        "Accept": "application/json, text/javascript, */*; q=0.01",
                        "X-Requested-With": "XMLHttpRequest",
                        "Origin": self.host,
                    })
                try:
                    enc = str((json.loads(resp) or {}).get("player_enc") or "")
                except Exception:
                    enc = ""
                if enc:
                    html = self._xor_decrypt(enc, pk)
                    m = re.search(r'<iframe[^>]+src="(https?://[^"]+)"', html or "", re.I)
                    if m:
                        embed = _html.unescape(m.group(1))
        if not embed:
            return ""
        master = "%s%s?u=%s&r=%s" % (
            worker, "/v" if line == "SW" else "/f4",
            urllib.parse.quote(embed, safe=""), urllib.parse.quote(durl, safe=""))
        status, text = self._fetch(
            master, extra_headers={"Accept": "application/vnd.apple.mpegurl,*/*"})
        if status == 200 and text and "#EXTM3U" in text:
            return master
        return ""

    def playerContent(self, flag, id, vipFlags=None):
        pid = str(id or "")
        header = {"User-Agent": self.ua, "Referer": self.host + "/"}
        if pid.startswith("ajax:"):
            parts = pid.split(":", 3)
            film_id = parts[1] if len(parts) > 1 else ""
            episode = parts[2] if len(parts) > 2 else "0"
            slug = parts[3] if len(parts) > 3 else ""
            master = self._widget_chain(slug, flag)
            if master:
                return {"parse": 0, "jx": 0, "url": master, "header": header}
            detail_url = "%s/play/%s" % (self.host, urllib.parse.quote(slug)) if slug else self.host + "/"
            # 详情页优先用缓存（少打请求），没有再现抓拿 cookie/令牌/服务器
            _, page = self._detail_cache.get(slug, (0, "")) if slug else (0, "")
            if not page:
                _, page = self._fetch(detail_url)
            pt, pk = self._token(page)
            fresh_film, servers = self._servers_of(page)
            if fresh_film:
                film_id = fresh_film
            if (not servers or not pt) and slug:
                f2, sv2, pt2, pk2 = self._player_pages(slug)
                film_id = film_id or f2
                servers = servers or sv2
                pt, pk = pt or pt2, pk or pk2
            episodes = []
            for label, ep in servers:
                if ep != "0" and not str(ep).startswith("-") and ep not in episodes and not re.search(
                        r"trailer|sample|preview|预告|VIP", label, re.I):
                    episodes.append(ep)
            if episode and episode != "0" and episode in episodes:
                episodes.remove(episode)
                episodes.insert(0, episode)
            if not episodes:
                episodes = [episode or "0"]
            iframe_fallback = ""
            for ep in episodes[:4]:
                player_html = self._ajax_player_html(detail_url, film_id, ep, pt, pk)
                url, is_iframe = self._extract_stream(player_html)
                if url and not is_iframe:
                    return {"parse": 0, "jx": 0, "url": url, "header": header}
                if url and is_iframe:
                    stream, ref = self._resolve_embed(url, detail_url)
                    if stream:
                        return {"parse": 0, "jx": 0, "url": stream,
                                "header": {"User-Agent": self.ua, "Referer": ref}}
                    iframe_fallback = iframe_fallback or url
                # 这条线只回预告/空，换下一条服务器线再试
            # pubjav ajax 全被拦：跨站同番号取线
            stream, ref = self._cross_site_play(slug, str(flag or ""))
            if stream:
                return {"parse": 0, "jx": 0, "url": stream,
                        "header": {"User-Agent": self.ua, "Referer": ref}}
            if iframe_fallback:
                return {"parse": 1, "jx": 1, "url": iframe_fallback, "header": header}
            # 不回退详情页嗅探：嗅到的多半是广告/预告；/v/ 播放页嗅探机会大些
            play_page = "%s/v/%s" % (self.host, urllib.parse.quote(slug)) if slug else detail_url
            return {"parse": 1, "jx": 1, "url": play_page, "header": header}
        if re.search(r"\.(m3u8|mp4)($|\?)", pid, re.I):
            return {"parse": 0, "jx": 0, "url": pid, "header": header}
        # 网页嗅探线也先试着自己解嵌入页
        if pid.startswith("http") and "/play/" not in pid and "/v/" not in pid:
            stream, ref = self._resolve_embed(pid, self.host + "/")
            if stream:
                return {"parse": 0, "jx": 0, "url": stream,
                        "header": {"User-Agent": self.ua, "Referer": ref}}
        return {"parse": 1, "jx": 1, "url": pid, "header": header}

    def localProxy(self, param):
        return [200, "text/plain", ""]

    def isVideoFormat(self, url):
        return bool(re.search(r"\.(m3u8|mp4|mkv|avi|mov|ts|webm|flv)($|\?)",
                              str(url or ""), re.I))

    def manualVideoCheck(self):
        return False
