
import { scoreBooks }  from './engine.js';
import { rankBBRE, inferTones } from './bbreEngine.js';

const state = {
  goodreads:        null,
  feedback:         null,
  history:          null,
  candidates:       null,
  currentlyReading: [],
  currentlyReadingFacts: null,
  ranking:          null,
  pending:          null,
  page:             0,
  viewMode:         'cards',
  activeThemes:     new Set(),
  activeTones:      new Set()
};

// DOM refs
const statusDot           = document.getElementById('statusDot');
const statusText          = document.getElementById('statusText');
const dataFreshnessNote   = document.getElementById('dataFreshnessNote');
const analyticsTiles      = document.getElementById('analyticsTiles');
const ratingDonut         = document.getElementById('ratingDonut');
const insightsList        = document.getElementById('insightsList');
const onThisDay           = document.getElementById('onThisDay');
const bookshelfBar        = document.getElementById('bookshelfBar');
const recommendationsGrid = document.getElementById('recommendationsGrid');
const refreshButton       = document.getElementById('refreshButton');
const dismissDialog            = document.getElementById('dismissDialog');
const dismissBookLabel         = document.getElementById('dismissBookLabel');
const dismissForm              = document.getElementById('dismissForm');
const dismissedToggle          = document.getElementById('dismissedToggle');
const dismissedPanel           = document.getElementById('dismissedPanel');
const dismissedCount           = document.getElementById('dismissedCount');
const dismissedList            = document.getElementById('dismissedList');
const currentlyReadingGrid     = document.getElementById('currentlyReadingGrid');
const myNextReadSection        = document.getElementById('myNextReadSection');
const myNextReadGrid           = document.getElementById('myNextReadGrid');
const filterToRead             = document.getElementById('filterToRead');
const filterOnlineFinds        = document.getElementById('filterOnlineFinds');
const filterFiction            = document.getElementById('filterFiction');
const filterNonfiction         = document.getElementById('filterNonfiction');
const filterTop10              = document.getElementById('filterTop10');
const filterHideLibraryUnavailable = document.getElementById('filterHideLibraryUnavailable');
const poolCountEl              = document.getElementById('poolCount');
const themeFilterBar           = document.getElementById('themeFilterBar');
const toneFilterBar            = document.getElementById('toneFilterBar');
const viewToggle               = document.getElementById('viewToggle');

const THEME_MACROS = [
  { label: 'Legal',      keys: ['legal', 'courtroom', 'attorney', 'lawyer'] },
  { label: 'Thriller',   keys: ['thriller', 'suspense'] },
  { label: 'Mystery',    keys: ['mystery', 'detective', 'whodunit', 'cold case'] },
  { label: 'Sci-Fi',     keys: ['speculative', 'sci-fi', 'dystopia', 'time travel', 'time-slip'] },
  { label: 'Historical', keys: ['historical', 'wwii', 'history', 'multigenerational', 'antebellum'] },
  { label: 'True Crime', keys: ['true crime', 'serial killer', 'investigative journalism'] },
  { label: 'Finance',    keys: ['finance', 'wall street', 'crypto', 'hedge', 'investing', 'junk bond', 'lbo'] },
  { label: 'Survival',   keys: ['survival', 'expedition', 'adventure'] },
  { label: 'Funny',      keys: ['funny', 'humor', 'comedy'] },
];

function bookMatchesMacro(book, macro) {
  const themes = (book.themes || []).map(t => String(t).toLowerCase());
  return macro.keys.some(k => themes.some(t => t.includes(k)));
}

function renderThemeChips(books) {
  if (!themeFilterBar) return;
  const available = THEME_MACROS.filter(m => books.some(b => bookMatchesMacro(b, m)));
  if (!available.length) { themeFilterBar.innerHTML = ''; return; }

  const hasActive = state.activeThemes.size > 0;
  const clearBtn  = hasActive
    ? `<button class="theme-clear-btn" id="themeClearBtn">Clear</button>` : '';

  themeFilterBar.innerHTML =
    `<span class="theme-filter-label">Genre</span>` +
    available.map(m => {
      const active = state.activeThemes.has(m.label) ? ' active' : '';
      return `<button class="theme-filter-chip${active}" data-label="${esc(m.label)}">${esc(m.label)}</button>`;
    }).join('') +
    clearBtn;

  themeFilterBar.querySelectorAll('.theme-filter-chip').forEach(btn => {
    btn.addEventListener('click', () => {
      const label = btn.dataset.label;
      if (state.activeThemes.has(label)) state.activeThemes.delete(label);
      else                               state.activeThemes.add(label);
      state.page = 0;
      recompute();
    });
  });

  document.getElementById('themeClearBtn')?.addEventListener('click', () => {
    state.activeThemes.clear();
    state.page = 0;
    recompute();
  });
}

// Ordered list of tones to potentially show in the filter — only those
// present in the current pool are actually rendered. Canonical 24-tone
// vocabulary (Session 16) — see CLAUDE.md's "Canonical Tone Vocabulary".
const TONE_FILTER_ORDER = [
  'propulsive', 'compulsive', 'slow-burn', 'twisty', 'procedural', 'nonlinear', 'ensemble',
  'dark', 'bleak', 'tense', 'heartwarming', 'poignant', 'inspiring',
  'funny', 'satirical', 'conversational',
  'atmospheric', 'lyrical', 'gritty', 'character-driven',
  'revelatory', 'dense', 'thoughtful', 'investigative',
];

function renderToneChips(books) {
  if (!toneFilterBar) return;
  const available = TONE_FILTER_ORDER.filter(tone =>
    books.some(b => inferTones(b).includes(tone))
  );
  if (!available.length) { toneFilterBar.innerHTML = ''; return; }

  const hasActive = state.activeTones.size > 0;
  const clearBtn  = hasActive
    ? `<button class="tone-clear-btn" id="toneClearBtn">Clear</button>` : '';

  toneFilterBar.innerHTML =
    `<span class="tone-filter-label">Style</span>` +
    available.map(tone => {
      const active = state.activeTones.has(tone) ? ' active' : '';
      const label  = tone.charAt(0).toUpperCase() + tone.slice(1);
      return `<button class="tone-filter-chip${active}" data-tone="${esc(tone)}">${esc(label)}</button>`;
    }).join('') +
    clearBtn;

  toneFilterBar.querySelectorAll('.tone-filter-chip').forEach(btn => {
    btn.addEventListener('click', () => {
      const tone = btn.dataset.tone;
      if (state.activeTones.has(tone)) state.activeTones.delete(tone);
      else                             state.activeTones.add(tone);
      state.page = 0;
      recompute();
    });
  });

  document.getElementById('toneClearBtn')?.addEventListener('click', () => {
    state.activeTones.clear();
    state.page = 0;
    recompute();
  });
}

// ── Utilities ──────────────────────────────────────────────────────────────

function setStatus(msg, mode = 'offline') {
  statusText.textContent = msg;
  statusDot.className    = `status-dot ${mode}`;
}

