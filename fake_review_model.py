import json

import logging

import math

import pickle

import re

from pathlib import Path

from typing import Any, Callable, Dict, Iterable, List, Optional



from sklearn.calibration import CalibratedClassifierCV

from sklearn.feature_extraction.text import TfidfVectorizer

from sklearn.pipeline import make_pipeline

from sklearn.svm import LinearSVC



import requests

from bs4 import BeautifulSoup



logger = logging.getLogger(__name__)



ProgressCallback = Callable[[str, str, Optional[dict]], None]



BASE_DIR = Path(__file__).resolve().parent

MODEL_PATH = BASE_DIR / "models" / "fake_review_model.pkl"



# Larger, more realistic training dataset for better ML model

REAL_REVIEWS = [

    "The battery lasts about 8 hours on medium use and the screen is bright enough for outdoor work.",

    "I bought this for my office setup and the build quality feels solid after three weeks of use.",

    "The delivery was fast and the product matches the description, though the charger cable feels a bit short.",

    "It performs well for video calls and the sound is clear, but the app interface could be simpler.",

    "The camera quality is decent in daylight and the phone stays cool during long calls.",

    "I noticed the packaging was secure and the product came with all the accessories mentioned in the listing.",

    "This laptop is okay for basic tasks like browsing and word processing, but struggles with heavy games.",

    "The shoes are comfortable for walking, but the sole started to wear off after a month of daily use.",

    "The coffee maker brews a good cup quickly, but it's a bit noisy and hard to clean.",

    "The shirt fits well and the fabric feels nice, but it shrunk a little after the first wash.",

    "The headphones have great sound quality, but they get uncomfortable after wearing them for more than an hour.",

    "The books arrived on time and in good condition, though the cover was slightly bent.",

]



FAKE_REVIEWS = [

    "This is the best product ever, I love it so much and everyone should buy it right now!",

    "Amazing quality, fantastic packaging, wow, I am shocked by how perfect everything is!",

    "A must buy, incredible value, 5 stars forever, absolutely perfect in every way.",

    "Excellent product, wonderful seller, unbelievable performance, I cannot stop praising it!",

    "Superb service and flawless everything, totally worth it, buy it immediately.",

    "Perfect in every way, absolutely amazing, no issues whatsoever, best purchase ever!",

    "OMG this is literally the greatest thing I've ever bought in my entire life!!!",

    "You won't find a better product anywhere, this is absolutely perfect in every single aspect.",

    "I would give this 10 stars if I could, it's that amazing!!!",

    "Don't hesitate, just buy it! You won't regret it for a second, it's flawless!",

]



REQUEST_HEADERS = {

    "User-Agent": (

        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "

        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/122.0 Safari/537.36"

    ),

    "Accept-Language": "en-IN,en-US;q=0.9,en;q=0.8",

    "Cache-Control": "no-cache",

}





def train_model() -> Dict[str, object]:

    train_texts = REAL_REVIEWS + FAKE_REVIEWS

    labels = [0] * len(REAL_REVIEWS) + [1] * len(FAKE_REVIEWS)



    # Calibrate LinearSVC so predict_proba is available for confidence scores.

    base = make_pipeline(

        TfidfVectorizer(ngram_range=(1, 2), min_df=1),

        CalibratedClassifierCV(LinearSVC(dual=True), cv=2),

    )

    base.fit(train_texts, labels)



    MODEL_PATH.parent.mkdir(parents=True, exist_ok=True)

    with open(MODEL_PATH, "wb") as handle:

        pickle.dump(base, handle)

    return {"model": base}





def load_model() -> Dict[str, object]:

    if MODEL_PATH.exists():

        with open(MODEL_PATH, "rb") as handle:

            loaded = pickle.load(handle)

            if isinstance(loaded, dict) and "model" in loaded:

                return loaded

            if hasattr(loaded, "predict_proba"):

                return {"model": loaded}

    return train_model()


def score_review(review: str, model_bundle: Dict[str, object]) -> Dict[str, float]:
    model = model_bundle["model"]

    probabilities = model.predict_proba([review])[0]

    classes = list(model.classes_)

    fake_index = classes.index(1)
    real_index = classes.index(0)

    prob_fake = float(probabilities[fake_index])
    prob_real = float(probabilities[real_index])

    return {
        "prob_fake": prob_fake,
        "prob_real": prob_real,
    }





def tokenize(text: str) -> List[str]:

    return re.findall(r"[a-zA-Z']+", text.lower())





def clean_text(text: str) -> str:

    text = re.sub(r"\s+", " ", text).strip()

    return text





