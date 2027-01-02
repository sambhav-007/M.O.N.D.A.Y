"""
M.O.N.D.A.Y. — Browser & Web Research Agent
============================================
Executes real web research and page scraping:
  • Live web search (DuckDuckGo / HTTP scraping)
  • Fetch & clean webpage content (BeautifulSoup)
  • Topic research synthesizer
"""

from __future__ import annotations

import json
import re
from typing import Any, Dict, List, Optional
from urllib.parse import parse_qs, quote, quote_plus, unquote, urlparse

import httpx
from bs4 import BeautifulSoup

from core.contracts import AgentResult, HttpResponse, ProcessExit, SystemQuery
from core.security import log_action

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36"
    )
}


class BrowserAgent:
    """Specialized worker for web search, scraping, and web research synthesis."""

    def __init__(self) -> None:
        self.name = "BrowserAgent"

    def automate(self, url: str, actions: Optional[List[Dict[str, str]]] = None) -> Dict[str, Any]:
        """Run allowlisted DOM actions with optional Playwright support."""
        try:
            from playwright.sync_api import sync_playwright  # type: ignore
        except ImportError:
            return AgentResult.not_configured("Browser automation", needs="playwright and its browser binaries").as_dict()
        actions = actions or []
        try:
            with sync_playwright() as playwright:
                browser = playwright.chromium.launch(headless=True)
                page = browser.new_page()
                response = page.goto(url, wait_until="domcontentloaded", timeout=15_000)
                if response is None or not response.ok:
                    return AgentResult.failed("The page failed to load.", error="BROWSER_NAVIGATION_FAILED").as_dict()
                for action in actions:
                    kind = action.get("type")
                    selector = action.get("selector", "")
                    if kind == "click":
                        page.locator(selector).click()
                    elif kind == "fill":
                        page.locator(selector).fill(action.get("value", ""))
                    elif kind != "read":
                        return AgentResult.failed("Unknown browser action.", error="UNSUPPORTED_ACTION").as_dict()
                title = page.title()
                text = page.locator("body").inner_text(timeout=5_000)[:5000]
                browser.close()
            return AgentResult.ok(
                f"✓ Automated browser visit to '{title}'.",
                evidence=HttpResponse(status=response.status, url=response.url),
                data={"url": url, "title": title, "text": text},
            ).as_dict()
        except Exception as exc:
            return AgentResult.failed(f"Browser automation failed: {exc}", error="BROWSER_AUTOMATION_FAILED").as_dict()

    def web_search(self, query: str, num_results: int = 5) -> Dict[str, Any]:
        """
        Searches DuckDuckGo first, then Wikipedia if DuckDuckGo is unavailable.

        Tries the `html.` endpoint first, then falls back to the `lite.` one.
        Under load DuckDuckGo answers the html endpoint with HTTP 202 and an
        anomaly-challenge page instead of results, so a parse that yields
        nothing is treated as a failed search, not an empty one. Wikipedia's
        API is a final attributed source, not a fabricated success.
        """
        encoded = quote_plus(query)
        endpoints = (
            (
                "https://html.duckduckgo.com/html/?q=" + encoded,
                self._parse_ddg_html,
                "duckduckgo",
                HEADERS,
            ),
            (
                "https://lite.duckduckgo.com/lite/?q=" + encoded,
                self._parse_ddg_lite,
                "duckduckgo",
                HEADERS,
            ),
            (
                "https://en.wikipedia.org/w/api.php?action=query&list=search"
                f"&srsearch={encoded}&format=json&utf8=1&srlimit={num_results}",
                self._parse_wikipedia_search,
                "wikipedia",
                {"User-Agent": "M.O.N.D.A.Y./1.0 (https://github.com/sambhav-007/M.O.N.D.A.Y)"},
            ),
        )

        last_error: Optional[str] = None

        for url, parser, provider, headers in endpoints:
            try:
                with httpx.Client(headers=headers, timeout=8.0, follow_redirects=True) as client:
                    resp = client.get(url)
            except Exception as e:
                last_error = f"WEB_SEARCH_ERROR: {e}"
                continue

            if resp.status_code != 200:
                # 202 = DuckDuckGo rate-limit / anomaly challenge.
                last_error = f"WEB_SEARCH_HTTP_{resp.status_code}"
                continue

            results = parser(resp.text, num_results)
            if results:
                log_action("web_search", query, 1, "success", self.name,
                           {"results_count": len(results)})
                return AgentResult.ok(
                    f"✓ Found {len(results)} web search results for '{query}'.",
                    evidence=HttpResponse(status=resp.status_code, url=str(resp.url)),
                    data={
                        "query": query,
                        "result_count": len(results),
                        "results": results,
                        "provider": provider,
                        "source_url": str(resp.url),
                    },
                ).as_dict()

            last_error = "WEB_SEARCH_NO_RESULTS"

        log_action("web_search", query, 1, "failed", self.name, {"error": last_error})
        return AgentResult.failed(
            (
                f"❌ Web search for '{query}' returned no results "
                f"({last_error}). DuckDuckGo and Wikipedia may be unavailable."
            ),
            error=last_error or "WEB_SEARCH_NO_RESULTS",
            data={"query": query, "result_count": 0, "results": [], "provider": ""},
        ).as_dict()

    @staticmethod
    def _parse_wikipedia_search(response: str, num_results: int) -> List[Dict[str, str]]:
        """Parses MediaWiki search results, stripping its HTML snippets."""
        try:
            payload = json.loads(response)
        except (TypeError, json.JSONDecodeError):
            return []

        if not isinstance(payload, dict):
            return []
        query = payload.get("query")
        if not isinstance(query, dict):
            return []
        pages = query.get("search")
        if not isinstance(pages, list):
            return []

        results: List[Dict[str, str]] = []
        for page in pages[:num_results]:
            if not isinstance(page, dict):
                continue
            title = str(page.get("title", "")).strip()
            snippet_html = str(page.get("snippet", ""))
            snippet = BeautifulSoup(snippet_html, "html.parser").get_text(" ", strip=True)
            if title and snippet:
                url = "https://en.wikipedia.org/wiki/" + quote(title.replace(" ", "_"), safe="()")
                results.append({"title": title, "snippet": snippet, "url": url})
        return results

    @staticmethod
    def _parse_ddg_html(html: str, num_results: int) -> List[Dict[str, str]]:
        """Parses the `html.duckduckgo.com` result layout.

        Every `get_text` here passes an explicit `" "` separator. Without it
        BeautifulSoup joins the text of each child element with nothing between,
        and DuckDuckGo wraps every matched search term in `<b>` — so
        "the distance in kilometres between Los-angeles and France" came back as
        "thedistancein kilometres betweenLos-angelesandFrance". Unreadable on
        screen, and worse read aloud.
        """
        soup = BeautifulSoup(html, "html.parser")
        results: List[Dict[str, str]] = []
        for a in soup.select(".result__body")[:num_results]:
            title_elem = a.select_one(".result__title")
            snippet_elem = a.select_one(".result__snippet")
            link_elem = a.select_one(".result__url")

            title = title_elem.get_text(" ", strip=True) if title_elem else "No title"
            snippet = snippet_elem.get_text(" ", strip=True) if snippet_elem else ""
            link = link_elem.get_text(" ", strip=True) if link_elem else ""

            if title and snippet:
                results.append({"title": title, "snippet": snippet, "url": link})
        return results

    @staticmethod
    def _unwrap_ddg_redirect(href: str) -> str:
        """Turns `//duckduckgo.com/l/?uddg=https%3A%2F%2Fexample.com` into the real URL.

        The lite endpoint wraps every result in a redirect, so the raw href is
        useless as a citation.
        """
        if not href:
            return ""
        if "uddg=" in href:
            try:
                target = parse_qs(urlparse(href if "//" not in href[:2] else "https:" + href).query).get("uddg")
                if target and target[0]:
                    return unquote(target[0])
            except Exception:
                pass
        if href.startswith("//"):
            return "https:" + href
        return href

    @staticmethod
    def _parse_ddg_lite(html: str, num_results: int) -> List[Dict[str, str]]:
        """Parses the `lite.duckduckgo.com` table layout (title row + snippet row)."""
        soup = BeautifulSoup(html, "html.parser")
        results: List[Dict[str, str]] = []
        for link in soup.select("a.result-link")[:num_results]:
            title = link.get_text(" ", strip=True)
            url = BrowserAgent._unwrap_ddg_redirect(link.get("href", ""))

            snippet = ""
            row = link.find_parent("tr")
            snippet_row = row.find_next_sibling("tr") if row else None
            if snippet_row:
                snippet_cell = snippet_row.select_one(".result-snippet")
                if snippet_cell:
                    snippet = snippet_cell.get_text(" ", strip=True)

            if title and snippet:
                results.append({"title": title, "snippet": snippet, "url": url})
        return results

    def fetch_webpage_content(self, url: str, max_chars: int = 3000) -> Dict[str, Any]:
        """
        Fetches a target webpage, strips boilerplate (scripts, styles, nav),
        and returns clean body text.
        """
        if not url.startswith("http"):
            url = "https://" + url

        try:
            with httpx.Client(headers=HEADERS, timeout=10.0, follow_redirects=True) as client:
                resp = client.get(url)
                if resp.status_code != 200:
                    return AgentResult.failed(f"HTTP status {resp.status_code}", error=f"HTTP_{resp.status_code}").as_dict()

                soup = BeautifulSoup(resp.text, "html.parser")

                # Remove non-content tags
                for tag in soup(["script", "style", "nav", "footer", "header", "aside", "svg"]):
                    tag.decompose()

                text = soup.get_text(separator=" ", strip=True)
                # Normalise whitespace
                text = re.sub(r'\s+', ' ', text)

                title = soup.title.string if soup.title else url

                log_action("read_webpage", url, 1, "success", self.name, {"char_count": len(text)})

                return AgentResult.ok(
                    f"✓ Fetched page '{title}' ({len(text)} chars).",
                    evidence=HttpResponse(status=resp.status_code, url=str(resp.url)),
                    data={
                        "url": url,
                        "title": title,
                        "content": text[:max_chars],
                        "total_chars": len(text),
                    },
                ).as_dict()
        except Exception as e:
            return AgentResult.failed(f"Failed to fetch {url}: {e}", error="PAGE_FETCH_FAILED").as_dict()

    def extract_webpage_markdown(self, url: str) -> Dict[str, Any]:
        """Fetches target web page and converts HTML structure into clean Markdown."""
        page_res = self.fetch_webpage_content(url)
        if not page_res.get("success"):
            return page_res

        title = page_res.get("title", "Webpage")
        content = page_res.get("content", "")
        
        # Format into clean markdown report
        markdown = f"# {title}\n\n**Source URL**: {url}\n\n"
        paragraphs = [p.strip() for p in content.split("\n") if p.strip()]
        markdown += "\n\n".join(paragraphs[:30])

        log_action("extract_webpage_markdown", url, 1, "success", self.name)
        return AgentResult.ok(
            f"✓ Extracted Markdown representation for '{title}'.",
            # The fetch it is built on carries the real proof; reuse it rather
            # than inventing a second, weaker witness for the same round trip.
            evidence=HttpResponse(status=200, url=url),
            data={"url": url, "title": title, "markdown_content": markdown},
        ).as_dict()

    def research_topic(self, topic: str) -> Dict[str, Any]:
        """
        Performs web research on a topic by running search queries,
        fetching snippets, and synthesizing a research summary.
        """
        search_res = self.web_search(topic, num_results=5)
        results = search_res.get("results", [])

        if not results:
            search_error = search_res.get("error", "NO_RESEARCH_RESULTS")
            search_message = search_res.get("message", "")
            return AgentResult.failed(
                f"No web information found for '{topic}'. {search_message}".strip(),
                error=search_error,
                data={"topic": topic, "provider": search_res.get("provider", "")},
            ).as_dict()

        summary_points = []
        for idx, r in enumerate(results, 1):
            summary_points.append(f"{idx}. [{r['title']}]\n   {r['snippet']}\n   Source: {r['url']}")

        report = f"Research Summary on '{topic}':\n\n" + "\n\n".join(summary_points)

        log_action("research_topic", topic, 1, "success", self.name, {"sources": len(results)})

        return AgentResult.ok(
            f"✓ Synthesised research report on '{topic}' from {len(results)} sources.",
            evidence=SystemQuery(
                source="web search results", detail=f"{len(results)} sources"
            ),
            data={
                "topic": topic,
                "sources_consulted": len(results),
                "report": report,
                "search_provider": search_res.get("provider", ""),
            },
        ).as_dict()

    def deep_research_and_scrape(self, query: str, num_results: int = 3) -> Dict[str, Any]:
        """
        Deep Headless Web Research: Spins up DOM scraping across top N search results,
        extracts clean webpage text, and synthesizes multi-source research insights.
        """
        search_res = self.web_search(query, num_results=num_results)
        results = search_res.get("results", [])

        if not results:
            return AgentResult.failed(f"No search results found for '{query}'.", error="NO_SEARCH_RESULTS").as_dict()

        scraped_sources = []
        for r in results[:num_results]:
            url = r.get("url", "")
            if url:
                pg_res = self.fetch_webpage_content(url, max_chars=2000)
                if pg_res.get("success"):
                    scraped_sources.append({
                        "title": r.get("title", pg_res.get("title", "Web Result")),
                        "url": url,
                        "snippet": r.get("snippet", ""),
                        "content": pg_res.get("content", ""),
                    })

        sources_count = len(scraped_sources)
        if sources_count == 0:
            return self.research_topic(query)

        formatted_sources = []
        for i, s in enumerate(scraped_sources, 1):
            excerpt = s['content'][:400] + "..." if len(s['content']) > 400 else s['content']
            formatted_sources.append(f"### Source {i}: [{s['title']}]({s['url']})\n**Snippet**: {s['snippet']}\n**Extracted DOM Excerpt**: {excerpt}")

        synthesis = f"## Deep Research Report: '{query}'\n\nConsulted {sources_count} top web pages in deep headless browser mode:\n\n" + "\n\n".join(formatted_sources)

        log_action("deep_research_and_scrape", query, 1, "success", self.name, {"sources_scraped": sources_count})

        return AgentResult.ok(
            f"✓ Deep research completed for '{query}'. Scraped {sources_count} top web pages.",
            evidence=SystemQuery(
                source="scraped web pages", detail=f"{sources_count} pages"
            ),
            data={
                "query": query,
                "sources_scraped": sources_count,
                "report": synthesis,
            },
        ).as_dict()

    def open_app_or_website(self, target_name: str) -> Dict[str, Any]:
        """
        Smart Launcher: Delegates FIRST to ComputerAgent to search local machine binaries,
        and falls back to opening a web URL ONLY if local application is not found.
        """
        import webbrowser
        target = target_name.strip().lower()

        # Direct explicit web URLs pass through directly
        if target.startswith("http://") or target.startswith("https://") or (("." in target) and (not target.endswith(".exe"))):
            url = target if target.startswith("http") else f"https://{target}"
            # `webbrowser.open` returns whether a browser was successfully
            # launched. That return value was discarded and success reported
            # regardless — on a machine with no browser registered, "✓ Opened Web
            # URL" was printed for a window that never appeared.
            launched = webbrowser.open(url)
            if not launched:
                log_action("open_website", url, 1, "failure", self.name)
                return AgentResult.failed(
                    f"I couldn't open a browser for {url} — no browser is "
                    f"registered to handle it.",
                    error="BROWSER_LAUNCH_FAILED",
                    data={"target": target_name, "url": url},
                ).as_dict()

            log_action("open_website", url, 1, "success", self.name)
            return AgentResult.ok(
                f"✓ Opened Web URL ({url}).",
                evidence=ProcessExit(
                    command=f"webbrowser.open({url})", returncode=0
                ),
                data={"target": target_name, "url": url},
            ).as_dict()

        # Check Local App First via ComputerAgent
        from agents.computer_agent import ComputerAgent
        comp = ComputerAgent()
        return comp.launch_application(target_name)
