#!/usr/bin/env python3
"""網站結構化資料（JSON-LD）、noscript 摘要與 /llms.txt 產生器。

林津陞 2026-11-03：社區簡報的資訊多半只在畫面上（3D、日照、步行地圖、影片口播），
AI 搜尋讀不到。這支把「頁面本身已經有的資料」整理成 JSON-LD 寫進各頁 <head>，
不另外編造：

- 社區／物件簡報：頁面內嵌的 window.DECK／window.SITE（事實欄、步行路線、優點與留意）
- data/communities.json：生活圈、學區（一律註明以教育局公告為準）
- data/videos.json：YouTube 影片（網址、上傳日、章節）
- data/narration.json：影片每段的畫面字卡與口播稿（指揮艙發布時寫入）
- decks.json：頁面清單與更新日

唯一一份程式在 9b-houseflow-tools/tools/property-deck/structured_data.py；
指揮艙發布時把它複製到網站 repo 的 scripts/，GitHub Actions 每次 push 都重跑，
所以改 videos.json 加影片網址也會自動更新各頁。只用標準函式庫（Actions 要能跑）。

2026-11-11 起社區頁另外產生看得見的分析文章（<article id="analysis">，接在章節列後面）、問句型 title／h1／meta
（「○○可以買嗎？交通、日照、學區與看屋重點」）、地圖頁的社區文章清單；社區頁不再放 noscript 摘要。
使照起造人／承造人來自 data/permits.json（社區版發布時由 deck_engine.publish_permit 依使照存根判讀寫入）。
文章、常見問題（與 FAQPage 同一份）不寫總價、售價、屋齡數字；社區／區域頁可寫實價登錄單價（2026-11-21 林津陞「社區分析拿掉單價限制」）；有一頁沒過整批不寫。

法遵：JSON-LD 一樣算廣告。不寫售價、單價、屋齡數字；禁用詞與最高級擋下；
聯絡只放手機與 LINE；揭露四行固定；距離只用頁面已有的步行路線，註明實際以現場為準。

用法：python structured_data.py <網站資料夾> [--check]
  --check：只檢查，不寫檔；有頁面需要更新就回傳 1。
"""
import collections
import html
import json
import math
import re
import statistics
import sys
from datetime import datetime
from pathlib import Path
from urllib.parse import quote

SITE = 'https://banqiaoasheng.com/'
BRAND = '板橋阿陞聊房'
AGENT_ID = SITE + '#agent'
PERSON_ID = SITE + 'about/#lin'
WEBSITE_ID = SITE + '#website'
YOUTUBE_CHANNEL = 'https://www.youtube.com/channel/UC_OqNkkqQTT6L7xLZZvlRfQ'
# 2026-11-26 Google 商家檔案已驗證：地圖連結（CID）與各社群帳號，讓 Google 把網站和商家檔案認成同一家
GBP_MAP = 'https://maps.google.com/?cid=10827041157387395974'
# 2026-12-05 SEO 工單：補 Threads（帳號 @f743182002）
SOCIAL = ['https://www.facebook.com/ARB0925635678', 'https://www.instagram.com/f743182002',
          'https://www.tiktok.com/@banqiao_asheng', 'https://www.threads.com/@f743182002']
LINE_URL = 'https://line.me/R/ti/p/%40banqiao.asheng'
MOBILE = '+886-925-635-678'
# 揭露四行（峯＝U+5CEF；林津陞是營業員，不是經紀人）
DISCLOSURE = ['全國不動產板橋加盟店', '經紀業 非凡不動產有限公司',
              '經紀人 謝政峯（99）北縣字第002181號', '營業員 林津陞（99）登字第148103號']
DISCLOSURE_TEXT = '｜'.join(DISCLOSURE)
WALK_NOTE = '步行路線為估算，實際以現場為準'
SCHOOL_NOTE = '學區以教育局公告為準'

LD_MARK = re.compile(r'<!-- LD:START -->.*?<!-- LD:END -->\n?', re.S)
NS_MARK = re.compile(r'<!-- LD-SUMMARY:START -->.*?<!-- LD-SUMMARY:END -->\n?', re.S)
LD_SCRIPT = re.compile(r'[ \t]*<script type="application/ld\+json">.*?</script>\n?', re.S)
# 2026-11-11 社區頁看得見的分析文章（Google 讀得到的純 HTML 文字）、頁首「看文字版分析」連結、地圖頁社區文章清單
ART_MARK = re.compile(r'<!-- ARTICLE:START -->.*?<!-- ARTICLE:END -->\n?', re.S)
ART_LINK_MARK = re.compile(r'<!-- ARTICLE-LINK:START -->.*?<!-- ARTICLE-LINK:END -->', re.S)
MAPLINKS_MARK = re.compile(r'<!-- MAPLINKS:START -->.*?<!-- MAPLINKS:END -->\n?', re.S)
GUIDE_MARK = re.compile(r'<!-- GUIDE:START -->.*?<!-- GUIDE:END -->', re.S)
THEME_MARK = re.compile(r'<!-- THEME:START -->.*?<!-- THEME:END -->\n?', re.S)
# 2026-11-24 林津陞「這個能不能跟上架中心一樣 有個深色模式開關阿 晚上看了很刺眼」：每頁 <head> 帶 assets/theme.js（預設淺色，按了才深色）
THEME_TAG = '<!-- THEME:START --><script src="/assets/theme.js?v=4"></script><!-- THEME:END -->\n'
GUIDE_KEYS = ('buy', 'sell')  # 2026-11-13 板橋買房指南／板橋賣房指南（data/guides.json）
# 頁尾完整揭露（SOP 3.1 完整版；峯＝U+5CEF）與買方攻略引流兩行（SOP 4.10，2026-10-29）
FULL_DISCLOSURE = ['全國不動產板橋加盟店', '經紀業｜非凡不動產有限公司',
                   '經紀人｜謝政峯（99）北縣字第002181號', '營業員｜林津陞（99）登字第148103號']
GUIDE_LINES = ['☆預約看屋請聯絡：林津陞 0925-635-678',
               '加官方 LINE：@banqiao.asheng，聊天室輸入「攻略」，系統自動傳送《買房避坑攻略》電子檔（約2萬字／38頁）']

# 禁用詞：deck_engine.BANNED ＋ SEO_BANNED（tests/test_structured_data.py 檢查兩邊一致），
# 再加 JSON-LD 專用：估價、最高級、來源內部用語、店電話。
BANNED = ['免費估價', '免費鑑價', '專業估價', '保證獲利', '穩賺', '保證增值', '投報率', '保證核貸', '增建', '頂樓加蓋', '加蓋', '夾層', '可隔套',
          '大空間', '空間大', '大坪數', '坪數大', '最便宜', '最高價收購', 'CP值最高', '屋主急售', '急售', '賠售', '低於行情', '捷運宅', '絕佳', '第一品牌', '全台最低',
          '塔樓', '雙塔', '街屋',
          '保證可裝', '一定可以', '一定能裝', '管委會不能拒絕', '不能拒絕', '不得拒絕', '友善',  # 2026-11-04 第四階段充電樁
          '保證', '增值', '估價', '鑑價',
          '最划算', '最好', '最佳', '最優', '最頂級', '最熱門', '首選', '唯一',
          '後台', 'houseflow', 'HouseFlow', '根據後台', '8258', '8100']
# 屋齡數字（2026-11-04 第二階段）：「屋齡29年」「屋齡：29 年」「屋齡約三十年」「30年屋」「三十年老屋」「29年屋齡」。
# 寫死的文字（title、meta、og、JSON-LD、llms.txt、noscript、YouTube、字幕、配音、591 文案）一律不可有；
# 只有簡報頁／地圖由瀏覽器即時計算的屋齡欄可以顯示（那段在 <script> 裡，靜態掃描不掃 script，見 static_text()）。
# deck_engine、site_map 共用這一條。
AGE_NUM = r'[\d０-９一二三四五六七八九十兩]'
AGE = re.compile(r'屋齡[\s：:〕】）)」約為近達已滿逾超過]*' + AGE_NUM + r'|' + AGE_NUM + r'+\s*年(?:老|新成)?屋(?![頂主況內外前後])|' + AGE_NUM + r'+\s*年屋齡')
# 價格與屋齡：句子裡有這些就整句拿掉（實價登錄的筆數、期間可以留，金額不留）
MONEY = re.compile(r'\d[\d,.]*\s*(?:萬(?![字人次筆個])|元|億)|[一二三四五六七八九十百千兩]+萬(?![字人次筆個])|萬元|每坪|單價|總價|售價|價格|價位|行情|'  # 2026-12-17 林津陞「這個在我們的網站解除好了」：「開價」不再擋
                   + AGE.pattern)
# 2026-11-04 林津陞「社區分析可以寫單價了」：社區分析（社區簡報、社區影片字幕／旁白、YouTube 說明欄、社區頁 JSON-LD）
# 可以寫實價登錄成交單價（萬/坪），例如「近一年成交單價約 60～68 萬/坪」「每坪大約八十三萬到一百萬」。
# 仍然不行：物件（listing）的售價／單價／總價、任何地方的屋齡數字、社區分析的總價／售價（只開放單價）。
# 同日補充：單價要寫清楚車位坪數與價格有沒有分算（參考樂居「成交單價皆已扣除車位的坪數及價格」）——
# 同一段文字（或同章節附註）要有 PARKING_NOTE 這類說明；不准自己估車位價拆分，只能照實價登錄原始資料有沒有拆分。
_PNUM = r'[\d０-９零一二兩三四五六七八九十百千,.]+'
_PRANGE = _PNUM + r'(?:\s*萬元?)?(?:\s*(?:～|~|〜|－|-|–|到|至)\s*' + _PNUM + r')?'
UNIT_PRICE = re.compile(
    r'(?:成交)?(?:單價|每坪)(?:[\s:：]*(?:約為|大約|大概|約|多在|落在|介於|在|為|是)?\s*' + _PRANGE + r'\s*萬元?(?:\s*[/／]\s*坪)?)?'
    r'(?:\s*[（(]\s*萬元?\s*[/／]\s*坪\s*[）)])?'
    r'|' + _PRANGE + r'\s*萬元?\s*(?:[/／]\s*坪|一坪)'
    r'|[（(]\s*萬元?\s*[/／]\s*坪\s*[）)]')
# 「含車位」只在講單價／拆分時才算（「57～69 坪（含車位）」講的是面積，不算車位分算說明）
PARKING_NOTE = re.compile(r'扣除車位(?:的)?(?:坪數)?(?:\s*[及與和、]\s*(?:車位)?價格)?|(?:單價|拆分)[^。；，,]{0,8}含車位|含車位(?:價格|價)'
                          r'|車位(?:價格)?(?:未|沒有|已|有)(?:另外)?拆分'
                          r'|(?:未|沒有|已|有)拆分(?:的)?車位(?:價格)?')


# 單價沒寫車位說明時補的預設說明（林津陞 2026-11-04：「沒寫不用擋住阿 就寫是含車位計算 無分算」）
DEFAULT_PARKING_NOTE = '單價含車位計算，車位未分算'


def unit_price_missing_parking(text, context=''):
    """社區分析：text 寫了單價（萬/坪、每坪、單價），text 與 context（同段、同章節附註）卻沒寫車位有沒有分算 → 回傳那段單價文字。"""
    m = UNIT_PRICE.search(str(text or ''))
    if m and not PARKING_NOTE.search(str(text or '') + ' ' + str(context or '')):
        return m[0]
    return None


def money_hit(text, community=False, context=''):
    """有不能寫的金額／屋齡就回傳 match（或字串）；沒有回 None。
    community=True：實價登錄單價（萬/坪）放行，但要有車位分算說明（PARKING_NOTE，可在 context）；總價、售價、屋齡照擋。"""
    t = str(text or '')
    if community:  # 單價沒寫車位說明不擋（林津陞 2026-11-04「沒寫不用擋住阿 就寫是含車位計算 無分算」；deck_engine 會自動補說明）
        t = PARKING_NOTE.sub(' ', UNIT_PRICE.sub(' ', t))
    m = MONEY.search(t)
    return m[0] if m else None


def static_text(page_html):
    """網頁的靜態文字：去掉 <script>、<style> 的內容（瀏覽器即時計算的屋齡欄只在 script 裡），留下 title、meta、og、
    JSON-LD 以外的 HTML 文字與屬性。JSON-LD（type=application/ld+json）另由 audit() 檢查，也一起留著掃。"""
    s = re.sub(r'<script(?![^>]*application/ld\+json)[^>]*>.*?</script>', ' ', str(page_html or ''), flags=re.S | re.I)
    return re.sub(r'<style[^>]*>.*?</style>', ' ', s, flags=re.S | re.I)


def static_age_problems(page_html):
    """靜態 HTML（含 noscript 摘要、meta、og、JSON-LD）不可有屋齡數字。回傳找到的字串清單。"""
    return [m[0] for m in AGE.finditer(static_text(page_html))]


# ---------------------------------------------------------------------- 文字
def clean(text, community=False):
    """去掉含金額、屋齡、禁用詞的句子；回傳剩下的文字（可能是空字串）。
    community=True（社區頁）：寫了實價登錄單價而且整段有車位分算說明的句子留著（money_hit）。"""
    text = re.sub(r'\s+', ' ', str(text or '')).strip()
    if not text:
        return ''
    parts = re.split(r'(?<=[。！？!?；])', text)
    keep = [p for p in parts if p.strip() and not money_hit(p, community, text) and not any(w in p for w in BANNED)]
    out = ''.join(keep).strip()
    if community and unit_price_missing_parking(out):  # 沒寫車位說明 → 補預設（林津陞 2026-11-04「就寫是含車位計算 無分算」）
        note = f'（{DEFAULT_PARKING_NOTE}）'
        out = out[:-1] + note + out[-1] if out[-1:] in '。！？；' else out + note
    return out


def clean_segments(text, sep='｜', community=False):
    """畫面字卡「A｜B・C」：逐段去掉有金額或禁用詞的段落（community 見 clean）。"""
    segs = [s.strip() for s in re.split(r'[｜|]', str(text or '')) if s.strip()]
    return sep.join(s for s in segs if not money_hit(s, community, text) and not any(w in s for w in BANNED))


# 法定稅目名稱不是推銷用語（禁用詞「增值」不該擋到「土地增值稅」）；掃禁用詞前先拿掉
LEGAL_TERMS = ('土地增值稅', '履約保證', '保證書', '保證範圍', '保證號碼')  # 履約保證：2026-11-23 房屋知識（制度名稱，不是對客戶的保證）
try:  # 社區版放行字（2026-11-19 林津陞「我這不是廣告」）；網站 repo 的副本單獨跑時沒有這個模組，用同一組字
    from community_wording import COMMUNITY_ALLOWED
except ImportError:  # pragma: no cover
    COMMUNITY_ALLOWED = ('增建', '頂樓加蓋', '加蓋', '夾層')


def banned_hits(text, community=False):
    for t in LEGAL_TERMS:
        text = text.replace(t, '')
    # 2026-11-20：社區頁照 11/19 社區版用字規則放行事實描述（例 國家文化館「1樓夾層設管理中心」），紅線照擋
    allowed = COMMUNITY_ALLOWED if community else ()
    return [w for w in BANNED if w in text and w not in allowed]


def audit(graph, community=False):
    """最後一道：整份 JSON-LD 不可有金額、屋齡、禁用詞（社區頁的單價見 money_hit）。"""
    problems = []

    def visit(v, path):
        if isinstance(v, dict):
            for k, x in v.items():
                visit(x, f'{path}.{k}')
        elif isinstance(v, list):
            for i, x in enumerate(v):
                visit(x, f'{path}[{i}]')
        elif isinstance(v, str) and not v.startswith('http'):
            m = money_hit(v, community)
            if m:
                problems.append(f'{path} 含金額／屋齡「{m}」')
            for w in banned_hits(v, community):
                problems.append(f'{path} 含禁用詞「{w}」')
    visit(graph, '$')
    return problems


def sentences(items):
    """幾段文字接成一段：每段補句號，不出現「。；」。"""
    return ''.join(x if x.endswith(('。', '！', '？')) else x + '。' for x in items if x)


def page_url(key):
    return SITE + (quote(key) + '/' if key else '')


def grab(text, name):
    """讀頁面內嵌的 window.NAME={...}；沒有就回 None。"""
    i = text.find('window.' + name + '=')
    if i < 0:
        return None
    j = text.index('{', i)
    return json.JSONDecoder().raw_decode(text[j:])[0]


def head_end(text):
    """<head> 結束位置。簡報範本沒有 <head> 標籤（瀏覽器自動補），以第一個 <body>／<header>／<main> 為界。"""
    i = text.find('</head>')
    if i >= 0:
        return i
    m = re.search(r'\n<(?:body|header|main)\b', text)
    return m.start() + 1 if m else 0


def head_of(text):
    return text[:head_end(text)]


def with_theme(text):
    """深色模式開關：<head> 結尾放一行 assets/theme.js（重跑不重複）。"""
    text = THEME_MARK.sub('', text)
    i = head_end(text)
    pre = text[:i]
    if pre and not pre.endswith('\n'):
        pre += '\n'
    return pre + THEME_TAG + text[i:]


def meta_content(text, name):
    m = re.search(r'<meta name="' + name + r'" content="([^"]*)"', head_of(text))
    return html.unescape(m[1]) if m else ''


def title_of(text):
    m = re.search(r'<title>([^<]*)</title>', head_of(text))
    return html.unescape(m[1]).strip() if m else ''


def walk_text(w):
    m = w.get('m')
    if m == 0:
        return '就在社區旁'
    dist = f"步行約{w['w']:,}公尺、" if w.get('w') else ''
    return f'{dist}約{m}分鐘' if m is not None else ''


KIND = {'station': '捷運站', 'bus_stop': '公車站', 'convenience': '便利商店', 'supermarket': '超市',
        'marketplace': '市場', 'park': '公園', 'school': '學校', 'hospital': '醫療院所', 'library': '圖書館'}


def walk_rows(site):
    """跟簡報畫面一樣：便利商店、超市各只列最近兩家。"""
    rows, seen = [], {}
    for w in (site or {}).get('walk') or []:
        k = w.get('k')
        if k in ('convenience', 'supermarket'):
            seen[k] = seen.get(k, 0) + 1
            if seen[k] > 2:
                continue
        if not w.get('n') or w.get('m') is None:
            continue
        rows.append(w)
    return rows


def walk_name(w):
    n = w['n']
    if w.get('k') == 'station':
        codes = '、'.join(w.get('codes') or [])
        n = f'捷運{n}' + (f'（{codes}）' if codes else '') + (f"{w['exit']}號出口" if w.get('exit') else '')
    return n


# ---------------------------------------------------------------------- 共用節點
def agent_nodes():
    """RealEstateAgent 與營業員本人。每一頁都放同一份（同一個 @id、同樣內容），不另寫不同版本。"""
    agent = {
        '@type': 'RealEstateAgent', '@id': AGENT_ID,
        # 2026-11-10 個人品牌：LOGO、分享圖用 assets/brand/（不用全國不動產 LOGO）；公司名稱只留在法定揭露（description、parentOrganization）
        'name': BRAND, 'alternateName': ['林津陞', '阿陞'],
        'url': SITE, 'logo': SITE + 'assets/brand/logo.png', 'image': SITE + 'assets/brand/og-1200x630.png',
        'description': '新北市板橋區的社區分析與看屋服務。' + DISCLOSURE_TEXT + '。',
        'telephone': MOBILE,
        'contactPoint': [
            {'@type': 'ContactPoint', 'telephone': MOBILE, 'contactType': '預約看屋', 'availableLanguage': 'zh-TW'},
            {'@type': 'ContactPoint', 'contactType': 'LINE 官方帳號 @banqiao.asheng', 'url': LINE_URL, 'availableLanguage': 'zh-TW'}],
        'areaServed': {'@type': 'AdministrativeArea', 'name': '新北市板橋區',
                       'containedInPlace': {'@type': 'AdministrativeArea', 'name': '新北市'}},
        'parentOrganization': {
            '@type': 'Organization', 'name': '非凡不動產有限公司', 'alternateName': '全國不動產板橋加盟店',
            'description': '經紀業',
            'employee': {'@type': 'Person', 'name': '謝政峯', 'jobTitle': '經紀人',
                         'hasCredential': {'@type': 'EducationalOccupationalCredential', 'name': '不動產經紀人證書',
                                           'identifier': '（99）北縣字第002181號'}}},
        'employee': {'@id': PERSON_ID},
        # 2026-12-07 店址，跟經濟部登記、Meta 商家驗證寫法一致（林津陞 12/07「要店址才能被mate企業認証 先過這關」）；店電話照舊不放
        'address': {'@type': 'PostalAddress', 'streetAddress': '文化路2段37號', 'addressLocality': '板橋區',
                    'addressRegion': '新北市', 'postalCode': '220', 'addressCountry': 'TW'},
        'hasMap': GBP_MAP,
        # 看屋請先預約；營業時間與 Google 商家檔案一致（每天 09:00–22:00）
        'openingHoursSpecification': [{'@type': 'OpeningHoursSpecification',
                                       'dayOfWeek': ['Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday', 'Sunday'],
                                       'opens': '09:00', 'closes': '22:00'}],
        'sameAs': [YOUTUBE_CHANNEL, GBP_MAP] + SOCIAL,
    }
    person = {
        '@type': 'Person', '@id': PERSON_ID, 'name': '林津陞', 'alternateName': '阿陞',
        'jobTitle': '營業員', 'url': SITE + 'about/', 'image': SITE + 'about/lin-portrait.png',
        'telephone': MOBILE, 'worksFor': {'@id': AGENT_ID},
        'hasCredential': {'@type': 'EducationalOccupationalCredential', 'name': '不動產經紀營業員',
                          'identifier': '（99）登字第148103號'},
        'knowsLanguage': 'zh-TW', 'sameAs': [YOUTUBE_CHANNEL] + SOCIAL,  # 2026-12-05：本人的 FB、IG、TikTok、Threads
    }
    # 2026-12-17：Google 搜尋結果網站名稱仍顯示網域，加 alternateName 給 Google 備選（Google 網站名稱說明建議）
    website = {'@type': 'WebSite', '@id': WEBSITE_ID, 'name': BRAND, 'alternateName': ['阿陞聊房', '板橋阿陞'],
               'url': SITE, 'inLanguage': 'zh-Hant-TW',
               'publisher': {'@id': AGENT_ID}}
    return [website, agent, person]


def breadcrumb(url, items):
    return {'@type': 'BreadcrumbList', '@id': url + '#breadcrumb',
            'itemListElement': [{'@type': 'ListItem', 'position': i + 1, 'name': n, 'item': u}
                                for i, (n, u) in enumerate(items)]}


def admin_area(county, district):
    county = county or '新北市'
    node = {'@type': 'AdministrativeArea', 'name': county}
    if district:
        node = {'@type': 'AdministrativeArea', 'name': district, 'containedInPlace': node}
    return node


def split_area(area):
    """decks.json 的 area／DECK.eyebrow「新北市板橋區・莊敬路」→ ('新北市','板橋區','莊敬路')"""
    a, _, road = str(area or '').partition('・')
    m = re.match(r'^(新北市|臺北市|台北市)?(\S*?區)?(.*)$', a.strip())
    return (m[1] or ''), (m[2] or ''), (road or m[3] or '').strip()


# ---------------------------------------------------------------------- 影片
def hms(sec):
    sec = int(round(float(sec)))
    h, m, s = sec // 3600, sec % 3600 // 60, sec % 60
    return 'PT' + (f'{h}H' if h else '') + (f'{m}M' if m else '') + f'{s}S'


def video_nodes(url, place_id, name, videos, narration, page_key):
    """VideoObject：YouTube 網址與章節；有口播稿就放 transcript，每段畫面字卡放成 Clip。"""
    out = []
    narr = narration or {}
    com = str(page_key or '').startswith('community/')  # 社區頁：單價（附車位分算說明）放行
    for v in videos or []:
        vid = v['id']
        watch = f'https://www.youtube.com/watch?v={vid}'
        thumb = f'https://i.ytimg.com/vi/{vid}/maxresdefault.jpg'
        node = {'@type': 'VideoObject', '@id': f'{url}#video-{vid}',
                'name': clean_segments(v.get('name'), '｜', com) or name,
                'url': watch, 'embedUrl': f'https://www.youtube.com/embed/{vid}',
                'thumbnailUrl': [thumb, f'https://i.ytimg.com/vi/{vid}/hqdefault.jpg'],
                'uploadDate': v['uploadDate'], 'inLanguage': 'zh-TW',
                'author': {'@id': PERSON_ID}, 'publisher': {'@id': AGENT_ID}, 'about': {'@id': place_id},
                'isPartOf': {'@type': 'CreativeWorkSeries', 'name': BRAND, 'url': YOUTUBE_CHANNEL}}
        if v.get('seconds'):
            node['duration'] = hms(v['seconds'])
        if v.get('contentUrl'):
            node['contentUrl'] = v['contentUrl']
        if v.get('format'):
            node['videoFrameSize'] = v['format']
        scenes = (narr.get('scenes') or []) if narr.get('video') == vid else []
        clips, t = [], 0.0
        for sc in scenes:
            d = float(sc.get('d') or 0)
            title = clean_segments(sc.get('t'), '｜', com)
            screen = clean_segments(sc.get('s'), '｜', com)
            if title and d:
                clip = {'@type': 'Clip', 'name': title, 'startOffset': int(t), 'endOffset': int(t + d),
                        'url': f'{watch}&t={int(t)}s'}
                if screen:
                    clip['description'] = '畫面字卡：' + screen
                clips.append(clip)
            t += d
        if not clips:
            for start, title in v.get('chapters') or []:
                title = clean_segments(title, community=com)
                if title:
                    clips.append({'@type': 'Clip', 'name': title, 'startOffset': int(start), 'url': f'{watch}&t={int(start)}s'})
            for i, c in enumerate(clips):
                end = clips[i + 1]['startOffset'] if i + 1 < len(clips) else v.get('seconds')
                if end:
                    c['endOffset'] = int(end)
        if clips:
            node['hasPart'] = clips
        chapters = '、'.join(c['name'] for c in clips[:10])
        desc = v.get('summary') or (f'{name}的影片介紹' + (f'，段落：{chapters}' if chapters else '') + '。')
        node['description'] = clean(desc + f'互動簡報：{url}', com) or name
        transcript = clean(''.join(sc.get('v') or '' for sc in scenes), com)
        if transcript:
            node['transcript'] = transcript
        image = {'@type': 'ImageObject', '@id': f'{url}#thumb-{vid}', 'contentUrl': thumb, 'url': thumb,
                 'caption': f'{name}影片封面', 'representativeOfPage': False}
        if v.get('thumbText'):
            image['description'] = '圖上文字：' + clean_segments(v['thumbText'], community=com)
        node['thumbnail'] = {'@id': image['@id']}
        out += [node, image]
    return out


# ---------------------------------------------------------------------- FAQ
def faq(url, qa):
    items = [{'@type': 'Question', 'name': q, 'acceptedAnswer': {'@type': 'Answer', 'text': a}}
             for q, a in qa if q and a]
    if not items:
        return []
    return [{'@type': 'FAQPage', '@id': url + '#faq', 'mainEntity': items, 'isPartOf': {'@id': url + '#webpage'},
             'author': {'@id': PERSON_ID}}]


def sun_text(narration, community=False):
    for sc in (narration or {}).get('scenes') or []:
        if '日照' in str(sc.get('t') or ''):
            return clean(sc.get('v'), community)
    return ''


# ---------------------------------------------------------------------- 社區／物件簡報（property-deck 產生的頁面）
def fact_rows(deck, listing=False):
    """DECK.facts 的 [標題, 數值, 單位] → (標題, 文字)；價格、費用、屋齡不列。"""
    out = []
    for r in deck.get('facts') or []:
        if not r or len(r) < 3:
            continue
        label = str(r[0]).strip()
        value = re.sub(r'\s+', ' ', f'{r[1]} {r[2]}').strip()
        value = re.sub(r'(?<=[一-鿿\d])\s+(?=[一-鿿\d（(%])', '', value)
        if not value or re.search(r'屋齡|價|費|貸', label) or MONEY.search(value):
            continue
        out.append((label, value))
    return out


def _fit(chunks, limit=120):
    """依序加入句子，超過字數上限的就跳過（第一句一定留）。同 deck_engine._fit。"""
    out = ''
    for i, c in enumerate(c for c in chunks if c):
        if i == 0 or len(out + c) <= limit:
            out += c
    return out


