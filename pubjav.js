// PubJAV (pubjav.com) TVBox drpy JS 源
// 2026-12-17 首版：分类/搜索/详情服务器 F4·SW·DD·ST，播放 POST /ajax/player
// （桌面 Chrome 头）-> iframe 嵌入页解包（SW 打包 hls / DD pass_md5 / data-api），
// pubjav ajax 被拦时跨站 javct/javplayer 同番号取线；广告/预告流过滤。
var rule = {
    title: 'PubJAV',
    host: 'https://pubjav.com',
    homeUrl: '/movies',
    url: '/movies?genre=fyclass&pg=fypage',
    searchUrl: '/search/**',
    searchable: 2,
    quickSearch: 0,
    filterable: 0,
    timeout: 15000,
    headers: {
        'User-Agent': 'Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.0 Mobile/15E148 Safari/604.1',
        'Referer': 'https://pubjav.com/'
    },
    class_name: '最新&Censored&Uncensored&Amateur&Reducing Mosaic&Uncensored Leaked&Married Woman&Mature Woman&Big Tits&Creampie&Cosplay&School Girls&FC2PPV&MADONNA&MOODYZ',
    class_url: '&censored&uncensored&amateur&genre:reducing-mosaic&genre:uncensored-leaked&genre:married-woman&genre:mature-woman&genre:big-tits&genre:creampie&genre:cosplay&genre:school-girls&studio:fc2ppv&studio:madonna&studio:moodyz',
    play_parse: true,
    lazy: $js.toString(() => {
        // input = ajax:filmId:episode:slug
        const DESKTOP = 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/128.0.0.0 Safari/537.36';
        const isAd = (u) => /doubleclick|exoclick|trafficjunky|adsterra|popads|juicyads|clickadu|hilltopads|propeller|monetag|\/ads?\/|banner|promo|vast|preroll/i.test(u || '');
        const isPreview = (u) => /sample|trailer|preview|_sm_|\/sm_|ps\.mp4/i.test(u || '');
        function extract(html) {
            const text = String(html || '').replace(/\\\//g, '/');
            const urls = (text.match(/https?:\/\/[^\s"'<>\\]+?\.(?:m3u8|mp4)(?:\?[^\s"'<>\\]*)?/gi) || [])
                .filter(u => !isAd(u));
            const m3u8 = urls.filter(u => /\.m3u8/i.test(u) && !isPreview(u));
            if (m3u8.length) return { url: m3u8[0], iframe: false };
            const iframes = [...text.matchAll(/<iframe[^>]+src=["']([^"']+)["']/gi)]
                .map(m => m[1]).filter(u => !isAd(u));
            if (iframes.length) return { url: iframes[0], iframe: true };
            const mp4 = urls.filter(u => /\.mp4/i.test(u) && !isPreview(u));
            if (mp4.length) return { url: mp4[0], iframe: false };
            return { url: '', iframe: true };
        }
        function unpack(html) {
            const out = [];
            const re = /eval\(function\(p,a,c,k,e,d\).*?\}\('(.*?)',(\d+),(\d+),'([^']*)'\.split\('\|'\)/gs;
            let m;
            while ((m = re.exec(html || '')) !== null) {
                const keywords = m[4].split('|');
                const radix = parseInt(m[2], 10);
                out.push(m[1].replace(/\b\w+\b/g, (w) => {
                    const i = parseInt(w, radix);
                    return (i < keywords.length && keywords[i]) ? keywords[i] : w;
                }));
            }
            return out;
        }
        function resolveEmbed(url, referer, depth) {
            if (!url || depth > 2) return '';
            let body = '';
            try { body = request(url, { headers: { 'User-Agent': DESKTOP, 'Referer': referer } }); } catch (e) {}
            if (!body) return '';
            const joined = [body].concat(unpack(body)).join('\n').replace(/\\\//g, '/');
            const pairs = {};
            for (const m of joined.matchAll(/(hls[234])\s*[:=]\s*["']([^"']+)["']/g)) {
                if (!pairs[m[1]]) pairs[m[1]] = m[2];
            }
            for (const k of ['hls4', 'hls3', 'hls2']) {
                if (pairs[k] && !isAd(pairs[k])) return pairs[k];
            }
            const pm = body.match(/(\/pass_md5\/[^\s"'<>]+)/);
            if (pm) {
                const origin = url.match(/^https?:\/\/[^/]+/)[0];
                let base = '';
                try { base = request(origin + pm[1], { headers: { 'User-Agent': DESKTOP, 'Referer': url } }); } catch (e) {}
                base = String(base || '').trim();
                if (/^https?:\/\//.test(base)) {
                    if (/\.(m3u8|mp4)($|\?)/i.test(base)) return base;
                    const tm = body.match(/makePlay\(\)[^}]*?["']([^"']+)["']/);
                    return base + (tm ? tm[1] : pm[1].replace(/\/$/, '').split('/').pop());
                }
            }
            const api = body.match(/data-api=["']([^"']+)["']/i);
            if (api) {
                let apiBody = '';
                try { apiBody = request(api[1], { headers: { 'User-Agent': DESKTOP, 'Referer': url } }); } catch (e) {}
                const s = extract(apiBody);
                if (s.url && !s.iframe) return s.url;
            }
            const s = extract(joined);
            if (s.url && !s.iframe) return s.url;
            if (s.url && s.iframe && s.url !== url) return resolveEmbed(s.url, url, depth + 1);
            return '';
        }
        function ajaxPlayer(origin, detailUrl, filmId, episode) {
            let body = '';
            try {
                body = request(origin + '/ajax/player', {
                    method: 'POST',
                    body: 'episode=' + encodeURIComponent(episode) + '&filmId=' + encodeURIComponent(filmId),
                    headers: {
                        'User-Agent': DESKTOP,
                        'Referer': detailUrl,
                        'Origin': origin,
                        'Content-Type': 'application/x-www-form-urlencoded; charset=UTF-8',
                        'Accept': 'application/json, text/javascript, */*; q=0.01',
                        'Accept-Language': 'zh-CN,zh;q=0.9,en;q=0.7',
                        'X-Requested-With': 'XMLHttpRequest',
                        'Sec-CH-UA': '"Google Chrome";v="128", "Chromium";v="128", "Not;A=Brand";v="24"',
                        'Sec-CH-UA-Mobile': '?0',
                        'Sec-CH-UA-Platform': '"Windows"',
                        'Sec-Fetch-Site': 'same-origin',
                        'Sec-Fetch-Mode': 'cors',
                        'Sec-Fetch-Dest': 'empty'
                    }
                });
            } catch (e) {}
            try {
                const obj = JSON.parse(body);
                return String(obj.player || obj.data || '');
            } catch (e) { return String(body || ''); }
        }
        function serversOf(page) {
            let filmId = '';
            const fm = String(page || '').match(/\bfilmId\s*=\s*["']?(\d+)/);
            if (fm) filmId = fm[1];
            const servers = [];
            const re = /(<(?:li|a|button|div|span)[^>]*\bdata-(?:episode|id)\s*=[^>]*>)(.*?)<\/(?:li|a|button|div|span)>/gis;
            let m;
            while ((m = re.exec(page || '')) !== null) {
                const tag = m[1];
                const attr = (n) => {
                    const am = tag.match(new RegExp(n + '=["\']([^"\']*)["\']', 'i'));
                    return am ? am[1] : '';
                };
                const ep = attr('data-episode') || attr('data-id');
                const source = attr('data-source') || attr('data-film');
                if (!ep || ep === '0' || ep.startsWith('-')) continue;
                if (!source && !/switch-source|server/i.test(tag)) continue;
                const label = (attr('data-server') || m[2].replace(/<[^>]+>/g, ' ').replace(/\s+/g, ' ').trim() || '服务器');
                if (source && !filmId) filmId = source;
                if (!servers.some(s => s.ep === ep)) servers.push({ label: label.slice(0, 30), ep });
            }
            return { filmId, servers };
        }
        function playFrom(origin, detailUrl, filmId, episode) {
            const html = ajaxPlayer(origin, detailUrl, filmId, episode);
            const s = extract(html);
            if (s.url && !s.iframe) return { parse: 0, url: s.url, header: { 'Referer': detailUrl } };
            if (s.url && s.iframe) {
                const stream = resolveEmbed(s.url, detailUrl, 0);
                if (stream) return { parse: 0, url: stream, header: { 'Referer': s.url } };
                return { parse: 1, url: s.url, header: { 'Referer': detailUrl } };
            }
            return null;
        }

        const parts = String(input || '').split(':');
        const filmId = parts[1] || '';
        const episode = parts[2] || '0';
        const slug = parts.slice(3).join(':');
        const detailUrl = 'https://pubjav.com/play/' + slug;
        let result = playFrom('https://pubjav.com', detailUrl, filmId, episode);
        if (!result || result.parse === 1) {
            // 跨站同番号取线
            const base = slug.replace(/-rm$/, '');
            const pages = [
                'https://javct.net/v/' + slug,
                'https://javct.net/v/' + base,
                'https://javct.net/v/' + base + '-rm',
                'https://javplayer.org/v/' + base,
                'https://javplayer.org/v/' + base + '-rm'
            ];
            for (const pageUrl of pages) {
                let page = '';
                try { page = request(pageUrl, { headers: { 'User-Agent': DESKTOP } }); } catch (e) {}
                const info = serversOf(page);
                if (!info.filmId || !info.servers.length) continue;
                const origin = pageUrl.match(/^https?:\/\/[^/]+/)[0];
                for (const srv of info.servers) {
                    if (/trailer|sample|preview|VIP/i.test(srv.label)) continue;
                    const r = playFrom(origin, pageUrl, info.filmId, srv.ep);
                    if (r && r.parse === 0) { result = r; break; }
                }
                if (result && result.parse === 0) break;
            }
        }
        input = result || { parse: 1, url: 'https://pubjav.com/v/' + slug };
    }),
    一级: $js.toString(() => {
        // genre:/studio: 分类走 /genre/{slug}/pg-{n}、/studio/{slug}，其余走 /movies?genre=
        let fetchUrl = input;
        const gm = String(input || '').match(/genre=([^&]+)&pg=(\d+)/);
        if (gm && gm[1].includes(':')) {
            const [kind, slug] = gm[1].split(':');
            fetchUrl = 'https://pubjav.com/' + kind + '/' + slug + (gm[2] > 1 ? '/pg-' + gm[2] : '');
        }
        const html = request(fetchUrl);
        const vods = [];
        const seen = new Set();
        const blocks = String(html || '').split(/<div[^>]+class="[^"]*\bml-item\b[^"]*"[^>]*>/i).slice(1);
        for (const block of blocks) {
            const link = block.match(/<a[^>]+href=["'](?:https?:\/\/[^"']*?)?\/play\/([^"'/?#]+)["'][^>]*>/i);
            if (!link || seen.has(link[1])) continue;
            const titleM = block.match(/title=["']([^"']+)["']/i) || block.match(/<h2[^>]*>(.*?)<\/h2>/is);
            const picM = block.match(/data-original=["']([^"']+)["']/i) || block.match(/<img[^>]+src=["']([^"']+)["']/i);
            const codeM = block.match(/class="[^"]*mli-code[^"]*"[^>]*>([^<]+)</i);
            seen.add(link[1]);
            vods.push({
                vod_id: link[1],
                vod_name: titleM ? titleM[1].replace(/<[^>]+>/g, '').trim() : link[1].toUpperCase(),
                vod_pic: picM ? picM[1] : '',
                vod_remarks: codeM ? codeM[1].trim() : link[1].toUpperCase()
            });
        }
        setResult(vods);
    }),
    二级: $js.toString(() => {
        const slug = String(input || '').split('/').pop();
        const detailUrl = 'https://pubjav.com/play/' + slug;
        const page = request(detailUrl);
        const meta = (prop) => {
            const m = String(page || '').match(new RegExp('<meta[^>]+(?:property|name)=["\']' + prop + '["\'][^>]+content=["\']([^"\']*)["\']', 'i'));
            return m ? m[1] : '';
        };
        let filmId = '';
        const fm = String(page || '').match(/\bfilmId\s*=\s*["']?(\d+)/);
        if (fm) filmId = fm[1];
        const servers = [];
        const re = /(<(?:li|a|button|div|span)[^>]*\bdata-(?:episode|id)\s*=[^>]*>)(.*?)<\/(?:li|a|button|div|span)>/gis;
        let m;
        while ((m = re.exec(page || '')) !== null) {
            const tag = m[1];
            const attr = (n) => {
                const am = tag.match(new RegExp(n + '=["\']([^"\']*)["\']', 'i'));
                return am ? am[1] : '';
            };
            const ep = attr('data-episode') || attr('data-id');
            const source = attr('data-source') || attr('data-film');
            if (!ep || ep === '0' || ep.startsWith('-')) continue;
            if (!source && !/switch-source|server/i.test(tag)) continue;
            const label = (attr('data-server') || m[2].replace(/<[^>]+>/g, ' ').replace(/\s+/g, ' ').trim() || '服务器');
            if (/VIP/i.test(label)) continue;
            if (source && !filmId) filmId = source;
            if (!servers.some(s => s.ep === ep)) servers.push({ label: label.slice(0, 30), ep });
        }
        const playFrom = [];
        const playUrl = [];
        for (const srv of servers) {
            playFrom.push(srv.label);
            playUrl.push(srv.label + '$ajax:' + filmId + ':' + srv.ep + ':' + slug);
        }
        playFrom.push('网页嗅探');
        playUrl.push('详情页$' + detailUrl + '#播放页$https://pubjav.com/v/' + slug);
        VOD = {
            vod_id: slug,
            vod_name: (meta('og:title') || slug.toUpperCase()).replace(/\s*\|\s*PUBJAV\.COM\s*$/i, ''),
            vod_pic: meta('og:image'),
            vod_remarks: slug.toUpperCase(),
            vod_content: meta('og:description'),
            vod_play_from: playFrom.join('$$$'),
            vod_play_url: playUrl.join('$$$')
        };
    }),
    搜索: $js.toString(() => {
        const kw = String(KEY || '').trim();
        const candidates = [kw];
        if (kw.includes(' ')) candidates.push(kw.replace(/ /g, '-'), kw.toLowerCase().replace(/ /g, '-'));
        let vods = [];
        const parseList = (html) => {
            const out = [];
            const seen = new Set();
            const blocks = String(html || '').split(/<div[^>]+class="[^"]*\bml-item\b[^"]*"[^>]*>/i).slice(1);
            for (const block of blocks) {
                const link = block.match(/<a[^>]+href=["'](?:https?:\/\/[^"']*?)?\/play\/([^"'/?#]+)["'][^>]*>/i);
                if (!link || seen.has(link[1])) continue;
                const titleM = block.match(/title=["']([^"']+)["']/i);
                const picM = block.match(/data-original=["']([^"']+)["']/i);
                seen.add(link[1]);
                out.push({
                    vod_id: link[1],
                    vod_name: titleM ? titleM[1].trim() : link[1].toUpperCase(),
                    vod_pic: picM ? picM[1] : '',
                    vod_remarks: link[1].toUpperCase()
                });
            }
            return out;
        };
        for (const cand of candidates) {
            try { vods = parseList(request('https://pubjav.com/search/' + encodeURIComponent(cand))); } catch (e) {}
            if (vods.length) break;
        }
        if (!vods.length && kw.includes(' ')) {
            const actor = kw.toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/^-|-$/g, '');
            try { vods = parseList(request('https://pubjav.com/actor/' + actor)); } catch (e) {}
        }
        setResult(vods);
    })
};
