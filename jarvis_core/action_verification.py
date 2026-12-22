"""Verify observable browser results before reporting completion."""

import asyncio
from urllib.parse import parse_qs, urlparse


def youtube_video_id(url):
    try:
        parsed = urlparse(str(url))
        if (parsed.scheme != "https" or parsed.hostname not in
                {"www.youtube.com", "youtube.com", "m.youtube.com"}
                or parsed.path != "/watch" or parsed.username or parsed.password
                or parsed.port not in {None, 443}):
            return None
        return parse_qs(parsed.query).get("v", [None])[0]
    except ValueError:
        return None


async def verify_youtube_navigation(host, session, page_id, expected_url, *, attempts=4):
    expected_id = youtube_video_id(expected_url)
    if not expected_id:
        return False
    script = """() => {
        const player = document.getElementById('movie_player');
        const data = player?.getVideoData?.() || {};
        const video = document.querySelector('video.html5-main-video, video');
        return {url: location.href, video_id: data.video_id || '',
                ready: !!video && video.readyState >= 1};
    }"""
    for attempt in range(attempts):
        # Recheck lifecycle ownership, even if another tab replaced this target.
        if await host.find_youtube_page(session) != page_id:
            return False
        result = await host.evaluate_mcp_script(session, page_id, script)
        if getattr(result, "isError", False):
            return False
        state = host._json_from_mcp_result(result, default={})
        if (isinstance(state, dict) and state.get("ready") is True
                and youtube_video_id(state.get("url")) == expected_id
                and state.get("video_id") == expected_id):
            return True
        if attempt + 1 < attempts:
            await asyncio.sleep(0.35)
    return False
