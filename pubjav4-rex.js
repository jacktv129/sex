// PubJAV Rex/Forward 模块 2026-12-17
// 列表/搜索/详情服务器 F4·SW·DD·ST；播放 POST /ajax/player -> 嵌入页解包，
// pubjav ajax 被拦时跨站 javct/javplayer 同番号取线；广告/预告流过滤。
WidgetMetadata = {
  id: "jack.pubjav4",
  title: "PubJAV",
  version: "1.0.6",
  requiredVersion: "0.0.1",
  description: "PubJAV 最新/分类/搜索与播放",
  author: "jack",
  site: "https://pubjav.com",
  modules: [
    {
      id: "latest",
      title: "最新更新",
      functionName: "loadList",
      cacheDuration: 600,
      params: [
        {
          name: "genre",
          title: "分类",
          type: "enumeration",
          value: "",
          enumOptions: [
            { title: "最新", value: "" },
            { title: "Censored", value: "censored" },
            { title: "Uncensored", value: "uncensored" },
            { title: "Amateur", value: "amateur" },
            { title: "Reducing Mosaic", value: "genre:reducing-mosaic" },
            { title: "Uncensored Leaked", value: "genre:uncensored-leaked" },
            { title: "Married Woman", value: "genre:married-woman" },
            { title: "Mature Woman", value: "genre:mature-woman" },
            { title: "Big Tits", value: "genre:big-tits" },
            { title: "Creampie", value: "genre:creampie" },
            { title: "Cosplay", value: "genre:cosplay" },
            { title: "School Girls", value: "genre:school-girls" },
            { title: "FC2PPV", value: "studio:fc2ppv" },
            { title: "MADONNA", value: "studio:madonna" },
            { title: "MOODYZ", value: "studio:moodyz" }
          ]
        },
        { name: "page", title: "页码", type: "page" }
      ]
    },
    {
      id: "loadResource",
      title: "加载资源",
      functionName: "loadResource",
      type: "stream",
      cacheDuration: 0,
      params: []
    },
    {
      id: "search",
      title: "搜索",
      functionName: "searchPubjav",
      params: [
        { name: "keyword", title: "搜索关键词", type: "input", description: "番号或演员名，如 IPBZ-022 / Mitsuri Nagahama" }
      ]
    }
  ],
  search: {
    title: "PubJAV 搜索",
    functionName: "searchPubjav",
    params: [
      { name: "keyword", title: "搜索关键词", type: "input", description: "番号或演员名，如 IPBZ-022 / Mitsuri Nagahama" }
    ]
  }
};

const HOST = "https://pubjav.com";
const UA_IOS = "Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.0 Mobile/15E148 Safari/604.1";
const UA_DESKTOP = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/128.0.0.0 Safari/537.36";

async function httpGet(url, ua, referer) {
  const res = await Widget.http.get(url, {
    headers: { "User-Agent": ua || UA_IOS, "Referer": referer || HOST + "/" }
  });
  return typeof res.data === "string" ? res.data : JSON.stringify(res.data || "");
}