function esc(s) {
  return String(s || '')
    .replace(/&/g, '&amp;').replace(/</g, '&lt;')
    .replace(/>/g, '&gt;').replace(/"/g, '&quot;');
}

function hashColor(str) {
  const palette = [
    '#5c3317','#1a3a5c','#2c5f2e','#4a1c40',
    '#1c4a3e','#3d1a1a','#2d3561','#4a3728',
    '#1e3a5f','#3c2415','#3b2314','#1f3d3c',
    '#4a2040','#163d2f','#2a1f4f','#3d2f1a'
  ];
  let h = 0;
  for (let i = 0; i < str.length; i++) h = (h * 31 + str.charCodeAt(i)) & 0x7fffffff;
  return palette[h % palette.length];
}

function starsHtml(rating, max = 5) {
  const n = Math.round(Number(rating) || 0);
  if (!n) return '';
  return `<span class="stars-gold">${'★'.repeat(Math.min(n, max))}${'☆'.repeat(Math.max(0, max - n))}</span>`;
}

function makePlaceholder(title, author, color) {
  return `<div class="cover-placeholder" style="background:${color}">
    <span class="cover-icon">📖</span>
    <span class="cover-title">${esc(title)}</span>
    <span class="cover-author">${esc(author)}</span>
  </div>`;
}

function coverHtml(book) {
  const color = hashColor(book.bookKey || book.title);
  const isbn  = book.isbn13 || book.isbn;
  const olUrl = isbn ? `https://covers.openlibrary.org/b/isbn/${isbn}-M.jpg` : null;
  // If coverUrl is an OL URL but we also have isbn13, prefer isbn13 (more reliable edition match).
  // Otherwise use coverUrl as-is, then fall back to isbn-based OL, then async Google Books.
  const isOLCoverUrl = (book.coverUrl || '').includes('covers.openlibrary.org');
  const staticUrl = (isOLCoverUrl && book.isbn13)
    ? `https://covers.openlibrary.org/b/isbn/${book.isbn13}-M.jpg`
    : book.coverUrl || olUrl;

  if (staticUrl) {
    // Offer a same-page OL-by-ISBN retry as a *second* static fallback,
    // tried before the async Google Books search -- it needs no API key
    // and sits on a different host, so a book whose stored coverUrl has
    // simply gone dead (common for Google Books-hosted images) isn't
    // funneled straight into Google's shared, keyless, easily-rate-limited
    // volumes-search endpoint on every single cache miss. Skipped when the
    // static URL we're about to try already IS that same OL URL, so a
    // dead OL cover doesn't retry itself before reaching Google.
    const olRetry = (isbn && staticUrl !== olUrl) ? olUrl : '';
    return `<div class="book-cover" style="background:${color}">
      <img src="${esc(staticUrl)}" alt="${esc(book.title)} cover"
           data-title="${esc(book.title)}" data-author="${esc(book.author)}"
           data-color="${color}" data-ol-retry="${esc(olRetry)}" class="cover-img" loading="lazy" />
    </div>`;
  }
  // No static cover — render placeholder and tag for async lookup
  return `<div class="book-cover" data-lookup="1"
       data-bookkey="${esc(book.bookKey || book.title)}"
       data-title="${esc(book.title)}" data-author="${esc(book.author)}"
       data-color="${esc(color)}">
    ${makePlaceholder(book.title, book.author, color)}
  </div>`;
}

function attachCoverFallbacks() {
  document.querySelectorAll('img.cover-img').forEach(img => {
    const tryGoogleFallback = async () => {
      const { title, author, color } = img.dataset;
      const wrap = img.parentElement;
      if (!wrap?.isConnected) return;
      const url = await fetchGoogleBooksCover(`${title}|||${author}`, cleanTitle(title), author);
      if (!wrap.isConnected) return;
      if (url) {
        wrap.innerHTML = `<img src="${esc(url)}" alt="${esc(title)} cover"
          data-title="${esc(title)}" data-author="${esc(author)}"
          data-color="${esc(color)}" class="cover-img" loading="lazy" />`;
        const newImg = wrap.querySelector('img');
        if (newImg) {
          newImg.addEventListener('load', () => {
            if (newImg.naturalWidth <= 1) wrap.innerHTML = makePlaceholder(title, author, color);
          });
          newImg.addEventListener('error', () => {
            wrap.innerHTML = makePlaceholder(title, author, color);
          });
        }
      } else {
        wrap.innerHTML = makePlaceholder(title, author, color);
      }
    };

    // Preloads the OL-by-ISBN retry off-DOM so a dead/blank response never
    // flashes into view -- swaps it in on a real load, otherwise moves on
    // to the Google Books search exactly as if OL had never been tried.
    const tryOlRetry = () => {
      const { title, author, color, olRetry } = img.dataset;
      const wrap = img.parentElement;
      if (!wrap?.isConnected) return;
      const probe = new Image();
      probe.addEventListener('load', () => {
        if (!wrap.isConnected) return;
        if (probe.naturalWidth <= 1 || probe.naturalHeight <= 1) { tryGoogleFallback(); return; }
        wrap.innerHTML = `<img src="${esc(olRetry)}" alt="${esc(title)} cover"
          data-title="${esc(title)}" data-author="${esc(author)}"
          data-color="${esc(color)}" class="cover-img" loading="lazy" />`;
      });
      probe.addEventListener('error', () => { if (wrap.isConnected) tryGoogleFallback(); });
      probe.src = olRetry;
    };

    const handleFailure = () => {
      if (img.dataset.olRetry) tryOlRetry();
      else tryGoogleFallback();
    };

    img.addEventListener('load', () => {
      if (img.naturalWidth <= 1 || img.naturalHeight <= 1) handleFailure();
    });
    img.addEventListener('error', handleFailure);
  });
}

// ── Google Books cover lookup (async fallback for books without ISBN) ──────

const coverCache = new Map();

async function fetchGoogleBooksCover(bookKey, title, author) {
  if (coverCache.has(bookKey)) return coverCache.get(bookKey);
  try {
    const q = encodeURIComponent(`intitle:${title} inauthor:${author}`);
    const res = await fetch(
      `https://www.googleapis.com/books/v1/volumes?q=${q}&maxResults=1&printType=books`,
      { signal: AbortSignal.timeout(6000) }
    );
    if (!res.ok) throw new Error(res.statusText);
    const data = await res.json();
    let url = data.items?.[0]?.volumeInfo?.imageLinks?.thumbnail ?? null;
    if (url) url = url.replace('http://', 'https://').replace('zoom=1', 'zoom=2');
    coverCache.set(bookKey, url);
    return url;
  } catch {
    coverCache.set(bookKey, null);
    return null;
  }
}

async function enhanceCovers() {
  const wraps = Array.from(document.querySelectorAll('.book-cover[data-lookup]'));
  await Promise.all(wraps.map(async wrap => {
    const { bookkey, title, author, color } = wrap.dataset;
    const url = await fetchGoogleBooksCover(bookkey, title, author);
    if (!url || !wrap.isConnected) return;
    wrap.innerHTML = `<img src="${esc(url)}" alt="${esc(title)} cover"
      data-title="${esc(title)}" data-author="${esc(author)}"
      data-color="${esc(color)}" class="cover-img" loading="lazy" />`;
    const img = wrap.querySelector('img');
    if (img) {
      img.addEventListener('load', () => {
        if (img.naturalWidth <= 1) wrap.innerHTML = makePlaceholder(title, author, color);
      });
      img.addEventListener('error', () => {
        wrap.innerHTML = makePlaceholder(title, author, color);
      });
    }
  }));
}

// ── Currently Reading ──────────────────────────────────────────────────────

const GOODREADS_RSS = 'https://www.goodreads.com/review/list_rss/37243238?shelf=currently-reading';

function parseGoodreadsRSS(xmlText) {
  const doc   = new DOMParser().parseFromString(xmlText, 'application/xml');
  const items = Array.from(doc.getElementsByTagName('item'));
  return items.map(item => {
    const text    = tag => item.getElementsByTagName(tag)[0]?.textContent?.trim() || '';
    const rawTitle = text('title');
    const author   = text('author_name');
    const title    = rawTitle.replace(/ by .+$/, '').trim() || rawTitle;
    const coverUrl = text('book_large_image_url');
    const isbn     = text('isbn');
    const avgRating = text('average_rating');
    const yearRaw  = text('book_published');
    const bookEl   = item.getElementsByTagName('book')[0];
    const pagesRaw = bookEl ? bookEl.getElementsByTagName('num_pages')[0]?.textContent?.trim() : '';
    return {
      title,
      author,
      coverUrl:   coverUrl || null,
      isbn:       isbn || null,
      avgRating:  avgRating ? Number(avgRating) : null,
      year:       yearRaw ? parseInt(yearRaw) : null,
      pages:      pagesRaw ? parseInt(pagesRaw) : null,
      shelf:      'currently-reading'
    };
  }).filter(b => b.title && b.author);
}

async function fetchCurrentlyReading() {
  // rss2json parses Goodreads RSS server-side and returns JSON — no domain registration needed
  try {
    const url  = `https://api.rss2json.com/v1/api.json?rss_url=${encodeURIComponent(GOODREADS_RSS)}`;
    const resp = await fetch(url, { signal: AbortSignal.timeout(8000) });
    if (!resp.ok) throw new Error(resp.statusText);
    const data = await resp.json();
    if (data.status !== 'ok' || !data.items?.length) throw new Error('empty');
    const books = data.items.map(item => {
      const rawTitle = item.title || '';
      const title    = rawTitle.replace(/ by .+$/, '').trim() || rawTitle;
      return {
        title,
        author:    item.author || '',
        coverUrl:  item.thumbnail || null,
        isbn:      null,
        avgRating: null,
        year:      null,
        pages:     null,
        shelf:     'currently-reading'
      };
    }).filter(b => b.title && b.author);
    if (books.length) return books;
  } catch (_) { /* fall through */ }
  // Fallback: allorigins (worked previously, may require domain registration now)
  try {
    const proxy = `https://api.allorigins.win/get?url=${encodeURIComponent(GOODREADS_RSS)}`;
    const resp  = await fetch(proxy, { signal: AbortSignal.timeout(8000) });
    if (!resp.ok) throw new Error(resp.statusText);
    const data  = await resp.json();
    const books = parseGoodreadsRSS(data.contents || '');
    if (books.length) return books;
  } catch (_) { /* fall through */ }
  return (state.goodreads.books || []).filter(b => b.shelf === 'currently-reading');
}

const SLACKER_LINES = [
  { headline: "You Absolute Slacker.",   sub: "Nothing on the nightstand? The to-read pile isn't going to read itself." },
  { headline: "Reading Drought Alert.",  sub: "It's been a minute since you cracked a book. Just saying." },
  { headline: "The Bookshelf Is Judging You.", sub: "Every unread spine on that shelf is staring at you right now." },
  { headline: "Plot Twist: You Stopped Reading.", sub: "Even a bad book beats zero books. Pick something." },
  { headline: "Currently Reading: Nothing.", sub: "Bold strategy. Not a good one, but bold." },
];

function normTitleAuthor(title, author) {
  const n = s => String(s || '').toLowerCase().replace(/\s*\([^)]*\)/g, '').replace(/[^a-z0-9]+/g, ' ').trim();
  return `${n(title)}|${n(author)}`;
}