def fetch_page_html(url: str, timeout: int = 20) -> str:

    try:

        logger.info(f"Fetching page: {url}")

        response = requests.get(url, timeout=timeout, headers=REQUEST_HEADERS, allow_redirects=True)

        response.raise_for_status()

        logger.info(f"Successfully fetched page: {url} ({len(response.text)} bytes)")

        return response.text

    except requests.RequestException as e:

        logger.error(f"Failed to fetch page {url}: {e}")

        raise





def _coerce_list(value: Any) -> List[Any]:

    if isinstance(value, list):

        return value

    if value is None:

        return []

    return [value]





def _iter_json_nodes(value: Any) -> Iterable[dict]:

    if isinstance(value, dict):

        yield value

        for nested in value.values():

            yield from _iter_json_nodes(nested)

    elif isinstance(value, list):

        for item in value:

            yield from _iter_json_nodes(item)





def _looks_like_review(text: str) -> bool:

    lowered = text.lower()

    if len(text) < 40 or len(text) > 1200:

        return False

    junk_markers = [

        "add to bag",

        "wishlist",

        "delivery options",

        "best seller",

        "customer photos",

        "product details",

        "size chart",

    ]

    return not any(marker in lowered for marker in junk_markers)





def _dedupe_reviews(items: List[str], limit: int = 20) -> List[str]:

    seen: set[str] = set()

    unique: List[str] = []

    for item in items:

        text = clean_text(item)

        if not _looks_like_review(text):

            continue

        key = re.sub(r"[^a-z0-9]+", "", text.lower())

        if not key or key in seen:

            continue

        seen.add(key)

        unique.append(text)

        if len(unique) >= limit:

            break

    return unique





def _extract_json_ld_reviews(soup: BeautifulSoup) -> List[str]:

    review_candidates: List[str] = []

    for script in soup.find_all("script", attrs={"type": "application/ld+json"}):

        raw = script.string or script.get_text(" ", strip=True)

        raw = raw.strip()

        if not raw:

            continue

        try:

            payload = json.loads(raw)

        except json.JSONDecodeError:

            continue



        for node in _iter_json_nodes(payload):

            raw_type = node.get("@type") or node.get("type") or ""

            types = [str(t).lower() for t in _coerce_list(raw_type)]

            if "review" not in types:

                continue

            body = (

                node.get("reviewBody")

                or node.get("description")

                or node.get("review")

                or node.get("name")

                or ""

            )

            if isinstance(body, dict):

                body = body.get("reviewBody") or body.get("description") or ""

            if isinstance(body, str) and body:

                review_candidates.append(body)

    return _dedupe_reviews(review_candidates)





def _extract_by_selectors(soup: BeautifulSoup, selectors: List[str]) -> List[str]:

    matches: List[str] = []

    for selector in selectors:

        for node in soup.select(selector):

            text = clean_text(node.get_text(" ", strip=True))

            if text:

                matches.append(text)

    return _dedupe_reviews(matches)





def extract_product_metadata(
    url: str,
    html: str,
    soup: BeautifulSoup
) -> Dict[str, str]:

    # -------------------------
    # Extract product title
    # -------------------------
    title = ""

    for selector in [
        lambda s: s.find("meta", attrs={"property": "og:title"}),
        lambda s: s.find("meta", attrs={"name": "twitter:title"}),
        lambda s: s.find("h1"),
        lambda s: s.find("h2"),
        lambda s: s.find("title"),
    ]:
        tag = selector(soup)

        if tag is not None:
            text = clean_text(
                tag.get("content") or tag.get_text(" ", strip=True)
            )

            if text:
                title = text
                break

    if not title:
        title = "Product"

    # -------------------------
    # Detect marketplace
    # -------------------------
    platform = "Unknown platform"
    lowered = url.lower()

    if "amazon" in lowered:
        platform = "Amazon"
    elif "flipkart" in lowered:
        platform = "Flipkart"
    elif "myntra" in lowered:
        platform = "Myntra"
    elif "ebay" in lowered:
        platform = "eBay"
    elif "shopify" in lowered:
        platform = "Shopify"

    # -------------------------
    # Extract product image
    # -------------------------
    image_url = ""

    # Amazon-specific extraction
    if "amazon." in lowered:
        amazon_img = (
            soup.find("img", id="landingImage")
            or soup.find("img", attrs={"data-old-hires": True})
            or soup.select_one("#imgTagWrapperId img")
        )

        if amazon_img is not None:

            # Highest-resolution Amazon image
            image_url = amazon_img.get("data-old-hires") or ""

            # Amazon dynamic image JSON
            if not image_url:
                dynamic_images = amazon_img.get("data-a-dynamic-image")

                if dynamic_images:
                    try:
                        import json

                        images = json.loads(dynamic_images)

                        if images:
                            image_url = next(iter(images.keys()))

                    except (json.JSONDecodeError, TypeError, ValueError):
                        pass

            # Standard image fallback
            if not image_url:
                image_url = (
                    amazon_img.get("src")
                    or amazon_img.get("data-src")
                    or ""
                )

    # -------------------------
    # Generic image fallback
    # -------------------------
    if not image_url:

        for selector in [
            lambda s: s.find(
                "meta",
                attrs={"property": "og:image"}
            ),
            lambda s: s.find(
                "meta",
                attrs={"name": "twitter:image"}
            ),
            lambda s: s.find(
                "meta",
                attrs={"itemprop": "image"}
            ),
            lambda s: s.find("img"),
        ]:

            tag = selector(soup)

            if tag is None:
                continue

            src = (
                tag.get("content")
                or tag.get("src")
                or tag.get("data-src")
                or ""
            )

            if src and not src.startswith("data:"):

                if src.startswith("http"):
                    image_url = src
                else:
                    image_url = requests.compat.urljoin(
                        url,
                        src
                    )

                break

    # -------------------------
    # Return metadata
    # -------------------------
    return {
        "product_name": title[:120],
        "platform": platform,
        "image_url": image_url,
    }





