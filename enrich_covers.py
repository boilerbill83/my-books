#!/usr/bin/env python3
"""
Backfills missing or broken cover URLs for all candidate pool books and
to-read shelf books.

Strategy per book:
  1. If book already has a non-OL coverUrl → skip (already reliable).
  2. Try OpenLibrary using isbn13: HEAD the URL, accept if Content-Length > 1 KB.
  3. Fall back to Google Books API (uses GOOGLE_BOOKS_API_KEY if set).
  4. If found, write coverUrl into the source JSON file.

Run manually:   GOOGLE_BOOKS_API_KEY=... python3 enrich_covers.py
GitHub Action:  .github/workflows/enrich-covers.yml (weekly + manual trigger)
"""

import json, os, re, sys, time, urllib.request, urllib.parse
from pathlib import Path

DATA_DIR = Path('data')
API_KEY  = os.environ.get('GOOGLE_BOOKS_API_KEY', '')
MIN_COVER_BYTES = 1024   # OL returns a ~42-byte 1×1 GIF for missing covers

# ── Helpers ────────────────────────────────────────────────────────────────

def ol_cover_url(isbn13):
    return f'https://covers.openlibrary.org/b/isbn/{isbn13}-M.jpg'

def ol_has_cover(isbn13):
    """Return True if OpenLibrary has a real cover (>1 KB) for this isbn13."""
    url = ol_cover_url(isbn13)
    try:
        req = urllib.request.Request(url, method='HEAD',
                                     headers={'User-Agent': 'Mozilla/5.0'})
        with urllib.request.urlopen(req, timeout=8) as resp:
            length = int(resp.headers.get('Content-Length', 0))
            return length > MIN_COVER_BYTES
    except Exception:
        return False

def google_books_cover(title, author):
    """Return a Google Books cover URL for title+author, or None."""
    bare = re.sub(r'\s*[:({\[].*', '', title).strip()[:50]
    bare = re.sub(r'\s*\(.*?\)\s*$', '', bare).strip()
    auth = author.split(',')[0].strip()

    q   = f'intitle:{bare} inauthor:{auth}'
    url = (f'https://www.googleapis.com/books/v1/volumes'
           f'?q={urllib.parse.quote(q)}&maxResults=1&printType=books'
           + (f'&key={API_KEY}' if API_KEY else ''))

    try:
        req = urllib.request.Request(url, headers={'User-Agent': 'Mozilla/5.0'})
        with urllib.request.urlopen(req, timeout=10) as resp:
            data = json.load(resp)
    except Exception as e:
        print(f'    GB error: {e}')
        return None

    items = data.get('items', [])
    if not items:
        return None

    info      = items[0].get('volumeInfo', {})
    links     = info.get('imageLinks', {})
    thumb_url = links.get('thumbnail') or links.get('smallThumbnail')
    if not thumb_url:
        return None

    # Prefer HTTPS and larger zoom
    thumb_url = thumb_url.replace('http://', 'https://').replace('zoom=1', 'zoom=2')

    # Sanity check: at least one significant word from our title appears in result
    ret_title = info.get('title', '').lower()
    sig_words = [w for w in re.split(r'\W+', bare.lower()) if len(w) > 3]
    if sig_words and not any(w in ret_title for w in sig_words):
        return None

    return thumb_url

def gb_direct_url(isbn13):
    """
    Google Books direct thumbnail URL — works for many books not in the API,
    including some Amazon Publishing titles. Returns a URL string (not validated).
    The browser will get a generic placeholder if Google doesn't have it,
    but it's still better than nothing.
    """
    return (f'https://books.google.com/books/content'
            f'?vid=ISBN{isbn13}&printsec=frontcover&img=1&zoom=2&source=gbs_api')