function funFactsHtml(book) {
  const f = state.currentlyReadingFacts;
  if (!f || !f.title || !Array.isArray(f.facts) || !f.facts.length) return '';
  if (normTitleAuthor(f.title, f.author) !== normTitleAuthor(book.title, book.author)) return '';
  const items = f.facts.map(fact => {
    const text   = typeof fact === 'string' ? fact : fact.text;
    const source = typeof fact === 'object' ? fact.source : null;
    if (!text) return '';
    return `<li>${esc(text)}${source ? ` <a href="${esc(source)}" target="_blank" rel="noreferrer" class="cr-fact-source">source</a>` : ''}</li>`;
  }).join('');
  if (!items) return '';
  return `
    <div class="cr-facts">
      <div class="cr-facts-heading">🔎 Fun Facts</div>
      <ul class="cr-facts-list">${items}</ul>
    </div>`;
}

function renderSlackerPlaceholder() {
  const pick = SLACKER_LINES[Math.floor(Math.random() * SLACKER_LINES.length)];
  currentlyReadingGrid.innerHTML = `
    <div class="cr-card cr-slacker card">
      <div class="cr-slacker-emoji" aria-hidden="true">🛋️😴📚</div>
      <div class="cr-info">
        <div class="cr-eyebrow">Currently Reading</div>
        <div class="cr-title">${esc(pick.headline)}</div>
        <p class="cr-reason">${esc(pick.sub)}</p>
      </div>
    </div>`;
}

function renderCurrentlyReading(books) {
  if (!currentlyReadingGrid) return;
  if (!books.length) { renderSlackerPlaceholder(); return; }
  const scored = scoreBooks(books, state.goodreads, state.feedback, state.history);

  currentlyReadingGrid.innerHTML = scored.map(book => {
    const color    = hashColor(book.bookKey || book.title);
    const coverSrc = book.coverUrl
      || ((book.isbn13 || book.isbn) ? `https://covers.openlibrary.org/b/isbn/${book.isbn13 || book.isbn}-M.jpg` : '');
    const coverEl  = coverSrc
      ? `<img src="${esc(coverSrc)}" alt="${esc(book.title)} cover" class="cr-cover-img" loading="lazy"
             onerror="this.style.display='none';this.parentElement.querySelector('.cr-cover-fallback').style.display=''" />`
      : '';

    const meta = [];
    if (book.year)  meta.push(`📅 ${book.year}`);
    if (book.pages) meta.push(`📄 ${book.pages} pp`);
    if (Number(book.avgRating) > 0) meta.push(`⭐ ${Number(book.avgRating).toFixed(1)}`);

    return `
      <div class="cr-card card">
        <div class="cr-cover-wrap" style="background:${color}">${coverEl}<span class="cr-cover-fallback" style="font-size:1.8rem${coverEl ? ';display:none' : ''}">📖</span></div>
        <div class="cr-info">
          <div class="cr-eyebrow">Currently Reading</div>
          <div class="cr-title">${esc(book.title)}</div>
          <div class="cr-author">by ${esc(book.author)}</div>
          ${meta.length ? `<div class="cr-meta">${meta.join(' &nbsp;·&nbsp; ')}</div>` : ''}
          <div class="cr-scores">
            <span class="score-pill" title="BBRE score: Bayesian taste model + citation network + diversity re-ranking">BBRE ${book.matchScore}</span>
          </div>
          <p class="cr-reason">${book.reason}</p>
          ${breakdownHtml(book.breakdown, book.matchScore)}
          ${funFactsHtml(book)}
        </div>
      </div>`;
  }).join('');
}