def extract_product_metadata(url: str, html: str, soup: BeautifulSoup) -> Dict[str, str]:

    title = ""

    for selector in [

        lambda s: s.find("meta", attrs={"property": "og:title"}),

        lambda s: s.find("meta", attrs={"name": "twitter:title"}),

        lambda s: s.find("h1"),

        lambda s: s.find("h2"),

        lambda s: s.find("title"),

    ]:

        tag = selector(soup)

        if tag is not None:

            text = clean_text(tag.get("content") or tag.get_text(" ", strip=True))

            if text:

                title = text

                break

    if not title:

        title = "Product"



    platform = "Unknown platform"

    lowered = url.lower()

    if "amazon" in lowered:

        platform = "Amazon"

    elif "flipkart" in lowered:

        platform = "Flipkart"

    elif "myntra" in lowered:

        platform = "Myntra"

    elif "ebay" in lowered:

        platform = "eBay"

    elif "shopify" in lowered:
        platform = "Shopify"

    # Initialize product image
    image_url = ""

    # Amazon-specific image extraction
    if "amazon" in lowered:
        amazon_img = (
            soup.find("img", id="landingImage")
            or soup.select_one("#imgTagWrapperId img")
        )

        if amazon_img is not None:
            image_url = amazon_img.get("data-old-hires") or ""

            if not image_url:
                dynamic_images = amazon_img.get("data-a-dynamic-image")

                if dynamic_images:
                    try:
                        import json
                        images = json.loads(dynamic_images)

                        if images:
                            image_url = next(iter(images.keys()))
                    except (json.JSONDecodeError, TypeError, ValueError):
                        pass

            if not image_url:
                image_url = (
                    amazon_img.get("src")
                    or amazon_img.get("data-src")
                    or ""
                )

    # Generic fallback
    if not image_url:
        for selector in [
            lambda s: s.find("meta", attrs={"property": "og:image"}),
            lambda s: s.find("meta", attrs={"name": "twitter:image"}),
            lambda s: s.find("meta", attrs={"itemprop": "image"}),
            lambda s: s.find("img"),
        ]:
            tag = selector(soup)

            if tag is None:
                continue

            src = tag.get("content") or tag.get("src") or tag.get("data-src") or ""

            if src and not src.startswith("data:"):
                if src.startswith("http"):
                    image_url = src
                else:
                    image_url = requests.compat.urljoin(url, src)
                break

    return {
        "product_name": title[:120],
        "platform": platform,
        "image_url": image_url,
    }