def deck_seo(deck, facts, walks, listing, county, district, road):
    """2026-11-02 以前發布的簡報沒有 SEO 標題與摘要：依頁面資料補（寫法同 deck_engine.seo_text）。"""
    name = str(deck.get('name') or '').strip()
    town = re.sub(r'區$', '', district) or county.rstrip('市')
    f = dict(facts)
    if listing:
        floor = deck.get('floor')
        title = f'{name} {floor}F 物件分析｜{town}{road}｜{BRAND}'
        head = f'{name}位於{county}{district}{road}' + (f"，{deck['subtitle']}" if deck.get('subtitle') else '') + '。'
        tail = ['物件分析整理日照模擬、步行地圖與周邊實價登錄。', '資料以現場及地政登記為準。']
    else:
        n = re.search(r'(\d+)', f.get('樓高', ''))
        kind = '大樓' if '大樓' in str(deck.get('subtitle') or '') or (n and int(n[1]) >= 8) else '住宅'
        title = f'{name}社區分析｜{town} {n[1]} 層{kind}｜{BRAND}' if n else f'{name}社區分析｜{town}{road}｜{BRAND}'
        bits = [f['完工'] + '完工' if f.get('完工') else '', f.get('樓高', ''),
                '地下' + f['地下層'] if f.get('地下層') else '', f.get('戶數', '').replace('（全案合計）', '')]
        head = f'{name}位於{county}{district}{road}' + ('，' + '、'.join(b for b in bits if b) if any(bits) else '') + '。'
        tail = ['社區分析整理大樓條件、日照模擬、步行地圖與實價登錄，優點與要留意的地方並列。', '資料依公開資料查證，實際以現場為準。']
    st = next((w for w in walks if w.get('k') == 'station'), None)
    life, seen = [], set()
    for w in walks:
        if w.get('k') in ('convenience', 'supermarket', 'park', 'marketplace') and w['n'] not in seen:
            seen.add(w['n'])
            life.append(f"{w['n']}" + ('就在社區旁' if w['m'] == 0 else f"步行約{w['m']}分鐘"))
    desc = _fit([head, f"捷運{st['n']}" + ('就在社區旁' if st['m'] == 0 else f"步行約{st['m']}分鐘") + '。' if st else '',
                 f"生活圈有{'、'.join(life[:2])}。" if life else ''] + tail)
    return title, clean(desc) or desc


def deck_graph(key, text, ctx):
    deck, site = grab(text, 'DECK'), grab(text, 'SITE')
    listing = not key.startswith('community/')
    com = not listing  # 社區頁：實價登錄單價（附車位分算說明）放行；物件頁照擋
    url = page_url(key)
    entry = ctx['decks'].get(key, {})
    name = str(deck.get('name') or entry.get('name') or '').strip()
    county, district, road = split_area(deck.get('eyebrow') or entry.get('area'))
    comm = ctx['communities'].get(name) if not listing else None
    narration = ctx['narration'].get(key)
    place_id = url + '#place'
    title, desc = title_of(text), meta_content(text, 'description')

    # 地址：社區版用實價登錄查詢範圍（頁面上就有的門牌區段）；物件版只到路名
    street = road
    m = re.search(r'查詢範圍：(?:新北市|臺北市)?(?:\S{1,3}區)?([^，,；]+?)(?:，|,|；)', ''.join(deck.get('dealsText') or []))
    if m and not listing:
        street = m[1].strip()
        if '（' in street and '）' not in street:  # 「360、362號（A～D 棟，…）」被逗號切斷
            street = street.split('（')[0].strip()
    address = {'@type': 'PostalAddress', 'addressCountry': 'TW', 'addressRegion': county or '新北市',
               'addressLocality': district, 'streetAddress': street}
    lat, lon = (comm or {}).get('lat') or deck.get('lat'), (comm or {}).get('lon') or deck.get('lon')

    facts = fact_rows(deck, listing)
    props = [{'@type': 'PropertyValue', 'name': k, 'value': v} for k, v in facts]
    if comm and comm.get('school'):
        props.append({'@type': 'PropertyValue', 'name': '學區', 'value': comm['school'].replace('・', '、'),
                      'description': SCHOOL_NOTE})
    walks = walk_rows(site)
    amen = [{'@type': 'LocationFeatureSpecification', 'name': walk_name(w),
             'value': walk_text(w), 'description': f"{KIND.get(w.get('k'), '生活機能')}；{WALK_NOTE}"} for w in walks]
    for row in deck.get('nearExtra') or []:
        if len(row) >= 3 and row[1]:
            amen.append({'@type': 'LocationFeatureSpecification', 'name': f'{row[0]} {row[1]}',
                         'value': '、'.join(x for x in row[2:] if x)})
    sun = sun_text(narration, com)
    if sun:
        props.append({'@type': 'PropertyValue', 'name': '日照模擬（冬至晴天，示意）', 'value': sun,
                      'description': '太陽位置以天文公式計算，周邊建物高度為估計，實際以現場為準'})

    area_name = (ctx['areas'].get((comm or {}).get('area')) or {}).get('name')
    if (comm or {}).get('zone'):  # 2026-12-16 林津陞：重劃區要標到分區（麗寶丹麥琥珀＝江子翠重劃區D區）
        area_name = comm['zone']
    contained = admin_area(county, district)
    if area_name:
        contained = {'@type': 'Place', 'name': area_name, 'description': '生活圈為板橋區約略分區，僅供參考',
                     'containedInPlace': contained}

    cover = deck.get('cover') or ((deck.get('photos') or [[None]])[0][0])
    caps = {p[0]: p[1] for p in deck.get('photos') or [] if p and len(p) > 1}
    og = (ctx['root'] / key / 'og.jpg').exists()
    graph = []
    if og:
        graph.append({'@type': 'ImageObject', '@id': url + '#cover', 'contentUrl': url + 'og.jpg', 'url': url + 'og.jpg',
                      'width': 1200, 'height': 630,
                      'caption': f"{name}｜{caps.get(cover) or ('社區航照' if not listing else '物件照片')}",
                      'description': clean(deck.get('interiorText'), com) or None})

    place = {'@type': 'Apartment' if listing else 'ApartmentComplex', '@id': place_id,
             'name': f"{name} {deck.get('floor')}F" if listing and deck.get('floor') else name,
             'alternateName': (names_of(ctx.get('keywords', {}).get(name), name) or None) if not listing else None,
             'description': clean(deck.get('interiorText') if listing else (deck.get('interiorText') or deck.get('subtitle')), com) or None,
             'url': url, 'address': address,
             'geo': {'@type': 'GeoCoordinates', 'latitude': lat, 'longitude': lon} if lat and lon else None,
             'containedInPlace': contained, 'additionalProperty': props or None, 'amenityFeature': amen or None,
             'image': {'@id': url + '#cover'} if og else None}
    if listing:
        place['containedInPlace'] = {'@type': 'ApartmentComplex', '@id': page_url('community/' + name) + '#place',
                                     'name': name, 'containedInPlace': contained} \
            if ('community/' + name) in ctx['decks'] else contained
        if deck.get('floor'):
            place['floorLevel'] = f"{deck['floor']}F"
        mm = re.search(r'(\d+)房(\d+)廳(\d+)衛', ''.join(f[1] for f in facts))
        if mm:
            place['numberOfRooms'] = int(mm[1])
            place['numberOfBedrooms'] = int(mm[1])
            place['numberOfBathroomsTotal'] = int(mm[3])
        place['photo'] = [{'@type': 'ImageObject', 'caption': clean(c, com)} for pid, c in caps.items() if clean(c, com)]
    else:
        units = next((v for k, v in facts if k == '戶數'), '')
        n = re.match(r'(\d+)\s*戶', units.replace(',', ''))
        if n:
            place['numberOfAccommodationUnits'] = {'@type': 'QuantitativeValue', 'value': int(n[1]), 'unitText': '戶'}
        # 舊簡報的照片說明可能有後來才禁用的字（塔樓、街屋），整句不放
        place['photo'] = [{'@type': 'ImageObject', 'caption': f'{name}｜{clean(c, com)}'} for pid, c in caps.items() if clean(c, com)]
    graph.append({k: v for k, v in place.items() if v not in (None, [], '')})

    videos = video_nodes(url, place_id, name, ctx['videos'].get(key), narration, key)
    pros = [clean(f"{p.get('h')}：{p.get('p')}", com) for p in deck.get('pros') or []]
    cons = [clean(f"{p.get('h')}：{p.get('p')}", com) for p in deck.get('cons') or []]
    stations = [w for w in walks if w.get('k') == 'station'][:3]
    life = [w for w in walks if w.get('k') not in ('station', 'school', 'bus_stop')][:6]
    built = next((v for k, v in facts if k == '完工'), '')
    floors = next((v for k, v in facts if k == '樓高'), '')
    if com:
        street = short_street(street)
        address['streetAddress'] = street
        # 2026-11-21 林津陞「社區分析拿掉單價限制 去改法遵」：文章與常見問題（FAQPage 同一份）也可以寫實價登錄單價
        # （11/11 原本整句拿掉）。總價、售價、屋齡照擋；沒寫車位說明由 clean 自動補預設說明。pros／cons 用上面 com 版。
        sun = sun_text(narration, com)
    where = f'{name}位於{county}{district}{street}' + (f'，屬{area_name}' if area_name else '') + \
            (f'，{built}完工' if built else '') + (f'，{floors}' if floors else '') + '。'
    wnote = walk_source(walks) if com else WALK_NOTE
    school = (comm or {}).get('school') or ''
    permit = ctx.get('permits', {}).get(name) if com else None
    qa = [(f'{name}在哪裡？', clean(where, com)),
          (f'{name}到捷運站走路多久？',
           clean('；'.join(f'{walk_name(w)}{walk_text(w)}' for w in stations) + f'。{wnote}。', com) if stations else ''),
          (f'{name}附近的生活機能有哪些？',
           clean('；'.join(f'{walk_name(w)}{walk_text(w)}' for w in life) + f'。{wnote}。', com) if life else ''),
          (f'{name}的學區是哪裡？',
           f"依政府公開資料，{name}的學區為{school.replace('・', '、')}，{SCHOOL_NOTE}。" if school else ''),
          (f'{name}的日照情況如何？', sun),
          (f'{name}有哪些優點？' if not listing else '這個物件有哪些優點？', sentences(pros)),
          (f'看{name}時要留意什麼？' if not listing else '看這個物件時要留意什麼？', sentences(cons))]
    if permit_answer(name, permit):
        qa.insert(1, permit_answer(name, permit))

    art = None
    if com:  # 2026-11-11 社區頁：問句型標題＋看得見的分析文章（title、h1、meta、JSON-LD 同一套文字）
        town = re.sub(r'區$', '', district) or county.rstrip('市')
        st = stations[0] if stations else None
        art = {'kind': 'deck', 'name': name, 'url': url, 'key': key,
               'updated': entry.get('updated'), 'where': clean(where, com), 'area_name': area_name,
               'interior': clean(deck.get('interiorText')), 'interior_h2': clean(deck.get('interiorH2')),
               'facts': facts, 'facts_src': clean(deck.get('factsSrc')), 'permit': permit,
               'stations': [(walk_name(w), walk_text(w)) for w in stations],
               'buses': [(walk_name(w), walk_text(w)) for w in walks if w.get('k') == 'bus_stop'][:2],
               'life': [(walk_name(w), walk_text(w), KIND.get(w.get('k'), '')) for w in life],
               # 興建中、規劃中的路線站點不寫（未完工建設，SOP 3.3／技能 E 類）
               'near_extra': [(f'{r[0]} {r[1]}', '、'.join(x for x in r[2:] if x)) for r in deck.get('nearExtra') or []
                              if len(r) >= 3 and r[1] and not re.search(r'興建中|規劃|未通車|預計', ' '.join(map(str, r)))],
               'schools_walk': [(walk_name(w), walk_text(w)) for w in walks if w.get('k') == 'school'],
               'walk_note': wnote, 'school': school.replace('・', '、'),
               'sun': sun, 'sun_src': clean(deck.get('sunSrc')), 'sunfix': sunfix_of(ctx, key),
               'pros': hp_rows(deck.get('pros'), False), 'cons': hp_rows(deck.get('cons'), False),
               'deals_h2': clean(deck.get('dealsH2')), 'deals': [x for x in (clean(t) for t in deck.get('dealsText') or []) if x],
               'layouts': deck.get('layouts') or None, 'ev': deck.get('ev') or None,
               'sources': [clean(s) for s in deck.get('sources') or [] if clean(s)],
               'videos': ctx['videos'].get(key) or [], 'image': article_image(ctx, key, text, deck, name),
               'facilities': ctx.get('facilities', {}).get(name),
               'buildings': building_info(ctx, name, text, deck),
               'nearby': nearby_communities(ctx, name, (comm or {}).get('lat') or lat, (comm or {}).get('lon') or lon)}
        finish_article(art, ctx.get('keywords', {}).get(name), town + road,
                       f'位於{county}{district}{road}' + (f'，{built}完工' if built else '') +
                       (f"、{floors.replace(' ', '')}" if floors else '') + '。',
                       f'{walk_name(st)}{walk_text(st)}。' if st else '', town=town)
        title, desc, qa = art['title'], art['desc'], art['qa']

    if not title or title in GENERIC_TITLES or not desc:
        t2, d2 = deck_seo(deck, facts, walks, listing, county, district, road)
        title = t2 if (not title or title in GENERIC_TITLES) else title
        desc = desc or d2
    page = {'@type': ['WebPage', 'ItemPage'] if listing else 'WebPage', '@id': url + '#webpage', 'url': url,
            'name': title or name, 'headline': art['h1'] if art else None, 'description': desc or None, 'inLanguage': 'zh-Hant-TW',
            'isPartOf': {'@id': WEBSITE_ID}, 'about': {'@id': place_id}, 'mainEntity': {'@id': place_id},
            'primaryImageOfPage': {'@id': url + '#cover'} if og else None,
            'dateModified': entry.get('updated'), 'author': {'@id': PERSON_ID}, 'publisher': {'@id': AGENT_ID},
            'video': [{'@id': n['@id']} for n in videos if n['@type'] == 'VideoObject'] or None,
            'breadcrumb': {'@id': url + '#breadcrumb'}}
    crumbs = [(BRAND, SITE), (name, url)]
    graph = [{k: v for k, v in page.items() if v not in (None, [], '')}] + graph + videos + faq(url, qa) + [breadcrumb(url, crumbs)]
    summary = {'name': place['name'], 'desc': desc, 'facts': facts, 'walks': [(walk_name(w), walk_text(w)) for w in walks],
               'school': comm.get('school') if comm else '', 'pros': pros, 'cons': cons, 'article': art}
    return graph, summary


def simple_community_graph(key, text, ctx):
    """不是 property-deck 產生的社區頁（新濠一滙）：只用 decks.json 與 communities.json。"""
    url = page_url(key)
    entry = ctx['decks'].get(key, {})
    name = entry.get('name') or key.split('/')[-1]
    comm = ctx['communities'].get(name) or {}
    county, district, road = split_area(entry.get('area'))
    place_id = url + '#place'
    area_name = (ctx['areas'].get(comm.get('area')) or {}).get('name')
    if comm.get('zone'):
        area_name = comm['zone']
    contained = admin_area(county, district)
    if area_name:
        contained = {'@type': 'Place', 'name': area_name, 'description': '生活圈為板橋區約略分區，僅供參考',
                     'containedInPlace': contained}
    props = [{'@type': 'PropertyValue', 'name': k, 'value': comm[f]} for k, f in
             (('完工', 'built'), ('樓高', 'floors'), ('戶數', 'units'), ('結構', 'structure')) if comm.get(f)]
    amen = []
    if comm.get('mrt'):
        amen.append({'@type': 'LocationFeatureSpecification', 'name': '捷運', 'value': comm['mrt'], 'description': WALK_NOTE})
    place = {'@type': 'ApartmentComplex', '@id': place_id, 'name': name, 'url': url,
             'alternateName': names_of(ctx.get('keywords', {}).get(name), name) or None,
             'description': clean(entry.get('subtitle'), True) or None,
             'address': {'@type': 'PostalAddress', 'addressCountry': 'TW', 'addressRegion': county or '新北市',
                         'addressLocality': district, 'streetAddress': road},
             'geo': {'@type': 'GeoCoordinates', 'latitude': comm['lat'], 'longitude': comm['lon']} if comm.get('lat') else None,
             'containedInPlace': contained, 'additionalProperty': props or None, 'amenityFeature': amen or None}
    videos = video_nodes(url, place_id, name, ctx['videos'].get(key), ctx['narration'].get(key), key)
    pros, cons = [clean(p, True) for p in comm.get('pros') or []], [clean(p, True) for p in comm.get('cautions') or []]
    # 舊格式頁（沒有 DECK）：捷運步行是頁面上 OpenStreetMap 步行路網估算的值
    wnote = 'OpenStreetMap 步行路網規劃，實際以現場為準'
    mrt = clean(comm.get('mrt'), True)
    town = re.sub(r'區$', '', district) or county.rstrip('市')
    built = comm.get('built') or ''
    where = clean(f'{name}位於{county}{district}{road}' + (f'，屬{area_name}' if area_name else '') + '。', True)
    facts = [(k, comm[f]) for k, f in (('完工', 'built'), ('樓高', 'floors'), ('戶數', 'units'), ('結構', 'structure')) if comm.get(f)]
    art = {'kind': 'simple', 'name': name, 'url': url, 'key': key,
           'updated': entry.get('updated'), 'where': where, 'area_name': area_name, 'interior': '', 'interior_h2': '',
           'facts': facts, 'facts_src': '', 'permit': ctx.get('permits', {}).get(name),
           'stations': [('捷運' + mrt.split(' ')[0], ' '.join(mrt.split(' ')[1:]))] if mrt else [], 'buses': [], 'life': [],
           'near_extra': [], 'schools_walk': [], 'walk_note': f'步行距離資料來源：{wnote}',
           'school': (comm.get('school') or '').replace('・', '、'), 'sun': '', 'sun_src': '', 'sunfix': sunfix_of(ctx, key),
           'pros': [(p, '') for p in pros if p], 'cons': [(p, '') for p in cons if p], 'deals_h2': '', 'deals': [],
           'layouts': None, 'ev': None, 'sources': [], 'videos': ctx['videos'].get(key) or [],
           'facilities': ctx.get('facilities', {}).get(name),
           'nearby': nearby_communities(ctx, name, comm.get('lat'), comm.get('lon'))}
    lp = ctx.get('legacy', {}).get(name)
    if lp:
        legacy_merge(art, lp, ctx, key, name)
        props = [{'@type': 'PropertyValue', 'name': k, 'value': v} for k, v in art['facts']]
        place['additionalProperty'] = props or None
        amen = [{'@type': 'LocationFeatureSpecification', 'name': n, 'value': t, 'description': art['walk_note']}
                for n, t in art['stations'] + [(n, t) for n, t, _ in art['life']]]
        place['amenityFeature'] = amen or None
        mrt = '；'.join(f'{n}{t}' for n, t in art['stations'][:1])
    finish_article(art, ctx.get('keywords', {}).get(name), town + road,
                   f'位於{county}{district}{road}' + (f'，{built}' if built and not re.search(r'\d', built)
                                                     else (f'，{built}完工' if built else '')) + '。',
                   # 2026-12-13 林津陞「修」：舊版頁合併後 mrt 已帶「捷運」，不再重複加（新濠一滙曾出現「捷運捷運江子翠站」）
                   (('' if mrt.startswith('捷運') else '捷運') + f'{mrt}。') if mrt else '', town=town)
    title, h1, desc = art['title'], art['h1'], art['desc']
    page = {'@type': 'WebPage', '@id': url + '#webpage', 'url': url, 'name': title, 'headline': h1, 'description': desc,
            'inLanguage': 'zh-Hant-TW', 'isPartOf': {'@id': WEBSITE_ID}, 'about': {'@id': place_id},
            'mainEntity': {'@id': place_id}, 'dateModified': entry.get('updated'),
            'author': {'@id': PERSON_ID}, 'publisher': {'@id': AGENT_ID},
            'video': [{'@id': n['@id']} for n in videos if n['@type'] == 'VideoObject'] or None,
            'breadcrumb': {'@id': url + '#breadcrumb'}}
    graph = [{k: v for k, v in page.items() if v not in (None, [], '')},
             {k: v for k, v in place.items() if v not in (None, [], '')}] + videos + faq(url, art['qa']) + \
            [breadcrumb(url, [(BRAND, SITE), (name, url)])]
    return graph, {'article': art}


LEGACY_LISTS = ('stations', 'buses', 'schools_walk', 'near_extra')


def legacy_merge(art, lp, ctx, key, name):
    """舊版頁（不是範本做的，例：新濠一滙）的完整文章資料：data/legacy_pages.json 的 {社區名: {...}}（2026-11-12）。
    只放查證過的值（建照、教育局學區、官方資料核對過的步行點）；金額、屋齡照樣由 clean()／article_problems() 擋。"""
    if lp.get('facts'):
        art['facts'] = [(clean(k), clean(v)) for k, v in lp['facts'] if clean(k) and clean(v)]
    for k in ('facts_src', 'school', 'sun', 'sun_src', 'interior', 'interior_h2', 'car_src', 'expected_completion', 'expected_src'):
        if lp.get(k):
            art[k] = clean(lp[k])
    if lp.get('walk_note'):
        art['walk_note'] = clean(lp['walk_note'])
    for k in LEGACY_LISTS:
        if lp.get(k):
            art[k] = [(clean(a), clean(b)) for a, b in lp[k] if clean(a)]
    if lp.get('life'):
        art['life'] = [(clean(r[0]), clean(r[1]), clean(r[2]) if len(r) > 2 else '') for r in lp['life'] if clean(r[0])]
    for k in ('pros', 'cons'):
        if lp.get(k):
            art[k] = [(clean(h), clean(p)) for h, p in lp[k] if clean(h)]
    if lp.get('sources'):
        art['sources'] = [clean(x) for x in lp['sources'] if clean(x)]
    img = lp.get('image') or {}
    if img.get('src') and re.fullmatch(r'[\w.-]+\.webp', img['src']):
        size = webp_size(ctx['root'] / key / img['src'])
        if size:
            cap = clean(img.get('caption')) or '社區航照'
            art['image'] = {'src': img['src'], 'w': size[0], 'h': size[1], 'alt': f'{name}航照｜{cap}',
                            'caption': f'{name}｜{cap}（航照：內政部國土測繪中心正射影像，現況以現場為準）'}


def describe_simple(key, ctx):
    entry = ctx['decks'].get(key, {})
    name = entry.get('name') or key
    comm = ctx['communities'].get(name) or {}
    county, district, road = split_area(entry.get('area'))
    parts = [f'{name}位於{county}{district}{road}' + (f"，{comm['built']}" if comm.get('built') else '') + '。']
    if comm.get('mrt'):
        parts.append(f"{comm['mrt']}。")
    parts.append(f"互動簡報整理{entry.get('subtitle') or '社區資訊'}，實際以現場為準。")
    return clean(''.join(parts), str(key).startswith('community/'))


# ---------------------------------------------------------------------- 獨立物件頁（S21140123：自己的 config.js／photos.js）
def js_strings(src, field):
    m = re.search(field + r"\s*:\s*\[(.*?)\]\s*,\s*\n", src, re.S)
    return re.findall(r"'([^']*)'", m[1]) if m else []


def standalone_listing_graph(key, text, ctx):
    folder = ctx['root'] / key
    cfg = (folder / 'config.js').read_text(encoding='utf-8')
    photos_src = (folder / 'photos.js').read_text(encoding='utf-8') if (folder / 'photos.js').exists() else ''
    url = page_url(key)
    entry = ctx['decks'].get(key, {})
    name = (re.search(r"title:\s*'([^']*)'", cfg) or [None, entry.get('name')])[1]
    county, district, road = split_area(entry.get('area'))
    loc = re.search(r'<p class="hero-location">([^<]*)</p>', text)
    loc_text = html.unescape(loc[1]) if loc else ''
    street = re.sub(r'\s+', '', loc_text.split('·')[0]).replace(district, '') if loc_text else road
    facts = [clean(f) for f in js_strings(cfg, 'facts')]
    facts = [f for f in facts if f]
    rooms = re.findall(r"\{id:'([^']*)',name:'([^']*)',description:'([^']*)'\}", cfg)
    notice = (re.search(r"notice:\s*'([^']*)'", cfg) or [None, ''])[1]
    hero = [html.unescape(x) for x in re.findall(r'<li>([^<]*)</li>', (re.search(r'<ul class="hero-facts">(.*?)</ul>', text, re.S) or [None, ''])[1])]
    place_id = url + '#place'
    photos = []
    if photos_src:
        i = photos_src.index('[')
        for p in json.JSONDecoder().raw_decode(photos_src[i:])[0]:
            photos.append({'@type': 'ImageObject', 'contentUrl': url + 'assets/photos/' + p['file'],
                           'caption': clean(f"{p.get('title')}：{p.get('caption')}") or p.get('title')})
    plan = {'@type': 'FloorPlan', 'name': '格局', 'description': clean('；'.join(f'{n}：{d}' for _, n, d in rooms)) or None}
    if (folder / 'assets' / 'floorplan.jpg').exists():
        plan['layoutImage'] = {'@type': 'ImageObject', 'contentUrl': url + 'assets/floorplan.jpg',
                               'caption': '原始格局圖（概繪圖，未依比例）', 'description': clean(notice) or None}
    mm = re.search(r'(\d+)房(\d+)廳(\d+)衛', ''.join(hero + facts))
    walk = next((h for h in hero if '步行' in h), '')
    place = {'@type': 'Apartment', '@id': place_id, 'name': name, 'url': url,
             'description': clean('；'.join(facts + [h for h in hero if '步行' in h])) or None,
             'address': {'@type': 'PostalAddress', 'addressCountry': 'TW', 'addressRegion': county or '新北市',
                         'addressLocality': district, 'streetAddress': street},
             'containedInPlace': admin_area(county, district),
             'numberOfRooms': int(mm[1]) if mm else None, 'numberOfBedrooms': int(mm[1]) if mm else None,
             'numberOfBathroomsTotal': int(mm[3]) if mm else None,
             'floorLevel': (re.search(r'(\d+F／\d+F)', ''.join(facts)) or [None, None])[1],
             'amenityFeature': [{'@type': 'LocationFeatureSpecification', 'name': '捷運', 'value': walk,
                                 'description': '步行規劃，實際以現場為準'}] if walk else None,
             'accommodationFloorPlan': {k: v for k, v in plan.items() if v},
             'photo': photos or None}
    desc = meta_content(text, 'description')
    videos = video_nodes(url, place_id, name, ctx['videos'].get(key), ctx['narration'].get(key), key)
    page = {'@type': ['WebPage', 'ItemPage'], '@id': url + '#webpage', 'url': url, 'name': name, 'description': desc or None,
            'inLanguage': 'zh-Hant-TW', 'isPartOf': {'@id': WEBSITE_ID}, 'about': {'@id': place_id},
            'mainEntity': {'@id': place_id}, 'dateModified': entry.get('updated'),
            'author': {'@id': PERSON_ID}, 'publisher': {'@id': AGENT_ID},
            'video': [{'@id': n['@id']} for n in videos if n['@type'] == 'VideoObject'] or None,
            'breadcrumb': {'@id': url + '#breadcrumb'}}
    graph = [{k: v for k, v in page.items() if v not in (None, [], '')},
             {k: v for k, v in place.items() if v not in (None, [], '')}] + videos + \
            [breadcrumb(url, [(BRAND, SITE), (name, url)])]
    return graph, None


# ---------------------------------------------------------------------- 首頁、地圖、關於我
def list_items(ctx, prefix):
    keys = sorted((k for k in ctx['decks'] if k.startswith('community/') == (prefix == 'community/')),
                  key=lambda k: ctx['decks'][k].get('updated') or '', reverse=True)
    return [{'@type': 'ListItem', 'position': i + 1, 'url': page_url(k),
             'name': ctx['decks'][k].get('name') + '｜' + (ctx['decks'][k].get('subtitle') or '')}
            for i, k in enumerate(keys)]


def home_graph(text, ctx):
    url = SITE
    lists = [{'@type': 'ItemList', '@id': url + '#communities', 'name': '社區分析互動簡報', 'itemListElement': list_items(ctx, 'community/')},
             {'@type': 'ItemList', '@id': url + '#listings', 'name': '物件簡報', 'itemListElement': list_items(ctx, 'S')}]
    page = {'@type': 'CollectionPage', '@id': url + '#webpage', 'url': url, 'name': title_of(text),
            'description': meta_content(text, 'description'), 'inLanguage': 'zh-Hant-TW',
            'isPartOf': {'@id': WEBSITE_ID}, 'about': {'@id': AGENT_ID}, 'author': {'@id': PERSON_ID},
            'publisher': {'@id': AGENT_ID}, 'hasPart': [{'@id': x['@id']} for x in lists],
            'significantLink': [SITE + 'map/', SITE + 'about/'] + [SITE + k + '/' for k in GUIDE_KEYS if k in ctx.get('guides', {})] + ['https://tax.banqiaoasheng.com/', 'https://loan.banqiaoasheng.com/']}
    return [page] + lists, None


