# coding=utf-8
"""ShunSources 听书源合集 v5.2 转 OK 规范 py [v5-1225]。
v4: 电台网加 vod_player=music+logo封面 -> 真机全部 Source error+logo大图裁切(回归)。
v5: 电台网回退 v3 播放形态(HLS 豁免不声明 music, 保播放优先);
    封面改方形占位图(站内只有200x60横版logo, 无频道图)。

原 JS 插件 31 站，本机实测保留 20 站（见 REPORT.md 排除清单）。
分类=站，筛选=站内分类；详情=章节，播放=音频直链/HLS（parse=0）。
ext 可选 JSON：{"cookie_bili":"SESSDATA=...; DedeUserID=...","cookie_xm":"1&_token=...",
"cookie_163":"MUSIC_U=...","cookie_qt":"qingting_id=..;access_token=.."}，无 cookie 公开内容可用。
"""
import hashlib
import hmac as hmac_mod
import json
import re
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import quote, unquote, urljoin

try:
    import requests
except Exception:
    requests = None

try:
    from base.spider import Spider as BaseSpider
except Exception:
    class BaseSpider(object):
        def getName(self):
            return ""

        def init(self, extend=""):
            pass

        def homeContent(self, filter):
            return {"class": [], "list": []}

        def homeVideoContent(self):
            return {"list": []}

        def categoryContent(self, tid, pg, filter, extend):
            return {"list": [], "page": pg, "pagecount": 1}

        def detailContent(self, ids):
            return {"list": []}

        def searchContent(self, key, quick, pg="1"):
            return {"list": [], "page": pg, "pagecount": 1}

        def playerContent(self, flag, id, vipFlags):
            return {"parse": 0, "url": id}

        def isVideoFormat(self, url):
            return False

        def manualVideoCheck(self):
            return False

        def getDependence(self):
            return []

        def localProxy(self, param):
            return {}

        def getProxyUrl(self, *a, **k):
            return ""

UA_D = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/124.0 Safari/537.36")
UA_M = ("Mozilla/5.0 (iPhone; CPU iPhone OS 16_0 like Mac OS X) AppleWebKit/605.1.15 "
        "(KHTML, like Gecko) Version/16.0 Mobile/15E148 Safari/604.1")
EP_CAP = 1000


def clean(s):
    s = re.sub(r"<[^>]+>", "", str(s or ""))
    return re.sub(r"\s+", " ", s).strip()


def esc(s):
    return str(s).replace("#", "＃").replace("$", "＄")