// "My Next Read" — 4 books Bill has already decided on (to-read + top10)
// that his library can actually get him (not on the library-unavailable
// shelf). Independent of the recommendation filter checkboxes above —
// this is "what he already picked," not a fresh suggestion.
function renderMyNextRead() {
  if (!myNextReadGrid) return;
  const qualifying = (state.goodreads.books || []).filter(b =>
    b.shelf === 'to-read' && b.top10 === true && !b.libraryUnavailable
  );
  if (!qualifying.length) {
    if (myNextReadSection) myNextReadSection.hidden = true;
    return;
  }
  if (myNextReadSection) myNextReadSection.hidden = false;

  // Ranked by the same full BBRE taste model (themes, similar-title
  // citations, tone profile, series/recency/dismissal adjustments — the
  // whole engine) that drives the Book Recommendations section below,
  // scoped to just this qualifying list so "top 4" means the same thing
  // it would there. Independent of that section's own filter checkboxes.
  const result = rankBBRE(state.goodreads, state.feedback, qualifying, state.history, state.enrichedMeta);
  const picks  = result.selected.slice(0, 4);

  myNextReadGrid.innerHTML = picks.map(book => {
    const dispTitle = cleanTitle(book.title);
    const goodreadsUrl = book.goodreadsUrl
      || `https://www.goodreads.com/search?q=${encodeURIComponent(book.title + ' ' + book.author)}`;

    const meta = [];
    if (book.year) meta.push(`<span class="meta-chip">📅 ${book.year}</span>`);
    if (book.pages) meta.push(`<span class="meta-chip">📄 ${book.pages} pp</span>`);
    if (Number(book.avgRating) > 0) {
      const n     = Number(book.avgRating);
      const full  = Math.round(n);
      const stars = '★'.repeat(Math.min(full, 5)) + '☆'.repeat(Math.max(0, 5 - full));
      const cnt   = Number(book.ratingsCount) || 0;
      const cntStr = cnt >= 1_000_000 ? `${(cnt/1_000_000).toFixed(1)}M`
                   : cnt >= 1_000     ? `${Math.round(cnt/1_000)}k`
                   : cnt > 0          ? String(cnt) : '';
      meta.push(`<span class="meta-chip" title="Goodreads community average: ${n.toFixed(2)}★ across ${cntStr || 'its'} ratings — not Bill's own rating"><span class="chip-stars">${stars}</span> ${n.toFixed(1)}${cntStr ? ` <span class="rating-count">(${cntStr})</span>` : ''}</span>`);
    }
    const metaRow = meta.length ? `<div class="meta-row">${meta.join('')}</div>` : '';

    return `
      <article class="book-card">
        ${coverHtml(book)}
        <div class="card-body">
          <div class="card-meta">
            <span class="shelf-tag to-read">⭐ Top-10 TBR</span>
          </div>
          <div class="card-title">${esc(dispTitle)}</div>
          <div class="card-author">${esc(book.author)}</div>
          ${metaRow}
          <div class="score-row">
            <span class="score-pill" title="BBRE score: Bayesian taste model + citation network + diversity re-ranking">BBRE ${book.matchScore}</span>
            ${Number.isFinite(book.bbreDetails?.predicted)
              ? `<span class="score-pill" title="Bayesian taste-model prediction, ${Math.round((book.bbreDetails.confidence || 0) * 100)}% confident">Predicted ${book.bbreDetails.predicted.toFixed(1)}★</span>`
              : ''}
          </div>
          <div class="card-actions">
            <a class="link-button primary" href="${esc(goodreadsUrl)}" target="_blank" rel="noreferrer">Goodreads</a>
            <a class="link-button" href="${esc(overdriveUrl(book.title))}" target="_blank" rel="noreferrer">OverDrive</a>
          </div>
        </div>
      </article>`;
  }).join('');

  attachCoverFallbacks();
  enhanceCovers();
}

// ── Analytics tiles ────────────────────────────────────────────────────────

function tile(label, value) {
  return `<div class="tile">
    <div class="tile-value">${value}</div>
    <div class="tile-label">${label}</div>
  </div>`;
}

function readingPaceTile() {
  const books2026 = (state.goodreads.books || []).filter(b =>
    b.shelf === 'read' && b.dateRead && b.dateRead.startsWith('2026')
  );
  if (!books2026.length) return '';
  const today   = new Date();
  const start   = new Date(today.getFullYear(), 0, 1);
  const dayOfYear = Math.ceil((today - start) / 86_400_000) + 1;
  const pace    = Math.round(books2026.length / dayOfYear * 365);
  return tile(`${books2026.length} in 2026`, `On pace for ${pace}`);
}

function renderAnalytics() {
  const p = state.ranking.profile;
  const paceTile = readingPaceTile();
  analyticsTiles.innerHTML = [
    tile('Books read',    p.booksRead),
    tile('5-star books',  p.fiveStarBooks),
    tile('Avg rating',    p.avgRating),
    tile('Top author',    p.favoriteAuthors[0]?.[0] || 'n/a'),
    tile('Median length', p.medianPages ? `${p.medianPages} pp` : 'n/a'),
    tile('To read',       state.goodreads.meta?.toReadCount || 0),
    paceTile,
  ].filter(Boolean).join('');
}

// ── Rating donut chart (visual appeal #5) ─────────────────────────────────

function renderDonut() {
  if (!ratingDonut) return;
  const readBooks = (state.goodreads.books || [])
    .filter(b => b.shelf === 'read' && b.myRating > 0);
  const counts = [0, 0, 0, 0, 0];
  for (const b of readBooks) {
    const r = b.myRating;
    if (r >= 1 && r <= 5) counts[r - 1]++;
  }
  const total = counts.reduce((a, b) => a + b, 0);
  if (!total) { ratingDonut.hidden = true; return; }

  const colors  = ['#94a3b8', '#60a5fa', '#34d399', '#fbbf24', '#c9911e'];
  const R = 36, cx = 50, cy = 50, C = 2 * Math.PI * R;

  let cum = 0;
  const segs = counts.map((count, i) => {
    if (!count) { cum += count / total; return ''; }
    const pct = count / total;
    const d   = pct * C;
    const off = C * (0.25 - cum);
    cum += pct;
    return `<circle cx="${cx}" cy="${cy}" r="${R}" fill="none"
      stroke="${colors[i]}" stroke-width="13"
      stroke-dasharray="${d.toFixed(2)} ${(C - d).toFixed(2)}"
      stroke-dashoffset="${off.toFixed(2)}" />`;
  }).join('');

  const fivePct = Math.round(counts[4] / total * 100);

  const legendRows = counts.map((c, i) => c ? `
    <div class="legend-row">
      <span class="legend-dot" style="background:${colors[i]}"></span>
      <span class="legend-stars">${'★'.repeat(i + 1)}</span>
      <span class="legend-count">${c}</span>
      <span class="legend-pct">${Math.round(c / total * 100)}%</span>
    </div>` : '').filter(Boolean).join('');

  ratingDonut.innerHTML = `
    <div class="donut-label">Your rating breakdown</div>
    <div class="donut-inner">
      <svg viewBox="0 0 100 100" width="90" height="90">
        <circle cx="${cx}" cy="${cy}" r="${R}" fill="none" stroke="#f4ede0" stroke-width="13" />
        ${segs}
        <text x="${cx}" y="46" text-anchor="middle" font-family="'Playfair Display',serif"
              font-size="13" font-weight="bold" fill="#2c1a0e">${fivePct}%</text>
        <text x="${cx}" y="57" text-anchor="middle" font-size="7" fill="#8b6f5a">5-star</text>
      </svg>
      <div class="donut-legend">${legendRows}</div>
    </div>`;
}

// ── Insights (randomised) ──────────────────────────────────────────────────

