"""Platform adapters: the only code that talks to Meta's Graph API.

Each publish function returns (external post id, public URL) or raises PublishError,
which says whether a retry is safe and whether the doctor must reconnect the account.
"""
import json
import time

import httpx

from app.config import settings


class PublishError(Exception):
    def __init__(self, message: str, *, transient: bool = False, reauth: bool = False):
        super().__init__(message)
        self.transient = transient  # safe to retry automatically
        self.reauth = reauth  # the stored token no longer works


# Graph error codes that mean "try again later" (temporary fault or rate limit).
TRANSIENT_CODES = {1, 2, 4, 17, 32, 341, 613}
REAUTH_CODES = {102, 190}


def graph(method: str, path: str, *, token: str | None = None, params: dict | None = None,
          data: dict | None = None, files: dict | None = None) -> dict:  # fmt: skip
    url = f"https://graph.facebook.com/{settings.meta_graph_version}{path}"
    params, data = dict(params or {}), dict(data or {})
    if token:
        (data if method == "POST" else params)["access_token"] = token
    try:
        response = httpx.request(method, url, params=params, data=data or None, files=files, timeout=90)
    except httpx.ConnectError as error:
        raise PublishError(f"Could not reach Meta: {error}", transient=True) from error
    except httpx.HTTPError as error:
        # The request may have gone through. Retrying could post twice, so a person must check.
        raise PublishError("Meta did not answer in time. Check the page before retrying.") from error
    try:
        body = response.json()
    except ValueError:
        body = {}
    if isinstance(body, dict) and "error" in body:
        error = body["error"]
        code = error.get("code")
        raise PublishError(
            error.get("error_user_msg") or error.get("message") or "Meta rejected the request",
            transient=bool(error.get("is_transient")) or code in TRANSIENT_CODES,
            reauth=code in REAUTH_CODES,
        )
    if response.status_code >= 500:
        raise PublishError(f"Meta returned {response.status_code}", transient=True)
    if response.status_code >= 400:
        raise PublishError(f"Meta returned {response.status_code}")
    return body


def publish_facebook(page_id: str, token: str, caption: str, images: list[bytes]) -> tuple[str, str]:
    """Text post, single photo, or a multi-photo post on a Facebook Page."""
    if not images:
        post_id = graph("POST", f"/{page_id}/feed", token=token, data={"message": caption})["id"]
    elif len(images) == 1:
        result = graph("POST", f"/{page_id}/photos", token=token, data={"caption": caption},
                       files={"source": ("post.jpg", images[0], "image/jpeg")})  # fmt: skip
        post_id = result.get("post_id") or result["id"]
    else:
        attached = {}
        for index, image in enumerate(images):
            photo = graph("POST", f"/{page_id}/photos", token=token, data={"published": "false"},
                          files={"source": (f"slide-{index + 1}.jpg", image, "image/jpeg")})  # fmt: skip
            attached[f"attached_media[{index}]"] = json.dumps({"media_fbid": photo["id"]})
        post_id = graph("POST", f"/{page_id}/feed", token=token, data={"message": caption, **attached})["id"]
    try:
        url = graph("GET", f"/{post_id}", token=token, params={"fields": "permalink_url"}).get("permalink_url")
    except PublishError:
        url = None  # the post exists; the link is a convenience
    return post_id, url or f"https://www.facebook.com/{post_id}"


def _wait_until_ready(container_id: str, token: str) -> None:
    """Instagram processes media asynchronously; publishing before it finishes fails."""
    for _ in range(20):
        status = graph("GET", f"/{container_id}", token=token, params={"fields": "status_code"}).get("status_code")
        if status in (None, "FINISHED"):
            return
        if status in ("ERROR", "EXPIRED"):
            raise PublishError(f"Instagram could not process the image ({status})")
        time.sleep(3)
    raise PublishError("Instagram took too long to process the image", transient=True)


def publish_instagram(account_id: str, token: str, caption: str, image_urls: list[str]) -> tuple[str, str]:
    """Single image or carousel. Instagram fetches the images itself, so the URLs must be public."""
    if not image_urls:
        raise PublishError("Instagram posts need an image")
    if len(image_urls) == 1:
        container = graph("POST", f"/{account_id}/media", token=token,
                          data={"image_url": image_urls[0], "caption": caption})["id"]  # fmt: skip
    else:
        children = []
        for url in image_urls[:10]:
            child = graph("POST", f"/{account_id}/media", token=token,
                          data={"image_url": url, "is_carousel_item": "true"})["id"]  # fmt: skip
            _wait_until_ready(child, token)
            children.append(child)
        container = graph("POST", f"/{account_id}/media", token=token,
                          data={"media_type": "CAROUSEL", "children": ",".join(children), "caption": caption})["id"]  # fmt: skip
    _wait_until_ready(container, token)
    media_id = graph("POST", f"/{account_id}/media_publish", token=token, data={"creation_id": container})["id"]
    try:
        url = graph("GET", f"/{media_id}", token=token, params={"fields": "permalink"}).get("permalink")
    except PublishError:
        url = None
    return media_id, url or "https://www.instagram.com/"


def delete_facebook(post_id: str, token: str) -> None:
    graph("DELETE", f"/{post_id}", token=token)