class Spider(BaseSpider):
    def __init__(self):
        try:
            super().__init__()
        except Exception:
            pass
        self.ext = {}
        self.cache = {}
        self.sess = requests.Session() if requests else None

    def getName(self):
        return "听书合集"

    def init(self, extend=""):
        try:
            if extend:
                self.ext = json.loads(extend) if isinstance(extend, str) else dict(extend)
        except Exception:
            self.ext = {}

    # ---------- http ----------
    def req(self, url, method="GET", headers=None, data=None, json_body=None,
            timeout=15, encoding=None, allow_redirects=True):
        h = {"User-Agent": UA_D}
        if headers:
            h.update(headers)
        r = self.sess.request(method, url, headers=h, data=data, json=json_body,
                              timeout=timeout, allow_redirects=allow_redirects)
        if encoding:
            r.encoding = encoding
        return r

    def get_text(self, url, **kw):
        return self.req(url, **kw).text

    def get_text_retry(self, url, tries=3, **kw):
        last = None
        for i in range(tries):
            try:
                return self.get_text(url, **kw)
            except Exception as e:
                last = e
                time.sleep(0.6 * (i + 1))
        raise last

    def get_json(self, url, **kw):
        r = self.req(url, **kw)
        try:
            return r.json()
        except Exception:
            return json.loads(r.text)

    # ---------- 站点表 ----------
    SITES = [
        ("ximalaya", "喜马拉雅"), ("lrts", "懒人听书"), ("qtfm", "蜻蜓FM"),
        ("bili", "哔哩哔哩"), ("wypod", "网易云播客"), ("wymusic", "网易云音乐"),
        ("tingyou", "听友听书"), ("bookan", "博看有声"), ("yuntu", "云图有声"),
        ("tingshuwang", "听书网"), ("qdysw", "起点有声网"), ("pingshu5", "单田芳评书网"),
        ("psmp3", "评书随身听"), ("xsmp3", "相声随身听"), ("vbus", "声音巴士"),
        ("xinli", "心理FM"), ("cctvty", "央视听音"), ("bjjt", "百家讲坛"),
        ("xwlb", "新闻联播"), ("diantai", "电台网"),
    ]

    FILTERS = {
        "bili": [("有声小说", "有声小说"), ("广播剧", "广播剧"), ("评书", "评书"),
                 ("相声", "相声"), ("有声漫画", "有声漫画"), ("经典老歌", "经典老歌")],
        "bookan": [("经典必读", "1314"), ("文学文艺", "1306"), ("国学经典", "1320"),
                   ("历史小说", "1312"), ("相声评书", "1319"), ("故事会", "1303"),
                   ("心理哲学", "1310"), ("商业财经", "1315"), ("儿童文学", "1304")],
        "yuntu": [("广播剧", "126"), ("影视原声", "127"), ("经典文学", "131"),
                  ("畅销小说", "137"), ("文化历史", "161"), ("军事", "173"), ("少儿", "152")],
        "lrts": [("玄幻", "11"), ("都市", "8"), ("武侠", "14"), ("历史", "12"),
                 ("科幻", "3021"), ("穿越", "3109"), ("军事", "9041"), ("儿童", "63"),
                 ("评书", "95"), ("相声", "89")],
        "qtfm": [("小说", "521"), ("评书", "3496"), ("相声", "527"), ("广播剧", "3442"),
                 ("儿童", "1599"), ("历史", "531"), ("文化", "3613"), ("情感", "529")],
        "wypod": [("有声书", "10001"), ("广播剧", "3088097"), ("相声曲艺", "3088098"),
                  ("故事", "3080097"), ("人文历史", "3080098"), ("知识", "11"), ("情感", "3")],
        "wymusic": [("推荐歌单", "rec"), ("排行榜", "top"), ("华语", "华语"), ("流行", "流行"),
                    ("摇滚", "摇滚"), ("民谣", "民谣"), ("古风", "古风"), ("轻音乐", "轻音乐")],
        "ximalaya": [("有声书", "youshengshu"), ("广播剧", "guangbojv"), ("相声评书", "xiangsheng"),
                     ("儿童", "ertong"), ("历史", "lishi"), ("人文", "renwen"),
                     ("戏曲", "xiqu"), ("情感生活", "qinggan")],
        "tingshuwang": [("全部", ""), ("连载", "lianzai/"), ("完结", "wanjie/"),
                        ("玄幻武侠", "xuanhuanwuxia/"), ("恐怖悬疑", "kongbuxuanyi/"),
                        ("都市言情", "dushiyanqing/"), ("军事历史", "junshilishi/"),
                        ("综艺娱乐", "zongyiyule/")],
        "qdysw": [("全部", "all"), ("玄幻奇幻", "xhqh"), ("武侠仙侠", "wxxx"),
                  ("都市言情", "xytl"), ("历史军事", "lsjs"), ("评书", "pingshu"),
                  ("相声曲艺", "xsqy"), ("儿童", "ertong")],
        "pingshu5": [("单田芳", "pbook"), ("袁阔成", "ykc"), ("刘兰芳", "llf"), ("连丽如", "llr")],
        "psmp3": [("单田芳", "stf"), ("袁阔成", "ykc"), ("田连元", "tly"), ("刘兰芳", "llf"),
                  ("连丽如", "llr"), ("张少佐", "zsz"), ("田战义", "tzy")],
        "xsmp3": [("郭德纲", "gdg"), ("德云社", "dys"), ("相声名家", "xsmj"), ("最新", "page")],
        "vbus": [("推荐", "recommend"), ("最新", "new"), ("最热", "hot")],
        "xinli": [("睡前", "bed|睡前"), ("减压", "relax|减压"), ("失眠", "sleepless|失眠"),
                  ("孤独", "alone|孤独"), ("快乐", "happy|快乐"), ("旅行", "trip|旅行")],
        "diantai": [("央广", "yangguang"), ("北京", "beijing"), ("上海", "shanghai"),
                    ("广东", "guangdong"), ("湖南", "hunan"), ("音乐", "yinyue"),
                    ("新闻", "xinwen"), ("交通", "jiaotong")],
    }

    def homeContent(self, filter):
        classes = [{"type_id": k, "type_name": v} for k, v in self.SITES]
        filters = {}
        year = time.localtime().tm_year
        dyn = dict(self.FILTERS)
        dyn["bjjt"] = [(str(y), str(y)) for y in range(year, year - 8, -1)]
        dyn["xwlb"] = [("最近", "")]
        dyn["tingyou"] = [("有声小说", "2"), ("评书", "1")]
        for k, opts in dyn.items():
            filters[k] = [{"key": "cat", "name": "分类",
                           "value": [{"n": n, "v": v} for n, v in opts]}]
        return {"class": classes, "filters": filters, "list": []}

    def homeVideoContent(self):
        try:
            return {"list": self.categoryContent("ximalaya", "1", False, {})["list"][:20]}
        except Exception:
            return {"list": []}

    # HLS 直播流站不声明 music: v4 电台网加 vod_player=music 真机全部
    # Source error(已证 music 声明与 HLS 直播流冲突), v5 回退豁免保播放;
    # 代价是这 4 站走视频播放器形态, 音频问题无解(见 REPORT)
    HLS_SITES = ("cctvty", "bjjt", "xwlb", "diantai")

    def book(self, site, payload, name, pic="", remarks="", actor="", director="", desc=""):
        d = {"vod_id": site + "|" + quote(str(payload), safe=""),
             "vod_name": clean(name), "vod_pic": pic or "",
             "vod_remarks": clean(remarks), "vod_actor": clean(actor),
             "vod_director": clean(director), "vod_content": clean(desc)}
        if site not in self.HLS_SITES:
            # 声明音频播放器: B站/听友无扩展名直链靠 #.mp3 提示真机仍走视频,
            # vod_player=music 是协议演示的媒体类型声明(v3 真机重点验)
            d["vod_player"] = "music"
        return d

    def categoryContent(self, tid, pg, filter, extend):
        pg = int(pg or 1)
        cat = ""
        if isinstance(extend, dict):
            cat = extend.get("cat", "") or ""
        fn = getattr(self, "list_" + tid, None)
        if not fn:
            return {"list": [], "page": pg, "pagecount": 1}
        try:
            lst, pagecount = fn(cat, pg)
        except Exception:
            lst, pagecount = [], pg
        return {"list": lst, "page": pg, "pagecount": max(pagecount, pg)}

    def detailContent(self, ids):
        out = []
        for vid in ids:
            site, _, payload = str(vid).partition("|")
            payload = unquote(payload)
            fn = getattr(self, "detail_" + site, None)
            if not fn:
                continue
            try:
                out.append(fn(payload))
            except Exception:
                continue
        return {"list": out}

    def detail_vod(self, site, payload, name, pic, eps, actor="", director="",
                   desc="", remarks=""):
        play = "#".join(esc(t) + "$" + site + "|" + quote(str(p), safe="")
                        for t, p in eps[:EP_CAP])
        d = {"vod_id": site + "|" + quote(str(payload), safe=""),
             "vod_name": clean(name), "vod_pic": pic or "",
             "vod_actor": clean(actor), "vod_director": clean(director),
             "vod_content": clean(desc), "vod_remarks": clean(remarks),
             "vod_play_from": "听书", "vod_play_url": play}
        if site not in self.HLS_SITES:
            d["vod_player"] = "music"
        return d

    def playerContent(self, flag, id, vipFlags):
        site, _, payload = str(id).partition("|")
        payload = unquote(payload)
        fn = getattr(self, "play_" + site, None)
        if not fn:
            return {"parse": 0, "url": payload}
        try:
            r = fn(payload)
        except Exception:
            r = ""
        if isinstance(r, dict):
            r = dict(r)
            if r.get("url"):
                r["url"] = self.audio_hint(r["url"])
            elif not r.get("msg"):
                r["msg"] = "未解析到可用地址（可能付费/无版权，需会员 cookie）"
            r.setdefault("parse", 0)
            return r
        if not r:
            return {"parse": 0, "url": "",
                    "msg": "未解析到可用地址（可能付费/无版权，需会员 cookie）"}
        return {"parse": 0, "url": self.audio_hint(r)}

    def audio_hint(self, url):
        # 宿主按 URL 扩展名决定是否唤起音频播放器(懒人 .m4a 真机已证)。
        # 无扩展名的直链(蜻蜓 redirect/听友 stream/B站音频流等)补 #.mp3
        # 片段提示: 片段不发给服务器, 不影响签名/防盗链; HLS/已有扩展名不动。
        u = str(url or "")
        if not u.startswith("http") or "#" in u:
            return u
        path = u.split("?", 1)[0].lower()
        if re.search(r"\.(mp3|m4a|m4s|aac|flac|ogg|wav)$", path):
            return u
        # 无扩展名直链与 HLS(m3u8) 都补 #.mp3: 全部统一唤起音频播放器
        # (huang 要求 20 站全走音频; HLS 4 站真机重点验, 不行回退此行)
        return u + "#.mp3"

    def isVideoFormat(self, url):
        return bool(re.search(r"\.(mp3|m4a|m4s|aac|flac|ogg|wav|mp4|m3u8)(\?|$)",
                              str(url), re.I))

    def manualVideoCheck(self):
        return False

    def getDependence(self):
        return []

    def localProxy(self, param):
        return {}

    # ---------- 搜索（跨站） ----------
    def searchContent(self, key, quick, pg="1"):
        sites = ["ximalaya", "bili", "tingyou", "qtfm", "bookan", "yuntu",
                 "wypod", "tingshuwang", "qdysw"]
        def one(s):
            fn = getattr(self, "search_" + s, None)
            if not fn:
                return []
            try:
                return fn(key)[:6]
            except Exception:
                return []
        out = []
        with ThreadPoolExecutor(max_workers=6) as ex:
            for r in ex.map(one, sites):
                out.extend(r)
        return {"list": out, "page": pg, "pagecount": 1}

    # ================= 哔哩哔哩 =================
    def bili_h(self):
        ck = self.ext.get("cookie_bili", "")
        buvid = str(uuid.uuid4()).upper() + "infoc"
        return {"Referer": "https://www.bilibili.com/",
                "Cookie": (ck + "; " if ck else "") + "buvid3=" + buvid}

    def bili_search(self, kw, pg):
        j = self.get_json("https://api.bilibili.com/x/web-interface/search/type"
                          "?search_type=video&keyword=%s&page=%d" % (quote(kw), pg),
                          headers=self.bili_h())
        d = j.get("data") or {}
        out = []
        for it in d.get("result") or []:
            pic = it.get("pic") or ""
            if pic.startswith("//"):
                pic = "https:" + pic
            payload = json.dumps({"bvid": it.get("bvid"), "aid": it.get("aid"),
                                  "title": clean(it.get("title")), "pic": pic,
                                  "author": it.get("author")}, ensure_ascii=False)
            out.append(self.book("bili", payload, it.get("title"), pic,
                                 it.get("duration", ""), it.get("author", ""),
                                 desc=it.get("description", "")))
        return out, int(d.get("numPages") or pg)

    def list_bili(self, cat, pg):
        return self.bili_search(cat or "有声小说", pg)

    def search_bili(self, kw):
        return self.bili_search(kw, 1)[0]

    def detail_bili(self, payload):
        info = json.loads(payload)
        j = self.get_json("https://api.bilibili.com/x/player/pagelist?bvid=" + info["bvid"],
                          headers=self.bili_h())
        eps = []
        for p in j.get("data") or []:
            eps.append((p.get("part") or ("P%d" % p.get("page", 1)),
                        "%s|%s" % (info.get("aid"), p.get("cid"))))
        return self.detail_vod("bili", payload, info.get("title"), info.get("pic"),
                               eps, actor=info.get("author", ""))

    def play_bili(self, payload):
        aid, _, cid = payload.partition("|")
        h = self.bili_h()
        j = self.get_json("https://api.bilibili.com/x/player/playurl?avid=%s&cid=%s"
                          "&fnval=16&fourk=0&otype=json" % (aid, cid), headers=h)
        audios = ((j.get("data") or {}).get("dash") or {}).get("audio") or []
        if audios:
            a = min(audios, key=lambda x: x.get("bandwidth") or 0)
            urls = [a.get("baseUrl") or a.get("base_url") or ""] + (a.get("backupUrl") or [])
            url = next((u for u in urls if "bilivideo.com" in u and "mcdn" not in u),
                       urls[0] if urls else "")
            if url:
                return {"parse": 0, "url": url,
                        "header": {"Referer": "https://www.bilibili.com/", "User-Agent": UA_D}}
        j = self.get_json("https://api.bilibili.com/x/player/playurl?avid=%s&cid=%s"
                          "&platform=html5&otype=json&qn=16&type=mp4&html5=1" % (aid, cid),
                          headers=h)
        durl = (j.get("data") or {}).get("durl") or []
        url = durl[0].get("url", "") if durl else ""
        return {"parse": 0, "url": url,
                "header": {"Referer": "https://www.bilibili.com/", "User-Agent": UA_D}}

    # ================= 博看有声 =================
    def bookan_books(self, items):
        return [self.book("bookan", it.get("id"), it.get("name"), it.get("cover", ""),
                          "%s集" % it.get("total", "")) for it in items]

    def list_bookan(self, cat, pg):
        j = self.get_json("https://api.bookan.com.cn/voice/book/list?instance_id=25304"
                          "&page=%d&category_id=%s&num=24" % (pg, cat or "1314"))
        d = j.get("data") or {}
        return self.bookan_books(d.get("list") or []), int(d.get("last_page") or pg)

    def search_bookan(self, kw):
        j = self.get_json("https://es.bookan.com.cn/api/v3/voice/book?instanceId=25304"
                          "&keyword=%s&pageNum=1&limitNum=20" % quote(kw))
        return self.bookan_books((j.get("data") or {}).get("list") or [])

    def detail_bookan(self, payload):
        eps, pg, name, pic = [], 1, "博看有声", ""
        while pg <= 50 and len(eps) < EP_CAP:
            j = self.get_json("https://api.bookan.com.cn/voice/album/units?album_id=%s"
                              "&page=%d&num=20&order=1" % (payload, pg))
            d = j.get("data") or {}
            for it in d.get("list") or []:
                eps.append((it.get("title") or "第%d集" % (len(eps) + 1), it.get("file", "")))
            if pg >= int(d.get("last_page") or pg):
                break
            pg += 1
        return self.detail_vod("bookan", payload, name, pic, eps)

    def play_bookan(self, payload):
        return payload

    # ================= 云图有声 =================
    YUNTU = "https://open-service.yuntuys.com/api/w_ys/book/"
    YUNTU_W = "wechat:07955551-706c-4259-9aa0-db4627dfca57"

    def yuntu_books(self, items):
        return [self.book("yuntu", it.get("bookId"), it.get("bookName"), it.get("cover", ""),
                          "%s章" % it.get("chapters", ""), it.get("anchorName", ""),
                          it.get("authorName", ""), it.get("summary", "")) for it in items]

    def list_yuntu(self, cat, pg):
        j = self.get_json(self.YUNTU + "getBookListByType/%s/%s?pageNum=%d&pageSize=20"
                          % (self.YUNTU_W, cat or "126", pg))
        d = j.get("data") or {}
        total = int(d.get("totalRow") or 0)
        return self.yuntu_books(d.get("list") or []), max(1, (total + 19) // 20)

    def search_yuntu(self, kw):
        j = self.get_json(self.YUNTU + "search/%s/%s?pageSize=20&pageNum=1"
                          % (self.YUNTU_W, quote(kw)))
        return self.yuntu_books((j.get("data") or {}).get("list") or [])

    def detail_yuntu(self, payload):
        eps, pg = [], 1
        while pg <= 5 and len(eps) < EP_CAP:
            j = self.get_json(self.YUNTU + "getChapters/%s/%s/true/asc?pageSize=200&pageNum=%d"
                              % (self.YUNTU_W, payload, pg))
            pq = (j.get("data") or {}).get("pageQuery") or {}
            for it in pq.get("list") or []:
                eps.append((it.get("name") or "第%d章" % (len(eps) + 1), it.get("audioUrl", "")))
            if pg >= int(pq.get("totalPage") or pg):
                break
            pg += 1
        return self.detail_vod("yuntu", payload, "云图有声", "", eps)

    def play_yuntu(self, payload):
        return payload

    # ================= 懒人听书 =================
    def lrts_h(self):
        return {"User-Agent": UA_M, "Referer": "https://m.lrts.me/"}

    def list_lrts(self, cat, pg):
        cat = cat or "11"
        if pg == 1 or ("lrts_ids_" + cat) not in self.cache:
            j = self.get_json("https://m.lrts.me/ajax/getResourceList?dsize=20&entityId=%s"
                              "&entityType=1&pageNum=1&showFilters=1" % cat, headers=self.lrts_h())
            self.cache["lrts_ids_" + cat] = j.get("bookIds") or []
            items = j.get("books") or []
        else:
            ids = self.cache["lrts_ids_" + cat][(pg - 1) * 20: pg * 20]
            j = self.get_json("https://m.lrts.me/ajax/getResourceList?dsize=20&entityId=%s"
                              "&entityType=0&pageNum=0&showFilters=0&page=%d&bookIds=[%s]"
                              % (cat, pg, ",".join(str(i) for i in ids)), headers=self.lrts_h())
            items = j.get("books") or []
        out = []
        for it in items:
            cover = it.get("cover") or ""
            out.append(self.book("lrts", it.get("id"), it.get("name"), cover,
                                 "完本" if it.get("state") == 2 else "连载",
                                 it.get("announcer", ""), it.get("author", ""),
                                 it.get("desc", "")))
        total = len(self.cache.get("lrts_ids_" + cat) or [])
        return out, max(1, (total + 19) // 20)

    def lrts_menu(self, book_id, pg):
        # 接口偶发 status 500 / n1006 服务器繁忙(v3 本机实测武炼巅峰/傲世九重天
        # 详情空即此因), 重试 3 次; pageSize 上限 50, 大了直接 n1006
        for i in range(3):
            try:
                j = self.get_json("https://m.lrts.me/ajax/getBookMenu?bookId=%s&pageNum=%d"
                                  "&pageSize=50&sortType=0" % (book_id, pg),
                                  headers=self.lrts_h(), timeout=12)
                if j.get("list") is not None:
                    return j
            except Exception:
                pass
            time.sleep(0.6 * (i + 1))
        return {}

    def detail_lrts(self, payload):
        if ("lrts_detail_" + payload) in self.cache:
            return self.cache["lrts_detail_" + payload]
        # v2 顺序拉 20 页约 39s(真机慢); v3 先取第1页知总集数, 其余页并发
        first = self.lrts_menu(payload, 1)
        sections = int(first.get("sections") or 0)
        pages = min(20, max(1, (sections + 49) // 50)) if sections else 1
        menus = {1: first}
        if pages > 1:
            with ThreadPoolExecutor(max_workers=8) as ex:
                for pg, j in zip(range(2, pages + 1),
                                 ex.map(lambda p: self.lrts_menu(payload, p),
                                        range(2, pages + 1))):
                    menus[pg] = j
        eps = []
        for pg in range(1, pages + 1):
            for it in menus.get(pg, {}).get("list") or []:
                tag = "" if it.get("payType") == 0 else " [付费]"
                eps.append(((it.get("name") or "第%s集" % it.get("section")) + tag,
                            "%s|%s" % (payload, it.get("section"))))
        info = {}
        try:
            info = self.get_json("https://m.lrts.me/ajax/getBookInfo?id=" + payload,
                                 headers=self.lrts_h(), timeout=12)
        except Exception:
            pass
        extra = info.get("extraInfos") or []
        vod = self.detail_vod("lrts", payload, info.get("name") or "懒人听书",
                               info.get("bestCover") or info.get("cover") or "", eps,
                               actor=info.get("announcer", ""), director=info.get("author", ""),
                               desc=extra[0].get("content", "") if extra else "",
                               remarks="%d集" % sections if sections else "")
        if eps:
            self.cache["lrts_detail_" + payload] = vod
        return vod

    def play_lrts(self, payload):
        book_id, _, section = payload.partition("|")
        j = self.get_json("https://m.lrts.me/ajax/getPlayPath?entityId=%s&entityType=3"
                          "&opType=1&sections=[%s]&type=0" % (book_id, section),
                          headers=self.lrts_h())
        lst = j.get("list") or []
        if lst and lst[0].get("path"):
            return lst[0]["path"]
        # 付费集服务端购买校验: status2 收费章节未购买, 无地址(v3 实测 type0/1
        # 与播放页未登录均无完整地址, 不绕); 填会员 cookie 后同接口可播
        return {"parse": 0, "url": "",
                "msg": "付费章节未购买（%s），需懒人会员 cookie" % (j.get("msg") or "收费章节")}

    # ================= 听友听书 =================
    def tingyou_base(self):
        if "tingyou_base" in self.cache:
            return self.cache["tingyou_base"]
        for base in ["https://api-preview.toulaopao.cc/api",
                     "https://appp.fdhtbz.cn/api", "https://laopaoaappi.oobyvy.vip/api"]:
            try:
                r = self.req(base + "/h5/listening/filters", headers=self.tingyou_h(),
                             timeout=8)
                if r.status_code == 200:
                    self.cache["tingyou_base"] = base
                    return base
            except Exception:
                continue
        return "https://api-preview.toulaopao.cc/api"

    def tingyou_h(self):
        return {"Origin": "https://tingyou.fm", "Referer": "https://tingyou.fm/",
                "x-listening-session": str(uuid.uuid4()),
                "x-listening-timezone": "Asia/Shanghai"}

    def tingyou_books(self, items):
        out = []
        for it in items:
            out.append(self.book("tingyou", it.get("id"), it.get("title"),
                                 it.get("cover_url", ""), "%s集" % it.get("count", ""),
                                 it.get("teller", ""), it.get("author", ""),
                                 it.get("intro") or it.get("description") or ""))
        return out

    def list_tingyou(self, cat, pg):
        base = self.tingyou_base()
        if not cat:
            j = self.get_json(base + "/h5/listening/filters", headers=self.tingyou_h())
            cats = j.get("categories") or []
            cat = str(cats[0].get("id")) if cats else "2"
        j = self.get_json(base + "/h5/listening/category?sort=popular&category=%s&page=%d"
                          % (cat, pg), headers=self.tingyou_h())
        return self.tingyou_books(j.get("data") or []), int(j.get("pages") or pg)

    def search_tingyou(self, kw):
        j = self.req(self.tingyou_base() + "/h5/listening/search", method="POST",
                     headers=self.tingyou_h(), json_body={"keyword": kw, "page": 1}).json()
        return self.tingyou_books(j.get("results") or [])

    def detail_tingyou(self, payload):
        base = self.tingyou_base()
        info = self.get_json(base + "/h5/listening/album/" + payload, headers=self.tingyou_h())
        j = self.get_json(base + "/h5/listening/chapters/" + payload, headers=self.tingyou_h())
        eps = [(c.get("title") or "第%s集" % c.get("index"),
                "%s|%s" % (payload, c.get("index"))) for c in (j.get("chapters") or [])]
        a = info.get("data") or info
        return self.detail_vod("tingyou", payload, a.get("title") or "听友听书",
                               a.get("cover_url", ""), eps, actor=a.get("teller", ""),
                               director=a.get("author", ""), desc=a.get("intro", ""))

    def play_tingyou(self, payload):
        album, _, idx = payload.partition("|")
        j = self.req(self.tingyou_base() + "/h5/listening/play", method="POST",
                     headers=self.tingyou_h(),
                     json_body={"album_id": str(album), "chapter_idx": int(idx)}).json()
        return j.get("play_url", "")

    # ================= 蜻蜓FM =================
    def qtfm_h(self):
        return {"Referer": "https://www.qtfm.cn/"}

    def qtfm_books(self, items):
        return [self.book("qtfm", it.get("id"), it.get("title"), it.get("cover", ""),
                          "", it.get("podcaster", ""), desc=it.get("description", ""))
                for it in items]

    def list_qtfm(self, cat, pg):
        j = self.get_json("https://i.qtfm.cn/capi/neo-channel-filter?category=%s"
                          "&curpage=%d" % (cat or "521", pg), headers=self.qtfm_h())
        d = j.get("data") or {}
        total = int(j.get("total") or d.get("total") or 0)
        return self.qtfm_books(d.get("channels") or []), max(1, (total + 11) // 12)

    def search_qtfm(self, kw):
        j = self.get_json("https://search.qtfm.cn/v3/search?categoryid=0&k=%s&page=1"
                          "&pagesize=20&include=channel_ondemand" % quote(kw),
                          headers=self.qtfm_h())
        docs = ((j.get("data") or {}).get("data") or {}).get("docs") or []
        return self.qtfm_books(docs)

    def detail_qtfm(self, payload):
        j = self.get_json("https://i.qtfm.cn/capi/v3/channel/" + payload, headers=self.qtfm_h())
        d = j.get("data") or {}
        v = d.get("v") or ""
        eps, pg = [], 1
        while pg <= 10 and len(eps) < EP_CAP:
            jj = self.get_json("https://i.qtfm.cn/capi/channel/%s/programs/%s?pagesize=100"
                               "&order=asc&curpage=%d" % (payload, v, pg), headers=self.qtfm_h())
            dd = jj.get("data") or {}
            for p in dd.get("programs") or []:
                tag = "" if p.get("isfree", True) else " [付费]"
                eps.append(((p.get("title") or "节目") + tag, "%s|%s" % (payload, p.get("id"))))
            if pg * 100 >= int(dd.get("total") or 0):
                break
            pg += 1
        pods = d.get("podcasters") or []
        return self.detail_vod("qtfm", payload, d.get("title") or "蜻蜓FM",
                               d.get("cover", ""), eps,
                               actor=pods[0].get("nick_name", "") if pods else "",
                               desc=d.get("description", ""))

    def play_qtfm(self, payload):
        cid, _, pid = payload.partition("|")
        access, qid = "", ""
        ck = self.ext.get("cookie_qt", "")
        m = re.search(r"access_token=([^;]+)", ck)
        if m:
            access = m.group(1)
        m = re.search(r"qingting_id=([^;]+)", ck)
        if m:
            qid = m.group(1)
        path = ("/audiostream/redirect/%s/%s?access_token=%s&device_id=MOBILESITE"
                "&qingting_id=%s&t=%d" % (cid, pid, quote(access), quote(qid),
                                          int(time.time() * 1000)))
        sign = hmac_mod.new(b"7l8CZ)SgZgM_bkrw", path.encode(), hashlib.md5).hexdigest()
        url = "https://audio.qtfm.cn" + path + "&sign=" + sign
        try:  # redirect 链接无扩展名宿主认不出音频; 解析到 .m4a 终点再给
            r = self.req(url, headers={"Range": "bytes=0-1"}, timeout=10)
            if r.url and r.url != url:
                return r.url
        except Exception:
            pass
        return url

    # ================= 央视听音 / CNTV 共用 =================
    def cntv_play(self, guid):
        j = self.get_json("https://vdn.apps.cntv.cn/api/getHttpVideoInfo.do?pid=" + guid,
                          headers={"Referer": "https://tv.cctv.com/"})
        return {"parse": 0, "url": j.get("hls_url", ""),
                "header": {"Referer": "https://tv.cctv.com/"}}

    def list_cctvty(self, cat, pg):
        j = self.get_json("https://api.cntv.cn/newVideoset/getVideoAlbumListByPageIdTvty"
                          "?serviceId=tvty&n=20&p=%d" % pg,
                          headers={"Referer": "https://tv.cctv.com/ty/m/index.shtml"})
        d = j.get("data") or {}
        out = [self.book("cctvty", it.get("id"), it.get("title"), it.get("image", ""),
                         it.get("sc", ""), desc=it.get("brief", ""))
               for it in d.get("list") or []]
        return out, max(1, min(50, (int(d.get("total") or 0) + 19) // 20))

    def detail_cctvty(self, payload):
        eps = []
        for mode in (0, 1):
            pg = 1
            while pg <= 10 and len(eps) < EP_CAP:
                j = self.get_json("https://api.cntv.cn/NewVideo/getVideoListByAlbumIdNew"
                                  "?id=%s&serviceId=tvcctv&mode=%d&pub=1&n=100&sort=asc&p=%d"
                                  % (payload, mode, pg),
                                  headers={"Referer": "https://tv.cctv.com/"})
                d = j.get("data") or {}
                for it in d.get("list") or []:
                    eps.append((it.get("title") or "节目", it.get("guid", "")))
                if pg * 100 >= int(d.get("total") or 0):
                    break
                pg += 1
            if eps:
                break
        info = self.get_json("https://api.cntv.cn/NewVideoset/getVideoAlbumInfo?id=%s"
                             "&serviceId=tvcctv" % payload,
                             headers={"Referer": "https://tv.cctv.com/"})
        d = info.get("data") or {}
        return self.detail_vod("cctvty", payload, d.get("title") or "央视听音",
                               d.get("image", ""), eps, desc=d.get("brief", ""))

    def play_cctvty(self, payload):
        return self.cntv_play(payload)

    # ================= 心理FM =================
    def xinli_h(self):
        return {"User-Agent": UA_M, "Referer": "https://fm.xinli001.com/",
                "X-Requested-With": "XMLHttpRequest"}

    def xinli_parse(self, html):
        out = []
        pat = re.compile(r'href="/(\d+)"[^>]*class="broadcast"><img src="([^"]+)"'
                         r'.*?class="broadcast broadcast_title">([^<]+)</a>'
                         r'(?:<span>主播\s*([^<]*)</span>)?', re.S)
        for m in pat.finditer(html):
            pic = m.group(2).split("!")[0]
            out.append(self.book("xinli", m.group(1), m.group(3), pic,
                                 actor=m.group(4) or ""))
        return out

    def list_xinli(self, cat, pg):
        tag, _, name = (cat or "bed|睡前").partition("|")
        page = tag if pg == 1 else str(pg)
        html = self.get_text("https://fm.xinli001.com/tagshow?p=%s&page=%s&n=%s"
                             % (tag, page, quote(name)), headers=self.xinli_h())
        return self.xinli_parse(html), pg + 1

    def detail_xinli(self, payload):
        j = self.get_json("https://fm.xinli001.com/broadcast?pk=" + payload,
                          headers=self.xinli_h())
        d = j.get("data") or {}
        eps = [(d.get("title") or "本期", payload)]
        jid = d.get("jingxuan_id") or 0
        if jid:
            try:
                q = self.get_json("https://fm.xinli001.com/broadcast-pk-list?pk=%s&id=%s"
                                  % (payload, jid), headers=self.xinli_h())
                for pk in (q.get("data") or [])[:30]:
                    if str(pk) == str(payload):
                        continue
                    try:
                        jj = self.get_json("https://fm.xinli001.com/broadcast?pk=%s" % pk,
                                           headers=self.xinli_h())
                        dd = jj.get("data") or {}
                        if dd.get("title"):
                            eps.append((dd["title"], str(pk)))
                    except Exception:
                        continue
            except Exception:
                pass
        return self.detail_vod("xinli", payload, d.get("title") or "心理FM",
                               d.get("cover", ""), eps, actor=d.get("speak", ""),
                               desc=d.get("content", ""))

    def play_xinli(self, payload):
        j = self.get_json("https://fm.xinli001.com/broadcast?pk=" + payload,
                          headers=self.xinli_h())
        return {"parse": 0, "url": (j.get("data") or {}).get("url", ""),
                "header": {"Referer": "https://fm.xinli001.com/"}}

    # ================= 网易云（播客+音乐） =================
    def wy_h(self):
        h = {"Referer": "https://music.163.com/"}
        if self.ext.get("cookie_163"):
            h["Cookie"] = self.ext["cookie_163"]
        return h

    def wy_play_url(self, song_id):
        url = ""
        try:
            j = self.get_json("https://music.163.com/api/song/enhance/player/url/v1"
                              "?ids=[%s]&level=standard&encodeType=mp3" % song_id,
                              headers=self.wy_h())
            d = j.get("data") or []
            url = d[0].get("url", "") if d else ""
            trial = (d[0].get("freeTrialInfo") if d else None)
        except Exception:
            trial = None
        if not url:  # 旧版接口兜底
            try:
                j = self.get_json("https://music.163.com/api/song/enhance/player/url"
                                  "?id=%s&ids=[%s]&br=128000" % (song_id, song_id),
                                  headers=self.wy_h())
                d = j.get("data") or []
                url = d[0].get("url", "") if d else ""
            except Exception:
                pass
        if url and url.startswith("http://"):
            url = "https://" + url[7:]
        if not url:
            return {"parse": 0, "url": "",
                    "msg": "无版权/会员歌曲，匿名无地址（ext 填 cookie_163）"}
        r = {"parse": 0, "url": url,
             "header": {"Referer": "https://music.163.com/"}}
        if trial:
            r["msg"] = "会员歌曲试听片段"
        return r

    def wypod_books(self, items):
        out = []
        for it in items:
            pic = (it.get("picUrl") or "") + "?param=300y300" if it.get("picUrl") else ""
            out.append(self.book("wypod", it.get("id"), it.get("name"), pic,
                                 "%s期" % it.get("programCount", ""),
                                 (it.get("dj") or {}).get("nickname", ""),
                                 desc=it.get("desc", "")))
        return out

    def list_wypod(self, cat, pg):
        j = self.get_json("https://music.163.com/api/djradio/hot?cateId=%s&limit=30&offset=%d"
                          % (cat or "10001", (pg - 1) * 30), headers=self.wy_h())
        return self.wypod_books(j.get("djRadios") or []), pg + (1 if j.get("hasMore") else 0)

    def search_wypod(self, kw):
        j = self.get_json("https://music.163.com/api/search/get?s=%s&type=1009&limit=30&offset=0"
                          % quote(kw), headers=self.wy_h())
        return self.wypod_books((j.get("result") or {}).get("djRadios") or [])

    def detail_wypod(self, payload):
        info = self.get_json("https://music.163.com/api/djradio/get?id=" + payload,
                             headers=self.wy_h())
        radio = info.get("djRadio") or {}
        eps, offset = [], 0
        while offset < EP_CAP:
            j = self.get_json("https://music.163.com/api/dj/program/byradio?radioId=%s"
                              "&limit=200&offset=%d&asc=true" % (payload, offset),
                              headers=self.wy_h())
            for p in j.get("programs") or []:
                sid = (p.get("mainSong") or {}).get("id") or p.get("mainTrackId")
                eps.append((p.get("name") or "节目", str(sid)))
            if not j.get("more"):
                break
            offset += 200
        pic = (radio.get("picUrl") or "") + "?param=300y300" if radio.get("picUrl") else ""
        return self.detail_vod("wypod", payload, radio.get("name") or "网易云播客", pic,
                               eps, actor=(radio.get("dj") or {}).get("nickname", ""),
                               desc=radio.get("desc", ""))

    def play_wypod(self, payload):
        return self.wy_play_url(payload)

    def list_wymusic(self, cat, pg):
        cat = cat or "rec"
        if cat == "rec":
            j = self.get_json("https://music.163.com/api/personalized/playlist?limit=30",
                              headers=self.wy_h())
            items = j.get("result") or []
            return [self.book("wymusic", "pl|%s" % it.get("id"), it.get("name"),
                              it.get("picUrl", ""), "%s首" % it.get("trackCount", ""))
                    for it in items], 1
        if cat == "top":
            j = self.get_json("https://music.163.com/api/toplist", headers=self.wy_h())
            return [self.book("wymusic", "pl|%s" % it.get("id"), it.get("name"),
                              it.get("coverImgUrl", ""), "%s首" % it.get("trackCount", ""))
                    for it in j.get("list") or []], 1
        j = self.get_json("https://music.163.com/api/playlist/list?cat=%s&order=hot"
                          "&limit=30&offset=%d" % (quote(cat), (pg - 1) * 30),
                          headers=self.wy_h())
        return [self.book("wymusic", "pl|%s" % it.get("id"), it.get("name"),
                          it.get("coverImgUrl", ""), "%s首" % it.get("trackCount", ""),
                          (it.get("creator") or {}).get("nickname", ""))
                for it in j.get("playlists") or []], pg + (1 if j.get("more") else 0)

    def detail_wymusic(self, payload):
        kind, _, pid = payload.partition("|")
        if kind == "al":
            j = self.get_json("https://music.163.com/api/v1/album/" + pid, headers=self.wy_h())
            al = j.get("album") or {}
            eps = [(s.get("name") or "歌曲", str(s.get("id"))) for s in j.get("songs") or []]
            return self.detail_vod("wymusic", payload, al.get("name") or "专辑",
                                   al.get("picUrl", ""), eps, desc=al.get("description", ""))
        j = self.get_json("https://music.163.com/api/v6/playlist/detail?id=%s&n=1000" % pid,
                          headers=self.wy_h())
        pl = j.get("playlist") or {}
        ids = [str(t.get("id")) for t in pl.get("trackIds") or []][:500]
        eps = []
        for i in range(0, len(ids), 100):
            chunk = ids[i:i + 100]
            body = {"c": json.dumps([{"id": x} for x in chunk])}
            jj = self.req("https://music.163.com/api/v3/song/detail", method="POST",
                          headers=dict(self.wy_h(),
                                       **{"Content-Type": "application/x-www-form-urlencoded"}),
                          data=body).json()
            privs = {str(p.get("id")): p for p in jj.get("privileges") or []}
            for s in jj.get("songs") or []:
                ars = "/".join(a.get("name", "") for a in s.get("ar") or [])
                p = privs.get(str(s.get("id"))) or {}
                tag = ""
                if p.get("st") == -100:
                    tag = " [无版权]"
                elif s.get("fee") == 1:
                    tag = " [VIP]"
                eps.append(("%s - %s%s" % (s.get("name", ""), ars, tag), str(s.get("id"))))
        return self.detail_vod("wymusic", payload, pl.get("name") or "歌单",
                               pl.get("coverImgUrl", ""), eps,
                               actor=(pl.get("creator") or {}).get("nickname", ""),
                               desc=pl.get("description", ""))

    def play_wymusic(self, payload):
        return self.wy_play_url(payload)

    # ================= 百家讲坛 =================
    BJJT = "TOPC1451557052519584"

    def bjjt_year(self, year):
        key = "bjjt_" + str(year)
        if key in self.cache:
            return self.cache[key]
        items, pg = [], 1
        while pg <= 10:
            j = self.get_json("https://api.cntv.cn/NewVideo/getVideoListByColumn?id=%s"
                              "&n=100&sort=asc&d=%s&mode=0&serviceId=tvcctv&p=%d"
                              % (self.BJJT, year, pg),
                              headers={"Referer": "https://tv.cctv.com/lm/bjjt/index.shtml"})
            d = j.get("data") or {}
            for it in d.get("list") or []:
                title = clean(it.get("title"))
                if title.startswith("[") or not it.get("guid"):
                    continue
                items.append(it)
            if pg * 100 >= int(d.get("total") or 0):
                break
            pg += 1
        self.cache[key] = items
        return items

    def bjjt_series(self, title):
        t = re.sub(r"^《?百家讲坛》?\s*", "", clean(title))
        m = re.split(r"[（(]\s*[一二三四五六七八九十百零\d]+\s*[）)]|第\s*\d+\s*[集期]|[①-⑳]", t)
        return m[0].strip(" ：:·-") or t

    def list_bjjt(self, cat, pg):
        year = cat or str(time.localtime().tm_year)
        groups = {}
        for it in self.bjjt_year(year):
            groups.setdefault(self.bjjt_series(it.get("title")), []).append(it)
        out = []
        for name, items in groups.items():
            out.append(self.book("bjjt", "%s|%s" % (year, name), name,
                                 items[0].get("image", ""), "%d期" % len(items),
                                 desc=items[0].get("brief", "")))
        return out, 1

    def detail_bjjt(self, payload):
        year, _, name = payload.partition("|")
        items = [it for it in self.bjjt_year(year)
                 if self.bjjt_series(it.get("title")) == name]
        eps = [(clean(it.get("title")), it.get("guid", "")) for it in items]
        pic = items[0].get("image", "") if items else ""
        return self.detail_vod("bjjt", payload, name, pic, eps)

    def play_bjjt(self, payload):
        return self.cntv_play(payload)

    # ================= 新闻联播 =================
    XWLB = "TOPC1451528971114112"

    def xwlb_items(self, params):
        j = self.get_json("https://api.cntv.cn/NewVideo/getVideoListByColumn?id=%s"
                          "&serviceId=tvcctv&%s" % (self.XWLB, params),
                          headers={"Referer": "https://tv.cctv.com/lm/xwlb/index.shtml"})
        return (j.get("data") or {}).get("list") or []

    def list_xwlb(self, cat, pg):
        items = self.xwlb_items("n=40&sort=desc&mode=0&p=%d" % pg)
        seen, out = set(), []
        for it in items:
            m = re.search(r"(\d{4})[-/]?(\d{2})[-/]?(\d{2})",
                          (it.get("title") or "") + (it.get("time") or ""))
            if not m:
                continue
            day = "".join(m.groups())
            if day in seen:
                continue
            seen.add(day)
            out.append(self.book("xwlb", day, "新闻联播 %s-%s-%s" % m.groups(),
                                 it.get("image", "")))
        return out, pg + 1

    def detail_xwlb(self, payload):
        items = self.xwlb_items("n=100&sort=asc&mode=2&p=1&d=" + payload)
        eps = [(clean(it.get("title")), it.get("guid", "")) for it in items
               if it.get("guid") and it.get("length") != "00:00:00"]
        pic = items[0].get("image", "") if items else ""
        return self.detail_vod("xwlb", payload, "新闻联播 " + payload, pic, eps)

    def play_xwlb(self, payload):
        return self.cntv_play(payload)

    # ================= 单田芳评书网 =================
    def list_pingshu5(self, cat, pg):
        html = self.get_text("https://www.pingshu5.net/%s/" % (cat or "pbook"),
                             encoding="utf-8")
        out, seen = [], set()
        for m in re.finditer(r'<a href="(/[^"]+/)"[^>]*title="([^"]+)"[^>]*>\s*'
                             r'<img[^>]+src="([^"]+)"', html):
            if m.group(1) in seen:
                continue
            seen.add(m.group(1))
            out.append(self.book("pingshu5", urljoin("https://www.pingshu5.net/", m.group(1)),
                                 m.group(2), m.group(3)))
        return out, 1

    def detail_pingshu5(self, payload):
        html = self.get_text_retry(payload, encoding="utf-8", timeout=15)
        name_m = re.search(r"<title>([^<]+)</title>", html)
        sec = html[html.find('book-list') if 'book-list' in html else 0:]
        items = []
        for m in re.finditer(r'<a[^>]+href="([^"]+\.html)"[^>]*>([^<]+)</a>', sec):
            title = clean(m.group(2))
            num = re.search(r"第(\d+)[回集]", title)
            if num:
                items.append((int(num.group(1)), title, urljoin(payload, m.group(1))))
        if not items:  # 集名无第X回的书兜底: 全部 .html 链接按出现顺序
            seen = set()
            for m in re.finditer(r'<a[^>]+href="([^"]+\.html)"[^>]*>([^<]+)</a>', sec):
                u = urljoin(payload, m.group(1))
                if u in seen or u == payload:
                    continue
                seen.add(u)
                items.append((len(items) + 1, clean(m.group(2)), u))
        items = sorted({u: (n, t) for n, t, u in items}.items(),
                       key=lambda kv: kv[1][0])
        eps = [(t, u) for u, (n, t) in items]
        pic_m = re.search(r'<img[^>]+src="([^"]+)"', html)
        return self.detail_vod("pingshu5", payload,
                               clean(name_m.group(1)) if name_m else "单田芳评书网",
                               urljoin(payload, pic_m.group(1)) if pic_m else "", eps)

    def play_pingshu5(self, payload):
        html = self.get_text_retry(payload, encoding="utf-8", timeout=15)
        m = re.search(r'<audio[^>]*>(?:\s*<source[^>]+src="([^"]+)")?|'
                      r'<audio[^>]+src="([^"]+)"', html)
        url = ""
        if m:
            url = m.group(1) or m.group(2) or ""
        if not url:
            m = re.search(r'<source[^>]+src="([^"]+)"', html)
            url = m.group(1) if m else ""
        if url:
            return {"parse": 0, "url": urljoin(payload, url),
                    "header": {"Referer": "https://www.pingshu5.net/", "User-Agent": UA_D}}
        return {"parse": 0, "url": "", "msg": "单田芳播放地址解析失败，请重试"}

    # ================= 声音巴士 =================
    def list_vbus(self, cat, pg):
        html = self.get_text("https://vbus.cc/%s/%d" % (cat or "recommend", pg),
                             headers={"User-Agent": UA_M})
        out = []
        for m in re.finditer(r'<li[^>]*>.*?<h3[^>]*>\s*<a[^>]+href="(/v/[^"]+)"[^>]*>([^<]+)</a>'
                             r'(.*?)</li>', html, re.S):
            meta = re.findall(r"<a[^>]*>([^<]+)</a>", m.group(3))
            out.append(self.book("vbus", "https://vbus.cc" + m.group(1), m.group(2),
                                 "https://via.placeholder.com/300x300?text=vbus",
                                 actor=meta[0] if meta else ""))
        return out, pg + (1 if "下一页" in html else 0)

    def detail_vbus(self, payload):
        html = self.get_text(payload, headers={"User-Agent": UA_M})
        name_m = re.search(r"<title>([^<]+)</title>", html)
        src = re.search(r'<(?:source|audio)[^>]+src="([^"]+)"', html)
        eps = [("播放", urljoin(payload, src.group(1)) if src else payload)]
        return self.detail_vod("vbus", payload,
                               clean(name_m.group(1)) if name_m else "声音巴士",
                               "https://via.placeholder.com/300x300?text=vbus", eps)

    def play_vbus(self, payload):
        return payload.replace("www.vbus.cc", "vbus.cc")

    # ================= 听书网 =================
    def tingshuwang_parse(self, html):
        out = []
        for m in re.finditer(r'<li[^>]*>.*?<div class="cover">.*?<img[^>]+src="([^"]+)"'
                             r'.*?<h5>\s*<a href="([^"]+)"[^>]*>([^<]+)</a>(.*?)</li>',
                             html, re.S):
            author = re.search(r'class="author"[^>]*>.*?<a[^>]*>([^<]+)</a>', m.group(4), re.S)
            intro = re.search(r'class="intro"[^>]*>([^<]+)<', m.group(4))
            out.append(self.book("tingshuwang", urljoin("https://m.tingshuwang.cc/", m.group(2)),
                                 m.group(3), m.group(1),
                                 actor=author.group(1) if author else "",
                                 desc=intro.group(1) if intro else ""))
        if not out:
            for m in re.finditer(r'<h5>\s*<a href="(/book/[^"]+)"[^>]*>([^<]+)</a>', html):
                out.append(self.book("tingshuwang",
                                     urljoin("https://m.tingshuwang.cc/", m.group(1)),
                                     m.group(2)))
        return out

    def list_tingshuwang(self, cat, pg):
        cat = cat or ""
        page = "index.html" if pg == 1 else "index_%d.html" % pg
        html = self.get_text("https://m.tingshuwang.cc/book/%s%s" % (cat, page),
                             headers={"User-Agent": UA_M,
                                      "Referer": "https://m.tingshuwang.cc/"})
        m = re.search(r"当前:\s*\d+/(\d+)", html)
        return self.tingshuwang_parse(html), int(m.group(1)) if m else pg

    def search_tingshuwang(self, kw):
        html = self.get_text("https://m.tingshuwang.cc/so/%s/" % quote(kw),
                             headers={"User-Agent": UA_M,
                                      "Referer": "https://m.tingshuwang.cc/"})
        return self.tingshuwang_parse(html)

    def detail_tingshuwang(self, payload):
        html = self.get_text(payload, headers={"User-Agent": UA_M,
                                               "Referer": "https://m.tingshuwang.cc/"})
        name_m = re.search(r'class="bookname"[^>]*>([^<]+)<', html)
        pic_m = re.search(r'class="book-details".*?<img[^>]+src="([^"]+)"', html, re.S)
        eps = []
        sec = re.search(r'class="chapter-list-data".*?</ul>', html, re.S)
        block = sec.group(0) if sec else ""
        items = []
        for m in re.finditer(r'<a href="([^"]+)"[^>]*>([^<]+)</a>', block):
            num = re.search(r"/(\d+)\.html", m.group(1))
            items.append((int(num.group(1)) if num else 0,
                          clean(m.group(2)), urljoin(payload, m.group(1))))
        items.sort(key=lambda x: x[0])
        eps = [(t, u) for _, t, u in items]
        return self.detail_vod("tingshuwang", payload,
                               clean(name_m.group(1)) if name_m else "听书网",
                               pic_m.group(1) if pic_m else "", eps)

    def play_tingshuwang(self, payload):
        url = ""
        for i in range(3):
            try:
                html = self.get_text(payload, headers={"User-Agent": UA_M,
                                     "Referer": "https://m.tingshuwang.cc/"}, timeout=12)
                m = re.search(r"videourl\s*:\s*'([^']*)'", html) or \
                    re.search(r'videourl\s*:\s*"([^"]*)"', html)
                url = m.group(1) if m else ""
                if url:
                    break
            except Exception:
                pass
            time.sleep(0.6 * (i + 1))
        if url.startswith("//"):
            url = "https:" + url
        if not url.startswith("http"):
            return {"parse": 0, "url": "", "msg": "听书网播放地址解析失败，请重试"}
        # v2 对 videotype=tc 直接返空(真机播放地址加载失败之一); v3 只要是
        # http 直链就给, 带移动 UA+Referer 防盗链头
        return {"parse": 0, "url": url,
                "header": {"Referer": "https://m.tingshuwang.cc/", "User-Agent": UA_M}}

    # ================= 起点有声网（ptcms） =================
    QD = "https://www.qdysw.com"

    def qdysw_parse(self, html):
        out = []
        for m in re.finditer(r'class="thumb" href="(/book/\d+\.html)" title="([^"]+)"'
                             r'.*?<img[^>]+data-original="([^"]+)"(.*?)</li>', html, re.S):
            author = re.search(r'class="book-author".*?<a[^>]*>([^<]+)</a>', m.group(4), re.S)
            desc = re.search(r'class="list-book-des"[^>]*>([^<]+)<', m.group(4))
            title = re.sub(r"有声小说$", "", clean(m.group(2)))
            out.append(self.book("qdysw", urljoin(self.QD, m.group(1)), title,
                                 urljoin(self.QD, m.group(3)),
                                 actor=author.group(1) if author else "",
                                 desc=desc.group(1) if desc else ""))
        return out

    def list_qdysw(self, cat, pg):
        cat = cat or "all"
        url = (self.QD + "/book/%s/lastupdate.html" % cat if pg == 1
               else self.QD + "/book/%s/lastupdate/%d.html" % (cat, pg))
        html = self.get_text(url)
        return self.qdysw_parse(html), pg + (1 if "下页" in html or "下一页" in html else 0)

    def search_qdysw(self, kw):
        r = self.req(self.QD + "/search.html", method="POST",
                     headers={"Referer": self.QD + "/", "Origin": self.QD},
                     data={"searchword": kw})
        return self.qdysw_parse(r.text)

    def detail_qdysw(self, payload):
        html = self.get_text(payload)
        name_m = re.search(r"<title>([^<]+)</title>", html)
        dir_m = re.search(r'class="dirurl"[^>]+href="([^"]+)"', html) or \
            re.search(r'href="([^"]+)"[^>]+class="dirurl"', html)
        eps = []
        if dir_m:
            dir_url = urljoin(payload, dir_m.group(1))
            pg = 1
            while pg <= 10 and len(eps) < EP_CAP:
                url = dir_url if pg == 1 else dir_url + "?page=%d" % pg
                dh = self.get_text(url, headers={"Referer": payload})
                sec = re.search(r'id="playlist".*?</ul>', dh, re.S)
                block = sec.group(0) if sec else ""
                found = re.findall(r"<a[^>]+href=['\"]([^'\"]+)['\"][^>]*>([^<]+)</a>", block)
                for href, title in found:
                    title = re.sub(r"[_\s]*催更.*$", "", clean(title))
                    eps.append((title, urljoin(url, href)))
                if len(found) < 50:
                    break
                pg += 1
        pic_m = re.search(r'class="thumb"[^>]*>\s*<img[^>]+(?:data-original|src)="([^"]+)"', html) or \
            re.search(r'<img[^>]+(?:data-original|src)="([^"]+)"[^>]*class="[^"]*cover', html)
        name = clean(name_m.group(1)) if name_m else "起点有声网"
        name = re.sub(r"有声小说.*$", "", name).strip(" -") or name
        eps = [(t, u) for t, u in eps if t.lower() not in ("source", "播放源", "线路")]
        return self.detail_vod("qdysw", payload, name,
                               urljoin(payload, pic_m.group(1)) if pic_m else "", eps)

    def play_qdysw(self, payload):
        # 站点慢/偶发超时(v3 本机实测), 全程重试; 赋值求值迭代到稳定
        # (变量定义顺序不一时 v2 会截断成 .../0001 无 .mp3/sign)
        for attempt in range(3):
            try:
                html = self.get_text(payload, timeout=20)
                m = re.search(r'<iframe[^>]+src="([^"]*player\.html[^"]*)"', html)
                if not m:
                    continue
                player_url = urljoin(payload, m.group(1).replace("&amp;", "&"))
                ph = self.get_text(player_url, headers={"Referer": payload}, timeout=20)
                assigns = {}
                for _ in range(4):
                    changed = False
                    for am in re.finditer(
                            r"(\w+)\s*=\s*((?:'[^']*'\s*(?:\+\s*(?:'[^']*'|\w+)\s*)*))", ph):
                        parts = re.findall(r"'([^']*)'|(\w+)", am.group(2))
                        val = "".join(p[0] if p[0] else assigns.get(p[1], "")
                                      for p in parts)
                        if assigns.get(am.group(1)) != val:
                            assigns[am.group(1)] = val
                            changed = True
                    if not changed:
                        break
                url = ""
                mm = re.search(r"mp3\s*:\s*''\s*\+\s*(\w+)", ph) or \
                    re.search(r"mp3\s*:\s*(\w+)", ph)
                if mm:
                    url = assigns.get(mm.group(1), "")
                if not (url.startswith("http") and ".mp3" in url):
                    cands = [v for v in assigns.values()
                             if v.startswith("http") and ".mp3" in v]
                    url = max(cands, key=len) if cands else ""
                if not url:
                    dm = re.search(r"https?://[^\s'\"]+\.mp3[^\s'\"]*", ph)
                    url = dm.group(0) if dm else ""
                if url:
                    return {"parse": 0, "url": url,
                            "header": {"Referer": self.QD + "/", "User-Agent": UA_D}}
            except Exception:
                pass
            time.sleep(0.8 * (attempt + 1))
        return {"parse": 0, "url": "", "msg": "起点播放地址解析失败（站点慢），请重试"}

    # ================= 电台网 =================
    def list_diantai(self, cat, pg):
        html = self.get_text("https://www.diantaiwang.com/%s/" % (cat or "yangguang"),
                             headers={"Referer": "https://www.diantaiwang.com/"},
                             encoding="gbk")
        out, seen = [], set()
        for m in re.finditer(r'<a href="([^"]*/fm/[^"/]+\.html)"[^>]*>([^<]+)</a>', html):
            url = urljoin("https://www.diantaiwang.com/", m.group(1))
            if url in seen:
                continue
            seen.add(url)
            out.append(self.book("diantai", url, m.group(2),
                                 "https://via.placeholder.com/300x300?text=FM",
                                 remarks="直播"))
        return out, 1

    def detail_diantai(self, payload):
        slug = re.search(r"/fm/([^/]+)\.html", payload)
        name = slug.group(1) if slug else "电台"
        pic = "https://via.placeholder.com/300x300?text=FM"
        try:
            html = self.get_text(payload, headers={"Referer": "https://www.diantaiwang.com/"},
                                 encoding="gbk", timeout=12)
            t = re.search(r"<title>([^<]+)</title>", html)
            if t:
                name = clean(t.group(1)).split("_")[0].split("-")[0].strip() or name
            imgs = [i for i in re.findall(r'<img[^>]+src="([^"]+)"', html)
                    if "logo" not in i]
            if imgs:
                pic = urljoin(payload, imgs[0])
        except Exception:
            pass
        return self.detail_vod("diantai", payload, name, pic, [("直播", payload)],
                               remarks="直播")

    def play_diantai(self, payload):
        slug = re.search(r"/fm/([^/]+)\.html", payload).group(1)
        html = self.get_text("https://www.diantaiwang.com/radio/%s.html" % slug,
                             headers={"Referer": payload}, encoding="gbk")
        for pat in [r'<audio[^>]+src="([^"]+)"', r'var\s+vvid\s*=\s*"([^"]+)"',
                    r"var\s+video\s*=\s*\[\s*'([^']+)'",
                    r'(https?://[^\s"\']+\.(?:m3u8|mp3|aac|flv)[^\s"\']*)']:
            m = re.search(pat, html)
            if m:
                url = m.group(1)
                if url.startswith("//"):
                    url = "https:" + url
                # 央广等流带 Referer 反而 403(v3 本机实测), 不带头直连
                return {"parse": 0, "url": url, "header": {"User-Agent": UA_D}}
        return {"parse": 0, "url": "", "msg": "电台直播地址解析失败，请重试"}

    # ================= 评书/相声随身听（Z-Blog + APlayer） =================
    def aplayer_tracks(self, html):
        out = []
        for m in re.finditer(r'name:\s*"((?:[^"\\]|\\.)*)"\s*,\s*artist:\s*"((?:[^"\\]|\\.)*)"'
                             r'\s*,\s*url:\s*"([^"]+)"', html):
            url = m.group(3).replace("\\/", "/")
            if url.startswith("//"):
                url = "https:" + url
            out.append((clean(m.group(1)), url))
        if not out:
            for m in re.finditer(r"name:\s*'([^']*)'\s*,\s*artist:\s*'([^']*)'"
                                 r"\s*,\s*url:\s*'([^']+)'", html):
                url = m.group(3).replace("\\/", "/")
                if url.startswith("//"):
                    url = "https:" + url
                out.append((clean(m.group(1)), url))
        return out

    def cf_retry_text(self, url, marker="post_list"):
        # 两站 CF 人机验证(One moment)间歇拦截, 原 JS 靠 WebView 过验证;
        # py 无 WebView, 只能移动 UA+会话 cookie+多次重试碰放行(v3 本机:
        # psmp3 列表曾通/详情被拦, xsmp3 全拦; 真机国内 IP 放行率更高)
        html = ""
        for i in range(6):
            try:
                html = self.get_text(url, headers={"User-Agent": UA_M}, timeout=15)
            except Exception:
                html = ""
            if marker in html and "One moment" not in html:
                break
            time.sleep(1 + i)
        return html

    def list_psmp3(self, cat, pg):
        cat = cat or "stf"
        html = self.cf_retry_text("https://www.psmp3.com/%s.html" % cat, "psmp3.com/")
        out, seen = [], set()
        for m in re.finditer(r'href="(https://www\.psmp3\.com/%s-[a-z0-9]+\.html)"[^>]*>([^<]*)</a>'
                             % cat, html):
            if m.group(1) in seen:
                continue
            seen.add(m.group(1))
            title = clean(m.group(2)) or m.group(1).rsplit("/", 1)[-1][:-5]
            out.append(self.book("psmp3", m.group(1), title,
                                 "https://www.psmp3.com/zb_users/theme/Jz52_zbpcool/style/images/noimg.png"))
        return out, 1

    def detail_psmp3(self, payload):
        html = self.cf_retry_text(payload)
        parts = []
        for m in re.finditer(r'class="post_list_li".*?<h2>\s*<a href="([^"]+)"', html, re.S):
            parts.append(urljoin(payload, m.group(1)))
        def part_no(u):
            mm = re.search(r"-(\d+)\.html$", u)
            return int(mm.group(1)) if mm else 0
        parts = sorted(set(parts), key=part_no)
        eps = []
        if parts:
            with ThreadPoolExecutor(max_workers=4) as ex:
                for tracks in ex.map(
                        lambda p: self.aplayer_tracks(self.cf_retry_text(p, "audio.psmp3")),
                        parts[:20]):
                    eps.extend(tracks)
                    if len(eps) >= EP_CAP:
                        break
        if not eps:
            eps = self.aplayer_tracks(html)
        name_m = re.search(r"<title>([^<]+)</title>", html)
        return self.detail_vod("psmp3", payload,
                               clean(name_m.group(1)) if name_m else "评书随身听",
                               "https://www.psmp3.com/zb_users/theme/Jz52_zbpcool/style/images/noimg.png",
                               eps)

    def play_psmp3(self, payload):
        return {"parse": 0, "url": payload,
                "header": {"Referer": "https://www.psmp3.com/", "User-Agent": UA_D}}

    def list_xsmp3(self, cat, pg):
        cat = cat or "gdg"
        if cat == "page":
            url = "https://www.xsmp3.com/page/%d.html" % pg
        else:
            url = ("https://www.xsmp3.com/%s.html" % cat if pg == 1
                   else "https://www.xsmp3.com/%s/%d.html" % (cat, pg))
        html = self.cf_retry_text(url)
        out = []
        for m in re.finditer(r'class="post_list_li".*?<h2>\s*<a href="(https://www\.xsmp3\.com/[a-z0-9-]+/[^"]+\.html)"[^>]*>([^<]+)</a>',
                             html, re.S):
            title = clean(m.group(2))
            mm = re.match(r"^(.*?)《(.+?)》", title)
            name = mm.group(2) if mm else title
            actor = mm.group(1) if mm else ""
            out.append(self.book("xsmp3", m.group(1), name,
                                 "https://www.xsmp3.com/zb_users/theme/Jz52_zbpcool/style/images/noimg.png",
                                 actor=actor))
        return out, pg + (1 if "下一页" in html else 0)

    def detail_xsmp3(self, payload):
        html = self.cf_retry_text(payload, "audio.xsmp3")
        name_m = re.search(r"<h1[^>]*>([^<]+)</h1>", html)
        title = clean(name_m.group(1)) if name_m else "相声随身听"
        mm = re.match(r"^(.*?)《(.+?)》", title)
        eps = self.aplayer_tracks(html)
        return self.detail_vod("xsmp3", payload, mm.group(2) if mm else title,
                               "https://www.xsmp3.com/zb_users/theme/Jz52_zbpcool/style/images/noimg.png",
                               eps, actor=mm.group(1) if mm else "")

    def play_xsmp3(self, payload):
        return {"parse": 0, "url": payload,
                "header": {"Referer": "https://www.xsmp3.com/", "User-Agent": UA_D}}

    # ================= 喜马拉雅 =================
    def xm_h(self):
        h = {"Referer": "https://www.ximalaya.com/"}
        if self.ext.get("cookie_xm"):
            h["Cookie"] = self.ext["cookie_xm"]
        return h

    def xm_pic(self, pic):
        pic = pic or ""
        if pic.startswith("//"):
            pic = "https:" + pic
        elif pic.startswith("http://"):
            pic = "https://" + pic[7:]
        return pic.split("!")[0]

    def xm_books(self, items):
        out = []
        for it in items:
            out.append(self.book("ximalaya", it.get("albumId"), it.get("title"),
                                 self.xm_pic(it.get("coverPath") or it.get("cover_path")),
                                 "%s集" % (it.get("trackCount") or it.get("tracks") or ""),
                                 it.get("anchorName") or it.get("nickname") or "",
                                 desc=it.get("intro") or ""))
        return out

    def list_ximalaya(self, cat, pg):
        j = {}
        for i in range(3):
            try:
                j = self.get_json("https://www.ximalaya.com/revision/category/queryCategoryPageAlbums"
                                  "?category=%s&subcategory=&meta=&sort=0&page=%d&perPage=30"
                                  % (cat or "youshengshu", pg), headers=self.xm_h(), timeout=12)
                if (j.get("data") or {}).get("albums"):
                    break
            except Exception:
                pass
            time.sleep(0.6 * (i + 1))
        d = j.get("data") or {}
        total = int(d.get("total") or 0)
        return self.xm_books(d.get("albums") or []), min(50, max(1, (total + 29) // 30))

    def search_ximalaya(self, kw):
        j = self.get_json("https://search.ximalaya.com/front/v1?core=album&kw=%s&page=1"
                          "&rows=20&spellchecker=true&condition=relation&device=android"
                          "&version=9.0.75" % quote(kw), headers=self.xm_h())
        docs = (j.get("response") or {}).get("docs") or []
        for it in docs:
            it["albumId"] = it.get("id")
        return self.xm_books(docs)

    def detail_ximalaya(self, payload):
        eps, pg, alb = [], 1, {}
        while pg <= 5 and len(eps) < EP_CAP:
            j = self.get_json("https://mobile.ximalaya.com/mobile/others/ca/album/track/"
                              "%s/true/%d/200" % (payload, pg), headers=self.xm_h())
            if not alb:
                alb = j.get("album") or {}
            tracks = j.get("tracks") or {}
            lst = tracks.get("list") or []
            for t in lst:
                tag = " [付费]" if t.get("isPaid") and not t.get("isFree") and not t.get("isAuthorized") else ""
                eps.append(((t.get("title") or "节目") + tag, str(t.get("trackId"))))
            if pg >= int(tracks.get("maxPageId") or pg) or not lst:
                break
            pg += 1
        return self.detail_vod("ximalaya", payload, alb.get("title") or "喜马拉雅",
                               self.xm_pic(alb.get("coverLarge") or alb.get("coverMiddle")),
                               eps, actor=alb.get("nickname", ""),
                               desc=alb.get("intro", ""))

    def play_ximalaya(self, payload):
        # 首选 redirect/free/play: 本机实测免费/VIP免费集 206 直达 .m4a
        # (audiopay.cos.tx.xmcdn.com, 带 buy_key 签名); 付费集返 JSON
        # {"ret":726,"msg":"立即购买畅听"} 无地址, 不绕付费。
        # baseInfo 接口本机/真机均 ret 1001 或加载失败, 仅作兜底。
        try:
            r = self.req("https://mobile.ximalaya.com/mobile/redirect/free/play/"
                         "%s/1" % payload, headers=dict(self.xm_h(),
                         Range="bytes=0-1"), timeout=12)
            ct = r.headers.get("Content-Type", "")
            if r.url and "redirect/free/play" not in r.url and \
                    ("audio" in ct or ".m4a" in r.url or ".mp3" in r.url):
                return r.url
            if "json" in ct:
                # 付费集 ret726 立即购买畅听(v3 实测第九特区第58集, baseInfo/
                # revision/play/track-detail 均无地址, 服务端购买校验, 不绕)
                return {"parse": 0, "url": "",
                        "msg": "付费章节，需购买/会员（ext 填 cookie_xm）"}
        except Exception:
            pass
        j = {}
        for _ in range(3):
            j = self.get_json("https://www.ximalaya.com/mobile-playpage/track/v3/baseInfo/%d"
                              "?device=web&trackId=%s&trackQualityLevel=1"
                              % (int(time.time() * 1000), payload), headers=self.xm_h())
            if j.get("ret") != 1001:
                break
            time.sleep(1)
        lst = ((j.get("trackInfo") or {}).get("playUrlList")) or []
        order = ["M4A_64", "MP3_64", "128KMP3", "M4A_24", "MP3_32", "AAC_24"]
        lst.sort(key=lambda x: order.index(x.get("type")) if x.get("type") in order else 99)
        for it in lst:
            url = xm_decrypt(it.get("url") or "")
            if url.startswith("http"):
                ext = ".mp3" if "MP3" in str(it.get("type")) else ".m4a"
                path = url.split("?", 1)[0].lower()
                if "#" not in url and not re.search(
                        r"\.(mp3|m4a|aac)$", path):
                    url += "#" + ext
                return url
        return ""


# ---------- 喜马拉雅播放地址解密：URL-safe Base64 + AES-128-ECB（纯 Python 实现） ----------
_XM_KEY = bytes.fromhex("aaad3e4fd540b0f79dca95606e72bf93")
_SBOX = []
_INV_SBOX = []
_RCON = [0x01, 0x02, 0x04, 0x08, 0x10, 0x20, 0x40, 0x80, 0x1b, 0x36]


def _init_sbox():
    if _SBOX:
        return
    p = q = 1
    sbox = [0] * 256
    while True:
        p = p ^ ((p << 1) & 0xFF) ^ (0x1B if p & 0x80 else 0)
        q ^= (q << 1) & 0xFF
        q ^= (q << 2) & 0xFF
        q ^= (q << 4) & 0xFF
        q &= 0xFF
        if q & 0x80:
            q ^= 0x09
        q &= 0xFF
        x = q
        for _ in range(4):
            x = ((x << 1) | (x >> 7)) & 0xFF
            q ^= x
        sbox[p] = (q ^ 0x63) & 0xFF
        if p == 1:
            break
    sbox[0] = 0x63
    _SBOX.extend(sbox)
    inv = [0] * 256
    for i, v in enumerate(sbox):
        inv[v] = i
    _INV_SBOX.extend(inv)


def _gmul(a, b):
    r = 0
    while b:
        if b & 1:
            r ^= a
        a = ((a << 1) ^ (0x1B if a & 0x80 else 0)) & 0xFF
        b >>= 1
    return r


def _aes_decrypt_block(block, round_keys):
    s = list(block)
    def add_rk(rnd):
        for i in range(16):
            s[i] ^= round_keys[rnd][i]
    add_rk(10)
    for rnd in range(9, 0, -1):
        # InvShiftRows
        t = s[:]
        for row in range(4):
            for col in range(4):
                s[col * 4 + row] = t[((col - row) % 4) * 4 + row]
        # InvSubBytes
        for i in range(16):
            s[i] = _INV_SBOX[s[i]]
        add_rk(rnd)
        # InvMixColumns
        for col in range(4):
            a = s[col * 4:col * 4 + 4]
            s[col * 4 + 0] = _gmul(a[0], 14) ^ _gmul(a[1], 11) ^ _gmul(a[2], 13) ^ _gmul(a[3], 9)
            s[col * 4 + 1] = _gmul(a[0], 9) ^ _gmul(a[1], 14) ^ _gmul(a[2], 11) ^ _gmul(a[3], 13)
            s[col * 4 + 2] = _gmul(a[0], 13) ^ _gmul(a[1], 9) ^ _gmul(a[2], 14) ^ _gmul(a[3], 11)
            s[col * 4 + 3] = _gmul(a[0], 11) ^ _gmul(a[1], 13) ^ _gmul(a[2], 9) ^ _gmul(a[3], 14)
    t = s[:]
    for row in range(4):
        for col in range(4):
            s[col * 4 + row] = t[((col - row) % 4) * 4 + row]
    for i in range(16):
        s[i] = _INV_SBOX[s[i]]
    add_rk(0)
    return bytes(s)


def xm_decrypt(cipher):
    if not cipher:
        return ""
    if cipher.startswith("http"):
        return cipher
    _init_sbox()
    import base64
    s = cipher.replace("-", "+").replace("_", "/")
    s += "=" * (-len(s) % 4)
    try:
        data = base64.b64decode(s)
    except Exception:
        return ""
    # key expansion
    w = list(_XM_KEY)
    for i in range(4, 44):
        temp = w[(i - 1) * 4:i * 4]
        if i % 4 == 0:
            temp = [_SBOX[temp[1]] ^ _RCON[i // 4 - 1], _SBOX[temp[2]],
                    _SBOX[temp[3]], _SBOX[temp[0]]]
        for j in range(4):
            w.append(w[(i - 4) * 4 + j] ^ temp[j])
    round_keys = [w[r * 16:(r + 1) * 16] for r in range(11)]
    out = b""
    for i in range(0, len(data) - 15, 16):
        out += _aes_decrypt_block(data[i:i + 16], round_keys)
    # 去 PKCS7
    if out and out[-1] <= 16:
        out = out[:-out[-1]]
    try:
        return out.decode("utf-8", "ignore").strip()
    except Exception:
        return ""