function parseList(html) {
  const out = [];
  const seen = new Set();
  const blocks = String(html || "").split(/<div[^>]+class="[^"]*\bml-item\b[^"]*"[^>]*>/i).slice(1);
  for (const block of blocks) {
    const link = block.match(/<a[^>]+href=["'](?:https?:\/\/[^"']*?)?\/play\/([^"'/?#]+)["'][^>]*>/i);
    if (!link || seen.has(link[1])) continue;
    const titleM = block.match(/title=["']([^"']+)["']/i) || block.match(/<h2[^>]*>(.*?)<\/h2>/is);
    const picM = block.match(/data-original=["']([^"']+)["']/i) || block.match(/<img[^>]+src=["']([^"']+)["']/i);
    const codeM = block.match(/class="[^"]*mli-code[^"]*"[^>]*>([^<]+)</i);
    const runM = block.match(/class="[^"]*mli-runtimes[^"]*"[^>]*>([^<]+)</i);
    seen.add(link[1]);
    out.push({
      id: HOST + "/play/" + link[1],
      type: "url",
      title: titleM ? titleM[1].replace(/<[^>]+>/g, "").trim() : link[1].toUpperCase(),
      posterPath: picM ? picM[1] : "",
      backdropPath: picM ? picM[1] : "",
      mediaType: "movie",
      genreTitle: codeM ? codeM[1].trim() : link[1].toUpperCase(),
      description: runM ? ("时长 " + runM[1].trim() + " 分钟") : "",
      link: HOST + "/play/" + link[1]
    });
  }
  return out;
}

async function loadList(params = {}) {
  const genre = params.genre || "";
  const page = parseInt(params.page || "1", 10) || 1;
  let url;
  if (genre.includes(":")) {
    const [kind, slug] = genre.split(":");
    url = HOST + "/" + kind + "/" + slug + (page > 1 ? "/pg-" + page : "");
  } else {
    url = HOST + "/movies?genre=" + genre + "&pg=" + page;
  }
  return parseList(await httpGet(url));
}

async function searchPubjav(params = {}) {
  const kw = String(params.keyword || params.query || "").trim();
  if (!kw) return [];
  const candidates = [kw];
  if (kw.includes(" ")) candidates.push(kw.replace(/ /g, "-"), kw.toLowerCase().replace(/ /g, "-"));
  for (const cand of candidates) {
    try {
      const vods = parseList(await httpGet(HOST + "/search/" + encodeURIComponent(cand)));
      if (vods.length) return vods;
    } catch (e) {}
  }
  if (kw.includes(" ")) {
    const actor = kw.toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, "");
    try { return parseList(await httpGet(HOST + "/actor/" + actor)); } catch (e) {}
  }
  return [];
}

function serversOf(page) {
  let filmId = "";
  const fm = String(page || "").match(/\bfilmId\s*=\s*["']?(\d+)/);
  if (fm) filmId = fm[1];
  const servers = [];
  const re = /(<(?:li|a|button|div|span)[^>]*\bdata-(?:episode|id)\s*=[^>]*>)(.*?)<\/(?:li|a|button|div|span)>/gis;
  let m;
  while ((m = re.exec(page || "")) !== null) {
    const tag = m[1];
    const attr = (n) => {
      const am = tag.match(new RegExp(n + '=["\']([^"\']*)["\']', "i"));
      return am ? am[1] : "";
    };
    const ep = attr("data-episode") || attr("data-id");
    const source = attr("data-source") || attr("data-film");
    if (!ep || ep === "0" || ep.startsWith("-")) continue;
    if (!source && !/switch-source|server/i.test(tag)) continue;
    const label = (attr("data-server") || m[2].replace(/<[^>]+>/g, " ").replace(/\s+/g, " ").trim() || "服务器");
    if (/VIP/i.test(label)) continue;
    if (source && !filmId) filmId = source;
    if (!servers.some(s => s.ep === ep)) servers.push({ label: label.slice(0, 30), ep });
  }
  return { filmId, servers };
}

async function loadDetail(link) {
  const slug = String(link || "").split("/").pop();
  const detailUrl = HOST + "/play/" + slug;
  const page = await httpGet(detailUrl);
  const meta = (prop) => {
    const m = String(page || "").match(new RegExp('<meta[^>]+(?:property|name)=["\']' + prop + '["\'][^>]+content=["\']([^"\']*)["\']', "i"));
    return m ? m[1] : "";
  };
  const info = serversOf(page);
  const episodeItems = [];
  for (const srv of info.servers) {
    const r = await playFrom(HOST, detailUrl, info.filmId, srv.ep, srv.label);
    if (r) {
      episodeItems.push({
        id: detailUrl + "#" + srv.label,
        type: "url",
        title: srv.label,
        mediaType: "movie",
        link: detailUrl,
        videoUrl: r.url,
        playerType: "app"
      });
    }
  }
  if (!episodeItems.length) {
    const cross = await loadResource({ link: detailUrl });
    for (const r of cross) {
      episodeItems.push({
        id: detailUrl + "#" + r.name,
        type: "url",
        title: r.name,
        description: r.description || "",
        mediaType: "movie",
        link: detailUrl,
        videoUrl: r.url,
        playerType: "app"
      });
    }
  }
  return {
    id: detailUrl,
    type: "url",
    title: (meta("og:title") || slug.toUpperCase()).replace(/\s*\|\s*PUBJAV\.COM\s*$/i, ""),
    description: meta("og:description"),
    posterPath: meta("og:image"),
    backdropPath: meta("og:image"),
    mediaType: "movie",
    genreTitle: slug.toUpperCase(),
    link: detailUrl,
    videoUrl: episodeItems.length ? episodeItems[0].videoUrl : "",
    playerType: "app",
    episodeItems: episodeItems,
    childItems: []
  };
}

const isAd = (u) => /doubleclick|exoclick|trafficjunky|adsterra|popads|juicyads|clickadu|hilltopads|propeller|monetag|\/ads?\/|banner|promo|vast|preroll/i.test(u || "");
const isPreview = (u) => /sample|trailer|preview|_sm_|\/sm_|ps\.mp4/i.test(u || "");

function extract(html) {
  const text = String(html || "").replace(/\\\//g, "/");
  const urls = (text.match(/https?:\/\/[^\s"'<>\\]+?\.(?:m3u8|mp4)(?:\?[^\s"'<>\\]*)?/gi) || []).filter(u => !isAd(u));
  const m3u8 = urls.filter(u => /\.m3u8/i.test(u) && !isPreview(u));
  if (m3u8.length) return { url: m3u8[0], iframe: false };
  const iframes = [...text.matchAll(/<iframe[^>]+src=["']([^"']+)["']/gi)].map(m => m[1]).filter(u => !isAd(u));
  if (iframes.length) return { url: iframes[0], iframe: true };
  const mp4 = urls.filter(u => /\.mp4/i.test(u) && !isPreview(u));
  if (mp4.length) return { url: mp4[0], iframe: false };
  return { url: "", iframe: true };
}

function unpack(html) {
  const out = [];
  const re = /eval\(function\(p,a,c,k,e,d\).*?\}\('(.*?)',(\d+),(\d+),'([^']*)'\.split\('\|'\)/gs;
  let m;
  while ((m = re.exec(html || "")) !== null) {
    const keywords = m[4].split("|");
    const radix = parseInt(m[2], 10);
    out.push(m[1].replace(/\b\w+\b/g, (w) => {
      const i = parseInt(w, radix);
      return (i < keywords.length && keywords[i]) ? keywords[i] : w;
    }));
  }
  return out;
}

async function resolveEmbed(url, referer, depth) {
  if (!url || depth > 2) return "";
  let body = "";
  try { body = await httpGet(url, UA_DESKTOP, referer); } catch (e) {}
  if (!body) return "";
  const joined = [body].concat(unpack(body)).join("\n").replace(/\\\//g, "/");
  const pairs = {};
  for (const m of joined.matchAll(/(hls[234])\s*[:=]\s*["']([^"']+)["']/g)) {
    if (!pairs[m[1]]) pairs[m[1]] = m[2];
  }
  for (const k of ["hls4", "hls3", "hls2"]) {
    if (pairs[k] && !isAd(pairs[k])) return pairs[k];
  }
  const pm = body.match(/(\/pass_md5\/[^\s"'<>]+)/);
  if (pm) {
    const origin = url.match(/^https?:\/\/[^/]+/)[0];
    let base = "";
    try { base = await httpGet(origin + pm[1], UA_DESKTOP, url); } catch (e) {}
    base = String(base || "").trim();
    if (/^https?:\/\//.test(base)) {
      if (/\.(m3u8|mp4)($|\?)/i.test(base)) return base;
      const tm = body.match(/makePlay\(\)[^}]*?["']([^"']+)["']/);
      return base + (tm ? tm[1] : pm[1].replace(/\/$/, "").split("/").pop());
    }
  }
  const api = body.match(/data-api=["']([^"']+)["']/i);
  if (api) {
    let apiBody = "";
    try { apiBody = await httpGet(api[1], UA_DESKTOP, url); } catch (e) {}
    const s = extract(apiBody);
    if (s.url && !s.iframe) return s.url;
  }
  const s = extract(joined);
  if (s.url && !s.iframe) return s.url;
  if (s.url && s.iframe && s.url !== url) return resolveEmbed(s.url, url, depth + 1);
  return "";
}

let lastAjaxDiag = "";
async function ajaxPlayer(origin, detailUrl, filmId, episode) {
  try {
    const res = await Widget.http.post(
      origin + "/ajax/player",
      "episode=" + encodeURIComponent(episode) + "&filmId=" + encodeURIComponent(filmId),
      {
        headers: {
          "User-Agent": UA_DESKTOP,
          "Referer": detailUrl,
          "Origin": origin,
          "Content-Type": "application/x-www-form-urlencoded; charset=UTF-8",
          "Accept": "application/json, text/javascript, */*; q=0.01",
          "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.7",
          "X-Requested-With": "XMLHttpRequest",
          "Sec-CH-UA": '"Google Chrome";v="128", "Chromium";v="128", "Not;A=Brand";v="24"',
          "Sec-CH-UA-Mobile": "?0",
          "Sec-CH-UA-Platform": '"Windows"',
          "Sec-Fetch-Site": "same-origin",
          "Sec-Fetch-Mode": "cors",
          "Sec-Fetch-Dest": "empty"
        }
      }
    );
    const data = res.data;
    lastAjaxDiag = origin + " ajax ok len=" + String(typeof data === "string" ? data.length : JSON.stringify(data || "").length);
    if (data && typeof data === "object") return String(data.player || data.data || "");
    try {
      const obj = JSON.parse(String(data || ""));
      return String(obj.player || obj.data || "");
    } catch (e) { return String(data || ""); }
  } catch (e) {
    lastAjaxDiag = origin + " ajax 失败 " + String(e && e.message || e).slice(0, 80);
    return "";
  }
}

async function playFrom(origin, detailUrl, filmId, episode, label) {
  const html = await ajaxPlayer(origin, detailUrl, filmId, episode);
  const s = extract(html);
  if (s.url && !s.iframe) {
    return { name: label || "PubJAV", description: "", url: s.url, playerType: "system", customHeaders: { "Referer": detailUrl, "User-Agent": UA_IOS } };
  }
  if (s.url && s.iframe) {
    const stream = await resolveEmbed(s.url, detailUrl, 0);
    if (stream) {
      return { name: label || "PubJAV", description: "", url: stream, playerType: "system", customHeaders: { "Referer": s.url, "User-Agent": UA_IOS } };
    }
  }
  return null;
}

async function loadResource(params) {
  const link = typeof params === "string" ? params
    : (params && (params.link || params.videoUrl || params.id)) || "";
  const results = [];
  let slug = "";
  // Rex 电影型详情会直接把详情链接传进来：现抓服务器逐条试，全部返回作线路
  if (/^https?:\/\//.test(String(link || ""))) {
    slug = String(link).split("/").pop();
    const detailUrl = HOST + "/play/" + slug;
    try {
      const page = await httpGet(detailUrl);
      const info = serversOf(page);
      for (const srv of info.servers) {
        const r = await playFrom(HOST, detailUrl, info.filmId, srv.ep, srv.label);
        if (r) results.push(r);
      }
    } catch (e) {}
  } else {
    const parts = String(link || "").split(":");
    const filmId = parts[1] || "";
    const episode = parts[2] || "0";
    slug = parts.slice(3).join(":");
    const detailUrl = HOST + "/play/" + slug;
    const main = await playFrom(HOST, detailUrl, filmId, episode, "PubJAV");
    if (main) results.push(main);
  }
  if (!results.length) {
    const base = slug.replace(/-rm$/, "");
    const pages = [
      "https://javct.net/v/" + slug,
      "https://javct.net/v/" + base,
      "https://javct.net/v/" + base + "-rm",
      "https://javplayer.org/v/" + base,
      "https://javplayer.org/v/" + base + "-rm"
    ];
    for (const pageUrl of pages) {
      let page = "";
      try { page = await httpGet(pageUrl, UA_DESKTOP); } catch (e) {}
      const info = serversOf(page);
      if (!info.filmId || !info.servers.length) continue;
      const origin = pageUrl.match(/^https?:\/\/[^/]+/)[0];
      for (const srv of info.servers) {
        if (/trailer|sample|preview/i.test(srv.label)) continue;
        const r = await playFrom(origin, pageUrl, info.filmId, srv.ep, srv.label);
        if (r) { results.push(r); break; }
      }
      if (results.length) break;
    }
  }
  if (!results.length) {
    results.push({
      name: "诊断(无可用线路)",
      description: lastAjaxDiag || "ajax 无回包",
      url: HOST + "/v/" + slug,
      playerType: "app",
      customHeaders: { "Referer": HOST + "/", "User-Agent": UA_IOS }
    });
  }
  return results;
}