function buildInsightPool() {
  const p    = state.ranking.profile;
  const g    = state.goodreads;
  const pool = [];

  pool.push(`You've read <strong>${p.booksRead}</strong> books total — impressive!`);
  pool.push(`Your to-read pile has <strong>${g.meta.toReadCount}</strong> books. You'll never be bored.`);
  pool.push(`You've given out <strong>${p.fiveStarBooks}</strong> five-star ratings.`);
  pool.push(`Your average Goodreads rating is <strong>${p.avgRating}</strong> out of 5.`);

  if (p.favoriteAuthors[0])
    pool.push(`Your most-read author: <strong>${esc(p.favoriteAuthors[0][0])}</strong> with ${p.favoriteAuthors[0][1]} books.`);
  if (p.favoriteAuthors[1])
    pool.push(`You've also read <strong>${p.favoriteAuthors[1][1]} books</strong> by ${esc(p.favoriteAuthors[1][0])}.`);
  if (p.favoriteAuthors[2])
    pool.push(`<strong>${esc(p.favoriteAuthors[2][0])}</strong> rounds out your top three most-read authors.`);
  if (p.medianPages)
    pool.push(`Your median book length is <strong>${p.medianPages} pages</strong>.`);
  if (p.mostRecentReadYear && p.mostRecentReadYear !== 'n/a')
    pool.push(`You were actively reading in <strong>${p.mostRecentReadYear}</strong>.`);
  if (p.booksRead > 0) {
    const pct = Math.round(p.fiveStarBooks / p.booksRead * 100);
    pool.push(`<strong>${pct}%</strong> of the books you've read earned a five-star rating from you.`);
  }

  const fiveStars = (g.books || []).filter(b => b.myRating === 5 && b.shelf === 'read');
  if (fiveStars.length) {
    const pick = fiveStars[Math.floor(Math.random() * fiveStars.length)];
    pool.push(`A standout from your shelf: <em>${esc(pick.title)}</em> by ${esc(pick.author)} ⭐⭐⭐⭐⭐`);
  }
  if (fiveStars.length > 1) {
    const pick = fiveStars[Math.floor(Math.random() * fiveStars.length)];
    pool.push(`Also loved: <em>${esc(pick.title)}</em> by ${esc(pick.author)}.`);
  }

  return pool;
}

function renderInsights() {
  const pool = buildInsightPool();
  for (let i = pool.length - 1; i > 0; i--) {
    const j = Math.floor(Math.random() * (i + 1));
    [pool[i], pool[j]] = [pool[j], pool[i]];
  }
  insightsList.innerHTML = pool.slice(0, 4).map(x => `<li>${x}</li>`).join('');
}

// ── On This Day spotlight (usefulness #2) ─────────────────────────────────

function renderOnThisDay() {
  if (!onThisDay) return;
  const today = new Date();
  const mm    = String(today.getMonth() + 1).padStart(2, '0');
  const dd    = String(today.getDate()).padStart(2, '0');
  const suffix      = `/${mm}/${dd}`;
  const thisYear    = String(today.getFullYear());
  const monthLabel  = today.toLocaleDateString('en-US', { month: 'long', day: 'numeric' });

  const matches = (state.goodreads.books || []).filter(b =>
    b.shelf === 'read' && b.dateRead &&
    b.dateRead.endsWith(suffix) &&
    !b.dateRead.startsWith(thisYear)
  );

  if (!matches.length) { onThisDay.hidden = true; return; }

  const book     = matches[Math.floor(Math.random() * matches.length)];
  const year     = parseInt(book.dateRead.slice(0, 4));
  const yearsAgo = today.getFullYear() - year;

  onThisDay.hidden   = false;
  onThisDay.innerHTML = `
    <div class="otd-card card">
      <div class="otd-header">
        <span class="otd-icon">📅</span>
        <div>
          <div class="otd-eyebrow">On This Day — ${monthLabel}</div>
          <div class="otd-sub">${yearsAgo} year${yearsAgo !== 1 ? 's' : ''} ago you finished:</div>
        </div>
      </div>
      <div class="otd-body">
        <div class="otd-cover">${coverHtml(book)}</div>
        <div class="otd-info">
          <div class="otd-title">${esc(book.title)}</div>
          <div class="otd-author">by ${esc(book.author)}</div>
          ${book.myRating ? `<div class="otd-stars">${starsHtml(book.myRating)}</div>` : ''}
          <div class="otd-meta">
            ${book.year ? `${book.year}` : ''}${book.year && book.pages ? ' · ' : ''}${book.pages ? `${book.pages} pages` : ''}
          </div>
          ${matches.length > 1 ? `<div class="otd-more">+${matches.length - 1} more book${matches.length > 2 ? 's' : ''} finished on this date</div>` : ''}
        </div>
      </div>
    </div>`;
}

// ── Bookshelf bar (visual appeal #2) ──────────────────────────────────────

function renderBookshelf() {
  if (!bookshelfBar) return;
  const books = (state.goodreads.books || [])
    .filter(b => b.shelf === 'read')
    .slice(0, 100);

  bookshelfBar.innerHTML = books.map((b, i) => {
    const color = hashColor(b.bookKey || b.title);
    const h     = 26 + (b.title.length * 3 + i * 7) % 26; // 26–52 px tall
    const w     = 11 + (b.author.length + i * 4) % 12;    // 11–23 px wide
    return `<div class="book-spine"
      style="height:${h}px;width:${w}px;background:${color}"
      title="${esc(b.title)} — ${esc(b.author)}"></div>`;
  }).join('');
}

function breakdownHtml(breakdown, matchScore) {
  if (!breakdown || breakdown.length === 0) return '';
  const sorted = breakdown.slice().sort((a, b) => Math.abs(b.pts) - Math.abs(a.pts));
  const maxAbs = Math.max(...sorted.map(s => Math.abs(s.pts)), 1);
  const rows = sorted.map(s => {
    const sign = s.pts >= 0 ? '+' : '';
    const cls  = s.pts >= 0 ? 'bd-pos' : 'bd-neg';
    const w    = Math.max(5, Math.round(Math.abs(s.pts) / maxAbs * 100));
    return `<li>
      <span class="bd-pts ${cls}">${sign}${s.pts}</span>
      <span class="bd-bar-track"><span class="bd-bar ${cls}" style="width:${w}%"></span></span>
      <span class="bd-label">${esc(s.label)}</span>
    </li>`;
  }).join('');
  const scoreLabel = Number.isFinite(matchScore) ? ` · ${Math.round(matchScore)} pts` : '';
  return `<details class="score-breakdown">
    <summary class="bd-toggle">Why this score?${scoreLabel}</summary>
    <ul class="bd-list">${rows}</ul>
  </details>`;
}

// ── Series helpers ─────────────────────────────────────────────────────────