def map_graph(text, ctx):
    url = SITE + 'map/'
    items = []
    for i, c in enumerate(ctx['communities'].values()):
        u = SITE + quote(c['deck']) if c.get('deck') else None
        area = (ctx['areas'].get(c.get('area')) or {}).get('name')
        node = {'@type': 'ApartmentComplex', 'name': c['name'],
                'geo': {'@type': 'GeoCoordinates', 'latitude': c['lat'], 'longitude': c['lon']},
                'containedInPlace': {'@type': 'Place', 'name': area} if area else None,
                'additionalProperty': [{'@type': 'PropertyValue', 'name': k, 'value': c[f]} for k, f in
                                       (('完工', 'built'), ('樓高', 'floors'), ('戶數', 'units'), ('捷運步行', 'mrt')) if c.get(f)] or None}
        if u:
            node['@id'] = u + '#place'
            node['url'] = u
        items.append({'@type': 'ListItem', 'position': i + 1, 'item': {k: v for k, v in node.items() if v}})
    page = {'@type': 'CollectionPage', '@id': url + '#webpage', 'url': url, 'name': title_of(text),
            'description': meta_content(text, 'description'), 'inLanguage': 'zh-Hant-TW',
            'isPartOf': {'@id': WEBSITE_ID}, 'author': {'@id': PERSON_ID}, 'publisher': {'@id': AGENT_ID},
            'mainEntity': {'@id': url + '#communities'}, 'breadcrumb': {'@id': url + '#breadcrumb'}}
    lst = {'@type': 'ItemList', '@id': url + '#communities', 'name': '板橋商圈地圖上的社區',
           'description': f'座標為建物輪廓中心；捷運步行時間為步行路線估算，實際以現場為準；{SCHOOL_NOTE}。',
           'itemListElement': items}
    return [page, lst, breadcrumb(url, [(BRAND, SITE), ('商圈地圖', url)])], None


def about_graph(text, ctx):
    url = SITE + 'about/'
    page = {'@type': 'ProfilePage', '@id': url + '#webpage', 'url': url, 'name': title_of(text),
            'description': meta_content(text, 'description'), 'inLanguage': 'zh-Hant-TW',
            'isPartOf': {'@id': WEBSITE_ID}, 'mainEntity': {'@id': PERSON_ID}, 'about': {'@id': AGENT_ID},
            'breadcrumb': {'@id': url + '#breadcrumb'}}
    return [page, breadcrumb(url, [(BRAND, SITE), ('關於我', url)])], None


# ---------------------------------------------------------------------- 社區分析文章（2026-11-11）
# 林津陞 2026-11-11 同意：社區頁內容多在 canvas／3D 裡，Google 只讀得到 JSON-LD；在簡報下方加一篇看得見的文章，
# 標題改成買方搜尋的問句（「新巨蛋可以買嗎？交通、日照、學區與看屋重點」）。文章只用頁面已有資料（DECK／SITE、
# communities.json、videos.json、narration.json）與使照存根判讀（data/permits.json）；查不到的整段不寫。
# 每句都過 clean()（金額、屋齡、禁用詞整句拿掉），最後 build_site() 再整篇掃一次，有一頁沒過整批不寫。

def short_street(street):
    """實價登錄查詢範圍「文化路一段188巷31～39號（單號）、總樓層 15／19 層」→「文化路一段188巷31～39號（單號）」。"""
    s = re.split(r'、總樓層|、建築完成|。', str(street or ''))[0].strip()
    return s.rstrip('、，, ')


def walk_source(walks):
    """步行距離出處（SOP 4.2.3：每個距離都要註明資料來源）：SITE.walk 的 wsrc；沒有就寫估算。"""
    srcs = []
    for w in walks or []:
        s = str(w.get('wsrc') or '').strip()
        if s and s not in srcs:
            srcs.append(s)
    return f"步行距離資料來源：{'、'.join(srcs)}，實際以現場為準" if srcs else WALK_NOTE


# 2026-11-11 第二輪（林津陞：「優化成就是買方會搜的關鍵字」）：data/keywords.json 存每個社區的 Google 搜尋自動完成與
# 「其他人也搜尋了」；依搜尋詞出現次數排主題順序，決定 title、h1、h2 問句與 FAQ。只寫有資料的主題（沒資料整題不寫）。
# 房價、行情、租金、增值不寫（法遵）；凶宅、跳樓等負面詞只記在 keywords.json 的 excluded，不進文章。
TOPICS = {  # 主題：（標題用字，搜尋詞裡出現就算一次）
    '捷運': ('捷運', ['捷運', '站', '共構', '交通']),
    '日照': ('日照', ['日照', '採光', '西曬', '座向']),
    '學區': ('學區', ['學區', '國小', '國中', '學校']),
    '車位': ('車位', ['車位', '停車']),
    '公設': ('公設', ['公設', '健身房', '游泳池', '泳池', '操場', '中庭']),
    '管委會': ('管委會', ['管委會', '管理委員會', '管理室', '管理中心', '管理費', '保全']),
    '建商': ('建商', ['建商', '建設', '營造', '起造']),
    '格局': ('格局', ['格局', '平面圖', '坪數', '戶型', '套房']),
    '生活': ('生活機能', ['全家', '全聯', '超市', '市場', '生活', '醫院', '公園']),
    '完工': ('完工年', ['屋齡', '完工', '幾年']),
    '實價': ('實價登錄', ['實價登錄', '實價', '成交']),
    '棟別': ('棟別與面向', ['棟', '面向', '方位', '邊間']),  # 2026-11-24；放最後、不進標題（finish_article）
}
TOPIC_DEFAULT = list(TOPICS)
NEGATIVE_WORDS = re.compile(r'凶宅|跳樓|上吊|意外|命案|自殺|法拍|釘子戶|災難|車禍|死')


def topic_order(kw):
    """依搜尋詞出現次數排主題（同分照預設順序）。kw 是 keywords.json 的一筆；沒有就用預設順序。"""
    qs = [q for q in (kw or {}).get('queries') or [] if not NEGATIVE_WORDS.search(q)]
    score = {t: sum(1 for q in qs if any(w in q for w in words)) for t, (_, words) in TOPICS.items()}
    return sorted(TOPIC_DEFAULT, key=lambda t: (-score[t], TOPIC_DEFAULT.index(t)))


def question_title(name, labels, town=''):
    """2026-11-21 SEO 複盤：前面加行政區（「板橋綠如意可以買嗎？」）。Search Console 的搜尋詞多半只打社區名，
    自動完成常見「板橋＋社區名」；加了也能跟同名的東西分開（文化勳章是韓國勳章、大禾是拉麵店）。名字裡已有就不重複。"""
    lab = [x for x in labels if x][:3]
    mid = ('、'.join(lab[:-1]) + '與' + lab[-1]) if len(lab) > 1 else (lab[0] if lab else '看屋重點')
    pre = town if town and town not in name else ''
    return f'{pre}{name}可以買嗎？優缺點、{mid}｜{BRAND}'


def question_h1(name, place, labels):
    lab = [x for x in labels if x][:5]
    return f'{name}可以買嗎？{place}社區優缺點' + (f"、{'、'.join(lab)}" if lab else '') + '與看屋重點'


def question_desc(name, where, station, labels):
    """meta description：社區名＋「社區分析」開頭（搜尋「○○ 社區分析」對得上），只寫已查證的位置、完工年月、捷運步行。"""
    topics = '、'.join(['優缺點'] + [x for x in labels if x][:5])
    return clean(_fit([f'{name}社區分析：{where}', station, f'整理{topics}，以及看屋要留意的地方。',
                       '資料依政府公開資料查證，實際以現場為準。'], 120))


def _join(items, sep='、'):
    return sep.join(x for x in items if x)


def _sent(text):
    t = str(text or '').strip()
    return t if not t or t[-1] in '。！？' else t + '。'


def _first_sentences(text, n=2):
    parts = [p for p in re.split(r'(?<=[。！？])', str(text or '')) if p.strip()]
    return ''.join(parts[:n]), ''.join(parts[n:])


def webp_size(path):
    """WebP 寬高（標準函式庫讀檔頭：VP8／VP8L／VP8X）；讀不到回 None。"""
    try:
        b = Path(path).read_bytes()[:40]
    except OSError:
        return None
    if b[:4] != b'RIFF' or b[8:12] != b'WEBP':
        return None
    kind = b[12:16]
    if kind == b'VP8 ':
        return int.from_bytes(b[26:28], 'little') & 0x3FFF, int.from_bytes(b[28:30], 'little') & 0x3FFF
    if kind == b'VP8L':
        v = int.from_bytes(b[21:25], 'little')
        return (v & 0x3FFF) + 1, ((v >> 14) & 0x3FFF) + 1
    if kind == b'VP8X':
        return int.from_bytes(b[24:27], 'little') + 1, int.from_bytes(b[27:30], 'little') + 1
    return None


def article_image(ctx, key, text, deck, name):
    """文章「先說結論」配一張簡報封面航照（同資料夾的 WebP），alt 與圖說寫社區名＋畫面內容＋航照出處。"""
    imgs = grab(text, 'IMG') or {}
    cover = deck.get('cover') or 'p1'
    fn = imgs.get(cover)
    if not fn or not re.fullmatch(r'[\w.-]+\.webp', fn):
        return None
    size = webp_size(ctx['root'] / key / fn)
    if not size:
        return None
    cap = next((clean(p[1]) for p in deck.get('photos') or [] if p and p[0] == cover and len(p) > 1), '') or '社區航照'
    return {'src': fn, 'w': size[0], 'h': size[1], 'alt': f'{name}航照｜{cap}',
            'caption': f'{name}｜{cap}（航照：內政部國土測繪中心正射影像，現況以現場為準）'}


# ---------------------------------------------------------------------- 同社區不同棟、不同面向
# 2026-11-24 林津陞「繼續做同社區不同棟面向怎麼看」（競品分析建議第 5 項）。只用頁面已有資料：
# SITE.blds（地圖建物輪廓，me＝本社區）、data/doors（門牌定位）、data/units（每戶最新一筆實價登錄）。
# 門牌對到最近的本社區建物（40 公尺內）；各面朝向＝輪廓每條邊的外法線方向，依長度合併成八方位。
# 「棟」是依輪廓與門牌推算，不是建商的棟別編號；方位的說明只寫一般日照常識，不寫模擬時數。
DIR8 = ['北', '東北', '東', '東南', '南', '西南', '西', '西北']
DIR_TIPS = {
    '南': '冬天太陽低，陽光照得進屋裡；夏天太陽高，直射比較少',
    '北': '一年到頭直射陽光少，光線比較穩定，冬天偏陰涼',
    '東': '早上有陽光，下午比較涼',
    '西': '下午會西曬，夏天要注意隔熱和窗簾',
    '東南': '上午陽光多，冬天也曬得到',
    '西南': '下午陽光多，夏天午後會西曬',
    '東北': '只有清晨有一點陽光，整體偏陰涼',
    '西北': '傍晚有陽光，夏天傍晚會西曬，冬天偏陰涼',
}