def extract_reviews(url: str, html: str = "") -> List[str]:

    if not html:

        try:

            html = fetch_page_html(url)

        except Exception:

            return []



    soup = BeautifulSoup(html, "html.parser")

    lowered_url = url.lower()



    structured_reviews = _extract_json_ld_reviews(soup)

    if structured_reviews:

        return structured_reviews



    if "amazon" in lowered_url:

        selector_reviews = _extract_by_selectors(

            soup,

            [

                '[data-hook="review-body"]',

                'div[data-hook="review"] span.a-size-base.review-text',

                'div[data-hook="review"] span.review-text-content',

            ],

        )

        if selector_reviews:

            return selector_reviews



    elif "flipkart" in lowered_url:

        selector_reviews = _extract_by_selectors(

            soup,

            [

                "div.t-ZTKy",

                "div._11pzQk",

                "div.ZmyHeo",

            ],

        )

        if selector_reviews:

            return selector_reviews



    elif "myntra" in lowered_url:

        selector_reviews = _extract_by_selectors(

            soup,

            [

                "div.user-review-reviewTextWrapper",

                "div.user-review-body",

                "div.review-preview",

                "div.index-reviewText",

                "p.review-text",

                "div.review-text",

                "div[data-qa='review-text']",

                "div[class*='reviewText']",

                "div[class*='review-body']",

            ],

        )

        if selector_reviews:

            return selector_reviews



    elif "ebay" in lowered_url:

        selector_reviews = _extract_by_selectors(

            soup,

            [

                "div.review-item-content",

                "div.review-item-body",

                "div.review-content",

            ],

        )

        if selector_reviews:

            return selector_reviews



        # Generic fallback for any marketplace
    generic_reviews = _extract_by_selectors(
        soup,
        [
            "[data-hook='review-body']",
            "[data-hook='review-collapsed']",
            ".review-text",
            ".reviewText",
            ".review-content",
            ".review-body",
            "[class*='review-text']",
            "[class*='reviewText']",
            "[class*='review-content']",
            "[class*='review-body']",
        ],
    )

    if generic_reviews:
        return generic_reviews

    # Last fallback: JSON-LD structured review data
    json_reviews = _extract_json_ld_reviews(soup)

    if json_reviews:
        return json_reviews

    return []





def classify_reviews(reviews: List[str]) -> List[Dict[str, object]]:

    model = load_model()

    results = []



    for review in reviews:

        scores = score_review(review, model)

        if scores["prob_fake"] >= 0.6:

            verdict = "Likely fake"

            confidence = round(scores["prob_fake"] * 100, 1)

        else:

            verdict = "Likely real"

            confidence = round(scores["prob_real"] * 100, 1)

        results.append(

            {

                "review": review,

                "verdict": verdict,

                "confidence": confidence,

            }

        )

    return results





def _emit(cb: Optional[ProgressCallback], step: str, message: str, data: Optional[dict] = None) -> None:

    if cb is not None:

        cb(step, message, data)





def analyze_url(url: str, progress_callback: Optional[ProgressCallback] = None) -> Dict[str, object]:

    _emit(progress_callback, "scrape", "Fetching product page HTML…")

    try:

        html = fetch_page_html(url, timeout=20)

        _emit(progress_callback, "scrape_ok", f"Page retrieved ({len(html):,} bytes).")

    except Exception as exc:

        html = ""

        _emit(progress_callback, "scrape_soft_fail", f"Direct scrape blocked or timed out — using fallback extractors. ({exc})")



    soup = BeautifulSoup(html, "html.parser") if html else None

    metadata = (

        extract_product_metadata(url, html, soup)

        if soup is not None

        else {"product_name": "Product", "platform": "Unknown platform", "image_url": ""}

    )

    _emit(

        progress_callback,

        "metadata",

        f"Resolved product: {metadata.get('product_name', 'Product')} · {metadata.get('platform', 'Unknown')}",

        metadata,

    )



    _emit(progress_callback, "parse_reviews", "Extracting review text candidates…")

    reviews = extract_reviews(url, html)

    _emit(progress_callback, "parse_reviews_done", f"Found {len(reviews)} review sample(s).")



    _emit(progress_callback, "classify", "Running authenticity classifier…")

    results = classify_reviews(reviews)

    _emit(progress_callback, "classify_done", f"Classified {len(results)} sample(s).")



    if not results:

        return {

            "url": url,

            "overall": "No readable review data found",

            "fake_count": 0,

            "real_count": 0,

            "total_reviews": 0,

            "message": "The platform page loaded, but no customer review text could be extracted from the HTML or structured product data.",

            "results": [],

            **metadata,

        }



    fake_count = sum(1 for item in results if item["verdict"] == "Likely fake")

    real_count = sum(1 for item in results if item["verdict"] == "Likely real")



    if fake_count > real_count:

        overall = "Suspicious review pattern"

    elif real_count > fake_count:

        overall = "Mostly trustworthy review pattern"

    else:

        overall = "Mixed review pattern"



    return {

        "url": url,

        "overall": overall,

        "fake_count": fake_count,

        "real_count": real_count,

        "total_reviews": len(results),

        "results": results,

        **metadata,

    }