def gb_direct_has_cover(isbn13):
    """Return True if the Google Books direct URL resolves to a real image (>1 KB)."""
    url = gb_direct_url(isbn13)
    try:
        req = urllib.request.Request(url, method='HEAD',
                                     headers={'User-Agent': 'Mozilla/5.0'})
        with urllib.request.urlopen(req, timeout=8) as resp:
            ct     = resp.headers.get('Content-Type', '')
            length = int(resp.headers.get('Content-Length', 0))
            return 'image' in ct and length > MIN_COVER_BYTES
    except Exception:
        return False

def best_cover_url(book):
    """
    Return the best available cover URL for book, or None if not found.
    Priority: OL → Google Books API → Google Books direct ISBN thumbnail.
    """
    isbn13 = book.get('isbn13', '')
    title  = book.get('title', '')
    author = book.get('author', '')

    if isbn13:
        if ol_has_cover(isbn13):
            return ol_cover_url(isbn13)
        print(f'    OL miss for {isbn13}, trying Google Books API…')
        time.sleep(0.3)

    # Google Books search API
    url = google_books_cover(title, author)
    time.sleep(0.6)
    if url:
        return url

    # Last resort: Google Books direct ISBN thumbnail (no search needed)
    if isbn13:
        print(f'    API miss, trying GB direct thumbnail…')
        if gb_direct_has_cover(isbn13):
            return gb_direct_url(isbn13)
        time.sleep(0.3)

    return None

# ── File enrichment ────────────────────────────────────────────────────────

def enrich_file(path, books_key):
    with open(path) as f:
        data = json.load(f)

    books   = data.get(books_key, [])
    changed = False
    added   = 0

    for book in books:
        # Originally to-read-only; extended to cover read-shelf books too
        # (Dec 2026) -- a read book missing a reliable coverUrl has no
        # source of a cover at all besides the live site's own client-side
        # fallback, which depends on an unauthenticated Google Books API
        # call that now hard-fails (confirmed: 0-queries/day quota on an
        # unauthenticated request, not a transient rate limit). Same
        # reasoning Session 15 already used to drop enrich_isbn.py's
        # identical to-read-only restriction: not scoring-critical, but
        # real incompleteness regardless of shelf.
        if books_key == 'books' and book.get('shelf') not in ('to-read', 'read'):
            continue

        # Skip if already has a reliable (non-OL) coverUrl
        existing = book.get('coverUrl', '') or ''
        if existing and 'openlibrary.org' not in existing:
            continue

        title  = book.get('title', '')
        author = book.get('author', '')
        isbn13 = book.get('isbn13', '')
        if not title or not author:
            continue

        print(f'  {path.name}: {title[:50]}…')
        url = best_cover_url(book)

        if url:
            book['coverUrl'] = url
            print(f'    → {url[:70]}')
            changed = True
            added  += 1
            # Save after every real find rather than once at the end of the
            # whole file's loop. The newly-expanded read-shelf scope makes a
            # single goodreadsData.json pass hundreds of books long (up to
            # 3 real network calls each); a run that hits the workflow's
            # 45-minute timeout partway through used to lose every book
            # found so far, not just the one in flight. json.dump(indent=2)
            # confirmed round-trips byte-identical against this file's real
            # on-disk format (checked before this change), so writing it
            # repeatedly is safe, not just a one-off convenience.
            with open(path, 'w') as f:
                json.dump(data, f, indent=2)
                f.write('\n')
        else:
            print(f'    → not found')

    if changed:
        with open(path, 'w') as f:
            json.dump(data, f, indent=2)
            f.write('\n')
        print(f'  Saved {path.name}')

    return added

# ── Main ───────────────────────────────────────────────────────────────────

def main():
    if not API_KEY:
        print('WARNING: GOOGLE_BOOKS_API_KEY not set — Google Books fallback will be rate-limited')

    total = 0

    print('=== Enriching candidate pools ===')
    for path in sorted(DATA_DIR.glob('candidatePool*.json')):
        total += enrich_file(path, 'candidates')

    print('\n=== Enriching goodreads to-read shelf ===')
    total += enrich_file(DATA_DIR / 'goodreadsData.json', 'books')

    print(f'\n✅  Done. {total} cover URLs added/updated.')

if __name__ == '__main__':
    main()