def dir8(deg):
    return DIR8[int(((deg % 360) + 22.5) // 45) % 8]


def _local_m(lat, lon, lat0, lon0):
    return ((lon - lon0) * 111320 * math.cos(math.radians(lat0)), (lat - lat0) * 110540)


def _in_poly(pt, poly):
    x, y = pt
    c = False
    for i in range(len(poly)):
        (x1, y1), (x2, y2) = poly[i], poly[i - 1]
        if (y1 > y) != (y2 > y) and x < (x2 - x1) * (y - y1) / (y2 - y1) + x1:
            c = not c
    return c


def _dist_poly(pt, poly):
    best = float('inf')
    for i in range(len(poly)):
        (x1, y1), (x2, y2) = poly[i - 1], poly[i]
        dx, dy = x2 - x1, y2 - y1
        t = max(0.0, min(1.0, ((pt[0] - x1) * dx + (pt[1] - y1) * dy) / ((dx * dx + dy * dy) or 1e-9)))
        best = min(best, math.hypot(pt[0] - x1 - t * dx, pt[1] - y1 - t * dy))
    return best


def poly_faces(poly):
    """建物輪廓各面朝向：[(八方位, 該方位牆面總長公尺)]，長的在前。座標 x＝東、y＝北（公尺）。"""
    area = sum(poly[i - 1][0] * poly[i][1] - poly[i][0] * poly[i - 1][1] for i in range(len(poly))) / 2
    acc = {}
    for i in range(len(poly)):
        (x1, y1), (x2, y2) = poly[i - 1], poly[i]
        dx, dy = x2 - x1, y2 - y1
        ln = math.hypot(dx, dy)
        if ln < 1:
            continue
        nx, ny = (dy, -dx) if area > 0 else (-dy, dx)  # 外法線
        k = dir8(math.degrees(math.atan2(nx, ny)))
        acc[k] = acc.get(k, 0) + ln
    return sorted(acc.items(), key=lambda kv: -kv[1])


def main_faces(faces, share=0.15):
    """佔牆面總長 share 以上的方位（長邊在前）。"""
    tot = sum(v for _, v in faces) or 1
    return [k for k, v in faces if v / tot >= share]


def _door_base(no):
    m = re.match(r'\d+', str(no or ''))
    return int(m[0]) if m else None


def building_info(ctx, name, text, deck):
    """回傳 {rows, per_door, road, cutoff, facing, floor}；資料不夠（沒有本社區輪廓或門牌）回 None。"""
    root = Path(ctx['root'])
    site = grab(text, 'SITE') or {}
    me = [b for b in site.get('blds') or [] if b.get('me') and len(b.get('p') or []) >= 3]
    try:
        doors = json.loads((root / 'data' / 'doors' / f'{name}.json').read_text(encoding='utf-8')).get('doors') or []
    except (OSError, ValueError):
        doors = []
    lat0, lon0 = deck.get('lat'), deck.get('lon')
    if not me or not doors or lat0 is None or lon0 is None:
        return None
    try:
        units = json.loads((root / 'data' / 'units' / f'{name}.json').read_text(encoding='utf-8'))
    except (OSError, ValueError):
        units = {}
    door_bldg = {}
    for d in doors:
        base = _door_base(d.get('no'))
        if base is None or d.get('lat') is None:
            continue
        p = _local_m(d['lat'], d['lon'], lat0, lon0)
        hit = next((i for i, b in enumerate(me) if _in_poly(p, b['p'])), None)
        if hit is None:
            dist, i = min((_dist_poly(p, b['p']), i) for i, b in enumerate(me))
            hit = i if dist <= 40 else None
        if hit is not None:
            door_bldg.setdefault(base, hit)
    if not door_bldg:
        return None
    floors_of = {}
    for addr, fl in (units.get('door_floors') or {}).items():
        b = _door_base(re.sub(r'^\D*', '', addr))
        if b is not None:
            floors_of[b] = max(floors_of.get(b, 0), fl or 0)
    price_of, road = {}, ''
    for u in units.get('units') or []:  # 每戶最新一筆；二樓以上住家；含車位未拆分的不算（同區域頁規則）
        if (u.get('floor') or 0) < 2 or u.get('use') != '住家用' or u.get('parking') == 'included' or not u.get('price'):
            continue
        b = _door_base(re.sub(r'^\D*', '', u.get('addr') or ''))
        if b is None:
            continue
        road = road or re.sub(r'\d.*$', '', u.get('addr') or '')
        price_of.setdefault(b, []).append(float(u['price']))
    rows = []
    for i in sorted(set(door_bldg.values())):
        ds = sorted(b for b, j in door_bldg.items() if j == i)
        ps = [x for b in ds for x in price_of.get(b, [])]
        fl = max((floors_of.get(b, 0) for b in ds), default=0)
        rows.append({'doors': ds, 'faces': main_faces(poly_faces(me[i]['p'])), 'floors': fl or None,
                     'n': len(ps), 'median': round(statistics.median(ps), 1) if len(ps) >= 3 else None})
    per_door = [(b, len(v), round(statistics.median(v), 1)) for b, v in sorted(price_of.items()) if len(v) >= 3]
    return {'rows': rows, 'per_door': per_door, 'road': road, 'cutoff': units.get('cutoff') or '',
            'period': units.get('period') or '', 'facing': deck.get('facing'), 'floor': deck.get('floor')}


def _doors_label(ds):
    return '、'.join(str(x) for x in ds) + '號'


def building_section(name, bi):
    """「不同棟、不同面向怎麼看」一節：{q, lead, body}；寫不出結論回 None。"""
    e = html.escape
    rows = bi['rows']
    note_price = (f"單價為二樓以上住家、每戶最新一筆的中位數，已扣除車位坪數與價格；車位未拆分的成交不計；"
                  f"不到 3 筆不算（{bi['cutoff']}）。")
    faces_all = []
    for r in rows:
        for k in r['faces']:
            if k not in faces_all:
                faces_all.append(k)
    if len(rows) >= 2:
        priced = [r for r in rows if r['median'] is not None]
        lead = f"依地圖建物輪廓與門牌位置，{name}的門牌分在{len(rows)}棟，各棟樓高、面向不一樣"
        if len(priced) >= 2:
            hi, lo = max(priced, key=lambda r: r['median']), min(priced, key=lambda r: r['median'])
            if hi is not lo:
                lead += (f"；實價登錄單價中位數，{_doors_label(hi['doors'])}那棟約{hi['median']}萬/坪、"
                         f"{_doors_label(lo['doors'])}那棟約{lo['median']}萬/坪（已扣除車位坪數與價格）")
        lead += '。'
        body = _table(['棟（門牌）', '樓高', '主要面向', '成交筆數', '單價中位數（萬/坪）'],
                      [(f"{bi['road']}{_doors_label(r['doors'])}", f"{r['floors']}層" if r['floors'] else '—',
                        '、'.join(r['faces']) or '—', str(r['n']), str(r['median']) if r['median'] is not None else '—')
                       for r in rows], min_width=560)
    else:
        r = rows[0]
        if len(r['faces']) < 2:
            return None
        opp = DIR8[(DIR8.index(r['faces'][0]) + 4) % 8]
        if opp in r['faces'][:2]:  # 長方形：最長兩面正好相對
            longs, shorts = r['faces'][:2], r['faces'][2:]
            lead = (f"依地圖建物輪廓，{name}的建物長邊朝{longs[0]}、{longs[1]}，大部分住戶的主要窗戶在這兩面"
                    + (f"；朝{'、'.join(shorts)}的短邊多半是邊間，多一面採光" if shorts else '') + '。')
        else:  # 輪廓不是長方形（L 形、幾棟相連），只寫外牆主要朝向
            lead = (f"依地圖建物輪廓，{name}的建物外牆主要朝{'、'.join(r['faces'])}，"
                    '不同位置的住戶面向不一樣，同樣坪數也可能一戶朝陽、一戶背陽。')
        body = ''
        pd = bi['per_door']
        if len(pd) >= 2:
            body += ('<p>不同門牌（不同的梯）成交單價也會有差，下表是各門牌的實價登錄：</p>'
                     + _table(['門牌', '成交筆數', '單價中位數（萬/坪）'],
                              [(f"{bi['road']}{b}號", str(n), str(m)) for b, n, m in pd], min_width=360))
    tips = [k for k in faces_all if k in DIR_TIPS]
    if tips:
        body += '<h3>各面向的一般日照特性</h3><ul>' + ''.join(f'<li>朝{e(k)}：{e(DIR_TIPS[k])}。</li>' for k in tips) + '</ul>'
    if bi.get('facing') is not None:
        body += (f"<p>簡報與影片的日照模擬是以正面朝{e(dir8(bi['facing']))}"
                 + (f"、{e(str(bi['floor']))}樓" if bi.get('floor') else '') + '示意；'
                 '其他面向、樓層，以及被周邊大樓擋到的程度都會不同，看屋時建議上午、下午各去一次，站到窗邊看。</p>')
    body += ('<p class="sa-note">棟別是依地圖建物輪廓（OpenStreetMap、內政部國土測繪中心）與門牌定位推算，不是建商的棟別編號；'
             '面向是建物外牆的大致方位，各戶實際座向以現場及權狀為準。' + (e(note_price) if len(rows) >= 2 or len(bi['per_door']) >= 2 else '') + '</p>')
    return {'q': f'{name}不同棟、不同面向差在哪？怎麼選？', 'lead': lead, 'body': body}


# 2026-11-30 日照更正連結（林津陞「2跟3都照你說的做」）：社區頁「看影片版」播的完整片日照段朝向設錯，完整片照放不換；
# data/sunfix.json 記 {頁面 key: {"fix": 更正版 YouTube 編號, "old": 朝向錯的完整片編號}}，文章「日照」那一節最後加一行更正句＋連結。
# 更正版只出現在這一行：不進 videos.json、VideoObject、影片按鈕（不會因為上傳日較新取代完整片）。
# old 必須還在這頁的 videos.json 裡才顯示（完整片換掉或下架後，更正句自動消失，不會指錯片）。
SUNFIX_TEXT = '影片中日照朝向有誤，正確的日照模擬請看：'
YT_ID = re.compile(r'[\w-]{11}')


def sunfix_of(ctx, key):
    fx = (ctx.get('sunfix') or {}).get(key) or {}
    fix, old = str(fx.get('fix') or ''), str(fx.get('old') or '')
    if not (YT_ID.fullmatch(fix) and YT_ID.fullmatch(old)) or fix == old:
        return None
    ids = {str(v.get('id') or '') for v in (ctx.get('videos') or {}).get(key) or []}
    if old not in ids or fix in ids:
        return None
    return fix


def sunfix_html(fix):
    if not fix:
        return ''
    url = f'https://youtu.be/{fix}'
    return f'<p class="sa-sunfix">{SUNFIX_TEXT}<a href="{url}" target="_blank" rel="noopener">{url}</a></p>'


UNITS_ROOT = [None]  # load_ctx 設定網站根目錄；社區頁實價題讀 data/units/<社區>.json


def unit_price_summary(name, ctx=None):
    """社區頁「實價登錄」題的成交單價（2026-12-18）。
    資料：data/units/<社區>.json 的 trend（同區域頁口徑：2 樓以上、住宅用途、成交在完工後、排除親友等特殊交易；
    車位有拆分的已扣除車位坪數與價格，車位未拆分的不列入）。只寫統計（中位數、範圍、筆數），不評論、不估價。
    林津陞 11/04「社區分析可以寫單價了」：只開放單價，總價／售價照擋。"""
    root = UNITS_ROOT[0]
    f = root / 'data' / 'units' / f'{name}.json' if root else None
    if not f or not f.exists():
        return None
    u = json.loads(f.read_text(encoding='utf-8'))
    tr = [t for t in u.get('trend') or [] if isinstance(t, list) and len(t) == 2]
    if len(tr) < 3:
        return None
    # 明顯異常（不到全體中位數一半、或超過兩倍；例：昇陽文化廳 110 年一筆 7.2 萬/坪）多半是申報或車位拆分錯誤，不列入
    m0 = _med([v for _, v in tr])
    odd = [t for t in tr if not (m0 / 2 <= t[1] <= m0 * 2)]
    tr = [t for t in tr if m0 / 2 <= t[1] <= m0 * 2]
    if len(tr) < 3:
        return None
    e = html.escape
    ym = lambda s: tuple(int(x) for x in s.split('/'))
    latest = max(ym(t[0]) for t in tr)
    year_ago = (latest[0] - 1, latest[1])
    recent = [v for d, v in tr if ym(d) > year_ago]
    by_year = collections.defaultdict(list)
    for d, v in tr:
        by_year[ym(d)[0]].append(v)
    rows = [(y, len(vs), _med(vs), min(vs), max(vs)) for y, vs in sorted(by_year.items())]
    cut = u.get('cutoff') or ''
    first = f'{tr and min(ym(t[0]) for t in tr)[0]}年'
    if len(recent) >= 3:
        head = (f'依內政部實價登錄（{cut}），{name}最近一年（{year_ago[0]}年{year_ago[1]}月之後）2樓以上住家成交{len(recent)}筆，'
                f'成交單價中位數約{_med(recent)}萬/坪，範圍{min(recent)}～{max(recent)}萬/坪')
    else:
        allv = [v for _, v in tr]
        head = (f'依內政部實價登錄（{cut}），{name}{first}以來2樓以上住家成交{len(tr)}筆，'
                f'成交單價中位數約{_med(allv)}萬/坪；最近一年只有{len(recent)}筆，筆數少，參考就好')
    lead = head + '；單價已扣除有拆分的車位，車位未拆分的成交不列入。樓層、面向、屋況不同，單價會差很多。'
    trows = [[f'{y}年', f'{n} 筆', f'{m}' if n >= 3 else '筆數少不列', f'{lo}～{hi}' if n >= 2 else f'{lo}'] for y, n, m, lo, hi in rows]
    note = ('資料來源：內政部不動產交易實價查詢服務網' + (f'，{e(cut)}' if cut else '') +
            '。只計 2 樓以上、住宅用途、大樓蓋好後的成交，已排除親友等特殊交易；單價已扣除有拆分的車位，車位未拆分的不列入'
            + (f'；另有{len(odd)}筆單價明顯偏離其他成交（可能是申報或車位拆分有誤），不列入' if odd else '')
            + '。中位數只是統計，不代表個別房屋。')
    body = (_table(['年度（民國）', '筆數', '單價中位數（萬/坪）', '單價範圍（萬/坪）'], trows)
            + f'<p class="sa-note">{note}</p>'
            + f'<p>每一戶的成交年月和單價，可以看<a href="/data/units/view.html?n={quote(name)}">{e(name)}每戶成交實價</a>。</p>')
    return {'lead': lead, 'body': body}


def article_sections(a):
    """文章的問答章節：每節 = {topic, q(h2 問句), lead(直接講結論的第一段，也是 FAQ 答案), body(HTML)}。
    資料只來自 a（頁面已有資料＋使照判讀）；沒資料的主題不產生。順序：結論 → 依關鍵字排的主題 → 優缺點 → 看屋確認。"""
    e = html.escape
    name, f = a['name'], dict(a['facts'])
    secs = {}

    # 位置、完工、樓層
    built, floors = f.get('完工', ''), f.get('樓高', '')
    if built or floors:
        bits = _join([f'{built}完工' if built and re.search(r'\d', built) else built, floors,
                      f"地下{f['地下層']}" if f.get('地下層') else '',
                      re.sub(r'（全案合計）$', '', f.get('戶數', '')), f.get('棟數', ''), f.get('結構', '')], '、')
        rows = [(k, re.sub(r'（全案合計）$', '', v) if v.startswith('全案') else v) for k, v in a['facts']]
        p = a.get('permit')
        if p:
            rows = [r for r in rows if r[0] not in ('建設', '營造')]
            rows.append(('使用執照', p['license']))
        body = '<table><tbody>' + ''.join(f'<tr><th scope="row">{e(k)}</th><td>{e(v)}</td></tr>' for k, v in rows) + '</tbody></table>'
        notes = _join([a.get('facts_src'), '使用執照依新北市政府工務局使用執照存根影像。' if p else ''], '')
        if notes:
            body += f'<p class="sa-note">{e(notes)}</p>'
        exp = a.get('expected_completion')
        if built == '興建中' and exp:  # 2026-11-12 林津陞：興建中的社區問「什麼時候完工」，答預計年份，不寫成保證
            rest = _join([floors, f"地下{f['地下層']}" if f.get('地下層') else '',
                          re.sub(r'（全案合計）$', '', f.get('戶數', '')), f.get('棟數', ''), f.get('結構', '')], '、')
            lead = f'{name}預計 {exp} 年完工，實際以使用執照核發為準' + (f'；規劃{rest}' if rest else '') + '。'
            if a.get('expected_src'):
                body += f'<p class="sa-note">預計完工時間：{e(clean(a["expected_src"]))}</p>'
            secs['完工'] = {'q': f'{name}什麼時候完工？幾層樓、幾戶？', 'lead': clean(lead), 'body': body}
        else:
            secs['完工'] = {'q': f'{name}是哪一年完工的？幾層樓、幾戶？', 'lead': clean(f'{name}{bits}。'), 'body': body}

    # 捷運
    st = a['stations']
    if st:
        lead = '；'.join(f'{n}{t}' for n, t in st) + '。'
        body = ''
        if a['buses']:
            body += '<p>最近的公車站：' + '；'.join(f'{e(n)}{e(t)}' for n, t in a['buses']) + '。</p>'
        if a.get('walk_measure'):
            body += f'<p class="sa-note">量法：{e(a["walk_measure"].rstrip("。"))}。</p>'
        body += f'<p class="sa-note">{e(a["walk_note"])}。</p>'
        secs['捷運'] = {'q': f'{name}到捷運站走路多久？', 'lead': clean(lead), 'body': body}

    # 生活機能
    if a['life'] or a['near_extra']:
        lead = '步行可到：' + '；'.join(f'{n}{t}' for n, t, _ in a['life'][:5]) + '。' if a['life'] else ''
        body = ('<ul>' + _li([(f'{n}（{k}）' if k else n, t) for n, t, k in a['life']]) + '</ul>') if a['life'] else ''
        if a['near_extra']:
            body += '<ul>' + _li(a['near_extra']) + '</ul>'
        if a['life']:
            body += f'<p class="sa-note">{e(a["walk_note"])}。地點名稱與位置參考政府開放資料與連鎖店官方門市查詢。</p>'
        if lead:
            secs['生活'] = {'q': f'{name}生活機能方便嗎？超市、超商、市場走路多久？', 'lead': clean(lead), 'body': body}

    # 學區
    if a['school']:
        body = '<p>學區每年可能調整，入學前記得再向學校或教育局確認。</p>'
        if a['schools_walk']:
            body += '<p>走路到學校：' + '；'.join(f'{e(n)}{e(t)}' for n, t in a['schools_walk']) + f'（{e(a["walk_note"])}）。</p>'
        secs['學區'] = {'q': f'{name}學區是哪裡？', 'lead': f'依政府公開資料，{name}的學區為{a["school"]}，實際以教育局公告為準。', 'body': body}

    # 日照
    if a['sun']:
        lead, rest = _first_sentences(a['sun'], 2)
        body = (f'<p>{e(rest)}</p>' if rest else '') + \
            '<p>日照會因為面向、樓層、前後棟距差很多，看屋時建議上午、下午各去一次，站到窗邊看實際的採光與視野。</p>' + \
            (f'<p class="sa-note">{e(a["sun_src"])}</p>' if a.get('sun_src') else '') + \
            sunfix_html(a.get('sunfix'))
        secs['日照'] = {'q': f'{name}日照好嗎？冬天曬得到太陽嗎？', 'lead': lead, 'body': body}

    # 同社區不同棟、不同面向（2026-11-24）
    if a.get('buildings'):
        sec = building_section(name, a['buildings'])
        if sec and clean(sec['lead'], True):
            secs['棟別'] = dict(sec, lead=clean(sec['lead'], True))

    # 車位
    ev = a.get('ev') or {}
    car = []
    if f.get('停車位'):
        car.append(f"依{a.get('car_src') or '使照'}資料，停車位為{f['停車位']}")
    if f.get('機車位'):
        car.append(f"機車位{f['機車位']}")
    if f.get('車位'):
        car.append(f"車位類型：{f['車位']}")
    deal_car = next((x for x in a['deals'] if re.match(r'^\s*車位[：:]', x)), '')
    if deal_car:
        car.append('實價登錄交易中，' + re.sub(r'^\s*車位[：:]\s*', '', re.split(r'(?<=[。])', deal_car)[0]).rstrip('。'))
    if car:
        asks = [x for x in (clean(y) for y in ev.get('ask') or []) if x]
        body = '<p>看屋時建議確認車位的產權登記方式、位置與進出動線，機車位是否需要另外申請。</p>'
        if asks:
            body += '<h3>電動車充電：可以先問管委會的事</h3><ul>' + ''.join(f'<li>{e(x)}</li>' for x in asks) + '</ul>'
            note = re.sub(r'[；;，,、]$', '。', clean(ev.get('note')))
            if note:
                body += f'<p class="sa-note">{e(note)}</p>'
        secs['車位'] = {'q': f'{name}有車位嗎？車位有多少？', 'lead': clean('；'.join(car) + '。'), 'body': body}

    # 公設（2026-11-11：簡報事實欄沒有的，用 data/facilities.json 補；只收建商資料或本店物件照片佐證的項目）
    fac = a.get('facilities') or {}
    if fac.get('items') and not f.get('公設'):
        f['公設'] = '、'.join(fac['items'])
    if fac.get('ratio') and not f.get('公設比'):
        f['公設比'] = fac['ratio']
    if f.get('公設') or f.get('公設比'):
        lead = _join([f"公設有{f['公設']}" if f.get('公設') else '', f"公設比{f['公設比']}" if f.get('公設比') else ''], '；') + '。'
        body = ''.join(f'<p>{e(x)}</p>' for x in (clean(t) for t in fac.get('notes') or []) if x)
        body += '<p>公設實際開放時間與使用規定，以管委會公告與規約為準，看屋時可以請管理室帶看。</p>'
        if fac.get('src'):
            body += f'<p class="sa-note">公設資料來源：{e(clean(fac["src"]))}</p>'
        secs['公設'] = {'q': f'{name}公設有哪些？公設比多少？', 'lead': clean(lead), 'body': body}

    # 管委會
    if f.get('管理'):
        secs['管委會'] = {'q': f'{name}有管委會嗎？管理方式怎麼樣？', 'lead': clean(f"管理方式：{f['管理']}。"),
                        'body': '<p>看屋時可以向管理室確認：社區規約、管理費收取方式、公共基金與近期公共修繕計畫，'
                                '以及有沒有進行中的社區爭議。</p>'}

    # 建商
    p = a.get('permit')
    ans = permit_answer(name, p)
    if ans:
        secs['建商'] = {'q': ans[0], 'lead': ans[1], 'body': ''}
    elif f.get('建設') or f.get('營造'):
        secs['建商'] = {'q': f'{name}是哪家建設公司蓋的？',
                      'lead': clean(_join([f"建設：{f['建設']}" if f.get('建設') else '', f"營造：{f['營造']}" if f.get('營造') else ''], '；') + '。'),
                      'body': ''}

    # 格局（實價登錄戶型分布）
    lay = a.get('layouts') or {}
    rows = [r for r in lay.get('rows') or [] if r.get('count')]
    if rows:
        top = max(rows, key=lambda r: r['count'])
        mp = top.get('main_ping') or []
        lead = (f"依實價登錄申報資料（{lay.get('cutoff') or ''}），{name}有成交紀錄的住宅以{top['label']}最多（{top['count']}筆）"
                + (f"，主建物約{mp[0]}～{mp[1]}坪" if len(mp) == 2 else '') + '。')
        body = ('<table><thead><tr><th scope="col">房數</th><th scope="col">筆數</th><th scope="col">主建物坪數</th></tr></thead><tbody>' +
                ''.join(f'<tr><td>{e(str(r.get("label")))}</td><td>{e(str(r.get("count")))}</td><td>'
                        + (e(f'{r["main_ping"][0]}～{r["main_ping"][1]} 坪') if len(r.get('main_ping') or []) == 2 else '')
                        + '</td></tr>' for r in rows) + '</tbody></table>')
        notes = ''.join(x for x in (clean(y) for y in lay.get('notes') or []) if x)
        if notes:
            body += f'<p class="sa-note">{e(notes)}</p>'
        secs['格局'] = {'q': f'{name}格局有哪些？幾房、幾坪？', 'lead': clean(lead), 'body': body}

    # 實價登錄（只寫筆數與期間；金額句已拿掉）
    deals = []
    for x in a['deals']:
        x = re.sub(r'^這[是些][^。]*。', '', x.strip()).strip()
        x = re.sub(r'[；;，,、]$', '。', x)
        if x and not re.match(r'^\s*車位[：:]', x):
            deals.append(x)
    up = unit_price_summary(name)  # 2026-12-18 林津陞「網域SEO要持續進行」「好」：實價題補成交單價（11/04「社區分析可以寫單價了」）
    if deals or up:
        lead, rest = _first_sentences(deals[0], 1) if deals else ('', '')
        body = ''.join(f'<p>{e(x)}</p>' for x in ([rest] if rest else []) + deals[1:])
        if up:  # 舊的「共幾筆、截至幾月公布」出自社區簡報，口徑與日期跟上面不同，有新統計就不再並列，免得數字對不起來
            body, lead = up['body'], up['lead']
        secs['實價'] = {'q': f'{name}實價登錄單價多少？有幾筆成交？' if up else f'{name}實價登錄有幾筆成交？', 'lead': lead, 'body': body}

    out = []
    # 結論（第一節）
    pros_h = [h or b for h, b in a['pros']][:3]
    cons_h = [h or b for h, b in a['cons']][:3]
    lead = _sent(a['where']) + (f'走到{st[0][0]}{st[0][1]}。' if st else '') + \
        (f"優點是{'、'.join(pros_h)}；" if pros_h else '') + (f"要留意的是{'、'.join(cons_h)}。" if cons_h else '')
    lead = lead.replace('；。', '。').rstrip('；') + ('' if lead.endswith('。') else '。')
    body = '<p>適不適合，要看你最在意的是什麼。下面把買方最常搜尋的問題一題一題整理，每題第一段先講結論，數字都標了出處，實際狀況還是以現場為準。</p>'
    im = a.get('image')
    if im:
        body += (f'<figure><img src="{e(im["src"], quote=True)}" alt="{e(im["alt"], quote=True)}" width="{im["w"]}" height="{im["h"]}" '
                 f'loading="lazy" decoding="async"><figcaption>{e(im["caption"])}</figcaption></figure>')
    if a.get('interior'):
        body += f'<h3>{e(a.get("interior_h2") or "從空中看" + name)}</h3><p>{e(a["interior"])}</p>'
    out.append({'topic': '結論', 'q': f'{name}可以買嗎？先說結論', 'lead': clean(lead), 'body': body})
    order = list(a.get('topic_order') or TOPIC_DEFAULT)
    if '棟別' in order and '日照' in order:  # 接在日照後面讀（不影響標題：finish_article 不拿它當標題字）
        order.remove('棟別')
        order.insert(order.index('日照') + 1, '棟別')
    out += [dict(secs[t], topic=t) for t in order if t in secs]
    # 優缺點、看屋確認
    if a['pros'] or a['cons']:
        lead = (f"優點：{'；'.join(pros_h)}。" if pros_h else '') + (f"要留意：{'；'.join(cons_h)}。" if cons_h else '')
        body = ''.join((f'<h3>{e(h)}</h3>' if h else '') + (f'<p>{e(b)}</p>' if b else '') for h, b in a['pros'])
        # 2026-11-21：題目加「評價」（Search Console 有「○○社區的評論」，自動完成多數社區都有「評價」「評論」）
        out.append({'topic': '優缺點', 'q': f'{name}評價如何？優缺點有哪些？', 'lead': clean(lead), 'body': body})
    if a['cons']:
        lead = f"看{name}要先確認的是：{'；'.join(cons_h)}。"
        body = ''.join((f'<h3>{e(h)}</h3>' if h else '') + (f'<p>{e(b)}</p>' if b else '') for h, b in a['cons'])
        out.append({'topic': '看屋', 'q': f'{name}缺點是什麼？看屋時要確認什麼？', 'lead': clean(lead), 'body': body})
    out = [s for s in out if s['lead']]
    # 日照更正連結的退路（2026-11-30 國家文化館：旁白沒有日照段、文章沒有日照節）：放在文章最後一節的結尾，獨立一段
    if a.get('sunfix') and out and not any(s['topic'] == '日照' for s in out):
        out[-1] = dict(out[-1], body=(out[-1].get('body') or '') + sunfix_html(a['sunfix']))
    return out


KEYWORD_SEEDS = ['', '優缺點', '可以買嗎', '缺點', '日照', '捷運', '學區', '管委會', '車位', '公設', '建商', '評價', '社區',
                 '格局', '坪數']


def fetch_keywords(name, seeds=KEYWORD_SEEDS, pause=0.4, bases=None):
    """Google 搜尋框自動完成（社區名＋空白、＋優缺點…），只留含社區名的詞；負面詞放 excluded。只用標準函式庫。
    bases：keywords.json 有 alias 時改用別名查（「大禾 」會帶出大禾拉麵、大禾設計這類同名店家）。"""
    import time
    import urllib.request
    got = []
    for b, s in [(b, s) for b in (bases or [name]) for s in seeds]:
        q = f'{b} {s}'.strip() + ('' if s else ' ')
        u = 'https://suggestqueries.google.com/complete/search?client=chrome&hl=zh-TW&gl=tw&q=' + quote(q)
        d = json.loads(urllib.request.urlopen(urllib.request.Request(u, headers={'User-Agent': 'Mozilla/5.0'}), timeout=20)
                       .read().decode('utf-8', 'replace'))
        got += [re.sub(r'\s+', '', x) for x in d[1] if re.sub(r'\s+', '', x) not in got]
        time.sleep(pause)
    mine = [x for x in dict.fromkeys(got) if name in x and not re.search(r'[乐价录卖电]', x)]
    return {'queries': [x for x in mine if not NEGATIVE_WORDS.search(x)],
            'excluded': [x for x in mine if NEGATIVE_WORDS.search(x)]}


def save_keywords(root, name, fetched=None):
    """data/keywords.json 合併新抓的自動完成（保留原本人工查的「其他人也搜尋了」等）。"""
    kf = Path(root) / 'data' / 'keywords.json'
    data = json.loads(kf.read_text(encoding='utf-8')) if kf.exists() else {}
    old = data.get(name) or {}
    new = fetched if fetched is not None else fetch_keywords(name, bases=aliases_of(old, name) or None)
    # 2026-12-13 重抓時保留人工欄位（title、desc、showing 等）：原本只留 alias／typos，
    # 龍鳳雙星本機預覽發布時把林津陞的「實際帶看經驗」洗掉；12/06 五頁的標題說明重發布時也會被洗掉
    entry = {**{k: v for k, v in old.items() if k not in ('queries', 'related', 'excluded', 'checked', 'source')},
             'queries': list(dict.fromkeys((old.get('queries') or []) + new['queries'])),
             'related': old.get('related') or [],
             'excluded': list(dict.fromkeys((old.get('excluded') or []) + new['excluded'])),
             'checked': __import__('datetime').date.today().isoformat(),
             'source': old.get('source') or 'Google 搜尋自動完成（社區名＋空白與優缺點、可以買嗎、日照、捷運、學區、管委會、車位、公設、建商等）'}
    if entry != old:
        data[name] = entry
        write_json(kf, data)
    return entry


def aliases_of(kw, name):
    """keywords.json 的 alias：買方實際搜尋的社區名（例：大禾 → 興富發大禾；2026-11-11 Google 自動完成幾乎都是「興富發大禾」）。"""
    al = (kw or {}).get('alias') or []
    al = [al] if isinstance(al, str) else al
    return [x.strip() for x in al if isinstance(x, str) and x.strip() and x.strip() != name and not NEGATIVE_WORDS.search(x)]


def typos_of(kw, name):
    """keywords.json 的 typos：買方常打錯的寫法（例：三輝歌劇苑 → 三輝歌劇院；2026-11-21 Search Console 實際搜尋詞）。
    只寫進文章開頭那一句與 JSON-LD alternateName，不進 title／h1。"""
    return aliases_of({'alias': (kw or {}).get('typos')}, name)


def names_of(kw, name):
    """別名＋常見錯字（JSON-LD alternateName 用）。"""
    out = []
    for x in aliases_of(kw, name) + typos_of(kw, name):
        if x not in out:
            out.append(x)
    return out


def display_name(name, alias):
    """title／h1 用的名字：別名含原名（興富發大禾 ⊃ 大禾）就用別名，否則「原名（別名）」。"""
    if not alias:
        return name
    return alias[0] if name in alias[0] else f'{name}（{alias[0]}）'


def finish_article(a, kw, place, where_short, station, town=''):
    """依關鍵字排序主題，產生章節、title、h1、meta description、FAQ（＝章節問句＋第一段）。"""
    a['topic_order'] = topic_order(kw)
    a['keywords'] = [q for q in (kw or {}).get('queries') or [] if not NEGATIVE_WORDS.search(q)]
    a['alias'] = aliases_of(kw, a['name'])
    a['typos'] = [x for x in typos_of(kw, a['name']) if x not in a['alias']]
    # 2026-12-13 林津陞「用地圖重量新埔民生站到社區大門，寫出量法」：人工重量的步行量法，寫在捷運那段（要在產生章節之前）
    a['walk_measure'] = clean(str((kw or {}).get('walk_measure') or '').strip())
    a['sections'] = article_sections(a)
    # 標題不放「實價登錄」「完工年」：搜這兩個詞的人多半要看房價，文章不寫價格，放標題會答非所問（章節照留）
    labels = [TOPICS[s['topic']][0] for s in a['sections'] if s['topic'] in TOPICS and s['topic'] not in ('實價', '完工', '棟別')]
    disp = display_name(a['name'], a['alias'])
    a['title'] = question_title(disp, labels, town)
    # 2026-11-26 林津陞同意（樣張二）：keywords.json 可指定單一社區的 title（例：國家文化館放實價登錄與捷運步行）；
    # 指定的字要先過法遵：步行分鐘要跟本頁步行路線一致，不寫價格數字
    if (kw or {}).get('title'):
        a['title'] = str(kw['title']).strip()
    a['h1'] = question_h1(disp, place, labels)
    a['desc'] = question_desc(disp, where_short, station, labels)
    # 2026-12-06 林津陞「４．好」（雲端轉達，問題：網站三項要不要上線，含 5 頁標題描述選全改或只改標題；未指定→照草稿全改）：
    # keywords.json 可指定單一社區的 desc，比照 title；照樣過 clean()（禁用詞、金額、屋齡整句刪）
    if (kw or {}).get('desc'):
        a['desc'] = clean(str(kw['desc']).strip()) or a['desc']
    # 2026-12-13 林津陞「這個新建的實際帶看經驗 應該是每個社區都要有阿」：keywords.json 單一社區可放 showing
    # （段落清單，只放他本人說過的帶看觀察）；照樣過 clean()；沒有就不顯示這一段
    a['showing'] = [t for t in (clean(str(p).strip()) for p in ((kw or {}).get('showing') or [])) if t]
    a['qa'] = [(s['q'], s['lead']) for s in a['sections']]
    return a


def hp_rows(items, community=True):
    """DECK.pros／cons 的 {h, p} → [(標題, 內文)]，兩段各自過 clean()。"""
    out = []
    for p in items or []:
        h, b = clean(p.get('h'), community), clean(p.get('p'), community)
        if h or b:
            out.append((h, b))
    return out


def nearby_communities(ctx, name, lat, lon, n=4):
    """附近社區：地圖上有簡報的社區，依直線距離取最近 n 個（只拿來排序，不寫距離數字）。"""
    rows = []
    for c in ctx['communities'].values():
        if c.get('name') == name or not c.get('deck') or not c.get('lat') or not lat:
            continue
        d = math.hypot(float(c['lat']) - float(lat), (float(c['lon']) - float(lon)) * 0.91)
        rows.append((d, c))
    rows.sort(key=lambda x: x[0])
    out = []
    for _, c in rows[:n]:
        entry = ctx['decks'].get(str(c['deck']).strip('/'), {})
        county, district, road = split_area(entry.get('area'))
        out.append({'name': c['name'], 'href': '/' + quote(str(c['deck']).strip('/')) + '/',
                    'where': f"{district}{c.get('road') or road}"})
    return out


def permit_entry(annex):
    """存根判讀 annex.json → data/permits.json 的一筆。只收看得清楚的名稱（「看不清楚」「姓名欄空白」不收），去掉括號裡的負責人姓名。"""
    if not annex or not annex.get('字號'):
        return None

    def names(v):
        out = []
        for x in (v if isinstance(v, list) else [v] if v else []):
            x = str(x).strip()
            if not x or re.match(r'(看不清楚|姓名欄|空白|不明)', x):
                continue
            x = re.sub(r'等$', '', re.split(r'[（(]', x)[0].strip()).strip()
            if x and re.search(r'(公司|工程|營造|建設|開發)', x):
                out.append(x)
        return out
    e = {'license': str(annex['字號']).strip(), 'builder': names(annex.get('起造人')),
         'contractor': names(annex.get('承造人')), 'src': '新北市政府工務局使用執照存根影像'}
    return e if e['builder'] or e['contractor'] else None


# 2026-11-11 林津陞核准（大禾「可以 寫上興富發」）：存根影像起造人欄空白時，可在 permits.json 人工加
# "builder_open": ["…"]＋"builder_open_src": "參考政府公開資料"（新北市使照開放資料的起造人欄）。只限起造人名稱，
# 層數、戶數、車位等數字一律仍以存根影像為準；存根看得到起造人（builder 有值）時不用開放資料。
OPEN_KEYS = ('builder_open', 'builder_open_src')


def builder_open(permit):
    """存根起造人空白時，permits.json 人工標註的開放資料起造人（只收公司名稱）。"""
    if not permit or permit.get('builder'):
        return []
    v = permit.get('builder_open') or []
    v = [v] if isinstance(v, str) else v
    return [x.strip() for x in v if isinstance(x, str) and re.search(r'(公司|工程|營造|建設|開發)', x) and not re.search(r'\d', x)]


def save_permit(root, name, annex):
    """社區版發布時把使照起造人／承造人寫進總站 data/permits.json（文章「基本資料」與常見問題用）；判讀不到就不動。
    人工加的開放資料起造人（builder_open／builder_open_src）重新發布時保留。"""
    e = permit_entry(annex)
    if not e:
        return None
    pf = Path(root) / 'data' / 'permits.json'
    data = json.loads(pf.read_text(encoding='utf-8')) if pf.exists() else {}
    old = data.get(name) or {}
    if old.get('license') == e['license']:
        e.update({k: old[k] for k in OPEN_KEYS if old.get(k)})
    if data.get(name) != e:
        data[name] = e
        write_json(pf, data)
    return e


def permit_answer(name, permit):
    if not permit:
        return None
    b, c = '、'.join(permit.get('builder') or []), '、'.join(permit.get('contractor') or [])
    bo = '、'.join(builder_open(permit))
    if bo:  # 存根起造人欄空白：起造人照開放資料寫，註明出處
        src = permit.get('builder_open_src') or '參考政府公開資料'
        lead = f"起造人（建設公司）是{bo}（{src}；使用執照存根影像的起造人欄空白）"
        if c:
            return (f'{name}是哪家建設公司、營造廠蓋的？', f"{lead}，使用執照（{permit['license']}）登記的承造人（營造廠）是{c}。")
        return (f'{name}是哪家建設公司蓋的？', f"{lead}。")
    if b and c:
        return (f'{name}是哪家建設公司、營造廠蓋的？', f"使用執照（{permit['license']}）登記的起造人是{b}，承造人（營造廠）是{c}。")
    if c:
        return (f'{name}是哪家營造廠蓋的？', f"使用執照（{permit['license']}）登記的承造人（營造廠）是{c}。")
    return (f'{name}的起造人是誰？', f"使用執照（{permit['license']}）登記的起造人是{b}。")


ARTICLE_CSS = (
    '#analysis{background:#fff;color:#0F2233;border-top:1px solid #E4E2EA;padding:32px 16px 56px;'
    'font:16px/1.85 system-ui,"PingFang TC","Noto Sans TC","Microsoft JhengHei",sans-serif;text-align:left}'
    '#analysis .sa-in{max-width:760px;margin:0 auto}'
    '#analysis h1{font-size:25px;line-height:1.45;margin:4px 0 10px;font-weight:800;color:#0F2233;letter-spacing:.01em}'
    '#analysis h2{font-size:20px;line-height:1.5;margin:34px 0 10px;padding-top:14px;border-top:1px solid #E4E2EA;color:#0F2233}'
    '#analysis h3{font-size:17px;line-height:1.5;margin:18px 0 4px;color:#0F2233}'
    '#analysis p{margin:0 0 12px}#analysis ul,#analysis ol{margin:0 0 12px;padding-left:1.4em}#analysis li{margin:2px 0}'
    '#analysis a{color:#0F2233;text-decoration:underline;text-decoration-color:#7C3AED;text-underline-offset:3px}'
    '#analysis .sa-meta,#analysis .sa-note{color:#4F5359;font-size:14px}'
    '#analysis .sa-lead{font-weight:600}'
    '#analysis figure{margin:10px 0 14px}#analysis figure img{display:block;width:100%;max-width:560px;height:auto;'
    'border-radius:6px;border:1px solid #E4E2EA}#analysis figcaption{font-size:13px;color:#4F5359;margin-top:4px}'
    '#analysis .sa-toc{background:#F4F2F9;border:1px solid #E4E2EA;border-radius:8px;padding:10px 14px;margin:8px 0 4px;font-size:15px}'
    '#analysis .sa-toc p{margin:0 0 4px;font-weight:600}#analysis .sa-toc ol{margin:0}'
    '#analysis .sa-kicker{display:inline-block;font-size:13px;color:#4F5359;border:1px solid #E4E2EA;border-radius:999px;padding:1px 10px}'
    '#analysis table{border-collapse:collapse;width:100%;margin:0 0 12px;font-size:15px}'
    '#analysis th,#analysis td{border-bottom:1px solid #E4E2EA;padding:6px 8px;text-align:left;vertical-align:top;'
    'white-space:normal;overflow-wrap:anywhere;font:inherit;color:#0F2233}'
    '#analysis th{white-space:nowrap;color:#4F5359;font-weight:600;width:7.5em}'
    '#analysis .sa-video{display:block;max-width:480px;text-decoration:none}'
    '#analysis .sa-video img{display:block;width:100%;height:auto;border-radius:6px;border:1px solid #E4E2EA}'
    '#analysis .sa-contact{background:#F4F2F9;border:1px solid #E4E2EA;border-radius:8px;padding:14px 16px;margin:12px 0}'
    '#analysis .sa-disc{font-size:13px;line-height:1.75;color:#4F5359;border-top:1px solid #E4E2EA;margin-top:28px;padding-top:12px}'
    '@media (max-width:520px){#analysis h1{font-size:22px}#analysis h2{font-size:19px}}')
# 簡報頁（property-deck）桌機版 html,body 固定 100% 高、簡報撐滿一個畫面：文章接在第一個畫面下面（往下捲才看到），
# 不擠壓簡報；手機版（860px 以下）本來就整頁捲動，文章照順序接在章節列後面。
ARTICLE_DECK_CSS = ('@media (min-width:861px){body{position:relative}#analysis{position:absolute;top:100%;left:0;right:0}}'
                    '@media (max-width:860px){#analysis{padding-left:0;padding-right:0}}')


def _li(rows):
    return ''.join(f'<li>{html.escape(a)}' + (f'：{html.escape(b)}' if b else '') + '</li>' for a, b in rows if a)


def fix_dup_words(t):
    """2026-12-13 林津陞「全站搜一次其他『捷運捷運』或類似重字，一起修」：社區名本身以「社區」結尾（千禧園社區）
    再接「社區分析」會變成「千禧園社區社區分析」；寫檔前統一收成一個。"""
    return t.replace('社區社區', '社區').replace('捷運捷運', '捷運')


def article_html(a):
    """社區分析文章（純 HTML，不靠 JS）。a 由 deck_graph／simple_community_graph 準備，每段文字都已過 clean()。"""
    e = html.escape
    name = a['name']
    out = [f'<p class="sa-kicker">社區分析・文字版</p>', f'<h1>{e(a["h1"])}</h1>',
           f'<p class="sa-meta">整理：林津陞（阿陞）' + (f'｜更新：{e(a["updated"])}' if a.get('updated') else '') + '</p>']
    also = list(a.get('alias') or []) + list(a.get('typos') or [])
    if also:  # 網路上常用的另一個名字、常見的錯字寫法（同一個社區）
        out.append(f'<p>{e(name)}在網路上也常寫成「' + '」「'.join(e(x) for x in also) + '」，指的是同一個社區。</p>')
    secs = a.get('sections') or []
    out.append(f'<p>帶看{e(name)}時，買方最常問的就是下面這幾題。我把查過的資料整理在這篇，每一題第一段先講結論，'
               '跟上面的互動簡報（3D 模型、日照模擬、步行地圖）是同一份資料，數字都標了出處，實際狀況還是要以現場為準。</p>')
    if len(secs) > 2:  # 目錄：讓讀者（與搜尋引擎）一眼看到這篇回答哪些問題
        out.append('<nav class="sa-toc" aria-label="本文問題"><p>這篇回答：</p><ol>' +
                   ''.join(f'<li><a href="#q-{i + 1}">{e(x["q"])}</a></li>' for i, x in enumerate(secs)) + '</ol></nav>')
    for i, x in enumerate(secs):
        out.append(f'<h2 id="q-{i + 1}">{e(x["q"])}</h2>')
        out.append(f'<p class="sa-lead">{e(x["lead"])}</p>')
        if x.get('body'):
            out.append(x['body'])
    if a.get('showing'):  # 2026-12-13 實際帶看經驗：林津陞本人帶看時的觀察；沒有內容不顯示
        out.append(f'<h2 id="showing">{e(name)}實際帶看經驗</h2>')
        out += [f'<p>{e(p)}</p>' for p in a['showing']]
        # 2026-12-13 副總：帶看經驗區只放老闆原話，不加提醒句

    vids =[v for v in a['videos'] if re.fullmatch(r'[\w-]{11}', str(v.get('id') or ''))]
    if vids:
        out.append(f'<h2>{e(name)}社區分析影片</h2>')
        for v in vids:
            vt = clean_segments(v.get('name'), '｜') or f'{name}社區分析'
            out.append(f'<p><a class="sa-video" href="https://www.youtube.com/watch?v={v["id"]}" target="_blank" rel="noopener">'
                       f'<img src="https://i.ytimg.com/vi/{v["id"]}/hqdefault.jpg" alt="{e(vt, quote=True)}" width="480" height="360" loading="lazy">'
                       f'</a></p><p>▶ <a href="https://www.youtube.com/watch?v={v["id"]}" target="_blank" rel="noopener">{e(vt)}</a>（YouTube）</p>')

    # 附近社區（內部連結，錨文字＝社區名＋社區分析）
    if a['nearby']:
        out.append(f'<h2>{e(name)}附近社區</h2>')
        out.append('<ul>' + ''.join(f'<li><a href="{e(c["href"], quote=True)}">{e(c["name"])}社區分析</a>'
                                    + (f'（{e(c["where"])}）' if c.get('where') else '') + '</li>' for c in a['nearby']) + '</ul>')
        out.append('<p>想一次比較位置，可以看<a href="/map/">板橋商圈地圖</a>，或回<a href="/">首頁</a>看全部社區分析。</p>')
    if a.get('area_page'):
        out.append(f'<p>{e(name)}所在區域的整理：<a href="{e(a["area_page"][1], quote=True)}">{e(a["area_page"][0])}</a>。</p>')
    if a.get('compare'):  # 2026-11-23 同區比較頁
        out.append(f'<p>{e(name)}和附近社區放在一起比：' + compare_links_html(a['compare']) + '。</p>')
    if a.get('guides'):
        out.append('<p>買房、賣房怎麼開始：' + '、'.join(f'<a href="/{k}/">{GUIDE_LABEL[k]}</a>' for k in a['guides']) + '。</p>')

    # 聯絡與完整揭露
    # 2026-11-23 買方、屋主兩個入口（林津陞選「買方屋主雙入口」）：原本文末只接買方；屋主那塊照賣房指南的寫法
    # （☆賣屋諮詢、LINE 關鍵字「賣房」，不放買方攻略）。興建中的社區還沒有屋主，只放買方。
    line = '<a href="https://line.me/R/ti/p/%40banqiao.asheng" target="_blank" rel="noopener">@banqiao.asheng</a>'
    tel = '<a href="tel:0925635678">0925-635-678</a>'
    guides = a.get('guides') or []
    out.append(related_html(a.get('related') or []))  # 2026-12-06 推薦閱讀（聯絡區塊前）
    seller = dict(a['facts']).get('完工') != '興建中'
    out.append(f'<h2>想買{e(name)}，還是你是{e(name)}屋主？</h2>' if seller else f'<h2>想看{e(name)}？</h2>')
    out.append(f'<div class="sa-contact"><h3 style="margin-top:0">我想買{e(name)}</h3>'
               f'<p>想知道{e(name)}目前有沒有房子在賣，歡迎聯絡；可以直接告訴我想要的格局、樓層和有沒有要車位。'
               + ('買房的預算、流程和費用，可以先看<a href="/buy/">板橋買房指南</a>。' if 'buy' in guides else '') + '</p>'
               f'<p>☆預約看屋請聯絡：林津陞 {tel}<br>加官方 LINE：{line}，'
               '聊天室輸入「攻略」，系統自動傳送《買房避坑攻略》電子檔（約2萬字／38頁）</p></div>')
    if seller:
        out.append(f'<div class="sa-contact"><h3 style="margin-top:0">我是{e(name)}屋主，在考慮要不要賣</h3>'
                   f'<p>可以告訴我坪數、樓層和屋況，我把{e(name)}實價登錄的成交紀錄整理給你參考，再一起看稅費和出售方式。'
                   + ('賣房的流程、稅費、文件與委託，可以先看<a href="/sell/">板橋賣房指南</a>。' if 'sell' in guides else '') + '</p>'
                   f'<p>☆賣屋諮詢請聯絡：林津陞 {tel}<br>加官方 LINE {line} 輸入「賣房」免費領《賣房不吃虧攻略》</p>'
                   + owner_line_btn(name) + '</div>')
    src = '；'.join(x.rstrip('。') for x in a.get('sources') or [])
    out.append('<div class="sa-disc"><p>' + '<br>'.join(e(x) for x in FULL_DISCLOSURE) + '</p>'
               '<p>' + (f'資料來源：{e(src)}。' if src else '本文資料參考政府公開資料。') +
               '步行距離與日照為規劃與模擬結果，學區以教育局公告為準，房屋資訊仍須以現場、產權資料及正式文件為準。</p></div>')
    css = ARTICLE_CSS + (ARTICLE_DECK_CSS if a['kind'] == 'deck' else '')
    return ('<!-- ARTICLE:START -->\n<style>' + css + '</style>\n'
            f'<article id="analysis" aria-label="{e(name)}社區分析文字版"><div class="sa-in">\n'
            + '\n'.join(x for x in out if x) + '\n</div></article>\n<!-- ARTICLE:END -->\n')


# 12/06 林津陞「3.好」（回答 Claude 問的第 3 項：網站屋主按鈕要不要放寬「行情」檢查、改回「我是屋主，想知道我家行情」）：
# 只放行這一句按鈕字，文章其他地方的「行情」照樣由 MONEY 擋（article_text 掃描前先拿掉這句）。
OWNER_BTN_TEXT = '我是屋主，想知道我家行情'


def owner_line_btn(name=''):
    """2026-12-05 屋主「查自家行情」入口（雲端轉達林津陞「這三個想法都不錯」，交辦 19 第三節）：
    按了打開官方 LINE、訊息框帶好「行情 社區名」，屋主自己按送出；網站不放表單、不存個資。不用「估價」。LINE 訊息帶「行情 社區名」讓 webhook 認得。
    按鈕字 12/05 原本寫「幫我整理成交紀錄」避開 MONEY 檢查，12/06 林津陞同意放寬，改回 OWNER_BTN_TEXT。
    官方 LINE 收到「行情」開頭的訊息由 line_webhook 回覆並記進客戶管理中心。"""
    from urllib.parse import quote as _q
    url = 'https://line.me/R/oaMessage/%40banqiao.asheng/?' + _q(('行情 ' + name).strip() if name else '行情 ', safe='')
    return ('<p class="sa-owner"><a class="sa-owner-btn" href="' + html.escape(url, quote=True) + '" target="_blank" rel="noopener" '
            'style="display:inline-block;background:#06C755;color:#fff;font-weight:700;padding:12px 18px;border-radius:999px;text-decoration:none">'
            + html.escape(OWNER_BTN_TEXT) + '</a></p>')  # 12/05 15:52 林津陞「小字拿掉，可以上線」


def article_text(block):
    """文章的純文字（法遵掃描用）：去掉 style 與標籤。"""
    s = re.sub(r'<style[^>]*>.*?</style>', ' ', block, flags=re.S)
    return html.unescape(re.sub(r'<[^>]+>', ' ', s)).replace(OWNER_BTN_TEXT, ' ')  # 屋主按鈕字放行（12/06）


def article_problems(block):
    """整篇再掃一次：金額（社區頁單價規則同 money_hit）、屋齡數字、禁用詞、店電話。"""
    t = article_text(block)
    probs = []
    for line in re.split(r'[。\n]', t):
        m = money_hit(line, True)  # 2026-11-21 文章只在社區／區域頁：實價登錄單價放行，總價、售價照擋
        if m:
            probs.append(f'含金額「{m}」')
    probs += [f'含屋齡數字「{m[0]}」' for m in AGE.finditer(t)]
    probs += [f'含禁用詞「{w}」' for w in banned_hits(t, community=True)]  # 文章只出現在社區／區域頁
    for must in ('謝政峯（99）北縣字第002181號', '林津陞（99）登字第148103號', '非凡不動產有限公司', '0925-635-678', '@banqiao.asheng'):
        if must not in t:
            probs.append(f'少了「{must}」')
    return probs


def set_head_text(head, title, desc):
    """社區頁：<title>、meta description、og:title／og:description（有才換）跟 JSON-LD 同一套文字。"""
    a = lambda s: html.escape(s, quote=True)
    head = re.sub(r'<title>[^<]*</title>', lambda m: f'<title>{html.escape(title)}</title>', head, count=1)
    for attr, val in (('name="description"', desc), ('property="og:title"', title), ('property="og:description"', desc),
                      ('name="twitter:title"', title), ('name="twitter:description"', desc)):
        head = re.sub(r'(<meta ' + re.escape(attr) + r' content=")[^"]*(")', lambda m: m[1] + a(val) + m[2], head, count=1)
    return head


def insert_article(rest, block):
    """文章接在章節列（<nav class="rail">）後面；找不到章節列就放在 </body> 前或檔尾。"""
    rest = ART_MARK.sub('', rest)
    m = re.search(r'<nav class="rail"[^>]*>\s*</nav>\n?', rest)
    if m:
        at = m.end()
        return rest[:at] + ('' if rest[at - 1] == '\n' else '\n') + block + rest[at:]
    i = rest.rfind('</body>')
    return (rest[:i] + block + rest[i:]) if i >= 0 else rest + block


def insert_article_link(rest):
    """頁首「看商圈地圖」旁加「看文字版分析」（跳到文章）。"""
    rest = ART_LINK_MARK.sub('', rest)
    link = '<!-- ARTICLE-LINK:START --><a href="#analysis">看文字版分析</a><!-- ARTICLE-LINK:END -->'
    m = re.search(r'href="/map/">看商圈地圖</a>', rest)
    if not m:
        return rest
    return rest[:m.end()] + link + rest[m.end():]


def map_links_block(ctx):
    """商圈地圖頁的靜態社區文章清單（地圖本身是 JS 畫的，爬蟲看不到連結）。錨文字＝社區名＋社區分析。"""
    items = []
    for c in ctx['communities'].values():
        if not c.get('deck'):
            continue
        key = str(c['deck']).strip('/')
        if not (ctx['root'] / key / 'index.html').exists():
            continue
        area = (ctx['areas'].get(c.get('area')) or {}).get('name') or ''
        items.append((area, c['name'], f'<li><a href="/{quote(key)}/">{html.escape(c["name"])}社區分析</a>'
                      + (f'（{html.escape(area)}・{html.escape(c.get("road") or "")}）' if area else '') + '</li>'))
    items.sort(key=lambda x: (x[0], x[1]))
    return ('<!-- MAPLINKS:START -->\n<style>.maplinks{margin:28px auto 8px;max-width:900px}.maplinks h2{font-size:22px;margin:0 0 8px}'
            '.maplinks ul{columns:2 260px;padding-left:1.2em;margin:8px 0 0}.maplinks li{margin:3px 0;break-inside:avoid}</style>\n'
            '<section class="wrap maplinks" id="community-articles" aria-label="社區分析文章">'
            '<h2>社區分析文章</h2><p>每個社區一篇：交通、日照、學區、生活機能與看屋重點，點社區名就能看完整分析。</p>'
            '<ul>' + ''.join(x[2] for x in items) + '</ul>'
            + (('<p>買房、賣房怎麼開始：' + '、'.join(f'<a href="/{k}/">{GUIDE_LABEL[k]}</a>' for k in GUIDE_KEYS if k in ctx.get('guides', {})) + '。</p>')
               if ctx.get('guides') else '')
            + '</section>\n<!-- MAPLINKS:END -->\n')


def apply_map_links(text, ctx):
    text = MAPLINKS_MARK.sub('', text)
    i = text.find('<footer class="site-foot"')
    if i < 0:
        return text
    return text[:i] + map_links_block(ctx) + text[i:]


GUIDE_LABEL = {'buy': '板橋買房指南', 'sell': '板橋賣房指南'}
GUIDE_LINK = re.compile(r'\[([^\]\[]+)\]\((/[^)\s]*|https://(?:tax|loan)\.banqiaoasheng\.com/[^)\s]*|https://lvr\.land\.moi\.gov\.tw/[^)\s]*|https://law\.moj\.gov\.tw/[^)\s]*|https://www\.land\.ntpc\.gov\.tw/[^)\s]*|https://www\.liquid\.net\.tw/[^)\s]*)\)')  # 12/17 加地政局、土壤液化查詢
# 指南不寫成交金額：數字＋萬／元／億、每坪、單價、總價、售價（「行情分析」「房價怎麼查」這類說法可以用）
# 2026-12-17 林津陞「這個在我們的網站解除好了」：「開價」二字不再擋（數字金額照擋）
GUIDE_MONEY = re.compile(r'\d[\d,.]*\s*(?:萬(?![字人次筆個])|元|億)|[一二三四五六七八九十百千兩]+萬(?![字人次筆個])|萬元|每坪|單價|總價|售價')


def guide_inline(text):
    """指南內文：先跳脫，再把 [文字](網址) 換成連結（只收本站、稅務小幫手、青安試算、內政部實價登錄）。"""
    return GUIDE_LINK.sub(lambda m: f'<a href="{m[2]}"' + ('' if m[2].startswith('/') else ' target="_blank" rel="noopener"')
                          + f'>{m[1]}</a>', html.escape(text, quote=False))


def guide_body(items):
    out = []
    for x in items or []:
        if isinstance(x, dict) and x.get('ul'):
            out.append('<ul>' + ''.join(f'<li>{guide_inline(y)}</li>' for y in x['ul']) + '</ul>')
        elif isinstance(x, dict) and x.get('html'):  # 程式產生、已跳脫的 HTML（區域頁的表格與清單）
            out.append(x['html'])
        elif isinstance(x, str) and x.strip():
            out.append(f'<p>{guide_inline(x)}</p>')
    return '\n'.join(out)


def guide_community_links(ctx):
    """指南頁連到每個社區分析（錨文字＝社區名＋社區分析）。"""
    rows = []
    for k in sorted((k for k in ctx['decks'] if k.startswith('community/')),
                    key=lambda k: (ctx['decks'][k].get('area') or '', ctx['decks'][k].get('name') or '')):
        if not (ctx['root'] / k / 'index.html').exists():
            continue
        d = ctx['decks'][k]
        where = re.sub(r'^新北市', '', (d.get('area') or '').replace('・', ''))
        rows.append(f'<li><a href="/{quote(k)}/">{html.escape(d["name"])}社區分析</a>'
                    + (f'（{html.escape(where)}）' if where else '') + '</li>')
    return rows


def guide_html(key, g, ctx):
    e = html.escape
    secs = g.get('sections') or []
    label = g.get('label') or GUIDE_LABEL[key]
    out = [f'<p class="sa-kicker">{e(label)}</p>', f'<h1>{e(g["h1"])}</h1>',
           '<p class="sa-meta">整理：林津陞（阿陞）' + (f'｜更新：{e(g["updated"])}' if g.get('updated') else '') + '</p>']
    out += [f'<p>{guide_inline(x)}</p>' for x in g.get('intro') or []]
    if len(secs) > 2:
        out.append('<nav class="sa-toc" aria-label="本文問題"><p>這篇回答：</p><ol>' +
                   ''.join(f'<li><a href="#q-{i + 1}">{e(x["q"])}</a></li>' for i, x in enumerate(secs)) + '</ol></nav>')
    for i, x in enumerate(secs):
        out += [f'<h2 id="q-{i + 1}">{e(x["q"])}</h2>', f'<p class="sa-lead">{e(x["lead"])}</p>', guide_body(x.get('body'))]
    rows = g['community_rows'] if 'community_rows' in g else guide_community_links(ctx)
    if rows:
        out.append(f'<h2>{e(g.get("community_h2") or "板橋社區分析")}</h2>')
        out.append('<p>每個社區一篇：捷運步行時間、日照、學區、生活機能、優缺點與看屋要確認的事。</p>')
        out.append('<ul>' + ''.join(rows) + '</ul>')
    other = [k for k in GUIDE_KEYS if k != key and k in ctx.get('guides', {})]
    areas = [] if key.startswith('area/') else area_links(ctx)
    if areas:
        out.append('<p>依區域看：' + '、'.join(areas) + '。</p>')
    if key == 'buy':  # 2026-11-23 同區比較頁：買房指南列全部，區域頁列本區的，比較頁列其他幾篇
        cmp_links = compare_links(ctx)
    elif key.startswith('area/'):
        cmp_links = compare_links(ctx, areas=ctx.get('area_pages', {}).get(key[5:], {}).get('areas') or [])
    elif key.startswith('compare/'):
        cmp_links = compare_links(ctx, skip=key[8:])
    else:
        cmp_links = []
    if cmp_links:
        out.append('<p>' + ('其他社區比較：' if key.startswith('compare/') else '社區比較：') + compare_links_html(cmp_links) + '。</p>')
    out.append('<p>想一次比較位置，可以看<a href="/map/">板橋商圈地圖</a>'
               + ''.join(f'；也可以看<a href="/{k}/">{GUIDE_LABEL[k]}</a>' for k in other) + '，或回<a href="/">首頁</a>。</p>')
    out.append('<h2>想聊聊？</h2>')
    kl = knowledge_links(ctx, skip=key[10:] if key.startswith('knowledge/') else None) if key in GUIDE_KEYS or key.startswith('knowledge') else []
    if kl and key != 'knowledge':  # 2026-11-23 房屋知識文章：買房／賣房指南與每篇知識文互相連
        out.insert(-1, '<p>' + ('其他房屋知識：' if key.startswith('knowledge/') else '房屋知識：') + compare_links_html(kl)
                   + '；全部文章在<a href="/knowledge/">房屋知識</a>。</p>')
    rel = related_html(related_items(key, ctx))  # 2026-12-06 推薦閱讀：區域頁、比較頁、知識文章，放在「想聊聊？」前
    if rel:
        out.insert(len(out) - 1, rel)
    seller_block = ('<div class="sa-contact"><p>☆賣屋諮詢請聯絡：林津陞 <a href="tel:0925635678">0925-635-678</a><br>'
                    '加官方 LINE <a href="https://line.me/R/ti/p/%40banqiao.asheng" target="_blank" rel="noopener">@banqiao.asheng</a>'
                    ' 輸入「賣房」免費領《賣房不吃虧攻略》</p></div>')
    if g.get('contact') == 'both':  # 房屋知識：買方、屋主都會看，兩塊分開放（屋主那塊不放買方攻略）
        out.append('<div class="sa-contact"><p>☆預約看屋請聯絡：林津陞 <a href="tel:0925635678">0925-635-678</a><br>'
                   '加官方 LINE：<a href="https://line.me/R/ti/p/%40banqiao.asheng" target="_blank" rel="noopener">@banqiao.asheng</a>，'
                   '聊天室輸入「攻略」，系統自動傳送《買房避坑攻略》電子檔（約2萬字／38頁）</p></div>')
        out.append(seller_block)
    elif g.get('contact') == 'seller':  # 給屋主的內容不放買方攻略（591-SOP 4.10）
        # 2026-11-13 林津陞：賣房攻略關鍵字「賣房」（不寫字數頁數，沒有查證過）
        out.append(seller_block)
    else:
        out.append('<div class="sa-contact"><p>☆預約看屋請聯絡：林津陞 <a href="tel:0925635678">0925-635-678</a><br>'
                   '加官方 LINE：<a href="https://line.me/R/ti/p/%40banqiao.asheng" target="_blank" rel="noopener">@banqiao.asheng</a>，'
                   '聊天室輸入「攻略」，系統自動傳送《買房避坑攻略》電子檔（約2萬字／38頁）</p></div>')
    # 2026-11-30 林津陞「好，請它加」：設定檔 fb_group {name, url, about} 有填才放 FB 社團連結（一般連結、不加 nofollow）
    fb = g.get('fb_group') or {}
    if fb.get('url', '').startswith('https://www.facebook.com/groups/') and fb.get('name'):
        out.append(f'<p>FB 社團：<a href="{e(fb["url"])}" target="_blank" rel="noopener">{e(fb["name"])}</a>'
                   + (f'，{e(fb["about"])}' if fb.get('about') else '') + '。</p>')
    src = '；'.join(x.rstrip('。') for x in g.get('sources') or [])
    out.append('<div class="sa-disc"><p>' + '<br>'.join(e(x) for x in FULL_DISCLOSURE) + '</p><p>'
               + (f'資料來源：{e(src)}。' if src else '') +
               (g.get('disclaimer') or '貸款條件依銀行核定；稅額以稅捐稽徵機關核定為準；房屋資訊仍須以現場、產權資料及正式文件為準。') + '</p></div>')
    return ('<!-- GUIDE:START -->\n<style>' + ARTICLE_CSS + '</style>\n'
            f'<article id="analysis" aria-label="{e(label)}"><div class="sa-in">\n'
            + '\n'.join(x for x in out if x) + '\n</div></article>\n<!-- GUIDE:END -->')


def guide_problems(block, g):
    """指南整篇掃一次：成交金額、屋齡數字、禁用詞、店電話、必要揭露與聯絡方式。"""
    t = article_text(block)
    for ok in g.get('money_ok') or []:  # 買方搜尋的問句本身（例「年薪一百萬可以買多少錢的房子？」）不是房價
        t = t.replace(ok, '')
    if g.get('unit_price_ok'):  # 區域頁：實價登錄單價依社區分析規則放行（要有車位分算說明），總價、售價照擋
        probs = [f'含金額「{m}」' for m in (money_hit(x, True) for x in re.split(r'[。\n]', t)) if m]
    else:
        probs = [f'含金額「{m[0]}」' for m in GUIDE_MONEY.finditer(t)]
    probs += [f'含屋齡數字「{m[0]}」' for m in AGE.finditer(t)]
    probs += [f'含禁用詞「{w}」' for w in banned_hits(t)]
    for must in ('謝政峯（99）北縣字第002181號', '林津陞（99）登字第148103號', '非凡不動產有限公司', '0925-635-678', '@banqiao.asheng'):
        if must not in t:
            probs.append(f'少了「{must}」')
    return probs


def guide_graph(key, text, ctx):
    g = ctx['guides'][key]
    url = page_url(key)
    page = {'@type': 'WebPage', '@id': url + '#webpage', 'url': url, 'name': g['title'], 'headline': g['h1'],
            'description': g['desc'], 'inLanguage': 'zh-Hant-TW', 'isPartOf': {'@id': WEBSITE_ID},
            'about': {'@id': AGENT_ID}, 'author': {'@id': PERSON_ID}, 'publisher': {'@id': AGENT_ID},
            'dateModified': g.get('updated'), 'breadcrumb': {'@id': url + '#breadcrumb'}}
    qa = [(x['q'], x['lead']) for x in g.get('sections') or []]
    graph = [{k: v for k, v in page.items() if v not in (None, '', [])}] + faq(url, qa) + \
        [breadcrumb(url, [(BRAND, SITE), (g.get('label') or GUIDE_LABEL[key], url)])]
    return graph, {'guide': g}


# ---------------------------------------------------------------------- 區域買房頁（2026-11-13）
# /area/<區域名>/：data/area_pages.json 設定區域名、標題與範圍說明，內容由本區社區頁已查證的資料彙整
# （捷運步行、生活機能、學區取自各社區頁；實價登錄只寫筆數與資料期間，取自 data/units）。查不到的整題不寫。

def area_members(ctx, cfg):
    out = []
    for c in ctx['communities'].values():
        if c.get('area') in cfg.get('areas', []) and c.get('deck'):
            key = str(c['deck']).strip('/')
            if (ctx['root'] / key / 'index.html').exists():
                out.append((key, c))
    return sorted(out, key=lambda x: x[1]['name'])


def area_page_of(ctx, name):
    c = ctx['communities'].get(name) or {}
    for n, cfg in ctx.get('area_pages', {}).items():
        if c.get('area') in cfg.get('areas', []) and (ctx['root'] / 'area' / n / 'index.html').exists():
            return ((cfg.get('label') or n) + '買房', '/' + quote('area/' + n) + '/')
    return None


def area_links(ctx):
    return [f'<a href="/{quote("area/" + n)}/">{html.escape(cfg.get("label") or n)}買房</a>'
            for n, cfg in ctx.get('area_pages', {}).items() if (ctx['root'] / 'area' / n / 'index.html').exists()]


def _school_short(x):
    """教育局全名 → 常用短名（新北市板橋區文聖國民小學 → 文聖國小；新北市立光復高級中學（國中部） → 光復高中（國中部））。"""
    x = re.sub(r'^新北市(?:板橋區|中和區|立)?', '', x.strip())
    return x.replace('國民小學', '國小').replace('國民中學', '國中').replace('高級中學', '高中')


def _minutes(t):
    m = re.search(r'約\s*(\d+)\s*分鐘', t or '')
    return int(m[1]) if m else None


def _table(head, rows, min_width=None):
    """區域頁的表格。外面包一層可左右滑的框（2026-11-23：手機上欄位多的表會把整頁撐寬）；
    min_width：欄位很多的表（整區總表）給最小寬度，手機上在框內左右滑，字不會被擠成一字一行。"""
    e = html.escape
    style = f' style="min-width:{min_width}px"' if min_width else ''
    return (f'<div class="sa-scroll" style="overflow-x:auto;-webkit-overflow-scrolling:touch"><table{style}><thead><tr>'
            + ''.join(f'<th scope="col">{e(h)}</th>' for h in head) + '</tr></thead><tbody>'
            + ''.join('<tr>' + ''.join(f'<td>{c}</td>' for c in r) + '</tr>' for r in rows) + '</tbody></table></div>')


def _half(ym):
    y, m = ym.split('/')
    return f'{int(y)}年{"上" if int(m) <= 6 else "下"}半年', (int(y), 0 if int(m) <= 6 else 1)


def _med(xs):
    xs = sorted(xs)
    n = len(xs)
    return round(xs[n // 2] if n % 2 else (xs[n // 2 - 1] + xs[n // 2]) / 2, 1)


def trend_svg(rows, label, caption=None, width=680):
    """每半年成交單價中位數（萬/坪）長條圖，純 SVG（不靠 JS，搜尋引擎與無障礙讀得到 title／desc）。
    caption、width：比較頁用同一張圖畫「各社區」的中位數（只有兩三根長條）時，換掉圖說、畫窄一點（手機上字才不會太小）。"""
    if not rows:
        return ''
    w, h, top, bottom, left = width, 250, 34, 46, 12
    vals = [r[2] for r in rows]
    lo = max(0, min(vals) * 0.8)
    hi = max(vals) * 1.05
    bw = (w - left * 2) / len(rows)
    parts = [f'<svg viewBox="0 0 {w} {h}" role="img" aria-labelledby="trend-t trend-d" style="width:100%;height:auto;max-width:{w}px">',
             f'<title id="trend-t">{html.escape(label)}實價登錄成交單價中位數（萬/坪）</title>',
             '<desc id="trend-d">' + html.escape('；'.join(f'{r[0]}{r[2]}萬/坪（{r[1]}筆）' for r in rows)) + '</desc>']
    for i, (period, n, v) in enumerate(rows):
        x = left + i * bw + bw * 0.18
        bh = (v - lo) / (hi - lo) * (h - top - bottom) if hi > lo else 10
        y = h - bottom - bh
        parts.append(f'<rect x="{x:.1f}" y="{y:.1f}" width="{bw * 0.64:.1f}" height="{bh:.1f}" rx="3" fill="#7C3AED"/>')
        parts.append(f'<text x="{x + bw * 0.32:.1f}" y="{y - 8:.1f}" text-anchor="middle" font-size="15" font-weight="700" fill="#0F2233">{v}</text>')
        short = re.sub(r'(\d+)年([上下])半年', r'\1\2', period).replace('（至目前）', '（至今）')  # 圖上用短標籤，表格寫全名
        parts.append(f'<text x="{x + bw * 0.32:.1f}" y="{h - bottom + 18:.1f}" text-anchor="middle" font-size="13" fill="#33475B">{html.escape(short)}</text>')
        parts.append(f'<text x="{x + bw * 0.32:.1f}" y="{h - bottom + 36:.1f}" text-anchor="middle" font-size="12" fill="#33475B">{n}筆</text>')
    parts.append('</svg>')
    return '<figure class="sa-chart" style="margin:12px 0">' + ''.join(parts) + '<figcaption class="sa-note">' + \
        html.escape(caption or '長條為每半年成交單價中位數（萬/坪），下方為期間（例：113上＝113年上半年）與筆數。') + '</figcaption></figure>'


def area_trend(arts, ctx, label, link):
    """區域頁的實價登錄單價走勢（2026-11-13 林津陞：「政府公告的 怎會算判斷？…你弄成圖表數據阿」）。
    資料：data/units/<社區>.json 的 trend（每筆成交的年月＋單價；2 樓以上、住宅用途、車位有拆分或沒有車位）。
    只做統計（中位數、筆數），不評論漲跌、不估價；資料期間與公布截止日照寫。"""
    e = html.escape
    pts, per, cut, periods = [], [], set(), set()
    for k, c, a in arts:
        f = ctx['root'] / 'data' / 'units' / f'{c["name"]}.json'
        if not f.exists():
            continue
        u = json.loads(f.read_text(encoding='utf-8'))
        tr = [t for t in u.get('trend') or [] if isinstance(t, list) and len(t) == 2]
        if not tr:
            continue
        cut.add(u.get('cutoff') or '')
        periods.add(u.get('period') or '')
        pts += tr
        per.append((k, c, tr))
    if len(pts) < 10:
        return None
    latest = max(pts, key=lambda t: tuple(int(x) for x in t[0].split('/')))[0]
    ly, lm = (int(x) for x in latest.split('/'))
    year_ago = (ly - 1, lm)
    groups = collections.defaultdict(list)
    for ym, v in pts:
        name, key = _half(ym)
        groups[(key, name)].append(v)
    cur = _half(latest)[0]  # 最新一期通常還沒過完（例：115年下半年只到公布截止日）
    rows = [(name + ('（至目前）' if name == cur else ''), len(vs), _med(vs))
            for (key, name), vs in sorted(groups.items()) if len(vs) >= 3][-6:]
    if not rows:
        return None
    cuts = '、'.join(sorted(x for x in cut if x))
    last = next((r for r in reversed(rows) if r[1] >= 10), rows[-1])  # 第一段用筆數夠多的最近一期
    lead = (f'依內政部實價登錄，{label}這幾個社區{last[0]}2樓以上住家的成交單價中位數約{last[2]}萬/坪（{last[1]}筆）'
            '；單價已扣除有拆分的車位，含車位未拆分的成交不列入。不同社區、樓層、屋況差很多，下面有每半年的走勢和各社區的數字'
            + (f'，資料{cuts}' if cuts else '') + '，以內政部最新資料為準。')
    trow = [[e(n), f'{c} 筆', f'{v}'] for n, c, v in rows]
    crow = []
    for k, c, tr in per:
        recent = [v for ym, v in tr if tuple(int(x) for x in ym.split('/')) > year_ago]
        crow.append([link(k, c), f'{len(recent)} 筆', f'{_med(recent)}' if len(recent) >= 3 else '筆數太少不列', f'{len(tr)} 筆'])
    notes = ('資料來源：內政部不動產交易實價查詢服務網（已排除親友等特殊交易與大樓蓋好前簽約的成交）'
             + (f'，資料期間{"、".join(sorted(x for x in periods if x))}' if periods else '') + (f'，{cuts}' if cuts else '')
             + '。只計 2 樓以上、住宅用途的成交；單價已扣除有拆分的車位，含車位未拆分的不列入；同一戶多次成交都列入。'
             '每半年少於 3 筆的期間不畫；之後的新成交未納入，以內政部最新資料為準。中位數只是統計，不代表個別房屋。')
    return {'q': f'{label}房價多少？實價登錄單價走勢',
            'lead': lead,
            'body': [{'html': trend_svg(rows, label)},
                     {'html': _table(['期間', '筆數', '單價中位數（萬/坪）'], trow)},
                     {'html': f'<h3>各社區近一年（{year_ago[0]}/{year_ago[1]:02d} 之後）</h3>'
                              + _table(['社區', '近一年筆數', '近一年單價中位數（萬/坪）', '資料期間總筆數'], crow)},
                     {'html': f'<p class="sa-note">{e(notes)}</p>'},
                     '每一戶的成交年月和單價，可以點各社區的「看每戶成交實價」查。']
            + ([{'html': '<p>新埔和江翠重劃區兩區並排看，在<a href="/price/">板橋房價一坪多少</a>。</p>'}] if price_live(ctx) else [])}


def price_live(ctx):
    """/price/ 板橋房價頁已上線（林津陞 2026-12-05「房價頁也上」）：檔案在、不是轉址頁。"""
    f = ctx['root'] / 'price' / 'index.html'
    return f.exists() and not redirect_stub(f)


def area_guide(name, ctx):
    """區域頁的內容（guide 格式）：每題第一段先講結論，資料全部來自本區社區頁。"""
    e = html.escape
    cfg = ctx['area_pages'][name]
    label = cfg.get('label') or name
    members = area_members(ctx, cfg)
    arts = []
    for key, c in members:
        text = (ctx['root'] / key / 'index.html').read_text(encoding='utf-8')
        _, summ = page_graph(key, text, ctx)
        a = (summ or {}).get('article') or {}
        arts.append((key, c, a))
    link = lambda key, c: f'<a href="/{quote(key)}/">{e(c["name"])}社區分析</a>'
    names = '、'.join(c['name'] for _, c, _ in arts)
    # 2026-11-23 整區總表（林津陞：「繼續做區域頁整區總表」）：本區每個社區一列，位置、完工、樓高、戶數、最近捷運、國小學區
    # 一張表看完；資料全部來自各社區頁已查證的事實欄（不寫屋齡數字、不寫價格），依走到最近捷運站的分鐘數排序。
    def row_of(k, c, a):
        f = dict(a.get('facts') or [])
        st = (a.get('stations') or [])[:1]
        mins = _minutes(st[0][1]) if st else None
        mrt = f'{_station_short(st[0][0])}約{mins}分鐘' if st and mins is not None else '—'  # 社區頁沒有列步行可到的捷運站
        sc = a.get('school') or (c.get('school') or '').replace('・', '、')
        es = '、'.join(x for x in (_school_short(y) for y in re.split(r'[、・]', sc)) if '國小' in x)
        return (mins if mins is not None else 999, c['name'],
                [f'<a href="/{quote(k)}/">{e(c["name"])}</a>', e(c.get('road') or ''), e(f.get('完工', '')),
                 e(re.sub(r'^地上', '', f.get('樓高', ''))), e(re.sub(r'（全案合計）$', '', f.get('戶數', ''))), e(mrt), e(es)])
    table = sorted(row_of(k, c, a) for k, c, a in arts)
    yrs = sorted(int(m[1]) for _, _, a in arts for m in [re.search(r'民國(\d+)年', dict(a.get('facts') or []).get('完工', ''))] if m)
    fls = sorted(int(m[1]) for _, _, a in arts for m in [re.search(r'(\d+)層', dict(a.get('facts') or []).get('樓高', ''))] if m)
    span = _join([f'完工從民國{yrs[0]}年到民國{yrs[-1]}年' if len(yrs) > 1 and yrs[0] != yrs[-1] else '',
                  f'樓高從{fls[0]}層到{fls[-1]}層' if len(fls) > 1 and fls[0] != fls[-1] else ''], '、')
    body = [{'html': _table(['社區', '位置', '完工', '樓高', '戶數', '最近捷運（步行）', '國小學區'], [r for _, _, r in table], min_width=720)},
            {'html': '<p class="sa-note">表格可以左右滑動。</p>'},
            {'html': '<p class="sa-note">依走到最近捷運站的時間排序（「—」是社區分析頁沒有列步行可到的捷運站）；完工、樓高、戶數取自各社區分析頁（使用執照等政府公開資料），'
                     '步行時間為估算，學區以教育局公告為準。屋齡請看各社區分析頁，依完工年月即時計算。</p>'}]
    cmp = compare_links(ctx, areas=cfg.get('areas') or [])
    if cmp:
        body.append({'html': '<p>位置相近的社區放在一起比：' + compare_links_html(cmp) + '。</p>'})
    secs = [{'q': f'{label}買房要看哪些社區？先說結論',
             'lead': f'我目前整理了{len(arts)}個{label}的社區：{names}' + (f'；{span}' if span else '') +
                     '。下面這張總表把位置、完工、樓高、捷運和學區排在一起，先挑出兩三個符合你需求的社區，再看各題的細節、實際去現場。',
             'body': body}]
    if cfg.get('range'):
        secs.append({'q': f'{label}的範圍在哪？', 'lead': cfg['range'],
                     'body': [f'想看各社區實際位置，可以打開[板橋商圈地圖](/map/)。'] + list(cfg.get('range_body') or [])})
    # 捷運
    rows, mins, notes = [], [], set()
    for k, c, a in arts:
        st = (a.get('stations') or [])[:1]
        if st:
            n, t = st[0]
            rows.append([link(k, c), e(n), e(t)])
            if _minutes(t) is not None:
                mins.append(_minutes(t))
            if a.get('walk_note'):
                notes.add(a['walk_note'].rstrip('。'))
    if rows:
        stations = []
        for r in rows:
            sname = html.unescape(re.sub(r'<[^>]+>', '', r[1]))
            sname = re.sub(r'（[^）]*）.*$|\d+號出口.*$', '', sname).strip()
            if sname not in stations:
                stations.append(sname)
        lead = (f'本區社區走到最近的捷運站，從約{min(mins)}分鐘到約{max(mins)}分鐘不等' if mins and min(mins) != max(mins)
                else (f'本區社區走到最近的捷運站約{mins[0]}分鐘' if mins else '本區社區到最近捷運站的步行時間列在下面'))
        lead += '；最近的站是' + '、'.join(stations) + '。'
        secs.append({'q': f'{label}到捷運站走路多久？', 'lead': lead,
                     'body': [{'html': _table(['社區', '最近捷運站', '步行'], rows)},
                              {'html': '<p class="sa-note">' + e('；'.join(sorted(notes)) or WALK_NOTE) + '。</p>'}]})
    # 生活機能
    life_rows, near = [], set()
    for k, c, a in arts:
        life = (a.get('life') or [])[:4]
        if life:
            life_rows.append([link(k, c), e('；'.join(f'{n}{t}' for n, t, _ in life))])
            near |= {n for n, t, _ in a.get('life') or [] if (_minutes(t) or 99) <= 5}
    if life_rows:
        lead = ((f'有社區走路5分鐘內就到的有：{"、".join(sorted(near)[:8])}' if near else '各社區步行可到的生活機能點列在下面')
                + '；每個社區最近的點不太一樣，可以對照下表。')
        secs.append({'q': f'{label}生活機能方便嗎？', 'lead': lead,
                     'body': [{'html': _table(['社區', '步行可到'], life_rows)},
                              {'html': '<p class="sa-note">地點名稱與位置參考政府開放資料與連鎖店官方門市查詢；步行距離出處同上一題。</p>'}]})
    # 學區
    sch_rows, es, jhs = [], [], []
    for k, c, a in arts:
        sc = a.get('school') or (c.get('school') or '').replace('・', '、')
        if sc:
            sch_rows.append([link(k, c), e('、'.join(_school_short(x) for x in re.split(r'[、・]', sc) if x.strip()))])
            for x in re.split(r'[、・]', sc):
                x = _school_short(x)
                tgt = es if '國小' in x or '國民小學' in x else jhs
                if x and x not in tgt:
                    tgt.append(x)
    if sch_rows:
        lead = ('依教育局學區查詢，本區社區的國小學區有' + '、'.join(es) + ('，國中有' + '、'.join(jhs) if jhs else '')
                + '；同一區不同里、鄰的學區不一樣，實際以教育局公告為準。')
        secs.append({'q': f'{label}學區是哪裡？', 'lead': lead,
                     'body': [{'html': _table(['社區', '學區'], sch_rows)},
                              '學區每年可能調整，入學前記得再向學校或教育局確認。']})
    # 實價登錄（只寫筆數與資料期間）
    deal_rows, total, cut, periods = [], 0, set(), set()
    for k, c, a in arts:
        f = ctx['root'] / 'data' / 'units' / f'{c["name"]}.json'
        if not f.exists():
            continue
        u = json.loads(f.read_text(encoding='utf-8'))
        n = sum(int(x.get('n') or 1) for x in u.get('units') or [])
        if not n:
            continue
        total += n
        cut.add(u.get('cutoff') or '')
        periods.add(u.get('period') or '')
        deal_rows.append([link(k, c), f'{n} 筆', e(u.get('period') or ''),
                          f'<a href="/data/units/view.html?n={quote(c["name"])}">看每戶成交實價</a>'])
    if deal_rows:
        cuts = '、'.join(sorted(x for x in cut if x))
        lead = (f'本區有每戶成交實價表的社區共{len(deal_rows)}個，合計{total}筆成交紀錄'
                + (f'（{cuts}）' if cuts else '') + '，已排除親友等特殊交易；之後的新成交以內政部最新公告為準。')
        secs.append({'q': f'{label}實價登錄有幾筆成交？', 'lead': lead,
                     'body': [{'html': _table(['社區', '筆數', '資料期間', '每戶成交實價'], deal_rows)},
                              {'html': '<p class="sa-note">資料來源：內政部不動產交易實價查詢服務網（已排除特殊交易），'
                                       '每個社區的門牌範圍與篩選條件寫在各自的每戶成交實價頁。</p>'}]})
    trend = area_trend(arts, ctx, label, link)
    if trend:  # 2026-11-21 林津陞同意：搜尋最多的是「○○房價」，房價這題排到結論後面第一題（原本排第 7）
        secs.insert(1, trend)
    # 看屋要確認
    cons, examples = [], []
    for k, c, a in arts:
        hs = [h for h, _ in (a.get('cons') or []) if h]
        if hs:
            cons.append(f'<li>{link(k, c)}：{e("；".join(hs))}</li>')
            examples.append(f'{c["name"]}要留意{hs[0]}')
    if cons:
        secs.append({'q': f'{label}買房要注意什麼？',
                     'lead': '每個社區要留意的地方不一樣，例如' + '，'.join(examples[:3]) +
                             '；看屋前先看各社區分析裡的「看屋要確認什麼」，到現場逐項確認。',
                     'body': [{'html': '<ul>' + ''.join(cons) + '</ul>'},
                              '買房的預算、流程和費用，可以先看[板橋買房指南](/buy/)；要賣房，可以看[板橋賣房指南](/sell/)。']})
    # 2026-12-17 關鍵字：area_pages.json 的 extra_qa（官方出處的題目，例如重劃單元、土壤液化），放在「範圍」那題後面
    pos = next((i + 1 for i, s in enumerate(secs) if s['q'].endswith('的範圍在哪？')), len(secs))
    for x in reversed(cfg.get('extra_qa') or []):
        secs.insert(pos, {'q': x['q'], 'lead': x['lead'], 'body': list(x.get('body') or [])})
    rows = [f'<li>{link(k, c)}' + (f'（{e(c.get("road") or "")}）' if c.get('road') else '') + '</li>' for k, c, _ in arts]
    # 2026-11-26 林津陞同意（樣張二）：標題、h1 可寫「{n}個社區」，數字由實際收錄的社區頁自動算，新增社區不會過時
    n = str(len(arts))
    return {'label': label, 'title': cfg['title'].replace('{n}', n), 'h1': cfg['h1'].replace('{n}', n),
            'desc': cfg['desc'].replace('{n}', n), 'updated': cfg.get('updated'),
            'contact': 'buyer', 'intro': cfg.get('intro') or [], 'sections': secs, 'unit_price_ok': True,
            'fb_group': cfg.get('fb_group'), 'community_rows': rows, 'community_h2': f'{label}社區分析',
            'sources': cfg.get('sources') or ['各社區分析頁（使照、教育局學區、官方資料核對過的步行點）', '內政部不動產交易實價查詢服務網']}


def area_graph(key, text, ctx):
    g = area_guide(key[5:], ctx)
    url = page_url(key)
    page = {'@type': 'WebPage', '@id': url + '#webpage', 'url': url, 'name': g['title'], 'headline': g['h1'],
            'description': g['desc'], 'inLanguage': 'zh-Hant-TW', 'isPartOf': {'@id': WEBSITE_ID},
            'about': {'@id': AGENT_ID}, 'author': {'@id': PERSON_ID}, 'publisher': {'@id': AGENT_ID},
            'dateModified': g.get('updated'), 'breadcrumb': {'@id': url + '#breadcrumb'}}
    qa = [(x['q'], x['lead']) for x in g['sections']]
    graph = [{k: v for k, v in page.items() if v not in (None, '', [])}] + faq(url, qa) + \
        [breadcrumb(url, [(BRAND, SITE), (g['label'], url)])]
    return graph, {'guide': g}


# ---------------------------------------------------------------------- 同區比較頁（2026-11-23）
# /compare/<名稱>/：林津陞 2026-11-23「幫我做同區比較頁」。data/compare_pages.json 只設定要比哪幾個社區
# （{名稱: {members:[社區名], place:'板橋新埔站周邊', updated, town?, title?, h1?, desc?, intro?}}），
# 內容全部來自各社區頁已查證的資料與 data/units 的實價登錄統計，並排成表格；只列事實，不評哪個比較好。
NUM_ZH = {2: '兩', 3: '三', 4: '四', 5: '五'}


def compare_label(cfg):
    return '、'.join(cfg.get('members') or []) + '比較'


def compare_links(ctx, name=None, areas=None, skip=None):
    """已上線的比較頁 [(文字, 網址)]。name：只列有這個社區的；areas：只列成員都在這些生活圈的；skip：不列自己。"""
    out = []
    for slug, cfg in ctx.get('compare_pages', {}).items():
        ms = cfg.get('members') or []
        if slug == skip or not (ctx['root'] / 'compare' / slug / 'index.html').exists():
            continue
        if name is not None and name not in ms:
            continue
        if areas is not None and not all((ctx['communities'].get(m) or {}).get('area') in areas for m in ms):
            continue
        out.append((compare_label(cfg), '/' + quote('compare/' + slug) + '/'))
    return out


def compare_links_html(links):
    return '、'.join(f'<a href="{html.escape(h, quote=True)}">{html.escape(t)}</a>' for t, h in links)


def ensure_compare_shells(root, ctx):
    """compare_pages.json 有、網站還沒有的比較頁：拿現成區域頁的外殼（頁首、揭露列、頁尾）建一頁空的，內容由 build_site 填。"""
    root = Path(root)
    src = next(iter(sorted((root / 'area').glob('*/index.html'))), None) if (root / 'area').is_dir() else None
    made = []
    for slug in ctx.get('compare_pages', {}):
        f = root / 'compare' / slug / 'index.html'
        if f.exists() or not src:
            continue
        t = GUIDE_MARK.sub('<!-- GUIDE:START --><!-- GUIDE:END -->', LD_MARK.sub('', src.read_text(encoding='utf-8')), count=1)
        t = t.replace(page_url('area/' + src.parent.name), page_url('compare/' + slug))
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(t, encoding='utf-8')
        made.append('compare/' + slug)
    return made


def _station_short(n):
    return re.sub(r'（[^）]*）.*$|\d+號出口.*$', '', n or '').strip()


def _ctable(arts, rows):
    """比較表：一欄一個社區（欄名連到社區頁）、一列一個項目；整列都沒資料的不列，單格沒資料寫「—」。"""
    e = html.escape
    rows = [(k, cells) for k, cells in rows if any(cells)]
    if not rows:
        return ''
    head = '<th scope="col">項目</th>' + ''.join(f'<th scope="col"><a href="/{quote(k)}/">{e(c["name"])}</a></th>' for k, c, _ in arts)
    body = ''.join(f'<tr><th scope="row" style="white-space:normal">{e(k)}</th>' + ''.join(f'<td>{c or "—"}</td>' for c in cells) + '</tr>' for k, cells in rows)
    return f'<div style="overflow-x:auto"><table><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table></div>'


def _ym(t):
    return tuple(int(x) for x in t.split('/'))


def compare_price(arts, ctx, names):
    """比較頁的實價登錄單價：每個社區近一年、近三年的筆數與單價中位數（口徑同區域頁 area_trend）。只做統計，不評高低。"""
    e = html.escape
    data, cut, periods = [], set(), set()
    for k, c, a in arts:
        f = ctx['root'] / 'data' / 'units' / f'{c["name"]}.json'
        u = json.loads(f.read_text(encoding='utf-8')) if f.exists() else {}
        tr = [t for t in u.get('trend') or [] if isinstance(t, list) and len(t) == 2]
        if tr:
            cut.add(u.get('cutoff') or '')
            periods.add(u.get('period') or '')
        data.append((k, c, tr, u))
    pts = [t for _, _, tr, _ in data for t in tr]
    if sum(1 for _, _, tr, _ in data if tr) < 2:
        return None
    ly, lm = _ym(max(pts, key=lambda t: _ym(t[0]))[0])
    spans = [('近一年', (ly - 1, lm)), ('近三年', (ly - 3, lm))]
    stat = {label: [[v for ym, v in tr if _ym(ym) > since] for _, _, tr, _ in data] for label, since in spans}
    basis = next(((label, since) for label, since in spans if sum(1 for vs in stat[label] if len(vs) >= 3) >= 2), None)
    cuts = '、'.join(sorted(x for x in cut if x))
    tail = '單價已扣除有拆分的車位，含車位未拆分的成交不列入；中位數只是統計，不代表個別房屋' + (f'，資料{cuts}' if cuts else '') + '，以內政部最新資料為準。'
    chart = ''
    if basis:
        label, since = basis
        ok = [(c['name'], len(vs), _med(vs)) for (_, c, _, _), vs in zip(data, stat[label]) if len(vs) >= 3]
        few = [c['name'] for (_, c, _, _), vs in zip(data, stat[label]) if len(vs) < 3]
        lead = (f'依內政部實價登錄，{label}（{since[0]}/{since[1]:02d} 之後）2樓以上住家的成交單價中位數：'
                + '、'.join(f'{n}約{v}萬/坪（{k}筆）' for n, k, v in ok)
                + (f'；{"、".join(few)}不到3筆，不列' if few else '') + '。' + tail)
        chart = trend_svg(ok, names + label, f'長條為{label}成交單價中位數（萬/坪），下方為社區與筆數；不到 3 筆的社區不畫。', width=420)
    else:
        lead = f'依內政部實價登錄，{names}近三年2樓以上住家的成交筆數都不多，算不出有代表性的中位數，筆數列在下表。' + tail
    med = lambda vs: f'{_med(vs)}' if len(vs) >= 3 else ('筆數太少不列' if vs else '')
    rows = []
    for label, since in spans:
        rows.append((f'{label}筆數', [f'{len(vs)} 筆' if tr else '' for vs, (_, _, tr, _) in zip(stat[label], data)]))
        rows.append((f'{label}單價中位數（萬/坪）', [med(vs) if tr else '' for vs, (_, _, tr, _) in zip(stat[label], data)]))
    rows.append(('資料期間總筆數', [f'{len(tr)} 筆' if tr else '' for _, _, tr, _ in data]))
    rows.append(('資料期間', [e(u.get('period') or '') if tr else '' for _, _, tr, u in data]))
    rows.append(('每一戶', [f'<a href="/data/units/view.html?n={quote(c["name"])}">看每戶成交實價</a>' if tr else '' for _, c, tr, _ in data]))
    notes = ('資料來源：內政部不動產交易實價查詢服務網（已排除親友等特殊交易與大樓蓋好前簽約的成交）'
             + (f'，{cuts}' if cuts else '') + f'。近一年指 {spans[0][1][0]}/{spans[0][1][1]:02d} 之後、近三年指 {spans[1][1][0]}/{spans[1][1][1]:02d} 之後的成交；'
             '只計 2 樓以上、住宅用途；單價已扣除有拆分的車位，含車位未拆分的不列入；同一戶多次成交都列入。'
             '之後的新成交未納入，以內政部最新資料為準。各社區成交的坪數、樓層、屋況組成不同，中位數只是統計，不代表個別房屋。')
    return {'q': f'{names}房價多少？實價登錄單價比較', 'lead': lead,
            'body': [{'html': chart}, {'html': _ctable(arts, rows)}, {'html': f'<p class="sa-note">{e(notes)}</p>'}]}


def compare_guide(slug, ctx):
    """比較頁的內容（guide 格式）：每題第一段先講結論，資料全部來自各社區頁；沒資料的題目不產生。"""
    e = html.escape
    cfg = ctx['compare_pages'][slug]
    arts = []
    for n in cfg.get('members') or []:
        c = ctx['communities'].get(n) or {}
        key = str(c.get('deck') or '').strip('/')
        if not key or not (ctx['root'] / key / 'index.html').exists():
            raise SystemExit(f'比較頁 {slug}：找不到「{n}」的社區頁')
        _, summ = page_graph(key, (ctx['root'] / key / 'index.html').read_text(encoding='utf-8'), ctx)
        arts.append((key, c, (summ or {}).get('article') or {}))
    if len(arts) < 2:
        raise SystemExit(f'比較頁 {slug}：至少要兩個社區')
    names = '、'.join(c['name'] for _, c, _ in arts)
    cnt = NUM_ZH.get(len(arts), str(len(arts))) + '個社區'
    place = cfg.get('place') or ''
    facts = [dict(a.get('facts') or []) for _, _, a in arts]
    each = lambda fn: [fn(c, a, f) or '' for (_, c, a), f in zip(arts, facts)]
    topics = []

    # 捷運
    st = each(lambda c, a, f: (a.get('stations') or [])[:2])
    mrt = None
    if any(st):
        near = sorted((_minutes(s[0][1]), c['name'], _station_short(s[0][0])) for s, (_, c, _) in zip(st, arts)
                      if s and _minutes(s[0][1]) is not None)
        if near and len({s for _, _, s in near}) == 1:
            mrt_lead = f'走到{near[0][2]}：' + '、'.join(f'{n}約{m}分鐘' for m, n, _ in near)
        else:
            mrt_lead = '走到最近的捷運站：' + '、'.join(f'{n}到{s}約{m}分鐘' for m, n, s in near)
        none = [c['name'] for s, (_, c, _) in zip(st, arts) if not s]
        if near:
            notes = sorted({a['walk_note'].rstrip('。') for _, _, a in arts if a.get('walk_note')})
            mrt = {'q': f'{names}哪個離捷運站近？',
                   'lead': mrt_lead + (f'；{"、".join(none)}的社區分析沒有列步行可到的捷運站' if none else '') + '。',
                   'body': [{'html': _ctable(arts, [('最近捷運站', [e(s[0][0]) if s else '' for s in st]),
                                                    ('步行', [e(s[0][1]) if s else '' for s in st]),
                                                    ('第二近', [e(f'{s[1][0]}，{s[1][1]}') if len(s) > 1 else '' for s in st])])},
                            {'html': '<p class="sa-note">' + e('；'.join(notes) or WALK_NOTE) + '。</p>'}]}
            topics.append('捷運')
    price = compare_price(arts, ctx, names)
    if price:
        topics.append('房價')

    # 格局
    lay = each(lambda c, a, f: [r for r in (a.get('layouts') or {}).get('rows') or [] if r.get('count') and r.get('label') != '其他'])
    layout = None
    if sum(1 for x in lay if x) >= 2:
        ping = lambda r: f'{r["main_ping"][0]}～{r["main_ping"][1]}坪' if len(r.get('main_ping') or []) == 2 else ''
        tops = [max(x, key=lambda r: r['count']) if x else None for x in lay]
        cutoffs = sorted({(a.get('layouts') or {}).get('cutoff') or '' for (_, _, a), x in zip(arts, lay) if x} - {''})
        layout = {'q': f'{names}格局有哪些？幾房、幾坪？',
                  'lead': '依實價登錄申報資料，有成交紀錄的住宅：' + '；'.join(
                      f'{c["name"]}以{t["label"]}最多' + (f'（主建物約{ping(t)}）' if ping(t) else '') for (_, c, _), t in zip(arts, tops) if t) + '。',
                  'body': [{'html': _ctable(arts, [('最多的房型', [e(f'{t["label"]}（{t["count"]}筆）') if t else '' for t in tops]),
                                                   ('各房型筆數', [e('、'.join(f'{r["label"]}{r["count"]}筆' for r in x)) for x in lay]),
                                                   ('主建物坪數', [e('；'.join(f'{r["label"]}{ping(r)}' for r in x if ping(r))) for x in lay])])},
                           {'html': '<p class="sa-note">資料來源：內政部實價登錄（申報資料，可能與現況不同，不代表個別房屋）'
                                    + (f'，{e("、".join(cutoffs))}' if cutoffs else '') + '；已排除特殊交易與預售屋，少於 3 筆的房型不列；'
                                    '坪數為主建物面積，僅供參考，實際以權狀與現場為準。</p>'}]}
        topics.append('格局')

    # 學區
    sch = each(lambda c, a, f: '、'.join(_school_short(x) for x in re.split(r'[、・]', a.get('school') or (c.get('school') or '')) if x.strip()))
    school = None
    if all(sch):
        if len(set(sch)) == 1:
            lead = f'依教育局學區查詢，{cnt}的學區相同：{sch[0]}'
        else:
            lead = '依教育局學區查詢，' + '；'.join(f'{c["name"]}是{s}' for (_, c, _), s in zip(arts, sch))
        school = {'q': f'{names}學區一樣嗎？', 'lead': lead + '；實際以教育局公告為準。',
                  'body': [{'html': _ctable(arts, [('學區', [e(s) for s in sch]),
                                                   ('走路到學校', each(lambda c, a, f: e('；'.join(f'{n}{t}' for n, t in a.get('schools_walk') or []))))])},
                           '學區每年可能調整，入學前記得再向學校或教育局確認。']}
        topics.append('學區')

    # 生活機能
    life = each(lambda c, a, f: a.get('life') or [])
    living = None
    if sum(1 for x in life if x) >= 2:
        bits = []
        for kind in ('便利商店', '超市'):
            got = [(c['name'], min(m for m in (_minutes(t) for n, t, k in x if k == kind) if m is not None))
                   for (_, c, _), x in zip(arts, life) if any(k == kind and _minutes(t) is not None for n, t, k in x)]
            if len(got) >= 2:
                bits.append(f'走到最近的{kind}：' + '、'.join(f'{n}約{m}分鐘' for n, m in got))
        living = {'q': f'{names}生活機能比較：超商、超市走路多久？',
                  'lead': ('；'.join(bits) if bits else '各社區步行可到的生活機能點列在下面') + '。每個社區最近的點不一樣，可以對照下表。',
                  'body': [{'html': _ctable(arts, [('步行可到', [e('；'.join(f'{n}{t}' for n, t, _ in x)) for x in life])])},
                           {'html': '<p class="sa-note">地點名稱與位置參考政府開放資料與連鎖店官方門市查詢；' + e(WALK_NOTE) + '。</p>'}]}

    # 車位、公設（至少兩個社區有資料的項目才比）
    fac = each(lambda c, a, f: a.get('facilities') or {})
    cand = [('停車位', [f.get('停車位', '') for f in facts]),
            ('公設比', [f.get('公設比') or re.split(r'[（(]', (x or {}).get('ratio') or '')[0].strip() for f, x in zip(facts, fac)]),
            ('公設', [f.get('公設') or '、'.join((x or {}).get('items') or []) for f, x in zip(facts, fac)]),
            ('管理', [f.get('管理', '') for f in facts])]
    cand = [(k, [clean(v) for v in vs]) for k, vs in cand]
    cand = [(k, vs) for k, vs in cand if sum(1 for v in vs if v) >= 2]
    head = [(k, vs) for k, vs in cand if k != '管理'][:2]  # 只有「管理」一列不成一題（每個社區都是「有管委會」）
    common = None
    if head:
        common = {'q': f'{names}的{"、".join(k for k, _ in head)}有什麼不同？',
                  'lead': '；'.join(f'{k}：' + '、'.join(f'{c["name"]}{v}' for (_, c, _), v in zip(arts, vs) if v) for k, vs in head) + '。',
                  'body': [{'html': _ctable(arts, [(k, [e(v) for v in vs]) for k, vs in cand])},
                           '車位的產權登記方式、公設開放時間與管理費，以管委會公告與規約為準，看屋時可以向管理室確認。']}

    # 優缺點
    pros = each(lambda c, a, f: [x for x in (clean(h or b) for h, b in a.get('pros') or []) if x])
    cons = each(lambda c, a, f: [x for x in (clean(h or b) for h, b in a.get('cons') or []) if x])
    pc = None
    if any(pros) or any(cons):
        pc = {'q': f'{names}各有什麼優缺點？',
              'lead': '；'.join(c['name'] + _join([f'優點是{"、".join(p[:2])}' if p else '', f'要留意{"、".join(n[:2])}' if n else ''], '，')
                              for (_, c, _), p, n in zip(arts, pros, cons) if p or n) + '。',
              'body': [{'html': _ctable(arts, [('優點', ['<br>'.join(e(x) for x in p) for p in pros]),
                                               ('看屋要留意', ['<br>'.join(e(x) for x in n) for n in cons])])},
                       '每一項的說明寫在各社區分析裡，看屋前先看「看屋時要確認什麼」，到現場逐項確認。'
                       '買房的預算、流程和費用，可以先看[板橋買房指南](/buy/)。']}
        topics.append('優缺點')

    # 結論＋基本資料
    built = each(lambda c, a, f: f.get('完工', ''))
    floors = each(lambda c, a, f: f.get('樓高', ''))
    lead = (f'{names}都在{place}。' if place else '')
    if mrt:
        lead += mrt['lead'].split('；')[0].rstrip('。') + '。'
    if all(built):
        lead += '完工：' + '、'.join(f'{c["name"]}{b}' for (_, c, _), b in zip(arts, built)) + '。'
    if all(floors):
        lead += '樓高：' + '、'.join(f'{c["name"]}{x}' for (_, c, _), x in zip(arts, floors)) + '。'
    main = [t for t in topics if t != '優缺點'][:4] or ['基本資料']
    lead += '怎麼選，看你最在意的是' + '、'.join(main) + '哪一項，下面一題一題比。'
    units = lambda v: re.sub(r'（全案合計）$', '', v or '')
    base = _ctable(arts, [('位置', each(lambda c, a, f: e(c.get('road') or ''))),
                          ('完工', [e(x) for x in built]),
                          ('樓高', each(lambda c, a, f: e(_join([f.get('樓高', ''), f"地下{f['地下層']}" if f.get('地下層') else ''], '、')))),
                          ('戶數', each(lambda c, a, f: e(units(f.get('戶數'))))),
                          ('結構', each(lambda c, a, f: e(f.get('結構', '')))),
                          ('使用執照', each(lambda c, a, f: e((a.get('permit') or {}).get('license') or '')))])
    secs = [{'q': f'{names}怎麼選？先說結論', 'lead': clean(lead),
             'body': [{'html': base},
                      {'html': '<p class="sa-note">資料取自各社區分析頁（使用執照、政府公開資料）；屋齡請看各社區分析頁，依完工年月即時計算。</p>'}]}]
    secs += [x for x in (price, mrt, layout, school, living, common, pc) if x]
    tlist = ('、'.join(main[:-1]) + '與' + main[-1]) if len(main) > 1 else main[0]
    town = cfg.get('town', '板橋')
    rows = [f'<li><a href="/{quote(k)}/">{e(c["name"])}社區分析</a>' + (f'（{e(c.get("road") or "")}）' if c.get('road') else '') + '</li>'
            for k, c, _ in arts]
    return {'label': compare_label(cfg),
            'title': cfg.get('title') or f'{"" if town in names else town}{names}比較：{tlist}｜{BRAND}',
            'h1': cfg.get('h1') or f'{names}怎麼選？{place}{cnt}比較',
            'desc': cfg.get('desc') or f'{names}比較：把{place}這{cnt}的{"、".join(main)}、生活機能與優缺點並排整理，資料來自各社區分析頁與內政部實價登錄。',
            'updated': cfg.get('updated'), 'contact': 'buyer', 'unit_price_ok': True,
            'intro': cfg.get('intro') or ['這幾個社區位置相近，適合放在一起比。這篇把各社區分析頁已查證的資料並排，每一題第一段先講結論；'
                                          '我只整理事實，哪個適合你要看你的需求，實際狀況還是以現場為準。'],
            'sections': secs, 'community_rows': rows, 'community_h2': f'{names}社區分析',
            'sources': cfg.get('sources') or ['各社區分析頁（使照、教育局學區、官方資料核對過的步行點）', '內政部不動產交易實價查詢服務網']}


def compare_graph(key, text, ctx):
    slug = key[8:]
    g = compare_guide(slug, ctx)
    url = page_url(key)
    page = {'@type': 'WebPage', '@id': url + '#webpage', 'url': url, 'name': g['title'], 'headline': g['h1'],
            'description': g['desc'], 'inLanguage': 'zh-Hant-TW', 'isPartOf': {'@id': WEBSITE_ID},
            'about': {'@id': AGENT_ID}, 'author': {'@id': PERSON_ID}, 'publisher': {'@id': AGENT_ID},
            'dateModified': g.get('updated'), 'breadcrumb': {'@id': url + '#breadcrumb'}}
    qa = [(x['q'], x['lead']) for x in g['sections']]
    ap = area_page_of(ctx, ctx['compare_pages'][slug]['members'][0])
    crumbs = [(BRAND, SITE)] + ([(ap[0], SITE.rstrip('/') + ap[1])] if ap else []) + [(g['label'], url)]
    graph = [{k: v for k, v in page.items() if v not in (None, '', [])}] + faq(url, qa) + [breadcrumb(url, crumbs)]
    return graph, {'guide': g}


# ---------------------------------------------------------------------- 房屋知識（2026-11-23）
# /knowledge/（目錄）與 /knowledge/<文章名>/：林津陞 2026-11-23「幫我做房屋知識文章」。內容只改 data/knowledge.json
# （{index:{title,h1,desc,intro,updated}, articles:{文章名:{title,h1,desc,updated,short,money_ok,intro,sections:[{q,lead,body}],sources,checked}}}），
# 格式同買房／賣房指南。法規一律先查全國法規資料庫或主管機關公告的現行原文再寫（技能 realtor-ad-compliance 第 8 節），
# sources 寫條號與查證日；不寫成交金額、估價、保證；每篇文末固定「個案仍以契約、事實與主管機關、法院認定為準」。
KNOWLEDGE_DISCLAIMER = '本文是一般性的法規與交易實務整理，不是個案的法律意見；個別情況仍以契約內容、實際事實與主管機關、法院的認定為準。'


def knowledge_links(ctx, skip=None):
    out = []
    for slug, g in (ctx.get('knowledge', {}).get('articles') or {}).items():
        if slug != skip and (ctx['root'] / 'knowledge' / slug / 'index.html').exists():
            out.append((g.get('short') or g.get('h1') or slug, '/' + quote('knowledge/' + slug) + '/'))
    return out


def knowledge_guide(key, ctx):
    kn = ctx['knowledge']
    if key == 'knowledge':  # 目錄頁：每篇文章一題（問句＋摘要＋連結）
        idx = kn.get('index') or {}
        secs = [{'q': g.get('short') or g['h1'], 'lead': g['desc'],
                 'body': [f'[看全文：{g.get("short") or g["h1"]}](/{quote("knowledge/" + slug)}/)']}
                for slug, g in (kn.get('articles') or {}).items() if (ctx['root'] / 'knowledge' / slug / 'index.html').exists()]
        return dict(idx, label='房屋知識', sections=secs, contact='both', community_rows=[], disclaimer=KNOWLEDGE_DISCLAIMER,
                    money_ok=sorted({m for g in (kn.get('articles') or {}).values() for m in g.get('money_ok') or []}))
    g = kn['articles'][key[10:]]
    return dict(g, label='房屋知識', contact=g.get('contact') or 'both', community_rows=[], disclaimer=KNOWLEDGE_DISCLAIMER)


def knowledge_graph(key, text, ctx):
    g = knowledge_guide(key, ctx)
    url = page_url(key)
    page = {'@type': 'WebPage', '@id': url + '#webpage', 'url': url, 'name': g['title'], 'headline': g['h1'],
            'description': g['desc'], 'inLanguage': 'zh-Hant-TW', 'isPartOf': {'@id': WEBSITE_ID},
            'about': {'@id': AGENT_ID}, 'author': {'@id': PERSON_ID}, 'publisher': {'@id': AGENT_ID},
            'dateModified': g.get('updated'), 'breadcrumb': {'@id': url + '#breadcrumb'}}
    qa = [(x['q'], x['lead']) for x in g.get('sections') or []]
    crumbs = [(BRAND, SITE), ('房屋知識', page_url('knowledge'))] + ([] if key == 'knowledge' else [(g.get('short') or g['h1'], url)])
    graph = [{k: v for k, v in page.items() if v not in (None, '', [])}] + faq(url, qa) + [breadcrumb(url, crumbs)]
    return graph, {'guide': g}


def ensure_knowledge_shells(root, ctx):
    """knowledge.json 有、網站還沒有的頁面：拿買房指南（沒有就拿區域頁）的外殼建一頁空的，內容由 build_site 填。"""
    root = Path(root)
    kn = ctx.get('knowledge') or {}
    if not kn.get('articles'):
        return []
    src_key = next((k for k in ('buy',) + tuple('area/' + d.name for d in sorted((root / 'area').glob('*')) if d.is_dir())
                    if (root / k / 'index.html').exists()), None)
    made = []
    for key in ['knowledge'] + ['knowledge/' + s for s in kn['articles']]:
        f = root / key / 'index.html'
        if f.exists() or not src_key:
            continue
        t = GUIDE_MARK.sub('<!-- GUIDE:START --><!-- GUIDE:END -->', LD_MARK.sub('', (root / src_key / 'index.html').read_text(encoding='utf-8')), count=1)
        t = t.replace(page_url(src_key), page_url(key))
        buyer = '系統自動傳送《買房避坑攻略》電子檔（約2萬字／38頁）<br>\n'  # 頁尾：買方、屋主都會看，補屋主那兩行
        i = t.find('<footer class="site-foot">')
        if i >= 0 and buyer in t[i:] and '賣屋諮詢請聯絡' not in t[i:]:
            j = t.index(buyer, i) + len(buyer)
            t = t[:j] + ('  <b>☆賣屋諮詢請聯絡：林津陞 0925-635-678</b><br>\n'
                         '  加官方 LINE @banqiao.asheng 輸入「賣房」免費領《賣房不吃虧攻略》<br>\n') + t[j:]
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(t, encoding='utf-8')
        made.append(key)
    return made


# ---------------------------------------------------------------------- 推薦閱讀（2026-12-06 SEO）
# 社區頁文章、房屋知識各篇、區域頁、比較頁、房價頁的文末（聯絡區塊前）自動列最多 3 個相關頁面。
# 標題與說明只取既有資料（社區名、生活圈、路名、比較頁 place、各頁 h1 問號後的副標），不另寫新事實；
# 不放數字、金額、屋齡、禁用詞（related_ok 不過的候選直接跳過）。不放首頁、隱私權、服務條款、404、物件頁 S*。
# 整篇仍照原本的 article_problems／guide_problems 掃描，另外 related_problems 再掃一次推薦區塊。
RELATED_MAX = 3
RELATED_BANNED = ('估價', '保證', '投資', '最便宜', 'CP值', 'cp值', 'ＣＰ值')
RELATED_NUM = re.compile(r'[0-9０-９]|[一二三四五六七八九十百千兩]+\s*(?:個|年|分鐘|萬|坪|樓|筆|戶|層|成|%|％)')
RELATED_MARK = re.compile(r'<section class="sa-rel".*?</section>', re.S)
RELATED_CSS = ('#analysis .sa-rel{margin:34px 0 8px}#analysis .sa-rel ul{list-style:none;margin:0;padding:0;display:grid;gap:10px}'
               '#analysis .sa-rel li{margin:0}'
               '#analysis .sa-rel a{display:block;min-height:44px;box-sizing:border-box;padding:12px 14px;background:#fff;color:#0F2233;'
               'border:1px solid #D9CCFA;border-left:4px solid #7C3AED;border-radius:8px;text-decoration:none}'
               '#analysis .sa-rel a:hover,#analysis .sa-rel a:focus-visible{background:#F3EFFE}'
               '#analysis .sa-rel .sa-rel-t{display:block;font-weight:700;font-size:17px;line-height:1.5;color:#5B21B6;overflow-wrap:anywhere}'
               '#analysis .sa-rel .sa-rel-d{display:block;margin-top:2px;font-size:14.5px;line-height:1.6;color:#4F5359}'
               '@media (min-width:700px){#analysis .sa-rel ul{grid-template-columns:repeat(auto-fit,minmax(200px,1fr))}}')


def related_ok(title, desc):
    """推薦連結的文字：不寫數字、金額、屋齡、禁用詞（含「估價」「保證」「投資」「最便宜」「CP值」）。"""
    # 2026-12-06 雲端審查：「履約保證」是法定制度名稱，先拿掉這四個字再比對；其他含「保證」照擋
    t = f'{title} {desc}'.replace('履約保證', ' ')
    return not (RELATED_NUM.search(t) or any(w in t for w in RELATED_BANNED) or MONEY.search(t)
                or GUIDE_MONEY.search(t) or AGE.search(t) or banned_hits(t))


def _after_q(h1):
    """h1「買到漏水屋怎麼辦？賣方要負責多久…」→ 問號後的副標（既有文字）。"""
    rest = (h1 or '').split('？', 1)
    return rest[1].strip() if len(rest) == 2 else ''


def _rel_exists(ctx, href):
    from urllib.parse import unquote
    return (ctx['root'] / unquote(href.strip('/')) / 'index.html').exists()


def _rel_community(ctx, c):
    key = str(c.get('deck') or '').strip('/')
    if not key:
        return None
    area = (ctx['areas'].get(c.get('area')) or {}).get('name') or ''
    where = '・'.join(x for x in (area, c.get('road') or '') if x)
    return (f'{c["name"]}社區分析', '/' + quote(key) + '/', (where + '：' if where else '') + '捷運、學區、生活機能與看屋重點')


def _rel_area(ctx, n):
    cfg = ctx.get('area_pages', {}).get(n) or {}
    return ((cfg.get('label') or n) + '買房', '/' + quote('area/' + n) + '/', '整區社區總表，另附捷運步行時間、生活機能、學區與各社區的看屋重點')


def _rel_compare(ctx, slug):
    cfg = ctx.get('compare_pages', {}).get(slug) or {}
    return (compare_label(cfg), '/' + quote('compare/' + slug) + '/',
            (cfg.get('place') + '，' if cfg.get('place') else '') + '把各社區分析頁已查證的資料並排整理')


def _rel_guide(ctx, k):
    g = ctx.get('guides', {}).get(k) or {}
    return (GUIDE_LABEL[k], f'/{k}/', _after_q(g.get('h1')))


def _rel_knowledge(ctx, slug):
    g = (ctx.get('knowledge', {}).get('articles') or {}).get(slug) or {}
    return (g.get('short') or g.get('h1') or slug, '/' + quote('knowledge/' + slug) + '/', _after_q(g.get('h1')))


def _bigrams(s):
    s = re.sub(r'[\s\W_]+', '', s or '')
    return {s[i:i + 2] for i in range(len(s) - 1)}


def _topic_text(g):
    return ' '.join([g.get('h1') or '', g.get('desc') or ''] + [x.get('q', '') + x.get('lead', '') for x in g.get('sections') or []])


def _sim(a, b):
    return len(a & b) / (len(a | b) or 1)


def _area_page_name(ctx, area_id):
    return next((n for n, cfg in ctx.get('area_pages', {}).items() if area_id in (cfg.get('areas') or [])), None)


def related_candidates(key, ctx):
    """依頁面類型排出候選（標題, 網址, 說明），由 related_items 過濾、去重、取前 3 個。"""
    out = []
    if key.startswith('community/'):
        name = (ctx['decks'].get(key) or {}).get('name') or key[10:]
        c = ctx['communities'].get(name) or {}
        # ① 同社區所在的比較頁 → ② 所屬區域頁 → ③ 同生活圈其他社區（依距離；同生活圈不夠再找同區域頁的其他生活圈）→ ④ 買房指南
        out += [_rel_compare(ctx, slug) for slug, cfg in ctx.get('compare_pages', {}).items() if name in (cfg.get('members') or [])]
        an = _area_page_name(ctx, c.get('area'))
        if an:
            out.append(_rel_area(ctx, an))
        group = set((ctx.get('area_pages', {}).get(an) or {}).get('areas') or []) if an else set()
        near = []
        if c.get('lat') and c.get('lon'):
            for o in ctx['communities'].values():
                if o.get('name') == name or not o.get('deck') or not o.get('lat') or not o.get('lon'):
                    continue
                if o.get('area') == c.get('area'):
                    tier = 0
                elif o.get('area') in group:
                    tier = 1
                else:
                    tier = 2
                if not (ctx['root'] / str(o['deck']).strip('/') / 'index.html').exists():
                    continue
                d = math.hypot(float(o['lat']) - float(c['lat']), (float(o['lon']) - float(c['lon'])) * 0.91)
                near.append((tier, d, o['name'], o))
        # 2026-12-06 雲端審查：同生活圈、同區域頁都沒有其他社區頁時，才依距離找最近的其他社區頁（不限生活圈；說明照實寫該社區自己的生活圈與路名）
        if any(x[0] < 2 for x in near):
            near = [x for x in near if x[0] < 2]
        out += [_rel_community(ctx, o) for *_, o in sorted(near, key=lambda x: x[:3])]
        if 'buy' in ctx.get('guides', {}):
            out.append(_rel_guide(ctx, 'buy'))
    elif key.startswith('knowledge/'):
        arts = ctx.get('knowledge', {}).get('articles') or {}
        me = _bigrams(_topic_text(arts.get(key[10:]) or {}))
        ks = sorted((s for s in arts if s != key[10:]), key=lambda s: (-_sim(me, _bigrams(_topic_text(arts[s]))), s))
        gs = sorted((k for k in GUIDE_KEYS if k in ctx.get('guides', {})),
                    key=lambda k: (-_sim(me, _bigrams(_topic_text(ctx['guides'][k]))), k))
        ks_ok = [x for x in (_rel_knowledge(ctx, s) for s in ks) if related_ok(x[0], x[2]) and _rel_exists(ctx, x[1])]
        # 其他知識文章（主題相近優先）留兩格，第三格給主題較相近的買房／賣房指南；不足時互相補
        out += ks_ok[:RELATED_MAX - 1] + [_rel_guide(ctx, k) for k in gs] + ks_ok[RELATED_MAX - 1:]
    elif key.startswith('area/'):
        n = key[5:]
        ids = (ctx.get('area_pages', {}).get(n) or {}).get('areas') or []
        out += [_rel_area(ctx, o) for o in ctx.get('area_pages', {}) if o != n]
        if 'buy' in ctx.get('guides', {}):
            out.append(_rel_guide(ctx, 'buy'))
        out += [_rel_compare(ctx, slug) for slug, cfg in ctx.get('compare_pages', {}).items()
                if all((ctx['communities'].get(m) or {}).get('area') in ids for m in cfg.get('members') or [])]
        if 'sell' in ctx.get('guides', {}):
            out.append(_rel_guide(ctx, 'sell'))
    elif key.startswith('compare/'):
        slug = key[8:]
        ms = (ctx.get('compare_pages', {}).get(slug) or {}).get('members') or []
        an = _area_page_name(ctx, (ctx['communities'].get(ms[0]) or {}).get('area')) if ms else None
        ids = ((ctx.get('area_pages', {}).get(an) or {}).get('areas') or []) if an else []
        if an:
            out.append(_rel_area(ctx, an))
        same = [s for s, cfg in ctx.get('compare_pages', {}).items() if s != slug and ids
                and all((ctx['communities'].get(m) or {}).get('area') in ids for m in cfg.get('members') or [])]
        out += [_rel_compare(ctx, s) for s in same]
        if 'buy' in ctx.get('guides', {}):
            out.append(_rel_guide(ctx, 'buy'))
        out += [_rel_compare(ctx, s) for s in ctx.get('compare_pages', {}) if s != slug and s not in same]
    elif key == 'price':  # 房價頁（make_price_draft.py 產生）：兩個區域頁＋買房／賣房指南
        out += [_rel_area(ctx, n) for n in ctx.get('area_pages', {})]
        out += [_rel_guide(ctx, k) for k in GUIDE_KEYS if k in ctx.get('guides', {})]
    return [x for x in out if x]


def related_items(key, ctx):
    self_href = '/' + quote(key) + '/'
    seen, items = {self_href}, []
    for t, h, d in related_candidates(key, ctx):
        if h in seen or not _rel_exists(ctx, h) or not related_ok(t, d):
            continue
        seen.add(h)
        items.append((t, h, d))
        if len(items) >= RELATED_MAX:
            break
    return items


def related_html(items):
    if not items:
        return ''
    e = html.escape
    return ('<section class="sa-rel" aria-label="推薦閱讀"><style>' + RELATED_CSS + '</style><h2>推薦閱讀</h2><ul>'
            + ''.join(f'<li><a href="{e(h, quote=True)}"><span class="sa-rel-t">{e(t)}</span>'
                      + (f'<span class="sa-rel-d">{e(d)}</span>' if d else '') + '</a></li>' for t, h, d in items)
            + '</ul></section>')


def related_problems(page):
    """推薦閱讀區塊再掃一次（額外檢查，不取代 article_problems／guide_problems）：數量、站外連結、數字、金額、屋齡、禁用詞。"""
    probs = []
    for m in RELATED_MARK.finditer(page):
        blk = m[0]
        if blk.count('<li>') > RELATED_MAX:
            probs.append('推薦閱讀超過 3 個')
        probs += [f'推薦閱讀連到站外「{h}」' for h in re.findall(r'href="([^"]+)"', blk) if not h.startswith('/')]
        t = article_text(blk).replace('推薦閱讀', ' ')
        if not related_ok(t, ''):
            probs.append(f'推薦閱讀含數字、金額、屋齡或禁用詞：{" ".join(t.split())[:80]}')
    return probs


# ---------------------------------------------------------------------- 寫進 HTML
def ld_block(graph):
    doc = {'@context': 'https://schema.org', '@graph': agent_nodes() + graph}
    body = json.dumps(doc, ensure_ascii=False, indent=1).replace('</', '<\\/')
    return '<!-- LD:START -->\n<script type="application/ld+json">\n' + body + '\n</script>\n<!-- LD:END -->\n'


def summary_block(s, url):
    e = html.escape
    li = lambda rows: ''.join(f'<li>{e(a)}：{e(b)}</li>' for a, b in rows)
    parts = [f'<h1>{e(s["name"])}</h1>']
    if s['desc']:
        parts.append(f'<p>{e(s["desc"])}</p>')
    if s['facts']:
        parts.append(f'<h2>基本資料</h2><ul>{li(s["facts"])}</ul>')
    if s['walks']:
        parts.append(f'<h2>步行可達（{WALK_NOTE}）</h2><ul>{li(s["walks"])}</ul>')
    if s['school']:
        parts.append(f'<p>學區：{e(s["school"].replace("・", "、"))}（{SCHOOL_NOTE}）</p>')
    if any(s['pros']):
        parts.append('<h2>優點</h2><ul>' + ''.join(f'<li>{e(p)}</li>' for p in s['pros'] if p) + '</ul>')
    if any(s['cons']):
        parts.append('<h2>看屋時留意</h2><ul>' + ''.join(f'<li>{e(p)}</li>' for p in s['cons'] if p) + '</ul>')
    parts.append(f'<p>林津陞 0925-635-678｜LINE @banqiao.asheng<br>{e("｜".join(DISCLOSURE))}</p>')
    return ('<!-- LD-SUMMARY:START -->\n<noscript><section style="max-width:760px;margin:16px auto;padding:0 16px">'
            + ''.join(parts) + '</section></noscript>\n<!-- LD-SUMMARY:END -->\n')


GENERIC_TITLES = ('社區分析簡報', '物件分析簡報')  # 2026-11-02 SEO 以前發布的簡報


def head_extras(head, key, ctx, graph):
    """沒有 description／canonical 的頁面補上（值取自 JSON-LD 的 WebPage）。"""
    page = next((n for n in graph if n.get('@id', '').endswith('#webpage')), {})
    add = []
    if 'name="description"' not in head:
        d = page.get('description') or describe_simple(key, ctx)
        if d:
            add.append(f'<meta name="description" content="{html.escape(d, quote=True)}">')
    if 'rel="canonical"' not in head:
        add.append(f'<link rel="canonical" href="{page_url(key)}">')
    return add


def apply(text, key, graph, summary, ctx):
    end = head_end(text)
    head, rest = text[:end], text[end:]
    head = LD_MARK.sub('', head)
    head = LD_SCRIPT.sub('', head)  # 舊的手寫 JSON-LD（首頁、地圖）由這裡統一產生
    page = next((n for n in graph if n.get('@id', '').endswith('#webpage')), {})
    m = re.search(r'<title>([^<]*)</title>\n?', head)
    if m and m[1].strip() in GENERIC_TITLES and page.get('name') not in (None, '', m[1].strip()):
        head = head.replace(m[0], f"<title>{html.escape(page['name'])}</title>\n", 1)
        m = re.search(r'<title>([^<]*)</title>\n?', head)
    extras = head_extras(head, key, ctx, graph)
    if extras and m:
        head = head[:m.end()] + ('' if head[m.end() - 1] == '\n' else '\n') + '\n'.join(extras) + '\n' + head[m.end():]
    elif extras:
        head += '\n'.join(extras) + '\n'
    guide = (summary or {}).get('guide')
    if guide:  # 買房／賣房指南：標題、摘要、文章、FAQ 同一份資料（data/guides.json）
        head = set_head_text(head, guide['title'], guide['desc'])
        if not head.endswith('\n'):
            head += '\n'
        return head + ld_block(graph) + GUIDE_MARK.sub(lambda m: guide_html(key, guide, ctx), rest, count=1)
    art = (summary or {}).get('article')
    if art:
        art['guides'] = [k for k in GUIDE_KEYS if k in ctx.get('guides', {})]
        art['area_page'] = area_page_of(ctx, art.get('name'))
        art['compare'] = compare_links(ctx, name=art.get('name'))
        art['related'] = related_items(key, ctx) if key.startswith('community/') else []
    if art:  # 社區頁：標題與摘要換成問句型（與 JSON-LD WebPage、文章 h1 同一套）
        head = set_head_text(head, art['title'], art['desc'])
    if not head.endswith('\n'):
        head += '\n'
    head += ld_block(graph)
    rest = NS_MARK.sub('', rest)
    if art:
        # 2026-11-11：社區頁改放看得見的文章，不再放 noscript 摘要（同一份內容出現兩次，且 noscript 內容搜尋引擎權重低）
        return head + insert_article_link(insert_article(rest, article_html(art)))
    if summary:
        # 有 <body> 放在 body 開頭；簡報範本沒有 html/head/body 標籤，放在 <main> 前（一定在 body 裡）
        b = re.search(r'<body[^>]*>\n?', rest)
        at = b.end() if b else (re.search(r'\n<main\b', rest) or re.search(r'\n<header\b', rest)).start() + 1
        rest = rest[:at] + summary_block(summary, page_url(key)) + rest[at:]
    return head + rest


def page_graph(key, text, ctx):
    if key == '':
        return home_graph(text, ctx)
    if key == 'map':
        return map_graph(text, ctx)
    if key == 'about':
        return about_graph(text, ctx)
    if key in GUIDE_KEYS and key in ctx.get('guides', {}):
        return guide_graph(key, text, ctx)
    if key.startswith('area/') and key[5:] in ctx.get('area_pages', {}):
        return area_graph(key, text, ctx)
    if key.startswith('compare/') and key[8:] in ctx.get('compare_pages', {}):
        return compare_graph(key, text, ctx)
    if (key == 'knowledge' and ctx.get('knowledge', {}).get('articles')) or \
            (key.startswith('knowledge/') and key[10:] in (ctx.get('knowledge', {}).get('articles') or {})):
        return knowledge_graph(key, text, ctx)
    if grab(text, 'DECK') is not None:
        return deck_graph(key, text, ctx)
    if (ctx['root'] / key / 'config.js').exists():
        return standalone_listing_graph(key, text, ctx)
    return simple_community_graph(key, text, ctx)


# ── 2026-12-05 SEO 工單第 6 項：/community/ 社區總表、/area/ 區域總表（原本是 noindex 跳轉頁與 404）──
HUB_CSS = '''<style id="hub-css">
.hub{padding-top:36px;padding-bottom:28px}
.hub h1{font-size:clamp(26px,3vw,34px);margin:0 0 10px}
.hub .lead{font-size:17px;line-height:1.7;margin:0 0 18px}
.hub h2{font-size:22px;margin:30px 0 10px}
.hub .sa-scroll{overflow-x:auto;-webkit-overflow-scrolling:touch}
.hub table{border-collapse:collapse;width:100%;min-width:560px;font-size:15px;background:var(--card)}
.hub th,.hub td{border:1px solid #E4E2EA;padding:8px 10px;text-align:left;vertical-align:top}
.hub th{background:#F3EFFE;color:#0F2233}
.hub .note{color:var(--muted);font-size:14px;line-height:1.6}
.hub .cards{display:grid;grid-template-columns:repeat(auto-fit,minmax(260px,1fr));gap:12px;margin:8px 0}
.hub .card{border:1px solid #D9CCFA;border-radius:12px;padding:14px 16px;background:var(--card)}
.hub .card b{font-size:18px}
</style>'''


def hub_shell(root, title, desc, url):
    src = (Path(root) / '404.html').read_text(encoding='utf-8')
    head, rest = src.split('<main', 1)
    foot = rest.split('</main>', 1)[1]
    e = lambda s: html.escape(s, quote=True)
    head = head.replace('<title>找不到這個頁面｜板橋阿陞聊房</title>',
                        f'<title>{e(title)}</title>\n<meta name="description" content="{e(desc)}">\n<link rel="canonical" href="{e(url)}">')
    head = head.replace('<meta name="robots" content="noindex">\n', '')
    head = head.replace('<meta property="og:title" content="找不到這個頁面｜板橋阿陞聊房">',
                        f'<meta property="og:title" content="{e(title)}">\n<meta property="og:description" content="{e(desc)}">\n'
                        f'<meta property="og:url" content="{e(url)}">\n<meta property="og:type" content="website">')
    head = re.sub(r'<style>.*?</style>', lambda m: HUB_CSS, head, count=1, flags=re.S)
    return head, foot


def hub_rows(ctx, names):
    e = html.escape
    rows = []
    for n in names:
        c = ctx['communities'][n]
        href = '/' + quote('community/' + n) + '/'
        rows.append('<tr><td><a href="' + e(href, quote=True) + f'">看{e(n)}社區分析</a></td><td>{e(c.get("road") or "—")}</td>'
                    f'<td>{e(c.get("mrt") or "—")}</td><td>{e(c.get("built") or "—")}</td><td>{e(c.get("floors") or "—")}</td></tr>')
    return ('<div class="sa-scroll"><table><thead><tr><th>社區</th><th>位置</th><th>最近捷運</th><th>完工</th><th>樓層</th></tr></thead><tbody>'
            + ''.join(rows) + '</tbody></table></div>')


def hub_area_page(ctx, aid):
    """這個生活圈若有區域頁，回傳 (區域頁名稱, 網址)。"""
    for n, cfg in ctx.get('area_pages', {}).items():
        if aid in (cfg.get('areas') or []) and (ctx['root'] / 'area' / n / 'index.html').exists():
            return n, '/' + quote('area/' + n) + '/'
    return None


def hub_groups(ctx):
    live = [n for n in ctx['communities'] if ('community/' + n) in ctx['decks']
            and (ctx['root'] / 'community' / n / 'index.html').exists()]
    groups = []
    for aid, a in ctx['areas'].items():
        ns = sorted((n for n in live if ctx['communities'][n].get('area') == aid), key=lambda n: (int((re.search(r'(\d+)分', ctx['communities'][n].get('mrt') or '') or [0, 999])[1]), n))  # 依捷運步行分鐘，沒有的排最後
        if ns:
            groups.append((aid, a.get('name') or aid, ns))
    known = {n for _, _, ns in groups for n in ns}
    rest = sorted(n for n in live if n not in known)
    if rest:
        groups.append(('other', '其他', rest))
    return groups


def hub_pages(root, ctx):
    """回傳 [(檔案, 內容, graph)]。內容只用 communities.json 已查證的欄位，不寫金額、屋齡數字。"""
    root = Path(root)
    if not (root / '404.html').exists():  # 外殼（頁首、揭露、頁尾）借 404 頁；沒有就不產生
        return []
    e = html.escape
    out = []
    groups = hub_groups(ctx)
    total = sum(len(ns) for _, _, ns in groups)
    # /community/
    url = SITE + 'community/'
    title = f'板橋社區評價總覽：{total}個大樓社區分析，依生活圈整理｜{BRAND}'  # 2026-12-17 關鍵字：社區評價、大樓
    desc = (f'板橋社區總覽：依新埔、江子翠、江翠北側重劃區等生活圈，列出{total}個板橋（含中和）社區分析，'
            '每個社區附最近捷運站步行時間、完工年與樓層，點進去看新成屋、中古屋大樓的優缺點評價、車位、學區與看屋重點。')
    head, foot = hub_shell(root, title, desc, url)
    body = [f'<main class="wrap hub">',
            '<nav class="note" aria-label="麵包屑"><a href="/">首頁</a> › 社區總覽</nav>',
            f'<h1>板橋社區評價總覽：{total}個大樓社區分析，依生活圈整理</h1>',
            f'<p class="lead">這裡列出我整理過的{total}個板橋（含中和）社區，依生活圈分組。每個社區頁都有建物資料、3D 日照模擬、'
            '捷運與生活機能步行路線、學區，以及優點和看屋要留意的地方。想看位置可以開<a href="/map/">商圈地圖</a>。</p>']
    toc = []
    items = []
    for aid, label, ns in groups:
        ap = hub_area_page(ctx, aid)
        toc.append(f'<a href="#{e(aid, quote=True)}">{e(label)}（{len(ns)}）</a>')
        body.append(f'<h2 id="{e(aid, quote=True)}">{e(label)}：{len(ns)}個社區</h2>')
        if ap:
            body.append(f'<p class="note">整區的捷運、學區與實價登錄單價走勢，看<a href="{e(ap[1], quote=True)}">{e(ap[0])}買房</a>。</p>')
        body.append(hub_rows(ctx, ns))
        items += ns
    body.insert(4, '<p class="note">生活圈：' + '｜'.join(toc) + '</p>')
    cl = compare_links(ctx)
    if cl:
        body.append('<h2>同區社區比較</h2><p>' + compare_links_html(cl) + '</p>')
    body.append('<p class="note">完工、樓層依使用執照與建物資料。步行時間取自各社區分析頁，資料來源寫在各社區頁（Google 地圖規劃建議路線或 OpenStreetMap 步行路網），實際以現場為準。名稱依網站社區頁。</p>')
    body.append('<p>想看哪個社區、或你家的社區還沒整理到，加 LINE <a href="https://line.me/R/ti/p/%40banqiao.asheng" target="_blank" rel="noopener">@banqiao.asheng</a> 或打 <a href="tel:0925635678">0925-635-678</a> 跟我說。</p>')
    body.append('</main>')
    graph = [{'@type': 'CollectionPage', '@id': url + '#webpage', 'url': url, 'name': title, 'description': desc,
              'inLanguage': 'zh-Hant-TW', 'isPartOf': {'@id': WEBSITE_ID}, 'publisher': {'@id': AGENT_ID},
              'breadcrumb': {'@id': url + '#breadcrumb'}, 'mainEntity': {'@id': url + '#list'}},
             {'@type': 'ItemList', '@id': url + '#list', 'name': '板橋社區分析', 'numberOfItems': len(items),
              'itemListElement': [{'@type': 'ListItem', 'position': i + 1, 'name': n, 'url': page_url('community/' + n)}
                                  for i, n in enumerate(items)]},
             breadcrumb(url, [('首頁', SITE), ('社區總覽', url)])]
    out.append((root / 'community' / 'index.html', head.replace('</head>', ld_block(graph) + '</head>', 1) + '\n'.join(body) + foot, graph))
    # /area/
    url = SITE + 'area/'
    ap = [(n, cfg) for n, cfg in ctx.get('area_pages', {}).items() if (root / 'area' / n / 'index.html').exists()]
    title = f'板橋區域買房總覽：新埔、江翠重劃區等生活圈整理｜{BRAND}'
    desc = ('板橋區域買房總覽：新埔、江翠北側重劃區有整區頁（捷運、學區、實價登錄單價走勢），'
            '其他生活圈先列出已整理的社區分析，依生活圈分組。')
    head, foot = hub_shell(root, title, desc, url)
    body = ['<main class="wrap hub">', '<nav class="note" aria-label="麵包屑"><a href="/">首頁</a> › 區域買房</nav>',
            '<h1>板橋區域買房總覽：依生活圈看社區、捷運與學區</h1>',
            '<p class="lead">板橋各生活圈差很多：捷運站、學區、屋齡帶都不一樣。已整理成整區頁的生活圈在下面，'
            '每頁有本區社區總表、捷運步行、學區與實價登錄單價走勢；其他生活圈先列出已整理的社區。</p>',
            '<h2>已有整區頁的生活圈</h2><div class="cards">']
    for n, cfg in ap:
        ids = cfg.get('areas') or []
        cnt = sum(len(ns) for aid, _, ns in groups if aid in ids)
        body.append(f'<div class="card"><b><a href="/{e(quote("area/" + n), quote=True)}/">{e(cfg.get("label") or n)}買房</a></b>'
                    f'<p class="note">{cnt}個社區｜{e(cfg.get("desc") or "")}</p></div>')
    body.append('</div>')
    covered = {aid for _, cfg in ap for aid in (cfg.get('areas') or [])}
    others = [(aid, label, ns) for aid, label, ns in groups if aid not in covered]
    if others:
        body.append('<h2>其他生活圈</h2>')
        for aid, label, ns in others:
            links = '、'.join(f'<a href="/{e(quote("community/" + x), quote=True)}/">{e(x)}</a>' for x in ns)
            body.append(f'<p><b>{e(label)}</b>（{len(ns)}個）：{links}</p>')
    body.append('<p>全部社區看<a href="/community/">社區總覽</a>，位置看<a href="/map/">商圈地圖</a>。</p>')
    if price_live(ctx):
        body.append('<p>兩個整區頁的實價登錄並排看：<a href="/price/">板橋房價一坪多少</a>。</p>')
    body.append('<p class="note">實價登錄單價只在整區頁列統計（中位數），不代表個別房屋；資料以內政部最新公布為準。</p>')
    body.append('</main>')
    graph = [{'@type': 'CollectionPage', '@id': url + '#webpage', 'url': url, 'name': title, 'description': desc,
              'inLanguage': 'zh-Hant-TW', 'isPartOf': {'@id': WEBSITE_ID}, 'publisher': {'@id': AGENT_ID},
              'breadcrumb': {'@id': url + '#breadcrumb'}, 'mainEntity': {'@id': url + '#list'}},
             {'@type': 'ItemList', '@id': url + '#list', 'name': '板橋區域買房頁', 'numberOfItems': len(ap),
              'itemListElement': [{'@type': 'ListItem', 'position': i + 1, 'name': (cfg.get('label') or n) + '買房',
                                   'url': page_url('area/' + n)} for i, (n, cfg) in enumerate(ap)]},
             breadcrumb(url, [('首頁', SITE), ('區域買房', url)])]
    out.append((root / 'area' / 'index.html', head.replace('</head>', ld_block(graph) + '</head>', 1) + '\n'.join(body) + foot, graph))
    return out


def load_ctx(root):
    root = Path(root)
    UNITS_ROOT[0] = root
    rd =lambda p, d: json.loads((root / p).read_text(encoding='utf-8')) if (root / p).exists() else d
    comm = rd('data/communities.json', {})
    return {'root': root, 'decks': rd('decks.json', {}),
            'communities': {c['name']: c for c in comm.get('communities', [])},
            'areas': {a['id']: a for a in comm.get('areas', [])},
            'videos': rd('data/videos.json', {}), 'narration': rd('data/narration.json', {}),
            'permits': rd('data/permits.json', {}), 'keywords': rd('data/keywords.json', {}),
            'facilities': rd('data/facilities.json', {}), 'legacy': rd('data/legacy_pages.json', {}),
            'sunfix': rd('data/sunfix.json', {}),
            'guides': rd('data/guides.json', {}), 'area_pages': rd('data/area_pages.json', {}),
            'compare_pages': rd('data/compare_pages.json', {}), 'knowledge': rd('data/knowledge.json', {})}


COVER_H1 = re.compile(r'<(h1|p) id="d-h1"[^>]*>.*?</\1>', re.S)
COVER_H1_STYLE = ('font-family:var(--f-display);font-weight:900;line-height:1.25;margin:0 0 12px;'
                  'text-wrap:balance;font-size:clamp(28px,3.4vw,42px)')


def cover_title(text, deck):
    """2026-12-05 SEO 工單第 4 項：簡報封面的大標題原本是空的 <h1 id="d-h1">（靠 JS 補字），頁面因此有兩個 h1。
    改成有字的 <p>（樣式照原本 h1），整頁只留文章那個 h1。JS 仍會用 innerHTML 寫入同樣的字，畫面不變。"""
    if not deck or not COVER_H1.search(text):
        return text
    name, sub = html.escape(deck.get('name') or ''), html.escape(deck.get('subtitle') or '')
    inner = f'<span class="nm">{name}</span>' + (f'<br>{sub}' if sub else '')
    return COVER_H1.sub(lambda m: f'<p id="d-h1" class="d-h1" style="{COVER_H1_STYLE}">{inner}</p>', text, count=1)


def redirect_stub(f):
    """2026-12-05 轉址頁（noindex＋meta refresh，例如已下架物件轉社區頁）：不產生結構化資料、不進 sitemap。"""
    try:
        t = Path(f).read_text(encoding='utf-8')[:3000]
    except OSError:
        return False
    return '<meta name="robots" content="noindex">' in t and 'http-equiv="refresh"' in t


def pages(root):
    root = Path(root)
    keys = [''] + [k for k in ('map', 'about') + GUIDE_KEYS if (root / k / 'index.html').exists()]
    if (root / 'area').is_dir():  # 2026-11-13 區域買房頁
        keys += ['area/' + d.name for d in sorted((root / 'area').iterdir()) if (d / 'index.html').exists()]
    if (root / 'knowledge' / 'index.html').exists():  # 2026-11-23 房屋知識
        keys += ['knowledge'] + ['knowledge/' + d.name for d in sorted((root / 'knowledge').iterdir()) if (d / 'index.html').exists()]
    if (root / 'compare').is_dir():  # 2026-11-23 同區比較頁（排在社區頁後面也可以，內容只讀社區頁，不互相依賴）
        keys += ['compare/' + d.name for d in sorted((root / 'compare').iterdir()) if (d / 'index.html').exists()]
    if (root / 'community').is_dir():
        keys += ['community/' + d.name for d in sorted((root / 'community').iterdir()) if (d / 'index.html').exists()]
    keys += [d.name for d in sorted(root.glob('S*')) if d.is_dir() and re.fullmatch(r'S\d+', d.name) and (d / 'index.html').exists()]
    return [k for k in keys if not redirect_stub(root / k / 'index.html')]


def llms_txt(ctx, descs):
    lines = [f'# {BRAND}（banqiaoasheng.com）', '',
             '> 新北市板橋區（含中和）社區分析資料站：每個社區一份互動簡報，整理大樓條件、3D 日照模擬、捷運與生活機能步行路線、'
             '學區與實價登錄筆數，優點與看屋要留意的地方並列。資料依政府公開資料查證，步行路線為估算，學區以教育局公告為準，實際以現場為準。',
             '', f'整理：林津陞（營業員）｜{DISCLOSURE_TEXT}', '聯絡：手機 0925-635-678｜LINE @banqiao.asheng', '',
             '每頁 <head> 都有 schema.org JSON-LD（ApartmentComplex、VideoObject 含口播稿、FAQPage），內容與畫面相同。', '',
             '## 網站', '',
             f'- [首頁]({SITE}): 社區分析與物件簡報清單',
             f'- [商圈地圖]({SITE}map/): 各社區位置、生活圈、完工年、捷運步行時間',
             f'- [關於林津陞]({SITE}about/): 營業員介紹與聯絡方式',
             *[f'- [{t}]({SITE}{k}/): {d}' for k, t, d in (('community', '社區總覽', '全部社區分析，依生活圈分組'),
                                                          ('area', '區域買房總覽', '各生活圈整區頁與社區清單'),
                                                          ('price', '板橋房價一坪多少', '新埔、江翠重劃區、府中站周邊實價登錄成交整理與每半年走勢（府中分大樓華廈、公寓）'))
               if (ctx['root'] / k / 'index.html').exists() and not redirect_stub(ctx['root'] / k / 'index.html')],
             *[f'- [{GUIDE_LABEL[k]}]({SITE}{k}/): ' + ctx['guides'][k].get('desc', '') for k in GUIDE_KEYS if k in ctx.get('guides', {})],
             *[f'- [{c.get("label") or n}買房]({page_url("area/" + n)}): ' + (c.get('desc') or '') for n, c in ctx.get('area_pages', {}).items()
               if (ctx['root'] / 'area' / n / 'index.html').exists()],
             *[f'- [{t}]({SITE.rstrip("/")}{h}): 同區社區並排比較（捷運、實價登錄單價、格局、學區、優缺點）' for t, h in compare_links(ctx)],
             *[f'- [房屋知識：{t}]({SITE.rstrip("/")}{h}): 法規與交易實務整理，附條號與查證日' for t, h in knowledge_links(ctx)],
             f'- [YouTube 板橋阿陞聊房]({YOUTUBE_CHANNEL}): 社區分析影片', '', '## 社區分析', '']
    for k in sorted((k for k in ctx['decks'] if k.startswith('community/')), key=lambda k: ctx['decks'][k].get('updated') or '', reverse=True):
        d = ctx['decks'][k]
        lines.append(f"- [{d['name']}]({page_url(k)}): {descs.get(k) or d.get('subtitle') or ''}")
    lines += ['', '## 物件簡報', '']
    for k in sorted((k for k in ctx['decks'] if not k.startswith('community/')), key=lambda k: ctx['decks'][k].get('updated') or '', reverse=True):
        d = ctx['decks'][k]
        lines.append(f"- [{d['name']}｜{d.get('subtitle') or ''}]({page_url(k)}): {d.get('area') or ''}")
    lines += ['', '## Optional', '', f'- [sitemap]({SITE}sitemap.xml)',
              '- [稅務小幫手](https://tax.banqiaoasheng.com/)', '- [青安 3.0 試算](https://loan.banqiaoasheng.com/)', '']
    return '\n'.join(lines)


def build_site(root, check=False):
    ctx = load_ctx(root)
    changed, problems, descs, writes = [], [], {}, []
    if not check:
        changed += ensure_compare_shells(root, ctx)
        changed += ensure_knowledge_shells(root, ctx)
    for key in pages(root):
        f = Path(root) / key / 'index.html'
        text = f.read_text(encoding='utf-8')
        graph, summary = page_graph(key, text, ctx)
        scan = graph
        if isinstance(summary, dict) and (summary.get('guide') or {}).get('money_ok'):  # 買方搜尋問句裡的年薪不是房價
            dump = json.dumps(graph, ensure_ascii=False)
            for ok in summary['guide']['money_ok']:
                dump = dump.replace(ok, '')
            scan = json.loads(dump)
        for p in audit(scan, community=key.startswith(('community/', 'area/', 'compare/'))):
            problems.append(f'{key or "首頁"}：{p}')
        new = apply(text, key, graph, summary, ctx)
        if key == 'map':
            new = apply_map_links(new, ctx)
        new = fix_dup_words(with_theme(new))
        if key.startswith('community/'):
            new = cover_title(new, ctx['decks'].get(key))
        m = ART_MARK.search(new)
        if m:
            problems += [f'{key}：文章{p}' for p in article_problems(m[0])]
        gd = summary.get('guide') if isinstance(summary, dict) else None
        if gd:
            g = GUIDE_MARK.search(new)
            problems += [f'{key}：指南{p}' for p in (guide_problems(g[0], gd) if g else ['頁面沒有 GUIDE 標記'])]
        problems += [f'{key or "首頁"}：{p}' for p in related_problems(new)]  # 2026-12-06 推薦閱讀額外檢查
        for s in static_age_problems(new):  # title、meta、og、noscript 等寫死的文字不可有屋齡數字（script 裡即時計算的不算）
            problems.append(f'{key or "首頁"}：靜態文字含屋齡數字「{s}」')
        page = next((n for n in graph if n.get('@id', '').endswith('#webpage')), {})
        descs[key] = page.get('description') or meta_content(new, 'description')
        if new != text:
            changed.append(key or '首頁')
            writes.append((f, new))
    for f, new, graph in hub_pages(root, ctx):  # 2026-12-05 社區總表、區域總表
        key = f.parent.name
        new = fix_dup_words(new)
        problems += [f'{key}總表：{p}' for p in audit(graph, community=True) + audit(static_text(new), community=True)]
        problems += [f'{key}總表：靜態文字含屋齡數字「{s}」' for s in static_age_problems(new)]
        old = f.read_text(encoding='utf-8') if f.exists() else ''
        if new != old:
            changed.append(key + '/')
            writes.append((f, new))
    llms = fix_dup_words(llms_txt(ctx, descs))
    # 2026-11-21 社區分析單價放行：llms.txt 裡社區頁、區域頁那幾行照社區規則，其他（指南、物件簡報）照舊全擋
    loose = [ln for ln in llms.splitlines() if '/community/' in ln or '/area/' in ln or '/compare/' in ln]
    strict = [ln for ln in llms.splitlines() if ln not in loose]
    problems += [f'llms.txt：{p}' for p in audit('\n'.join(strict)) + audit('\n'.join(loose), community=True)]
    if problems:  # 有一頁沒過就整批不寫
        raise SystemExit('JSON-LD 法遵檢查沒過：\n' + '\n'.join(problems))
    if not check:
        for f, new in writes:
            f.write_text(new, encoding='utf-8')
    lf = Path(root) / 'llms.txt'
    if not lf.exists() or lf.read_text(encoding='utf-8') != llms:
        changed.append('llms.txt')
        if not check:
            lf.write_text(llms, encoding='utf-8')
    return changed


# ---------------------------------------------------------------------- 指揮艙發布時用
def narration_entry(scenes, video_id=None, community=False):
    """把 scenes.voice.json 整理成 data/narration.json 的一筆（先過法遵：去掉金額句）。"""
    out = []
    for sc in scenes:
        out.append({'t': clean_segments(sc.get('t'), community=community), 's': clean_segments(sc.get('s'), community=community),
                    'v': clean(sc.get('v'), community), 'd': round(float(sc.get('d') or 0), 2)})
    return {'video': video_id, 'scenes': out}


def fetch_youtube(video_id):
    """讀 YouTube 公開影片頁：標題、上傳日、長度、說明欄章節（只用標準函式庫）。"""
    import urllib.request
    req = urllib.request.Request(f'https://www.youtube.com/watch?v={video_id}',
                                 headers={'User-Agent': 'Mozilla/5.0', 'Accept-Language': 'zh-TW'})
    t = urllib.request.urlopen(req, timeout=30).read().decode('utf-8', 'replace')
    bs = chr(92)
    s = '"((?:[^"' + bs + bs + ']|' + bs + bs + '.)*)"'

    def g(p):
        m = re.search(p, t)
        return m[1] if m else None
    title = g('"videoDetails":' + bs + '{"videoId":"[^"]+","title":' + s)
    desc = g('"shortDescription":' + s)
    up = g('"uploadDate":"([^"]+)"')
    if not (title and up):
        raise RuntimeError(f'讀不到 YouTube 影片 {video_id}（私人或已刪除？）')
    desc = json.loads('"' + desc + '"') if desc else ''
    chapters = []
    for m in re.finditer(r'^(?:(\d+):)?(\d{1,2}):(\d{2})\s+(.+)$', desc, re.M):
        chapters.append([int(m[1] or 0) * 3600 + int(m[2]) * 60 + int(m[3]), m[4].strip()])
    return {'id': video_id, 'platform': 'YouTube', 'name': json.loads('"' + title + '"'), 'uploadDate': up,
            'seconds': int(g('"lengthSeconds":"(' + bs + 'd+)"') or 0) or None, 'chapters': chapters}


def video_id_of(url):
    m = re.search(r'(?:v=|youtu\.be/|shorts/|embed/)([\w-]{11})', url) or re.fullmatch(r'([\w-]{11})', url)
    if not m:
        raise SystemExit(f'看不出 YouTube 影片編號：{url}')
    return m[1]


def _upload_ts(v):
    """uploadDate（ISO、帶時區）轉秒數，時區不同也比得對；沒有或看不懂＝0。"""
    try:
        return datetime.fromisoformat(str(v.get('uploadDate') or '').replace('Z', '+00:00')).timestamp()
    except ValueError:
        return 0


def add_video(root, key, url, content_url=None):
    """data/videos.json 加一支影片；口播稿長度對得上（±2 秒）就自動綁到這支影片。"""
    root = Path(root)
    vf, nf = root / 'data' / 'videos.json', root / 'data' / 'narration.json'
    videos = json.loads(vf.read_text(encoding='utf-8')) if vf.exists() else {}
    narr = json.loads(nf.read_text(encoding='utf-8')) if nf.exists() else {}
    v = fetch_youtube(video_id_of(url))
    if content_url:
        v['contentUrl'] = content_url
    lst = [x for x in videos.get(key, []) if x['id'] != v['id']] + [v]
    # 新→舊：重做片排第一，社區頁「看影片版」與文章影片清單都先看到最新一支（2026-11-27 民生捷座按鈕播到舊片）
    videos[key] = sorted(lst, key=_upload_ts, reverse=True)
    n = narr.get(key)
    if n and not n.get('video') and v.get('seconds'):
        total = sum(float(sc.get('d') or 0) for sc in n.get('scenes') or [])
        if abs(total - v['seconds']) <= 2:
            n['video'] = v['id']
            write_json(nf, narr)
    write_json(vf, videos)
    return v


def write_json(path, obj):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, ensure_ascii=False, indent=1) + '\n', encoding='utf-8')


def save_narration(root, key, scenes, video_id=None):
    nf = Path(root) / 'data' / 'narration.json'
    narr = json.loads(nf.read_text(encoding='utf-8')) if nf.exists() else {}
    old = narr.get(key) or {}
    entry = narration_entry(scenes, video_id or None, community=str(key).startswith('community/'))
    # 重新發布、影片還沒重傳：口播長度沒變就保留原本綁定的影片
    if not entry['video'] and old.get('video'):
        same = abs(sum(s['d'] for s in entry['scenes']) - sum(float(s.get('d') or 0) for s in old.get('scenes') or [])) <= 2
        entry['video'] = old['video'] if same else None
    narr[key] = entry
    write_json(nf, narr)


USAGE = """用法：
  python structured_data.py <網站資料夾> [--check]          重新產生每頁 JSON-LD、noscript 摘要、llms.txt
  python structured_data.py add-video <網站資料夾> <頁面> <YouTube網址> [影片檔網址]
        例：add-video . community/高閣 https://youtu.be/xxxxxxxxxxx
  python structured_data.py narration <網站資料夾> <頁面> <scenes.voice.json> [YouTube網址]
  python structured_data.py permit <網站資料夾> <社區名> <使照存根庫\\字號\\annex.json>
  python structured_data.py keywords <網站資料夾> <社區名>     （Google 自動完成 → data/keywords.json）"""


def main(argv):
    if not argv or argv[0] in ('-h', '--help'):
        print(__doc__ + '\n' + USAGE)
        return 0
    if argv[0] == 'add-video':
        v = add_video(argv[1], argv[2], argv[3], argv[4] if len(argv) > 4 else None)
        print(f"已加入 {argv[2]}：{v['name']}（{v['uploadDate']}）")
        argv = [argv[1]]
    elif argv[0] == 'permit':  # permit <網站資料夾> <社區名> <annex.json>：使照存根判讀寫進 data/permits.json
        e = save_permit(argv[1], argv[2], json.loads(Path(argv[3]).read_text(encoding='utf-8')))
        print(f'{argv[2]}：' + (json.dumps(e, ensure_ascii=False) if e else '存根判讀沒有看得清楚的起造人／承造人，未寫入'))
        argv = [argv[1]]
    elif argv[0] == 'keywords':  # keywords <網站資料夾> <社區名>：抓 Google 自動完成寫進 data/keywords.json
        e = save_keywords(argv[1], argv[2])
        print(f"{argv[2]}：{len(e['queries'])} 個搜尋詞（排除負面詞 {len(e['excluded'])} 個）")
        argv = [argv[1]]
    elif argv[0] == 'narration':
        scenes = json.loads(Path(argv[3]).read_text(encoding='utf-8'))
        save_narration(argv[1], argv[2], scenes, video_id_of(argv[4]) if len(argv) > 4 else None)
        argv = [argv[1]]
    check = '--check' in argv
    root = next(a for a in argv if not a.startswith('--'))
    changed = build_site(root, check)
    print(('需要更新：' if check else '已更新：') + ('、'.join(changed) if changed else '無'))
    return 1 if (check and changed) else 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
