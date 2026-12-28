import json
import re
from concurrent.futures import ThreadPoolExecutor
from html.parser import HTMLParser
from urllib.error import URLError
from urllib.parse import quote, urlencode
from urllib.request import Request, urlopen


DOI_PATTERN = re.compile(r"10\.\d{4,9}/[^\s<>\"?#]{1,180}", re.IGNORECASE)
WORD = re.compile(r"[^\W_]+", re.UNICODE)


class PlainText(HTMLParser):
    def __init__(self):
        super().__init__()
        self.parts = []

    def handle_data(self, data):
        self.parts.append(data)


def plain_text(value):
    parser = PlainText()
    parser.feed(value or "")
    return " ".join(" ".join(parser.parts).split())


def get_json(url):
    request = Request(url, headers={
        "Accept": "application/json",
        "User-Agent": "PROVIA-Academic/3.0 (educational source lookup)",
    })
    with urlopen(request, timeout=8) as response:
        return json.loads(response.read(2_000_000))


def crossref_record(record):
    doi = record.get("DOI", "")
    titles = record.get("title") or []
    title = plain_text(titles[0]) if titles else ""
    excerpt = plain_text(record.get("abstract"))
    if not DOI_PATTERN.fullmatch(doi) or not title or len(excerpt) < 90:
        return None
    return {"title": title[:280], "url": "https://doi.org/" + quote(doi, safe="/"),
            "origin": "Crossref · DOI", "excerpt": excerpt[:3000]}


def crossref_search(query):
    params = urlencode({"query.bibliographic": query, "rows": 9, "filter": "has-abstract:true",
                        "select": "DOI,title,abstract"})
    items = get_json("https://api.crossref.org/works?" + params)["message"]["items"]
    return [source for item in items if (source := crossref_record(item))]


def find_doi(doi):
    record = get_json("https://api.crossref.org/works/" + quote(doi, safe="/"))["message"]
    source = crossref_record(record)
    return [source] if source else []


def wikipedia_search(query, language):
    host = f"https://{language}.wikipedia.org"
    params = urlencode({
        "action": "query", "generator": "search", "gsrsearch": query, "gsrlimit": 5,
        "prop": "extracts|pageprops", "exintro": "1", "explaintext": "1", "exlimit": 5,
        "ppprop": "disambiguation", "format": "json", "formatversion": 2,
    })
    records = get_json(f"{host}/w/api.php?{params}").get("query", {}).get("pages", [])
    sources = []
    for page in sorted(records, key=lambda item: item.get("index", 999)):
        excerpt = " ".join(page.get("extract", "").split())
        if len(excerpt) < 120 or "disambiguation" in page.get("pageprops", {}):
            continue
        sources.append({"title": page["title"][:280], "url": f"{host}/?curid={int(page['pageid'])}",
                        "origin": f"Wikipedia · {language.upper()}", "excerpt": excerpt[:3000]})
    return sources


STOP_WORDS = {
    "the", "and", "for", "with", "from", "about", "its", "into", "their", "using", "what", "who",
    "нужно", "для", "как", "при", "или", "что", "его", "это",
    "uchun", "bilan", "haqida", "yoki", "tutilgan", "qanday", "ahamiyati",
}
NORMALIZE = str.maketrans({"’": "'", "‘": "'", "ʻ": "'", "ʼ": "'", "ё": "е"})


def terms(text):
    return {
        word for word in WORD.findall(text.casefold().translate(NORMALIZE).replace("'", ""))
        if len(word) >= 3 and word not in STOP_WORDS
    }


def relevant(source, query):
    wanted = terms(query)
    actual = terms(source["title"] + " " + source["excerpt"])
    matches = sum(any(word == other or (len(word) >= 5 and len(other) >= 5 and word[:5] == other[:5])
                      for other in actual) for word in wanted)
    return matches >= min(2, len(wanted)) and bool(wanted)


def lookup(topic, keywords, dois, language):
    query = keywords or topic
    with ThreadPoolExecutor(max_workers=7) as executor:
        explicit = [executor.submit(find_doi, doi) for doi in dois]
        search = [executor.submit(crossref_search, query), executor.submit(wikipedia_search, query, language)]
        records = {}
        for result in explicit + search:
            try:
                for source in result.result():
                    if result in explicit or relevant(source, query):
                        records.setdefault(source["url"].casefold(), source)
            except (OSError, URLError, ValueError, KeyError, TypeError):
                continue
    explicit_urls = {"https://doi.org/" + quote(doi, safe="/").casefold() for doi in dois}
    candidates = list(records.values())
    direct = [source for source in candidates if source["url"].casefold() in explicit_urls]
    remaining = [source for source in candidates if source["url"].casefold() not in explicit_urls]
    query_string = " ".join(WORD.findall(query.casefold().translate(NORMALIZE)))

    def source_score(source):
        title = " ".join(WORD.findall(source["title"].casefold().translate(NORMALIZE)))
        exact = f" {query_string} " in f" {title} "
        return 10 * exact + len(terms(query) & terms(source["title"]))

    return (direct + sorted(remaining, key=source_score, reverse=True))[:6]
