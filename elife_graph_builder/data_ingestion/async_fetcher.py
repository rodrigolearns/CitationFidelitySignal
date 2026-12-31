"""Async fetcher for high-performance article downloads."""

import asyncio
import aiohttp
import ssl
import certifi
from pathlib import Path
from typing import List, Optional, Dict
import xml.etree.ElementTree as ET
import logging
from tqdm import tqdm
import time
import random

logger = logging.getLogger(__name__)


class RateLimitError(Exception):
    """Raised when rate limited by server."""
    pass


class AsyncELifeFetcher:
    """
    High-performance async fetcher for eLife articles.
    
    Uses aiohttp with controlled concurrency to download
    many articles simultaneously without overwhelming servers.
    """
    
    ELIFE_API_URL = "https://api.elifesciences.org/articles"
    GITHUB_RAW_URL = "https://raw.githubusercontent.com/elifesciences/elife-article-xml/master/articles"
    
    def __init__(self, output_dir: Path, max_concurrent: int = 5):
        """
        Initialize async fetcher.
        
        Args:
            output_dir: Directory to save downloaded files
            max_concurrent: Maximum concurrent downloads (default: 5)
        """
        self.output_dir = Path(output_dir)
        self.output_dir.mkdir(parents=True, exist_ok=True)
        self.max_concurrent = max_concurrent
        self.semaphore = asyncio.Semaphore(max_concurrent)
        self.stats = {
            'downloaded': 0,
            'cached': 0,
            'failed': 0,
            'rate_limited': 0,
            'start_time': None
        }
        self.backoff_delay = 1.0  # Start with 1 second
        self.max_backoff = 300.0  # Max 5 minutes
        
        # Headers to identify ourselves
        self.headers = {
            'User-Agent': 'eLife Citation Research Tool/1.0 (Academic Research)',
            'Accept': 'application/vnd.elife.article-list+json;version=1'
        }
        
        # Separate headers for XML downloads
        self.xml_headers = {
            'User-Agent': 'eLife Citation Research Tool/1.0 (Academic Research)'
        }
    
    async def get_recent_articles_async(
        self, 
        session: aiohttp.ClientSession,
        count: int = 100,
        page: int = 1,
        start_date: Optional[str] = None,
        exclude: set[str] | None = None
    ) -> List[Dict]:
        """
        Fetch article metadata from eLife API (newest first).
        
        Args:
            session: aiohttp session
            count: Number of articles to fetch
            page: Starting page number
            start_date: Resume from this date (ISO format)
        
        Returns:
            List of article metadata, ordered by publication date DESC
        """
        articles = []
        # A fixed page size keeps checkpoints valid across batch sizes.
        per_page = 100
        
        while len(articles) < count:
            try:
                async with session.get(
                    self.ELIFE_API_URL,
                    params={
                        'per-page': per_page, 
                        'page': page, 
                        'order': 'desc'  # Most recent first
                    },
                    headers=self.headers,
                    timeout=aiohttp.ClientTimeout(total=30)
                ) as response:
                    response.raise_for_status()
                    
                    data = await response.json()
                    items = data.get('items', [])
                    
                    if not items:
                        break
                    
                    # Filter research articles
                    self.last_api_page = page
                    items = [
                        a for a in items if a.get('type') == 'research-article'
                        and a.get('id') and (not exclude or a['id'] not in exclude)
                    ]
                    articles.extend(items)
                    
                    if len(articles) >= count:
                        break
                    
                    page += 1
                    await asyncio.sleep(1.0)  # Be respectful: 1 second between pages
                    
            except Exception as e:
                logger.error(f"Failed to fetch from API: {e}")
                raise
        
        return articles[:count]
    
    async def get_latest_version_async(
        self,
        session: aiohttp.ClientSession,
        article_id: str
    ) -> int:
        """
        Query eLife API to get the latest version number for an article.
        
        Args:
            session: aiohttp session
            article_id: eLife article ID
            
        Returns:
            Version number or 1 if API call fails
        """
        try:
            api_url = f"{self.ELIFE_API_URL}/{article_id}"
            async with session.get(api_url, timeout=aiohttp.ClientTimeout(total=10)) as response:
                if response.status == 200:
                    data = await response.json()
                    version = data.get('version', 1)
                    logger.debug(f"Article {article_id}: latest version is v{version}")
                    return version
                else:
                    logger.warning(f"Failed to query API for {article_id}: HTTP {response.status}, defaulting to v1")
                    return 1
        except Exception as e:
            logger.warning(f"Failed to query API for {article_id}: {e}, defaulting to v1")
            return 1
    
    def check_xml_body_content(self, xml_path: Path) -> bool:
        """
        Check if XML file contains a <body> element (not just metadata).
        
        Args:
            xml_path: Path to XML file
            
        Returns:
            True if body element exists, False otherwise
        """
        try:
            tree = ET.parse(xml_path)
            root = tree.getroot()
            body = root.find('.//body')
            return body is not None and len(body) > 0
        except Exception as e:
            logger.warning(f"Failed to parse {xml_path.name}: {e}")
            return False
    
    async def download_article_xml_async(
        self,
        session: aiohttp.ClientSession,
        article_id: str,
        version: int = 1,
        progress_bar: Optional[tqdm] = None
    ) -> Optional[Path]:
        """
        Download a single article XML asynchronously with version detection and validation.
        
        Tries to:
        1. Detect latest version from API
        2. Download from GitHub
        3. Validate body content exists
        4. Try alternate versions if needed (v1, v2, v3)
        
        Args:
            session: aiohttp session
            article_id: eLife article ID
            version: Fallback article version if the latest is unavailable
            progress_bar: Optional tqdm progress bar
        
        Returns:
            Path to downloaded file or None if failed
        """
        async with self.semaphore:
            try:
                if not article_id or not article_id.isascii() or not article_id.isdigit():
                    raise ValueError("Invalid eLife article ID")
                latest = await self.get_latest_version_async(session, article_id)
                versions = list(dict.fromkeys([latest, version, 3, 2, 1]))
                for candidate in versions:
                    path = self.output_dir / f"elife-{article_id}-v{candidate}.xml"
                    if path.exists() and self.check_xml_body_content(path):
                        self.stats["cached"] += 1
                        return path

                for candidate in versions:
                    path = self.output_dir / f"elife-{article_id}-v{candidate}.xml"
                    try:
                        async with session.get(
                            f"{self.GITHUB_RAW_URL}/{path.name}",
                            headers=self.xml_headers,
                            timeout=aiohttp.ClientTimeout(total=30),
                        ) as response:
                            if response.status in (403, 429):
                                self.stats["rate_limited"] += 1
                                self.backoff_delay = min(self.backoff_delay * 2, self.max_backoff)
                                pause = self.backoff_delay * random.uniform(1, 1.1)
                                logger.warning("Rate limited. Waiting %.1fs", pause)
                                await asyncio.sleep(pause)
                                break
                            if response.status != 200:
                                continue
                            content = await response.read()
                        # Skip metadata-only versions. Never cache an error response.
                        body = ET.fromstring(content).find(".//body")
                        if body is None or not len(body):
                            continue
                        path.write_bytes(content)
                        self.stats["downloaded"] += 1
                        self.backoff_delay = 1.0
                        await asyncio.sleep(0.5)
                        return path
                    except (aiohttp.ClientError, asyncio.TimeoutError, ET.ParseError) as exc:
                        logger.warning("Could not retrieve %s: %s", path.name, exc)
                self.stats["failed"] += 1
                logger.warning("No full XML available for %s", article_id)
                return None
            finally:
                if progress_bar is not None:
                    progress_bar.update(1)

    async def download_batch_async(
        self,
        articles: List[Dict],
        show_progress: bool = True
    ) -> List[Path]:
        """
        Download multiple articles concurrently.
        
        Args:
            articles: List of article metadata dicts
            show_progress: Show progress bar
        
        Returns:
            List of paths to successfully downloaded files
        """
        # Each synchronous batch starts a fresh event loop.
        self.semaphore = asyncio.Semaphore(self.max_concurrent)
        self.stats['start_time'] = time.time()
        
        # Create SSL context with certifi certificates
        ssl_context = ssl.create_default_context(cafile=certifi.where())
        
        # Create custom connector with connection pooling
        connector = aiohttp.TCPConnector(
            limit=self.max_concurrent,
            limit_per_host=self.max_concurrent,
            ttl_dns_cache=300,
            ssl=ssl_context
        )
        
        async with aiohttp.ClientSession(
            connector=connector,
            headers={'User-Agent': 'eLife-Citation-Graph-Builder/0.1'}
        ) as session:
            
            # Create progress bar
            progress_bar = None
            if show_progress:
                progress_bar = tqdm(
                    total=len(articles),
                    desc="Downloading",
                    unit="articles"
                )
            
            # Create download tasks
            tasks = [
                self.download_article_xml_async(
                    session,
                    article.get('id'),
                    article.get('version', 1),
                    progress_bar
                )
                for article in articles
            ]
            
            # Execute all downloads concurrently
            results = await asyncio.gather(*tasks)
            
            if progress_bar:
                progress_bar.close()
        
        # Filter out unavailable articles
        downloaded_paths = [
            r for r in results 
            if r is not None and isinstance(r, Path)
        ]
        
        elapsed = time.time() - self.stats['start_time']
        rate = len(articles) / elapsed if elapsed > 0 else 0
        
        logger.info(
            f"\n✅ Download complete: {len(downloaded_paths)}/{len(articles)} articles"
        )
        logger.info(f"   Downloaded: {self.stats['downloaded']}")
        logger.info(f"   Cached: {self.stats['cached']}")
        logger.info(f"   Failed: {self.stats['failed']}")
        logger.info(f"   Time: {elapsed:.1f}s")
        logger.info(f"   Rate: {rate:.1f} articles/sec")
        
        return downloaded_paths
    
    def get_latest_version(self, article_id: str) -> int:
        """
        Query eLife API to get the latest version number for an article (synchronous).
        
        Args:
            article_id: eLife article ID
            
        Returns:
            Version number or 1 if API call fails
        """
        import requests
        
        try:
            api_url = f"{self.ELIFE_API_URL}/{article_id}"
            response = requests.get(api_url, timeout=10)
            
            if response.status_code == 200:
                data = response.json()
                version = data.get('version', 1)
                logger.debug(f"Article {article_id}: latest version is v{version}")
                return version
            else:
                logger.warning(f"API returned {response.status_code} for {article_id}, defaulting to v1")
                return 1
                
        except Exception as e:
            logger.warning(f"Failed to query API for {article_id}: {e}, defaulting to v1")
            return 1
    
    def download_article_xml(self, article_id: str, version: Optional[int] = None) -> Optional[Path]:
        """
        Download a single article XML (synchronous wrapper with version detection).
        
        Args:
            article_id: eLife article ID
            version: Article version (None = query API for latest)
            
        Returns:
            Path to downloaded file or None if failed
        """
        version = version or 1
        
        # Use async download in a sync wrapper
        async def _download():
            ssl_context = ssl.create_default_context(cafile=certifi.where())
            connector = aiohttp.TCPConnector(ssl=ssl_context)
            async with aiohttp.ClientSession(connector=connector) as session:
                return await self.download_article_xml_async(session, article_id, version)
        
        return asyncio.run(_download())
    
    def download_sample_articles(
        self,
        count: int = 50,
        page: int = 1,
        max_concurrent: int = None,
        exclude: set[str] | None = None,
    ) -> List[Path]:
        """
        Sync wrapper for async download.
        
        Args:
            count: Number of articles to download
            page: Starting API page
            max_concurrent: Override default concurrency
        
        Returns:
            List of paths to downloaded files
        """
        if max_concurrent:
            self.max_concurrent = max_concurrent
            self.semaphore = asyncio.Semaphore(max_concurrent)
        
        async def _download():
            # Create SSL context with certifi certificates
            ssl_context = ssl.create_default_context(cafile=certifi.where())
            
            # Create session with proper headers and SSL
            connector = aiohttp.TCPConnector(limit=self.max_concurrent, ssl=ssl_context)
            async with aiohttp.ClientSession(connector=connector, headers=self.headers) as session:
                # Get article list starting from page
                logger.info(f"Fetching {count} articles from eLife API (page {page})...")
                articles = await self.get_recent_articles_async(session, count, page=page, exclude=exclude)
                
                if not articles:
                    logger.error("No articles found")
                    return []
                
                logger.info(f"Found {len(articles)} articles, downloading XMLs...")
                
            # Download XMLs
            paths = await self.download_batch_async(articles[:count])
            if not paths:
                raise RuntimeError("No article XML downloaded. Check the eLife archive and retry.")
            return paths
        
        # Run async code
        return asyncio.run(_download())