function parseSeries(title) {
  const m = String(title || '').match(/\(([^,#)]+),?\s*#(\d+)\)/);
  return m ? { name: m[1].trim(), num: parseInt(m[2], 10) } : null;
}

function cleanTitle(title) {
  return String(title || '').replace(/\s*\([^)]+#\d+[^)]*\)\s*$/, '').trim();
}

// Bill's library-borrowing site. Series notation stripped (cleanTitle) for
// a cleaner search — "Th1rt3en (Eddie Flynn, #4)" searches as "Th1rt3en".
function overdriveUrl(title) {
  return `https://indypl.overdrive.com/search?${new URLSearchParams({ query: cleanTitle(title) })}`;
}

// ── List view ──────────────────────────────────────────────────────────────

function renderListView() {
  const all = state.ranking.selected;
  if (!all.length) {
    recommendationsGrid.className = 'recs-list';
    recommendationsGrid.innerHTML = `<div class="empty-state">No recommendations available yet.</div>`;
    return;
  }

  recommendationsGrid.className = 'recs-list';
  recommendationsGrid.innerHTML = all.map(book => {
    const series     = parseSeries(book.title);
    const dispTitle  = cleanTitle(book.title);
    const tones      = inferTones(book).slice(0, 2);
    const grUrl      = book.goodreadsUrl
      || `https://www.goodreads.com/search?q=${encodeURIComponent(book.title + ' ' + book.author)}`;
    const isbn       = book.isbn13 || book.isbn;
    const coverUrl   = book.coverUrl || (isbn ? `https://covers.openlibrary.org/b/isbn/${isbn}-S.jpg` : null);
    const coverEl    = coverUrl ? `<img src="${esc(coverUrl)}" alt="" onerror="this.style.display='none'">` : '';
    const typeBadge  = (book.type && book.type !== 'unknown') ? `<span class="type-tag ${book.type}">${book.type}</span>` : '';
    const libUnavailBadge = book.libraryUnavailable ? `<span class="library-unavailable-tag" title="On your Goodreads 'library unavailable' shelf">🚫</span>` : '';
    const fromBadge  = book.fromToRead ? `<span class="shelf-tag to-read">on list</span>` : '';
    const toneChips  = tones.map(t => `<span class="tone-chip">${esc(t)}</span>`).join('');
    const seriesStr  = series ? ` · <em>Bk&nbsp;${series.num}</em>` : '';

    return `
      <div class="list-row">
        <span class="list-rank">${book.rank}</span>
        <div class="list-cover-mini" style="background:${hashColor(book.bookKey || book.title)}">${coverEl}</div>
        <div class="list-info">
          <div class="list-title">${esc(dispTitle)}</div>
          <div class="list-sub">${esc(book.author)}${seriesStr}</div>
          ${toneChips ? `<div class="list-tones">${toneChips}</div>` : ''}
        </div>
        <div class="list-badges">${typeBadge}${fromBadge}${libUnavailBadge}</div>
        <span class="score-pill">BBRE&nbsp;${book.matchScore}</span>
        <a class="link-button primary list-gr-btn" href="${esc(grUrl)}" target="_blank" rel="noreferrer">GR</a>
        <a class="link-button list-gr-btn" href="${esc(overdriveUrl(book.title))}" target="_blank" rel="noreferrer">OD</a>
        <button class="danger-button list-dismiss-btn" data-key="${esc(book.bookKey)}">✕</button>
      </div>`;
  }).join('');

  recommendationsGrid.querySelectorAll('.list-dismiss-btn').forEach(btn => {
    btn.addEventListener('click', () => {
      const book = all.find(x => x.bookKey === btn.dataset.key);
      if (!book) return;
      state.pending = book;
      dismissBookLabel.textContent = `"${book.title}" — ${book.author}`;
      dismissDialog.showModal();
    });
  });
}

// ── Recommendations ────────────────────────────────────────────────────────

function renderRecommendations() {
  if (state.viewMode === 'list') { renderListView(); return; }

  const raw = state.ranking.selected;
  if (!raw.length) {
    recommendationsGrid.innerHTML = `<div class="empty-state">No recommendations available yet.</div>`;
    return;
  }

  // Diversity cap: at most 4 books per dominant similar-author cluster
  const clusterCount = new Map();
  const all = raw.filter(book => {
    const key = (book.similarToAuthors || [])[0];
    if (!key) return true;
    const n = clusterCount.get(key) || 0;
    if (n >= 4) return false;
    clusterCount.set(key, n + 1);
    return true;
  });

  const pageSize = 8;
  const pages    = Math.ceil(all.length / pageSize);
  const start    = (state.page % pages) * pageSize;
  const slice    = all.slice(start, start + pageSize);

  recommendationsGrid.className = 'recs-grid';
  recommendationsGrid.innerHTML = slice.map(book => {
    const series     = parseSeries(book.title);
    const dispTitle  = cleanTitle(book.title);
    const shelfBadge = book.fromToRead
      ? `<span class="shelf-tag to-read">on your list</span>`
      : `<span class="shelf-tag">curated pick</span>`;
    const typeBadge = (book.type && book.type !== 'unknown')
      ? `<span class="type-tag ${book.type}">${book.type}</span>` : '';
    const libraryUnavailableBadge = book.libraryUnavailable
      ? `<span class="library-unavailable-tag" title="On your Goodreads 'library unavailable' shelf">🚫 Library unavailable</span>` : '';
    const seriesBadge = series
      ? `<span class="series-badge">Book&nbsp;${series.num} · ${esc(series.name)}</span>` : '';
    const goodreadsUrl = book.goodreadsUrl
      || `https://www.goodreads.com/search?q=${encodeURIComponent(book.title + ' ' + book.author)}`;

    // metadata chips
    const meta = [];
    if (book.year) meta.push(`<span class="meta-chip">📅 ${book.year}</span>`);
    if (book.pages) meta.push(`<span class="meta-chip">📄 ${book.pages} pp</span>`);
    if (Number(book.avgRating) > 0) {
      const n     = Number(book.avgRating);
      const full  = Math.round(n);
      const stars = '★'.repeat(Math.min(full, 5)) + '☆'.repeat(Math.max(0, 5 - full));
      const cnt   = Number(book.ratingsCount) || 0;
      const cntStr = cnt >= 1_000_000 ? `${(cnt/1_000_000).toFixed(1)}M`
                   : cnt >= 1_000     ? `${Math.round(cnt/1_000)}k`
                   : cnt > 0          ? String(cnt) : '';
      meta.push(`<span class="meta-chip" title="Goodreads: ${n.toFixed(2)}★ · ${cntStr} ratings"><span class="chip-stars">${stars}</span> ${n.toFixed(1)}${cntStr ? ` <span class="rating-count">(${cntStr})</span>` : ''}</span>`);
    }
    if (book.publisher) meta.push(`<span class="meta-chip pub">${esc(book.publisher)}</span>`);
    const metaRow = meta.length ? `<div class="meta-row">${meta.join('')}</div>` : '';

    // themes (L2) + tones (L3)
    const themes   = (book.themes || []).slice(0, 3);
    const themeRow = themes.length
      ? `<div class="theme-row">${themes.map(t => `<span class="theme-chip">${esc(t)}</span>`).join('')}</div>`
      : '';
    const tones   = inferTones(book).slice(0, 3);
    const toneRow = tones.length
      ? `<div class="tone-row">${tones.map(t => `<span class="tone-chip">${esc(t)}</span>`).join('')}</div>`
      : '';

    // similar-to
    const simAuthors = (book.similarToAuthors || []).slice(0, 2);
    const simRow     = simAuthors.length
      ? `<div class="sim-row"><span class="sim-label">Fans of:</span> ${simAuthors.map(a => `<span class="sim-name">${esc(a)}</span>`).join(', ')}</div>`
      : '';

    return `
      <article class="book-card">
        ${coverHtml(book)}
        <div class="card-body">
          <div class="card-meta">
            <span class="rank-badge">#${book.rank}</span>
            ${shelfBadge}
            ${typeBadge}
            ${libraryUnavailableBadge}
          </div>
          <div class="card-title">${esc(dispTitle)}</div>
          <div class="card-author">${esc(book.author)}</div>
          ${seriesBadge}
          ${metaRow}
          ${themeRow}
          ${toneRow}
          ${simRow}
          <div class="score-row">
            <span class="score-pill" title="BBRE score: Bayesian taste model + citation network + diversity re-ranking">BBRE ${book.matchScore}</span>
          </div>
          <p class="card-reason">${book.reason}</p>
          ${breakdownHtml(book.breakdown, book.matchScore)}
          <div class="card-actions">
            <a class="link-button primary" href="${esc(goodreadsUrl)}" target="_blank" rel="noreferrer">Goodreads</a>
            <a class="link-button" href="${esc(overdriveUrl(book.title))}" target="_blank" rel="noreferrer">OverDrive</a>
            <button class="danger-button" data-key="${esc(book.bookKey)}">Dismiss</button>
          </div>
        </div>
      </article>`;
  }).join('');

  attachCoverFallbacks();
  enhanceCovers();

  recommendationsGrid.querySelectorAll('.danger-button').forEach(btn => {
    btn.addEventListener('click', () => {
      const book = all.find(x => x.bookKey === btn.dataset.key);
      if (!book) return;
      state.pending = book;
      dismissBookLabel.textContent = `"${book.title}" — ${book.author}`;
      dismissDialog.showModal();
    });
  });
}

// ── Scraped-ratings merge ──────────────────────────────────────────────────

function scrapedKey(book) {
  let title = String(book.title || '').replace(/\s*[:({\[].*/, '').trim().toLowerCase();
  title = title.replace(/\s*\(.*?\)\s*$/, '').trim();
  const author = String(book.author || '').split(',')[0].trim().toLowerCase();
  return `${title}|||${author}`;
}

function mergeScraped(book, scraped) {
  const entry = scraped[scrapedKey(book)];
  if (!entry) return book;
  // Always apply ISBN + scraped coverUrl if missing from book data
  let merged = { ...book };
  if (entry.isbn13  && !merged.isbn13)   merged = { ...merged, isbn13:   entry.isbn13 };
  if (entry.coverUrl && !merged.coverUrl) merged = { ...merged, coverUrl: entry.coverUrl };
  if (entry.source === 'not_found' || entry.source === 'cover_only') return merged;
  const sg  = entry.storyGraph;
  const amz = entry.amazon;
  if (sg && sg.rating)  return { ...merged, storyGraphRating: sg.rating, storyGraphRatingCount: sg.count, storyGraphMoods: sg.moods, storyGraphPace: sg.pace };
  if (amz && amz.rating) return { ...merged, amazonRating: amz.rating, amazonRatingCount: amz.count };
  return merged;
}

// ── Data & Recompute ───────────────────────────────────────────────────────

function recompute() {
  const external    = filterOnlineFinds?.checked !== false ? (state.candidates || []) : [];
  const toReadCands = filterToRead?.checked !== false
    ? (state.goodreads.books || [])
        .filter(b => b.shelf === 'to-read')
        .map(b => ({ ...b, fromToRead: true }))
    : [];

  const showFiction    = filterFiction?.checked !== false;
  const showNonfiction = filterNonfiction?.checked !== false;
  const showTop10Only  = filterTop10?.checked === true;
  const hideLibraryUnavailable = filterHideLibraryUnavailable?.checked === true;

  let allCands = [...external, ...toReadCands];
  if (showTop10Only) {
    allCands = allCands.filter(b => b.top10);
  }
  if (hideLibraryUnavailable) {
    allCands = allCands.filter(b => !b.libraryUnavailable);
  }
  if (!showFiction || !showNonfiction) {
    allCands = allCands.filter(b => {
      const t = String(b.type || '').toLowerCase();
      if ((t === 'nonfiction' || t === 'non-fiction') && !showNonfiction) return false;
      if (t === 'fiction' && !showFiction) return false;
      return true;
    });
  }

  // L2 genre filter
  renderThemeChips(allCands);
  if (state.activeThemes.size > 0) {
    const active = THEME_MACROS.filter(m => state.activeThemes.has(m.label));
    allCands = allCands.filter(b => active.some(m => bookMatchesMacro(b, m)));
  }

  // L3 tone filter — rendered from the theme-filtered pool so chips stay relevant
  renderToneChips(allCands);
  if (state.activeTones.size > 0) {
    allCands = allCands.filter(b => inferTones(b).some(t => state.activeTones.has(t)));
  }

  if (poolCountEl) poolCountEl.textContent = `${allCands.length.toLocaleString()} in pool`;

  state.ranking = rankBBRE(
    state.goodreads,
    state.feedback,
    allCands,
    state.history,
    state.enrichedMeta
  );

  renderAnalytics();
  renderDonut();
  renderInsights();
  renderOnThisDay();
  renderBookshelf();
  renderRecommendations();
}

// ── Local feedback persistence (survives refresh via localStorage) ─────────

const LOCAL_FEEDBACK_KEY = 'mybooks_feedback_v1';

function loadLocalFeedback() {
  try {
    const parsed = JSON.parse(localStorage.getItem(LOCAL_FEEDBACK_KEY));
    return { added: parsed?.added || [], removedKeys: parsed?.removedKeys || [] };
  } catch { return { added: [], removedKeys: [] }; }
}

function saveLocalFeedback(local) {
  try { localStorage.setItem(LOCAL_FEEDBACK_KEY, JSON.stringify(local)); }
  catch { /* private browsing / storage full — dismissals last this session only */ }
}

async function load() {
  const get = url => fetch(url).then(r => { if (!r.ok) throw new Error(r.statusText); return r.json(); });
  const getOpt = url => get(url).catch(() => null);  // optional data files
  const [goodreads, feedback, history, candIndex, scraped, currentlyReading, enrichedMeta, currentlyReadingFacts] = await Promise.all([
    get('./data/goodreadsData.json'),
    get('./data/feedbackData.json'),
    get('./data/recommendationHistory.json'),
    get('./data/candidateIndex.json').catch(() => ['candidatePool.json']),
    get('./data/scrapedRatings.json').catch(() => ({})),
    get('./data/currentlyReading.json').catch(() => []),
    getOpt('./data/enrichedMetadata.json'),
    getOpt('./data/currentlyReadingFacts.json')
  ]);
  state.currentlyReadingFacts = currentlyReadingFacts;
  state.enrichedMeta = enrichedMeta;

  // Merge scraped ratings into to-read books
  state.goodreads = {
    ...goodreads,
    books: (goodreads.books || []).map(b =>
      b.shelf === 'to-read' ? mergeScraped(b, scraped) : b
    )
  };
  // Merge locally persisted dismissals with committed feedbackData.json.
  // Once a local interaction is committed to the JSON, it's pruned from localStorage.
  const local = loadLocalFeedback();
  const committed = feedback.interactions || [];
  const committedKeys = new Set(committed.map(e => `${e.bookKey}|${e.timestamp}`));
  local.added       = local.added.filter(e => !committedKeys.has(`${e.bookKey}|${e.timestamp}`));
  local.removedKeys = local.removedKeys.filter(k => committed.some(e => e.bookKey === k));
  saveLocalFeedback(local);
  state.localFeedback = local;

  state.feedback = {
    ...feedback,
    interactions: [
      ...committed.filter(e => !local.removedKeys.includes(e.bookKey)),
      ...local.added
    ]
  };
  state.history         = history;
  state.currentlyReading = Array.isArray(currentlyReading) ? currentlyReading : [];

  const files  = Array.isArray(candIndex) ? candIndex : ['candidatePool.json'];
  const arrays = await Promise.all(
    files.map(f => get(`./data/${f}`).then(d => d.candidates || []).catch(() => []))
  );
  state.candidates = arrays.flat().map(b => mergeScraped(b, scraped));
}

// ── Dismissed books panel ─────────────────────────────────────────────────

const REASON_LABELS = {
  not_interesting:        "Doesn't look interesting",
  topic_doesnt_appeal:    "Topic doesn't appeal",
  not_my_vibe:            "Not my vibe",
  started_did_not_like:   "Started, didn't finish",
  no_longer_relevant:     "No longer relevant",
  already_seen_adaptation:"Already saw the movie / show",
  already_read_or_owned:  "Already read or own it",
  dont_know_author:       "Don't know the author",
  too_long:               "Too long for what it offers",
};

function renderDismissedPanel() {
  const dismissed = (state.feedback?.interactions || [])
    .filter(e => e.excludeFromRecommendations)
    .slice()
    .sort((a, b) => (b.timestamp || '').localeCompare(a.timestamp || ''));

  dismissedCount.textContent = dismissed.length;

  if (!dismissed.length) {
    dismissedList.innerHTML = '<p style="padding:16px;color:var(--text-muted);font-size:0.85rem;">No dismissed books.</p>';
    return;
  }

  dismissedList.innerHTML = dismissed.map(entry => {
    const reasonLabel = REASON_LABELS[entry.reasonCode] || entry.reasonCode || '—';
    const date = entry.timestamp ? new Date(entry.timestamp).toLocaleDateString('en-US', { month: 'short', day: 'numeric', year: 'numeric' }) : '';
    return `<div class="dismissed-row" data-key="${esc(entry.bookKey)}">
      <div class="dismissed-info">
        <span class="dismissed-title">${esc(entry.title)}</span>
        <span class="dismissed-meta">${esc(entry.author)}${date ? ' · ' + date : ''}</span>
      </div>
      <span class="dismissed-reason">${esc(reasonLabel)}</span>
      <button class="undo-btn" data-key="${esc(entry.bookKey)}">Undo</button>
    </div>`;
  }).join('');
}

function undismiss(bookKey) {
  state.feedback.interactions = state.feedback.interactions.filter(
    e => !(e.bookKey === bookKey && e.excludeFromRecommendations)
  );

  const local = state.localFeedback ??= { added: [], removedKeys: [] };
  const before = local.added.length;
  local.added = local.added.filter(e => !(e.bookKey === bookKey && e.excludeFromRecommendations));
  // If it wasn't a local dismissal, it came from committed feedbackData.json — mark it removed
  if (local.added.length === before && !local.removedKeys.includes(bookKey)) {
    local.removedKeys.push(bookKey);
  }
  saveLocalFeedback(local);

  recompute();
  renderDismissedPanel();
  setStatus('Dismissal removed.', 'online');
}

dismissedToggle?.addEventListener('click', () => {
  const open = dismissedPanel.hidden;
  dismissedPanel.hidden = !open;
  dismissedToggle.setAttribute('aria-expanded', String(open));
  if (open) renderDismissedPanel();
});

dismissedList?.addEventListener('click', e => {
  const btn = e.target.closest('.undo-btn');
  if (btn) undismiss(btn.dataset.key);
});

// Copy full merged feedback as JSON — paste into data/feedbackData.json to commit,
// which prunes the matching entries from localStorage on next load.
document.getElementById('copyFeedbackBtn')?.addEventListener('click', async () => {
  const json = JSON.stringify({ ...state.feedback, interactions: state.feedback.interactions }, null, 2);
  try {
    await navigator.clipboard.writeText(json);
    setStatus('Feedback JSON copied — paste into data/feedbackData.json and commit.', 'online');
  } catch {
    setStatus('Clipboard unavailable — check browser permissions.', 'offline');
  }
});

// ── Dismiss (local-only) ───────────────────────────────────────────────────

function dismiss(reasonCode) {
  if (!state.pending) return;
  const book = state.pending;

  const interaction = {
    bookKey:  book.bookKey,
    title:    book.title,
    author:   book.author,
    type:     book.type   || '',
    themes:   book.themes || [],
    tones:    book.tones  || [],
    interactionType: 'dismiss',
    reasonCode,
    timestamp: new Date().toISOString(),
    excludeFromRecommendations: true
  };
  state.feedback.interactions.push(interaction);

  state.localFeedback ??= { added: [], removedKeys: [] };
  state.localFeedback.added.push(interaction);
  state.localFeedback.removedKeys = state.localFeedback.removedKeys.filter(k => k !== book.bookKey);
  saveLocalFeedback(state.localFeedback);

  let row = state.history.history.find(x => x.bookKey === book.bookKey);
  if (!row) {
    state.history.history.push({
      bookKey: book.bookKey,
      firstShownDate: new Date().toISOString(),
      lastShownDate:  new Date().toISOString(),
      timesShown: 1, timesDismissed: 1, timesSaved: 0, timesClicked: 0
    });
  } else {
    row.timesDismissed = (row.timesDismissed || 0) + 1;
    row.lastShownDate  = new Date().toISOString();
  }

  state.pending = null;
  recompute();
  setStatus(`Dismissed "${book.title}".`, 'online');
  dismissedCount.textContent = state.feedback.interactions.filter(e => e.excludeFromRecommendations).length;
  if (!dismissedPanel.hidden) renderDismissedPanel();
}

// ── Event wiring ───────────────────────────────────────────────────────────

// Filter checkboxes reset page and theme selection, then recompute
[filterToRead, filterOnlineFinds, filterFiction, filterNonfiction, filterTop10, filterHideLibraryUnavailable].forEach(el => {
  el?.addEventListener('change', () => { state.activeThemes.clear(); state.activeTones.clear(); state.page = 0; recompute(); });
});

// View toggle: Cards ↔ List
viewToggle?.addEventListener('click', e => {
  const btn = e.target.closest('.view-toggle-btn');
  if (!btn || btn.dataset.view === state.viewMode) return;
  state.viewMode = btn.dataset.view;
  viewToggle.querySelectorAll('.view-toggle-btn').forEach(b =>
    b.classList.toggle('active', b.dataset.view === state.viewMode)
  );
  refreshButton.style.display = state.viewMode === 'list' ? 'none' : '';
  renderRecommendations();
});

// Animated refresh (visual appeal #1)
refreshButton.addEventListener('click', () => {
  recommendationsGrid.classList.add('fade-out');
  setTimeout(() => {
    state.page++;
    renderRecommendations();
    // force reflow so removing the class triggers the transition back in
    void recommendationsGrid.offsetHeight;
    recommendationsGrid.classList.remove('fade-out');
  }, 220);
});

dismissForm.addEventListener('submit', e => {
  e.preventDefault();
  dismissDialog.close();
  dismiss(new FormData(dismissForm).get('dismissReason'));
});

// ── Data freshness note ─────────────────────────────────────────────────
// How many days since anything under data/ was last committed -- a real,
// live signal (the most recent commit GitHub actually has), not a
// timestamp a workflow has to remember to write. Public-repo commit
// history is reachable unauthenticated with CORS enabled, so this is a
// single plain fetch with no token. Fails silently (note stays hidden)
// on a rate limit or network hiccup -- this is a nice-to-have, never
// something that should block or break the rest of the page.
async function renderDataFreshness() {
  try {
    const res = await fetch(
      'https://api.github.com/repos/boilerbill83/my-books/commits?path=data&per_page=1'
    );
    if (!res.ok) return;
    const commits = await res.json();
    const dateStr = commits?.[0]?.commit?.committer?.date || commits?.[0]?.commit?.author?.date;
    if (!dateStr) return;
    const committed = new Date(dateStr);
    const days = Math.floor((Date.now() - committed.getTime()) / 86_400_000);
    const when = days <= 0 ? 'today' : days === 1 ? 'yesterday' : `${days} days ago`;
    const dateLabel = committed.toLocaleDateString('en-US', { month: 'short', day: 'numeric', year: 'numeric' });
    dataFreshnessNote.innerHTML = `📅 Data last refreshed <strong>${when}</strong> (${dateLabel})`;
    dataFreshnessNote.hidden = false;
  } catch {
    // leave hidden -- same graceful-degrade as every other optional fetch here
  }
}

// ── Bootstrap ──────────────────────────────────────────────────────────────

async function initialize() {
  setStatus('Loading…', 'loading');
  renderDataFreshness(); // fire-and-forget, never blocks the real page load
  await load();
  // currentlyReading.json is kept fresh by the GitHub Action (every 6 hours).
  // Fall back to goodreadsData.json if the file is empty.
  const crBooks = state.currentlyReading.length > 0
    ? state.currentlyReading
    : (state.goodreads.books || []).filter(b => b.shelf === 'currently-reading');
  recompute();
  renderCurrentlyReading(crBooks);
  renderMyNextRead();
  dismissedCount.textContent = (state.feedback?.interactions || []).filter(e => e.excludeFromRecommendations).length;
  const readCount = state.goodreads.meta?.readCount || 0;
  setStatus(
    `${readCount} books read · ${state.ranking.selected.length} recommendations available`,
    readCount > 0 ? 'online' : 'offline'
  );
}

initialize().catch(err => setStatus(`Failed to load: ${err.message}`));
