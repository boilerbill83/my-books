#!/usr/bin/env python3
"""
Closes the real gap found in Session 52: OMDb's API returns Rotten
Tomatoes/Metacritic scores for movies but essentially never for TV shows
(confirmed against OMDb's own GitHub issue tracker — a TV query with
tomatoes=true still comes back N/A for every RT field; not a bug in
enrich_omdb.py's extraction). Both RT and Metacritic genuinely do carry
show-level scores on their own sites, they're just not exposed through
OMDb's API — so this scrapes them directly via Playwright, the same
approach scrape_ratings.py already uses for Amazon on the book side.

Results are cached separately in trakt/data/scrapedShowRatings.json
(never blended into omdbMetadata.json itself, so the source of every
value stays traceable — same discipline that keeps TMDB/OMDb/scraped
data in three separate cache files throughout this project) and merged
at read time by discover.js/quality.js/recommend.js/prune_candidate_pool.js: OMDb's
own rottenTomatoes/metacritic values win when present (movies), this
cache fills the gap only when OMDb has neither (mostly shows).

Keyed by titleKey (exact TMDB id) rather than a fuzzy title match — every
title in this project already carries one, sidestepping the whole
title-matching bug class the book side's scraper has to work around via
book_key(). Each site is searched independently via that site's own
search page (not a third-party search engine, since this sandbox's
network egress proxy blocks Google/DuckDuckGo/Bing too when tested, and
using the site's own intended search feature is also the more legitimate
approach).

RESULT OF 3 REAL LIVE TEST BATCHES (see SCRAPE_RT below): Metacritic's
CRITIC score verified accurate via spot-check against real outside
sources (Elsbeth scraped 69, real Metascore is 69 exactly). Rotten
Tomatoes' critic (Tomatometer) score was confirmed WRONG on the same
title in all 3 attempts (scraped 62% against a real 92% Tomatometer,
despite correctly identifying the right show entity). Root-caused and
fixed for real (see name_field_matches_title()'s docstring and
SCRAPE_RT's own comment below) — RT critic scoring is re-enabled and
verified at 12/12 then 93.8% of a real 494-title production batch.

AUDIENCE/USER SCORE — a separate investigation from the critic-score
fix above, tracking the real viewer-opinion fields (RT's Popcornmeter,
Metacritic's user score) rather than the professional-critic ones.
FINAL RESULT: BOTH are now real and verified. Metacritic's user score —
`title="User score X.X out of 10"`, confirmed 8/8 against
independently-researched ground truth in two separate live runs (rounds
5 and 6) — via extract_user_score_title_attr(). Rotten Tomatoes'
audience/Popcornmeter score — via extract_media_scorecard_json(), round
7, see its own docstring — confirmed against 8/8 real ground-truth
titles in round 7's live verification run (run 32670128709: e.g. 88 vs.
real ~88, 97 vs. real ~97, 94 vs. real ~94, all exact or within normal
review-count drift).

Six earlier hypotheses (rounds 1-6) were tried and genuinely disproven
before this one worked — JSON-LD 5-star block, a <score-board>
element's HTML attributes, a __NEXT_DATA__ blob, a much longer
hydration wait, ruling out bot detection via _page_diagnostics(), and
unblocking svg resource requests — every one a clean, concrete
negative on real pages, not a coding mistake. The real difference round
7 found: RT does carry a third, independently-named embedded JSON
blob (`<script id="media-scorecard-json" type="application/json">`)
that none of rounds 1-6 had looked for, containing keys like
`audienceScore.score` and `criticsScore.score` — but as NUMERIC
STRINGS ("88", not 88), which the first version of
extract_media_scorecard_json() didn't handle and so still returned
`None` in round 7's very first pass despite the script tag being found
every time (`mediaScorecardFound: True` on all 12 titles) — a real bug
in this scraper's own code, not a further dead end. Fixed by widening
the number-parsing helper to accept numeric strings; the corrected
version was verified against round 7's own already-captured real job
log data (the same 12 real pages, no need for a second live fetch to
confirm the parsing fix itself) before being trusted, then confirmed
again in a follow-up live run. `rtAudience` is now populated the same
way `metacriticUser` is — see load_pending()'s docstring for the
one-time-attempt-per-title stamping discipline both fields share.

ROUND 7 (Bill: "keep trying to figure out how to get the RT audience
score" — a second explicit continuation past the round-6 "genuine
ceiling" conclusion, which this round overturned with real evidence).
Not another guess from training-data recollection: real WebSearch
research (this sandbox can reach general web search/fetch even though
rottentomatoes.com itself is egress-blocked) turned up a specific,
current, cross-corroborated technical claim from two independent
search results, both describing the same structure — see above for the
full real result. Unit-tested (25 cases covering both the originally-
guessed bare-numeric/nested-int shapes and the real confirmed
numeric-string shape, absent/malformed script tags, a non-numeric
consensus-only object correctly not fabricated into a score, and
wiring priority against the already-trusted JSON-LD critic score).

A FULL DATA-QUALITY AUDIT of the real 447-title production batch found
Metacritic itself is NOT immune to the same wrong-page failure shape
that killed RT above, just less often: the direct-URL-slug-guess
strategy has no confirmation step, so a title whose bare slug is
already occupied by a DIFFERENT same-named work (an older show, a
reboot's original) silently lands a real but wrong Metascore instead of
a miss. Confirmed via real outside cross-checks on 9 titles: 3 unreleased
shows (Cupertino/Neagley/Crystal Lake, each showing a fabricated 93-97
"critic score" despite zero aired episodes) and 6 title collisions
(Lost in Space 2018 reboot scored 93 from the wrong 1965-original page
vs. its real 58; Perry Mason 2020 scored 96 from the wrong classic-
franchise page vs. its real 68; The Agency 2024 scored 97 vs. its real
"Generally Favorable" band; Legends 2026 scored 59 from the wrong 2014
show's page vs. its real 75; plus Ambitions and Elway, both landing a
score despite genuinely having none yet on Metacritic). All 9 corrected
to null in the committed cache. Root cause fixed with two independent,
conservative guards, both unit-tested (never require a signal to be
present, only reject on an explicit, positive conflict — the same
asymmetric discipline resolve_titles.py's is_confident_match() already
uses): is_unreleased() discards any score for a title with a known
future release/air date outright; extract_metascore()/
page_title_matches() cross-check the fetched page's own JSON-LD date
field and <title> tag against the expected title/year before trusting
anything scraped from it.

A FULL RE-SCRAPE with those guards deployed (447 titles) then exposed a
real gap in that fix: is_unreleased() worked (3/3 real hits), but 6 of
the 9 originally-confirmed-wrong titles (Elway, Ambitions, The Agency,
Lost in Space, Perry Mason, Legends) came back with the EXACT SAME wrong
scores as before — the wrong page for each apparently states no
explicit conflicting year anywhere in its <title> or JSON-LD, so that
guard had nothing to act on (deliberately asymmetric — it was built to
never reject a legitimate no-year match like The Boys or Fleabag, and
that same caution left it with no signal here). All 6 corrected back to
null again. Fixed with a HARDER signal, page_imdb_matches(): every title
reaching this script is already OMDb-eligible, which itself requires a
resolved IMDb id — cross-checking Metacritic's own IMDb reference (a
generic imdb.com/title/ttNNNNNNN scan across the whole page, not one
assumed markup location) against that already-known id is an exact-id
comparison, not fuzzy text matching, and is treated as authoritative
when it can run: a mismatch rejects outright regardless of what the
title check says, a confirmed match skips the title check entirely, and
"no id found on the page at all" falls back to the pre-existing title/
date check unchanged. Unit-tested against all 6 real newly-confirmed-bad
cases (synthetic HTML reconstructing "wrong page, no year signal, wrong
imdb id present" — every one now correctly rejected) plus every prior
regression case (The Boys, Fleabag, no-imdb-known candidates). NOT yet
verified against a real live re-scrape at the time of this commit — this
sandbox still can't fetch metacritic.com to confirm the real wrong pages
actually carry a mismatched (not just absent) IMDb reference the way the
fix assumes; the next real scheduled or manual run is the actual test,
same discipline as every other scraper fix in this project's history.

FRANCHISE-PREFIX MISMATCH (Aug 2026, a real 34-title production run): a
new, different failure mode from every round above — not a wrong page,
not a fabricated score, but a genuinely CORRECT page's real score being
rejected. Marvel's Jessica Jones landed on the real, correct RT page
(confirmed via WebSearch: a genuine 83% Tomatometer) but
page_title_matches()/name_field_matches_title() both require the FULL
stored title to appear as a substring of the page's own title/name —
RT's real branding is "Marvel - Jessica Jones", not "Marvel's Jessica
Jones", so the literal expected string is never a substring no matter
how correct the page is. Same root cause hit SAS: Rogue Heroes (page:
"Rogue Heroes"), and, on the Metacritic side, blocked the slug-guess
from ever finding several pages at all (Star Wars: Andor's real slug is
"andor", not "star-wars-andor"). Fixed with _strip_franchise_prefix()
(strips a leading possessive "X's " or colon-prefixed "X: " segment),
used as a fallback in both title-verification functions and as a
second slug guess in scrape_metacritic() — never a replacement for the
original full-title check, so it can only make a genuinely-right page
easier to accept, not a wrong one. Unit-tested against the real
newly-confirmed-good cases (Jessica Jones, SAS: Rogue Heroes) alongside
every prior regression case (the real Andor-vs-Bad-Batch wrong page
from this same run, still correctly rejected; the Lost in Space
1965-vs-2018 year-collision case, unaffected since neither title in
that pair carries a franchise prefix to strip). RE-VERIFIED against a
real live re-scrape of all 18 previously-affected titles: 4 recovered
with correct, verified scores and zero false positives (Marvel's
Jessica Jones RT 83%, matching the real Tomatometer exactly; SAS:
Rogue Heroes RT 100%/MC 79; Guillermo del Toro's Cabinet of Curiosities
RT 93%; Star Wars: Andor MC 84). The other 14 turned out to need a
different fix — see below.

AUDIENCE-SCORE ELIGIBILITY GATE (same session, following Bill's "don't
stop until 100%"): load_pending() was skipping any title where OMDb
already had a critic score, on the theory that OMDb "already answered"
it — but OMDb never returns rtAudience/metacriticUser for ANYTHING,
so 271 titles (267 of them movies, ~98% of all movies) were
permanently excluded from ever getting a real audience score, even
though the same page fetch that would find a critic score carries the
audience score right next to it. Removed the skip; a title is now
eligible purely on needsMC/needsRT's existing attempted-stamp/cooldown
logic, regardless of whether OMDb already had the critic half. No
extra network cost — the page fetch already parses both scores
together, this just stops discarding one of them.

RT MULTI-CANDIDATE SEARCH (same session): the 14 titles the franchise-
prefix fix above didn't recover turned out to share a different root
cause — scrape_rt() only ever tried the FIRST result from RT's own
search page, and for a short/franchise-adjacent query that first
result is often a different show (Andor's search still surfaces "Star
Wars: The Bad Batch" first; Manhunt (2024) surfaces a 2017 miniseries
of the same name; Knight Watchmen surfaces the famous HBO Watchmen).
Each of those was already being correctly REJECTED by
extract_rt_scores()'s identity guards — the function just gave up
after the first rejection instead of trying the next search result.
Now tries up to RT_SEARCH_CANDIDATES (3) results in order, stopping at
the first one that yields a real, verified score.

RT MULTI-CANDIDATE FALSE POSITIVES (same session, found via re-verifying
the above rather than trusting it): trying more search results measurably
increased exposure to a real, separate bug the identity guards hadn't
closed — a short, generic stored title (e.g. "The Bureau," "GLOW,"
"Power") is a literal substring of a completely unrelated, much longer
title (e.g. "The Bureau of Magical Things," "Glow Up," "The Lord of the
Rings: The Rings of Power"), which the old normalized-substring-only
containment check in name_field_matches_title()/page_title_matches()
happily accepted as a match. A broad audit of already-cached scores
(comparing normalized title against normalized URL slug) found 8
confirmed-wrong cache entries this way, verified individually against
real outside sources (WebSearch): The Bureau, Girls, GLOW, Invasion,
Brotherhood, FROM, Power, Lost. Two independent, complementary guards
fixed it: _plausible_length_ratio() (a normalized-length-ratio floor,
0.45, derived from the real confirmed-bad ratios — all ≤0.38 — vs. the
one legitimate short/long pair found, "This City Is Ours" / "This City
Is Ours: A Crime Family Saga," at 0.467) catches 6 of the 8 on its own;
_prefix_extension_is_subtitle() (does the longer title's extra content
start with a real subtitle separator — colon/dash/paren — rather than a
bare extra word?) catches the remaining 2 the ratio alone couldn't
(GLOW/Glow Up at 0.667, Invasion/Secret Invasion at 0.571). Both now live
in one shared _title_plausibly_matches() used by both the per-block and
whole-page guards, so the fix can't drift out of sync between them the
way the underlying bug did. extract_rt_scores()'s per-block acceptance
logic also had a real, separate hole: a block with an explicitly
CONFIRMED mismatched name (name_match is False, not just unverified) was
still being accepted as the `critic is None` fallback, since a wrong
page typically has only one aggregateRating block — meaning the identity
check was a no-op in practice for exactly the case it most needed to
catch. Fixed to reject outright on a confirmed mismatch. Unit-tested
against all 8 confirmed-bad cases (now correctly rejected) and every
previously-confirmed-good case (Jessica Jones, SAS: Rogue Heroes,
Manhunt 2024, Cabinet of Curiosities, This City Is Ours, Andor — all
still pass). All 8 bad cache entries corrected to null (RT side for all
8; MC side too for Invasion, whose cached "invasion" slug turned out to
also be wrong — the real page is "invasion-2021," confirmed via
WebSearch — while the other 7 titles' MC values were independently
verified correct, several matching the real published Metascore/user-
score exactly).

RE-VERIFIED AGAINST A REAL LIVE RE-SCRAPE (same session, run 32777832090):
genuinely mixed, not a clean win — read the real job log line by line
rather than just checking the cache came back null. 5 of the 8 (Bureau,
Girls, GLOW, FROM, Lost) landed on a DIFFERENT wrong RT candidate than
before and were correctly rejected via a genuine name_match=False, proof
the new guard generalizes rather than just memorizing the original 8
cases. But 2 of the 8 (Brotherhood, Invasion) turned out to have a REAL,
correct RT page findable by the search (an exact per-block name match,
plausible ratingValue) that got wrongly discarded anyway — root cause
was a SEPARATE, pre-existing piece of this session's own work:
require_imdb_match=True (added earlier the same session for any
candidate beyond the first) demanded an explicit page_imdb_matches() ==
True and refused to fall back to a confirmed name match at all, but real
RT pages for older TV-catalog titles don't always expose a scannable
imdb.com link. That gate was built back when the title/name checks were
still naive substring-only and needed the extra IMDb-only strictness;
now that they carry the length-ratio + subtitle-extension guards, a
confirmed per-block name match is itself strong enough evidence and no
longer needs an IMDb id on top of it. Fixed: require_imdb_match now
falls back to a confirmed name match (critic_name_matched/
audience_name_matched) when no IMDb id is found on the page, only
blocking the genuinely unverified case (no `name` field on the block, or
a value from the regex/scoreboard/scorecard fallback with no per-block
check backing it). A second, real gap was ALSO caught while writing the
unit test for this: a synthetic "The Bureau (2009)" name was passing
_prefix_extension_is_subtitle() purely because it starts with an open
paren, exactly the RT/MC disambiguation convention for two same-named
shows released in different years (the same collision class "Lost in
Space (1965)" vs. the 2018 reboot already needed a dedicated year check
for elsewhere) — but name_field_matches_title() never receives a year to
check against, so a parenthetical was wrongly treated as always-safe.
Fixed: a parenthetical that looks like a bare year is no longer accepted
as a subtitle extension. Both fixes unit-tested — the real Brotherhood/
Invasion cases now accept, the real Bureau/Girls/GLOW/FROM/Lost/Power
cases still correctly reject, and a synthetic year-in-parens collision
now correctly rejects too. Brotherhood/Invasion's RT cache fields cleared
again to force a real re-test under the fixed logic — NOT yet re-
verified a second time at the time of this commit; the next real run is
the actual test, same discipline as every prior round of this file's
history.

METACRITIC "REVIEWS" TITLE-SUFFIX REGRESSION (Aug 2026, found while
investigating why Audience Score's QUALITY metric — both RT and MC user
score present — sat at 73.8% despite 95.7% population): a diagnostic
re-scrape of 8 real, well-known titles found 4/4 movies (American
Sniper, Booksmart, Creed III, Deadpool & Wolverine) had a real MC page
fetched successfully with the real user score sitting right in the raw
HTML (e.g. `title="User score 6.6 out of 10"`) — but the result was
discarded anyway. Root cause: Metacritic's own page-title convention is
"<Title> Reviews - Metacritic" (confirmed identically on all 4), and
_strip_site_branding() only stripped the site name, leaving a bare
"Reviews" trailing word that _prefix_extension_is_subtitle() correctly
flagged as "not a real subtitle" (no separator) — a real regression
this session's own earlier RT false-positive fix introduced on the MC
side, never covered by that fix's unit tests. Fixed by also stripping a
trailing " Reviews" in _strip_site_branding(), the same boilerplate
treatment as the site name itself. A broader scan found 74 titles
dataset-wide with this exact shape (a real MC page fetched, mcUrl
cached, but no score) vs. 104 with a different, harder problem (no page
found at all — the direct-slug guess AND the search fallback both come
up empty, a separate, not-yet-fixed limitation, not addressed here).
Cleared all 74 to measure the fix's real impact via a live re-scrape —
NOT yet re-verified at the time of this commit, the next real run is
the actual test, same discipline as every prior round.

Run manually:   python3 trakt/scrape_show_ratings.py [batch_size]
GitHub Action:  .github/workflows/trakt-scrape-show-ratings.yml
"""

import json, re, sys, time, random, signal
from datetime import datetime, timedelta
from html import unescape
from pathlib import Path
from urllib.parse import quote

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / 'trakt' / 'data'
CACHE_FILE = DATA_DIR / 'scrapedShowRatings.json'
BATCH_SIZE = int(sys.argv[1]) if len(sys.argv) > 1 else 40
# Calibrated for RT originally (known aggressive bot protection); with RT
# now disabled, 3 real Metacritic-only test batches showed no sign of
# rate-limiting or blocking at all, so this can run faster. Still a real
# delay, not zero, since this is still a live third-party site.
MIN_DELAY = 3
MAX_DELAY = 6
# Hang protection (2026-11-27 incident: one run sat 120 minutes with no output
# and was killed by the workflow timeout, losing everything). Each title gets a
# hard wall-clock limit, and the whole run stops cleanly (saving the cache)
# before the workflow's own timeout can kill it.
PER_TITLE_LIMIT_S = 150
RUN_BUDGET_S = 90 * 60


class _TitleTimeout(Exception):
    pass


def _fresh_page(ctx, old):
    """After a timeout the page may be wedged mid-navigation; replace it."""
    try:
        old.close()
    except Exception:
        pass
    pg = ctx.new_page()
    pg.route('**/*.{png,jpg,jpeg,gif,webp,woff,woff2,ttf}', lambda r: r.abort())
    return pg


def _on_alarm(signum, frame):
    raise _TitleTimeout('per-title time limit hit')


RETRY_COOLDOWN_DAYS = 14   # same convention as scrape_ratings.py: a miss
                            # (not a permanent "no score exists") is retried
                            # after this long, a real score is cached forever

# RE-ENABLED after root-causing the real bug (see extract_rt_scores()'s
# docstring): the failure across all 3 prior attempts wasn't a wrong
# page or a scale-confusion bug (both already ruled out/fixed earlier) —
# it was the scraper accepting ANY aggregateRating block with
# bestRating==100 on the page, last-one-wins, with no check that the
# block's own `name` actually named the show being looked up. A show
# page can embed more than one such block (a "similar shows" rail is
# common). Fixed via name_field_matches_title() preferring a
# name-matched block, re-verified against 12 real, independently
# researched Tomatometer scores (12/12 matched within a few points —
# see the trakt-verify-rt.yml workflow run history) before being
# trusted here. rtAttempted (stamped on every cache write once RT is
# genuinely attempted, hit or miss) lets load_pending() backfill RT for
# titles that already had a real Metacritic score cached from the
# SCRAPE_RT=False era, without re-scraping Metacritic needlessly.
SCRAPE_RT = True

# Round 3 of the audience/user-score investigation. Rounds 1-2 (a real
# per-block name-matching fix, then two real structural hypotheses about
# where RT/MC embed audience data — a <score-board> element, a
# __NEXT_DATA__ blob) both verified cleanly against real pages: round 1
# fixed the critic score for real (12/12, then 93.8% in a 494-title
# production run); round 2's two extraction paths found NEITHER piece of
# markup present on any of 12 real pages checked, even though the critic
# score extracted fine from the same pages — ruling out "wrong element
# name" as cleanly as a positive result would have confirmed one. That
# leaves one real hypothesis neither prior round tested: the audience
# widget genuinely isn't in the DOM yet at the point this scraper reads
# it (`domcontentloaded` + a short fixed wait), regardless of what markup
# it eventually uses. HYDRATION_WAIT_MS bumps the settle wait several
# times longer, and _wait_for_hydration() additionally waits for network
# activity to go quiet (`networkidle`) before falling back to the fixed
# wait — a real signal that async/lazy-loaded content has had a chance
# to finish, not just "wait longer and hope." Bill's explicit go-ahead
# for this specific next step, after round 2's clean negative result was
# reported (this project's "no third blind attempt without checking in"
# discipline).
#
# REAL ROUND 3 RESULT (a 12-title verification run, same sample as
# rounds 1-2): also cleanly negative, and more conclusively so than
# round 2 — waiting longer (networkidle + a 6-9s floor, vs. round 2's
# fixed 2-4s) did NOT reveal a <score-board> tag or a __NEXT_DATA__
# script on any of the 12 real pages either; identical zero-signal
# result to round 2, ruling out "just needed more time to hydrate" as
# cleanly as round 2 ruled out "wrong element name entirely." Critic
# score held at 12/12 throughout, confirming the fetch itself works
# fine — this is specifically about where/whether RT and MC expose
# audience data, not a broken scrape. Three distinct, real technical
# hypotheses have now failed with concrete diagnostic evidence each
# time (not ambiguous "sometimes works" noise) — per this project's
# "no third blind attempt" rule, a 4th guess from training-data
# recollection isn't warranted; the actual next step would need real
# information (e.g. someone pasting real RT/MC page source) rather than
# another autonomous guess at markup this scraper still can't see.
#
# ROUND 4 (bot-detection diagnostic) and ROUND 4c (svg-unblock) both also
# came back clean negatives — see BOT_CHALLENGE_MARKERS/_page_diagnostics()
# below for round 4's real evidence (200 status, correct title, no
# challenge marker, full-size HTML on all 24 fetches — ruling out
# datacenter-IP degradation), and the RT resource-blocking comment in
# main() for round 4c (removing svg from the abort list, tested for real
# in round 6, made no difference). ROUND 6 (final, real 12-title run):
# RT audience still 0/8 matched against ground truth — a 5th distinct
# real hypothesis, cleanly disproven, on top of round 3's two. Per Bill's
# explicit "keep trying to figure it out" this was pursued past the
# original "no third blind attempt" checkpoint, but five concrete
# real-evidence negatives in a row is where autonomous guessing stops —
# RT audience is treated as a genuine ceiling of this approach from here.
HYDRATION_WAIT_MS = (6000, 9000)


def _wait_for_hydration(page):
    """Give a detail page real extra time to finish loading dynamic
    content before reading it — specifically aimed at whatever the
    audience/user-score widget needs that the critic score apparently
    doesn't (see HYDRATION_WAIT_MS's comment above for why this is being
    tried now). Tries `networkidle` first (waits until there's been no
    network activity for ~500ms) since that's a real signal an async
    fetch has actually completed, not just a fixed delay — some pages
    never truly go idle (an analytics beacon, a chat widget polling in
    the background), so a networkidle timeout is caught and treated as
    "waited as long as reasonably possible" rather than a failure; either
    way, a real fixed settle wait (much longer than the pre-round-3
    2-4s window) always runs afterward as a floor."""
    from playwright.sync_api import TimeoutError as PWTimeout
    try:
        page.wait_for_load_state('networkidle', timeout=8_000)
    except PWTimeout:
        pass
    page.wait_for_timeout(random.randint(*HYDRATION_WAIT_MS))


# Real, well-documented phrases these sites' own bot-challenge/interstitial
# pages are known to show, per real scraper write-ups (WebSearch, this
# session — "Pardon Our Interruption" is Rotten Tomatoes' own real
# interstitial page title for suspected-bot traffic; the rest are generic
# Cloudflare challenge-page markers many sites share). Checked as the
# leading alternative explanation for rounds 2-3's clean negative
# results: a scraper running from a cloud/datacenter IP (which is exactly
# what a GitHub Actions runner is) is a well-documented Cloudflare
# low-trust signal, and RT/MC could plausibly still serve a real,
# SEO-cacheable critic score to that traffic while withholding the
# client-injected audience widget specifically — which would explain
# "critic score always works, audience score never does, regardless of
# how long we wait" far more coherently than three unrelated markup
# guesses being wrong. This function doesn't fix anything by itself — it
# just makes that hypothesis checkable with real evidence on the next run
# instead of staying an unconfirmed theory.
BOT_CHALLENGE_MARKERS = [
    'pardon our interruption', 'just a moment', 'attention required',
    'checking your browser', 'cf-chl', 'cf_chl_opt', 'challenge-platform',
    'verify you are a human', 'unusual traffic',
]


def _page_diagnostics(response, html):
    """Real evidence for or against bot detection being why rounds 2-3
    found no audience data — not another guess at markup, a check on
    WHY the fetch itself might be getting a degraded response. Returns
    a dict: status (HTTP status code or None), title (the page's own
    <title> tag, truncated), botChallengeSignal (which marker phrase
    matched, if any, else None). A normal status (200) with a normal
    title and no challenge marker doesn't prove bot detection ISN'T
    happening (a silent content-stripping response wouldn't show any of
    these), but a challenge marker or an abnormal status/title would be
    a real, positive finding, not an assumption."""
    status = response.status if response else None
    title_m = re.search(r'<title[^>]*>(.*?)</title>', html, re.I | re.S)
    title = unescape(title_m.group(1)).strip()[:120] if title_m else None
    html_lower = html.lower()
    signal = next((m for m in BOT_CHALLENGE_MARKERS if m in html_lower), None)
    return {'status': status, 'title': title, 'botChallengeSignal': signal, 'htmlLength': len(html)}


def load_cache():
    if CACHE_FILE.exists():
        return json.load(open(CACHE_FILE))
    return {}


def save_cache(cache):
    json.dump(cache, open(CACHE_FILE, 'w'), indent=1)
    with open(CACHE_FILE, 'a') as f:
        f.write('\n')


def is_unreleased(release_date):
    """A title with a known future release/air date can't have a real
    critic score yet, no matter what a scrape returns for it — a
    confirmed real bug in the wild (a full data-quality analysis pass
    found 3 unreleased titles, Cupertino/Neagley/Crystal Lake, each with
    an implausible 93-97 "critic score" despite zero episodes having
    aired; cross-checked against real outside sources, which confirmed
    none of the three has any critic reviews yet). Root cause not fully
    pinned down without live access to the actual page (this sandbox
    can't fetch metacritic.com directly), but the leading hypothesis is
    an "anticipation"/hype-poll widget on the pre-release page getting
    misread as a critic aggregateRating by scrape_metacritic()'s JSON-LD
    parser, which assumes a missing bestRating means a 0-100 critic
    scale rather than treating it as ambiguous. Rather than chase the
    exact parsing bug blind, this is a robust plausibility gate at the
    point of use: any score for a title we already know hasn't aired yet
    is impossible on its face and discarded regardless of source."""
    if not release_date:
        return False
    try:
        return datetime.strptime(release_date, '%Y-%m-%d') > datetime.utcnow()
    except ValueError:
        return False


def page_imdb_matches(expected_imdb_id, html_content):
    """Cross-check Metacritic's own IMDb reference against the IMDb id
    already known for this title (every title reaching this scraper is
    OMDb-eligible, which itself requires a resolved IMDb id — see
    load_pending()) — an exact-id comparison, not fuzzy text matching, so
    it's a much harder signal than page_title_matches() below.

    Built after a real production run exposed that title/date checking
    alone isn't sufficient: a full re-scrape (447 titles, after
    page_title_matches()/extract_metascore() first shipped) still landed
    the exact same wrong scores on 6 of the 9 originally-confirmed-wrong
    titles (Elway, Ambitions, The Agency, Lost in Space, Perry Mason,
    Legends) — the guessed wrong page for each apparently doesn't state
    an explicit conflicting year anywhere in its <title> or JSON-LD, so
    that check had nothing to act on. An id is a much smaller surface for
    a "looks right but isn't" false negative than a human-readable title
    string.

    Scans the raw page HTML for ANY imdb.com/title/ttNNNNNNN reference
    rather than depending on one specific markup location (an infobox
    link, a JSON-LD sameAs field, etc.) — this sandbox can't fetch a real
    page to know exactly where Metacritic embeds it, so a generic scan is
    the more robust choice over guessing one exact selector/field.

    Returns True (a matching id was found — treat as strongly confirmed,
    the caller may skip the softer title check entirely), False (an id
    was found and it does NOT match — a confirmed wrong page, reject
    regardless of what the title check would say), or None (no IMDb id
    found anywhere on the page — can't verify this way, caller should
    fall back to page_title_matches())."""
    if not expected_imdb_id:
        return None
    ids_found = set(re.findall(r'imdb\.com/title/(tt\d+)', html_content))
    if not ids_found:
        return None
    return expected_imdb_id in ids_found


def page_title_matches(expected_title, expected_year, html_content):
    """Verify the fetched page's own <title> tag plausibly refers to the
    title being looked up, not a different work landed via the direct-
    URL-slug-guess strategy (see scrape_metacritic()'s docstring — that
    strategy has no built-in confirmation step at all). A real, confirmed
    bug found by a full data-quality audit: guessing
    metacritic.com/tv/lost-in-space/ silently resolved to a DIFFERENT
    "Lost in Space" page than the 2018 reboot actually being tracked
    here, landing a fabricated Metascore of 93 vs. the real 2018 reboot's
    actual 58 (verified against real outside sources) — the exact same
    failure hit /tv/perry-mason/ (96 vs. the real perry-mason-2020's 68)
    and /tv/the-agency/ (97 vs. the real the-agency-2024's "Generally
    Favorable" band, nowhere near 97). All three are reboots/remakes that
    share a bare title with an older, unrelated work — the same title-
    collision failure shape resolve_titles.py's is_confident_match() was
    already built to guard against on the manual-resolution side of this
    pipeline, just missing here on the scraping side until now.

    Deliberately asymmetric, and only ever rejects on a POSITIVE
    conflict — an earlier version of this function required a year to be
    present in the title for anything under 15 normalized characters,
    which sounded like the same discipline is_confident_match() uses,
    but a unit test replaying real confirmed-good matches (The Boys,
    Fleabag, Squid Game, Ambitions — none of which show a year in their
    real Metacritic <title>, since none of them actually collide with an
    older same-named work) immediately caught it as wrong: it would have
    silently discarded a large share of genuinely correct short-title
    matches, not just the real bad ones. A title with no collision risk
    simply never gets a year suffix at all, so requiring one can't tell
    "no collision" apart from "wrong page" — only an explicit,
    disagreeing year can.

    Returns True (title matches, and either no year is stated or it
    agrees), False (confirmed mismatch — either the title itself doesn't
    match, or the page states an explicit year that conflicts with the
    one expected — the caller should discard the result, same as a real
    miss), or None (couldn't check at all — no <title> tag found —
    caller should fall back to the pre-existing, unverified behavior
    rather than discard a possibly-good result on a technicality).

    The actual match logic (beyond the franchise-prefix retry mentioned
    above) lives in the shared _title_plausibly_matches() — see its own
    docstring for the length-ratio + subtitle-extension guard added
    after an Aug 2026 audit found raw containment alone was accepting
    short, generic titles ("The Bureau," "GLOW," "Invasion," "Power,"
    "Lost," "Girls," "Brotherhood," "FROM") matched to unrelated, much
    longer titles that merely happened to contain them as a substring —
    the exact same real bug this function's per-page check shares with
    name_field_matches_title()'s per-block check, now fixed in one
    shared place so it can't drift back out of sync between the two. A
    review site's own <title> also carries real branding text (" |
    Rotten Tomatoes" etc.) that would otherwise inflate the "longer"
    side of that ratio for every page regardless of whether the title
    itself is a real match — _strip_site_branding() removes it first."""
    m = re.search(r'<title[^>]*>(.*?)</title>', html_content, re.I | re.S)
    if not m:
        return None
    page_title = unescape(m.group(1))
    page_title_clean = _strip_site_branding(page_title)
    if not _title_plausibly_matches(expected_title, page_title_clean):
        return False
    if expected_year:
        year_match = re.search(r'\((\d{4})\)', page_title)
        if year_match and int(year_match.group(1)) != int(expected_year):
            return False
    return True


def extract_next_data_user_score(html):
    """Metacritic's real site is a Next.js app, which server-renders the
    full page props into a <script id="__NEXT_DATA__"
    type="application/json"> blob regardless of client-side hydration —
    a real, specific hypothesis for a pattern the actual 406-title
    production Metacritic backfill run surfaced: extract_metascore()'s
    JSON-LD scan reliably finds a critic Metascore block (bestRating==
    100) but never once found a user-score block (bestRating==10) across
    the whole run, despite a real user score genuinely existing for most
    titles on Metacritic's own page. MC may simply not duplicate the
    user score into schema.org markup at all, only into this Next.js
    props blob (the same theory that motivated RT's <score-board>
    extraction just above — a critic-only schema.org block alongside a
    separate audience number that never made it into that format).

    Doesn't assume one exact key shape (the real props schema isn't
    known with confidence without live page access) — tries a few
    plausible key patterns and reports which one (if any) matched, so a
    real run's job log gives concrete evidence either way rather than a
    bare "still didn't find it." A candidate value above 10 is treated
    as a non-match (MC's user score is natively 0-10, one decimal) not a
    different scale to rescale — the same "never guess-convert an
    ambiguous value" rule as everywhere else in this file.

    REAL RESULT (a 12-title verification run, see verify_rt_sample.py):
    disproven cleanly, not just still-empty — nextDataFound was False on
    ALL 12 titles, meaning the fetched Metacritic page has no
    <script id="__NEXT_DATA__"> tag at all in this fetch strategy
    (domcontentloaded + a short settle wait). Either this specific
    hypothesis about MC's stack/markup is wrong, or the tag genuinely
    isn't present until later client-side hydration this scraper doesn't
    wait for. Left in place since it's a pure no-op when absent (never
    overrides a value found elsewhere), but NOT trusted for a bulk
    backfill — a second real, different technical approach (e.g. waiting
    for networkidle or a specific selector) would be a 3rd distinct
    attempt at this exact problem and should get an explicit go-ahead
    rather than another autonomous guess, per this project's own
    "no third blind attempt" discipline (see extract_score_board_scores()
    and extract_metascore()'s own histories for why that discipline
    exists).

    Returns (user_score_0_to_100_or_None, debug_dict)."""
    debug = {'nextDataFound': False, 'matchedPattern': None, 'blobLength': None}
    m = re.search(r'<script id="__NEXT_DATA__"[^>]*>(.*?)</script>', html, re.S)
    if not m:
        return None, debug
    blob = m.group(1)
    debug['nextDataFound'] = True
    debug['blobLength'] = len(blob)
    patterns = [
        ('userScoreSummary.score', r'"userScoreSummary"\s*:\s*\{[^}]*?"score"\s*:\s*"?(\d+(?:\.\d+)?)"?'),
        ('userScore', r'"userScore"\s*:\s*"?(\d+(?:\.\d+)?)"?'),
        ('user_score', r'"user_score"\s*:\s*"?(\d+(?:\.\d+)?)"?'),
    ]
    for name, pat in patterns:
        um = re.search(pat, blob)
        if um:
            val = float(um.group(1))
            if val <= 10:
                debug['matchedPattern'] = name
                return round(val * 10), debug
    return None, debug


def extract_user_score_title_attr(html):
    """REAL, VERIFIED extraction path — found via round 4b's word-
    presence diagnostic (not a guess): Metacritic's real page embeds the
    user score as a `title` attribute on a score element:
    `title="User score X.X out of 10"`. Confirmed against real,
    independently-researched ground truth on a live 12-title run (all 8
    checkable titles matched: WandaVision 7.1, Chernobyl 9.1, Band of
    Brothers 9.3, Mare of Easttown 8.4, The Last Dance 8.8 vs. a real
    ~8.6, Baby Reindeer 7.3, Sharp Objects 7.3, Normal People 8.4 vs. a
    real ~8.3 — exact or within normal review-count drift on every one).

    A second, decoy occurrence — `title="User score null out of 10"` —
    also appears on every real page checked (most likely a not-yet-rated
    widget for the current, logged-out viewer). The regex requires a
    real digit, so it can never match the null decoy; `re.search()`
    returns the FIRST match in document order, which was the real value
    on every one of the 12 real pages checked (the null decoy always
    appeared later in the page) — not guaranteed by construction, so
    still logged as a real risk rather than assumed safe forever, but
    matching real production behavior as observed.

    Supersedes extract_next_data_user_score() as the primary source
    (that function's own hypothesis — a __NEXT_DATA__ Next.js props
    blob — was cleanly disproven by the same real run: nextDataFound
    was False on all 12 pages checked). extract_next_data_user_score()
    is kept as a harmless secondary fallback, not removed, in case a
    future Metacritic redesign brings that pattern back."""
    m = re.search(r'title="User score (\d+(?:\.\d+)?) out of 10"', html)
    if not m:
        return None
    return round(float(m.group(1)) * 10)


def extract_metascore(html, title, year, imdb_id=None):
    """Parses a fetched Metacritic page's raw HTML for a critic Metascore
    and/or user score. Pulled out of scrape_metacritic() into its own
    pure function (no Playwright dependency) specifically so it's
    directly unit-testable against synthetic HTML — the same discipline
    resolve_titles.py's is_confident_match() already gets, applied here
    after a full data-quality audit found this exact code path producing
    confirmed-wrong scores for several real titles (see
    page_title_matches()'s docstring). Returns (metascore, userScore,
    debug, metascoreCount), either score possibly None; debug reports the
    __NEXT_DATA__ extraction's own findings regardless of outcome (see
    extract_next_data_user_score()). metascoreCount is the real critic
    review/rating count backing the Metascore when the JSON-LD block
    exposed one, else None (never guessed — no count field on the page
    is a different, weaker signal than a confirmed low count, and this
    function's own callers must be able to tell the two apart rather
    than treating "unknown" as "zero"). There's no equivalent count for
    the user score (userScore) — extract_user_score_title_attr()'s
    `title="User score X.X out of 10"` attribute has no adjacent count
    in its own markup, and no further extraction attempt was made here
    per this project's "no third blind attempt without a go-ahead"
    discipline (see this function's own module docstring history)."""
    metascore = user_score = None
    # Captures the SAME ratingCount/reviewCount value that's already being
    # computed a few lines below (originally used only as a fabrication
    # guard, then discarded) — set only at the exact point the critic
    # Metascore itself is accepted, so this can never be confused with a
    # count belonging to a DIFFERENT, rejected block. No new extraction
    # risk: this is capturing a number this function already had in hand.
    metascore_count = None
    # Round 5, a real production re-scrape this session: rounds 3 and 4
    # (the ratingCount=0 guard, then the exact-97/98 guard) were BOTH
    # verified live and BOTH found not working — Elway/Ambitions/Thieves'
    # Highway/Kyle XY all came back with the exact same wrong scores a
    # second time, guards live and all. Root cause, found by re-reading
    # this function's own control flow rather than guessing at a 5th
    # content heuristic: when a guard above does `continue`, it correctly
    # skips setting `metascore` from THIS aggregateRating block — but the
    # regex fallback below (`if metascore is None: ...`) doesn't know a
    # value was deliberately rejected versus never found at all, and
    # re-scans the ENTIRE raw HTML for any text matching "Metascore: NN"
    # — which finds the identical fabricated number rendered as plain
    # text elsewhere on the same page, completely bypassing every content
    # guard above it. This `rejected` flag is the actual fix: any guard
    # that deliberately discards a candidate value now also sets it, and
    # the regex fallback is skipped entirely when set — a considered "no,"
    # not a "we don't know, keep looking."
    rejected = False
    for ld_raw in re.findall(r'<script[^>]*type="application/ld\+json"[^>]*>(.*?)</script>', html, re.S):
        try:
            obj = json.loads(ld_raw)
            objs = obj if isinstance(obj, list) else [obj]
            for o in objs:
                if not isinstance(o, dict):
                    continue
                ar = o.get('aggregateRating')
                if ar and ar.get('ratingValue'):
                    # Cross-check the SAME object's own date field
                    # against the year expected, when both are present —
                    # more reliable than the <title>-tag check below
                    # since it's structured data tied directly to the
                    # entity that produced this aggregateRating, not a
                    # human-facing string that may or may not mention a
                    # year at all. Same asymmetric rule as
                    # page_title_matches(): only a positive, explicit
                    # conflict disqualifies — a missing date field can't
                    # tell "no collision" apart from "wrong page," so it
                    # falls through unchanged.
                    own_date = o.get('datePublished') or o.get('startDate')
                    if year and own_date:
                        dm = re.match(r'(\d{4})', str(own_date))
                        if dm and int(dm.group(1)) != int(year):
                            continue
                    # Two content guards, both real-data-audit findings this
                    # session (Elway/Ambitions/Thieves' Highway/Kyle XY all
                    # scraped a suspiciously high score from their own
                    # correct page despite having zero real critic reviews,
                    # confirmed via WebSearch): (1) reject when the JSON-LD's
                    # own ratingCount/reviewCount is explicitly present and
                    # zero; (2) reject a Metascore of exactly 97 or 98 with
                    # no real count to back it — every score >=90 in the
                    # real cache that landed on exactly 97 or 98 turned out
                    # fabricated, while every genuine acclaimed title lands
                    # at 90-95, never exactly 97/98. Both asymmetric like
                    # every guard here: an absent count can't tell "no
                    # reviews" from "count just isn't emitted," so it never
                    # blocks a title that lacks the count field entirely.
                    count = ar.get('ratingCount')
                    if count is None:
                        count = ar.get('reviewCount')
                    val = float(ar['ratingValue'])
                    best = ar.get('bestRating')
                    best_num = float(best) if best not in (None, '') else None
                    if best_num == 100 or best_num is None:
                        candidate = round(val)
                        if (count is not None and int(count) == 0) or (candidate in (97, 98) and count is None):
                            # Confirmed live this session: simply skipping
                            # the assignment here used to still let the
                            # regex fallback below re-find this exact same
                            # fabricated number elsewhere in the raw page
                            # text — both content guards above were
                            # verified working in isolation but verified
                            # NOT working end-to-end for that reason, twice,
                            # against real re-scrapes. `rejected` closes
                            # that hole: a deliberate rejection here now
                            # means "no," not "keep looking."
                            rejected = True
                            continue
                        metascore = candidate
                        metascore_count = int(count) if count is not None else None
                    elif best_num == 10:
                        user_score = round(val * 10)
        except Exception:
            pass

    if metascore is None and not rejected:
        mm = re.search(r'Metascore["\s:]+(\d{1,3})\b', html)
        if mm:
            metascore = int(mm.group(1))

    # Real, verified extraction path (round 4c) — the `title="User score
    # X.X out of 10"` attribute, confirmed against real ground truth on
    # a live 12-title run (see extract_user_score_title_attr()'s
    # docstring). This is now the primary source for the user score.
    if user_score is None:
        user_score = extract_user_score_title_attr(html)

    # Second, independent extraction path for the user score — always
    # run and logged regardless of whether the paths above already found
    # one, so a real job log shows the real comparison. Its own
    # hypothesis (a __NEXT_DATA__ blob) was disproven by the same round-4
    # run that found the title-attribute path above, but kept as a
    # harmless secondary fallback rather than removed.
    nd_user_score, nd_debug = extract_next_data_user_score(html)
    if user_score is None:
        user_score = nd_user_score

    # Round 4b (same reasoning as extract_rt_scores()'s equivalent
    # check): does the word "user score" appear ANYWHERE in the real
    # page HTML at all, regardless of shape — a purely observational
    # check, not another extraction guess.
    usr_word_matches = re.findall(r'.{0,25}user\s*score.{0,40}', html, re.I)
    nd_debug['userScoreWordContext'] = usr_word_matches[:5] if usr_word_matches else \
        'DOES NOT APPEAR ANYWHERE ON THE PAGE'

    # Confirm the page we actually landed on is the title we meant to
    # look up before trusting anything scraped from it. Try the hard
    # signal first (an exact IMDb id match, per page_imdb_matches()'s
    # docstring — built after a real production run showed the softer
    # title/date check alone wasn't sufficient); an id match is treated
    # as authoritative and skips the title check entirely, an id
    # mismatch rejects immediately regardless of what the title check
    # would say, and "no id found at all" falls back to the pre-existing
    # title/date check unchanged.
    if metascore is not None or user_score is not None:
        imdb_check = page_imdb_matches(imdb_id, html)
        if imdb_check is False:
            return None, None, nd_debug, None
        if imdb_check is None and page_title_matches(title, year, html) is False:
            return None, None, nd_debug, None

    return metascore, user_score, nd_debug, metascore_count


def _in_cooldown(entry):
    """A real score is permanent; a total miss is retried after
    RETRY_COOLDOWN_DAYS — the same one-off-failure-vs-real-no-data
    distinction scrape_ratings.py already makes for Amazon. Factored out
    of is_cached_done() so load_pending() can reuse it for the
    MC-specific "still worth retrying" check independent of RT.

    A third state exists beyond "found" and "on cooldown": entry.get(
    'confirmedNoCoverage') — set by hand (not by this script) when a
    human directly checked RT/MC's own site and confirmed no page exists
    for a title at all, stronger evidence than a scraper miss (which
    could still be a URL-guessing gap this file's own history has
    repeatedly found real fixes for). load_pending() checks this flag
    directly rather than through this function, since it needs to
    override needsMC/needsRT permanently — RETRY_COOLDOWN_DAYS would
    otherwise put the title back in the queue forever, re-attempting a
    site a human already confirmed has nothing to find."""
    if entry is None:
        return False
    checked_at = entry.get('checkedAt')
    if not checked_at:
        return False
    try:
        age = datetime.utcnow() - datetime.strptime(checked_at, '%Y-%m-%d')
    except ValueError:
        return False
    return age < timedelta(days=RETRY_COOLDOWN_DAYS)


def is_cached_done(entry):
    """A real score (rt or mc found) is permanent. A total miss is on
    cooldown for a while before being retried."""
    if entry is None:
        return False
    if entry.get('rottenTomatoes') is not None or entry.get('metacritic') is not None:
        return True
    return _in_cooldown(entry)


def load_pending(cache):
    """Every OMDb-enriched title, gated by needsMC/needsRT below rather
    than by whether OMDb already answered the CRITIC score — a real
    eligibility bug fixed in a later session than this function's
    original design: OMDb's API never returns rtAudience/metacriticUser
    for ANYTHING, movie or show, so a title skipped here purely because
    OMDb already had a critic score (271 titles found live, 267 of them
    movies — ~98% of all movies) could never get a real audience score
    either, even though the exact same RT/MC page fetch that finds the
    critic score also carries the audience score right next to it. No
    extra network cost from including these: scrape_rt()/
    scrape_metacritic() already parse both scores off the one page
    fetch regardless of which one the caller actually needed, so
    widening eligibility here is free, not a bigger scrape. A title
    with no OMDb record at all yet is still out of scope (enrich_omdb.py
    needs to run first; title/year for the search query come from
    enrichedMetadata.json, which every title here already has by
    construction).

    Each returned title carries needsMC/needsRT so main() knows exactly
    what to (re)scrape — critically, a title whose Metacritic score is
    already real and cached does NOT get needsMC=True just because it
    also needs an RT backfill (see below), so main() never re-touches an
    already-good MC value. needsRT is gated on rtAttempted, a stamp
    added to every cache write once RT is genuinely attempted (hit or
    miss) — this makes the RT-was-disabled-for-a-while backfill
    self-limiting: a title only ever needs one real RT attempt, and
    every already-cached MC-only entry from the SCRAPE_RT=False era
    naturally gets exactly one such attempt across however many runs it
    takes, never repeatedly.

    needsMC is gated the same way on mcUserAttempted, a stamp added
    whenever MC is genuinely attempted — added when
    extract_user_score_title_attr() (the real, verified Metacritic
    user-score fix) shipped, since hundreds of entries already had a
    real critic `metacritic` score cached (permanently "done" under the
    original gate) but had never once had a real attempt at the sibling
    `metacriticUser` field, which didn't exist as an extractable value
    until this fix. Without this stamp, those entries would never be
    revisited — the original gate only ever re-checks a title whose
    critic score itself is still missing. Same self-limiting shape as
    rtAttempted: one real attempt per title, ever, whether or not that
    attempt actually finds a user score (some titles genuinely have too
    few MC user ratings for one to exist).

    needsRT additionally checks rtAudienceAttempted, the exact same
    backfill-gap fix applied to the RT side once
    extract_media_scorecard_json() (round 7's real, verified RT
    audience-score fix) shipped: virtually every title already had
    rtAttempted stamped from the many production runs before this fix
    existed, so without this second stamp the original rtAttempted-only
    gate would mark every one of them permanently done and
    rtAudience would never backfill for any already-scraped title, only
    brand-new ones. One real attempt per title, ever, same as the other
    two stamps.

    mcCountAttempted/rtCountAttempted (Bill: "yes fix it" on the real,
    previously-mis-assessed audience-score-no-sample-size-guard finding)
    are the same backfill-gap fix a third time: metacriticCount/
    rtCriticCount didn't exist as extractable values until this session
    persisted the review count extract_metascore()/extract_rt_scores()
    were already computing internally (as a fabrication guard) but had
    never returned outward. Every already-cached title gets exactly one
    more visit to backfill these two new fields, at no extra network
    cost — the same page fetch that already finds the score also carries
    the count right next to it. This does NOT extend to a real count for
    metacriticUser or rtAudience — neither extraction path that supplies
    those two scores exposes an accessible count, and no new extraction
    was attempted to find one, per this project's "no third blind
    attempt without a go-ahead" discipline (see extract_metascore()'s own
    module-docstring history)."""
    omdb = json.load(open(DATA_DIR / 'omdbMetadata.json')) if (DATA_DIR / 'omdbMetadata.json').exists() else {}
    enriched = json.load(open(DATA_DIR / 'enrichedMetadata.json')) if (DATA_DIR / 'enrichedMetadata.json').exists() else {}

    titles = []
    seen = set()
    # manualRatings.json: real ratings Bill gave in-app instead of via a Trakt
    # export (mergeManualRatings() in engine.js folds them into library for
    # scoring). Missing here, 44 of its 48 titles never got OMDb data.
    for name in ('watchlist.json', 'library.json', 'manualRatings.json', 'candidatePool.json'):
        p = DATA_DIR / name
        if not p.exists():
            continue
        for t in json.load(open(p)).get('titles', []):
            key = t.get('titleKey')
            if not key or key in seen:
                continue
            omdb_entry = omdb.get(key)
            if not omdb_entry:
                continue  # not OMDb-enriched yet, out of scope for this script
            meta = enriched.get(key, {})
            title = meta.get('title') or t.get('title')
            year = meta.get('year') or t.get('year')
            if not title:
                continue
            seen.add(key)

            cached = cache.get(key)
            # confirmedNoCoverage overrides the cooldown-retry logic below
            # entirely — a real, hand-verified "no page exists on this
            # site at all" (see its own comment near _in_cooldown()) is
            # stronger evidence than a scraper miss, and shouldn't keep
            # re-entering the queue every RETRY_COOLDOWN_DAYS forever.
            needs_mc = not (cached and cached.get('confirmedNoCoverage')) and (
                cached is None
                or not cached.get('mcUserAttempted')
                # Same backfill-gap shape as mcUserAttempted/rtAudienceAttempted
                # themselves: metacriticCount didn't exist as an extractable
                # value until this fix shipped, so an already-"done" title
                # (real metacritic score already cached) still needs exactly
                # one more visit to capture the count that now rides along
                # with the same page fetch, at no extra network cost.
                or not cached.get('mcCountAttempted')
                or (cached.get('metacritic') is None and not _in_cooldown(cached))
            )
            needs_rt = SCRAPE_RT and not (cached and cached.get('confirmedNoCoverage')) and (
                cached is None
                or not cached.get('rtAttempted')
                or not cached.get('rtAudienceAttempted')
                or not cached.get('rtCountAttempted')  # same backfill-gap reasoning as mcCountAttempted above
                # Real bug found 2026-10-01: once all 3 "attempted" stamps
                # above are set, this gate used to go permanently False
                # regardless of whether rottenTomatoes itself ever actually
                # resolved to a real score - MC's sibling gate (needs_mc,
                # above) already retries a null value after the cooldown
                # via this exact clause; RT never had the equivalent. Found
                # via a real production incident: a 120-min timeout run the
                # same day scraped a null RT for 10 well-known, definitely-
                # scored titles (Shōgun, Spotlight, TÁR, Sinners, Steve Jobs,
                # The Iron Claw, Smile, The Crash, Sugar, Super Pumped) -
                # almost certainly a transient site/rate-limit issue, not a
                # real "no coverage" result - and without this clause those
                # 10 would have been stuck at null forever, not just for the
                # 14-day cooldown.
                or (cached.get('rottenTomatoes') is None and not _in_cooldown(cached))
            )
            if not needs_mc and not needs_rt:
                continue  # fully resolved already (or a fresh miss still on cooldown)

            release_date = meta.get('releaseDate') or meta.get('firstAirDate')
            # Every title reaching this point is OMDb-eligible (checked
            # above), which itself requires a resolved IMDb id — so this
            # should be present for essentially every title, from either
            # the raw Trakt export (library/watchlist) or TMDB's
            # external_ids backfill (candidatePool stubs, which have no
            # ids.imdb of their own). Threaded through to
            # page_imdb_matches() for a real, verified fix — see its
            # docstring.
            imdb_id = t.get('ids', {}).get('imdb') or meta.get('imdbId')
            titles.append({'titleKey': key, 'type': t.get('type'), 'title': title, 'year': year,
                            'releaseDate': release_date, 'imdbId': imdb_id,
                            'needsMC': needs_mc, 'needsRT': needs_rt})

    return titles


# ── Rotten Tomatoes ──────────────────────────────────────────────────────

def _strip_franchise_prefix(title):
    """Strip a leading franchise/possessive prefix TMDB's title carries
    that a review site's own on-page branding often doesn't: "Marvel's
    Jessica Jones" -> "Jessica Jones", "Star Wars: Andor" -> "Andor",
    "SAS: Rogue Heroes" -> "Rogue Heroes", "Tyler Perry's The Oval" ->
    "The Oval". Returns None when no such pattern is found, so callers
    can tell "nothing to strip" apart from "stripped to empty" and skip
    a pointless retry rather than treat the input unchanged.

    Found via a real 34-title production run (Aug 2026): 8 of the titles
    that came back with a real, verified-via-WebSearch score sitting on
    the page (Marvel's Jessica Jones: a real 83% Tomatometer, JSON-LD
    `name` literally "Marvel - Jessica Jones") were being rejected by
    page_title_matches()/name_field_matches_title() purely because those
    functions required the FULL stored title to appear as a substring of
    the page's own title/name field — a one-directional check that a
    review site's shorter, prefix-dropped branding can never satisfy no
    matter how correct the page is. See both functions' own comments for
    where this is used as a fallback, never a replacement, for the
    original full-title check."""
    if not title:
        return None
    m = re.match(r"^.+?'s\s+(.+)$", title)
    if m:
        return m.group(1)
    m = re.match(r'^[^:]+:\s*(.+)$', title)
    if m:
        return m.group(1)
    return None


def _strip_site_branding(raw_title):
    """RT/Metacritic's own <title> tag appends site branding after a
    separator (e.g. "The Bureau of Magical Things | Rotten Tomatoes",
    "Marvel - Jessica Jones | Rotten Tomatoes") — strip a trailing site-
    name segment (case-insensitive) before running any length- or
    extension-based comparison against it, so real branding text can't
    inflate the "longer" side of a length ratio or get mistaken for a
    genuine subtitle continuation. A no-op when no such suffix is
    present.

    A real, confirmed regression found via a live re-scrape (Aug 2026):
    Metacritic's own page-title convention is "<Title> Reviews -
    Metacritic" (e.g. "American Sniper Reviews - Metacritic", confirmed
    identically across 4/4 real movie samples checked) — the site-name
    strip alone left a bare "Reviews" trailing word, which
    _prefix_extension_is_subtitle() then correctly flagged as "not a
    real subtitle" (no colon/dash/paren separator), discarding a
    genuinely correct, fully-extracted result (the real user score was
    sitting right in the page HTML). "Reviews" is exactly the same kind
    of site boilerplate as the site name itself, not part of any real
    title, so it's stripped the same way, after the site-name strip."""
    if not raw_title:
        return raw_title
    stripped = re.sub(r'\s*[|\-–—]\s*(Rotten Tomatoes|Metacritic)\s*$', '', raw_title, flags=re.I).strip()
    stripped = re.sub(r'\s+Reviews\s*$', '', stripped, flags=re.I).strip()
    return stripped


def _plausible_length_ratio(a_norm, b_norm, threshold=0.45):
    """Does a normalized substring match still look like plausibly the
    same title, or is one side so much shorter than the other that bare
    containment can't tell "the same show" from "a short, generic title
    that happens to sit inside a much longer, unrelated one"?

    A real, confirmed bug found via a broader Aug 2026 audit of already-
    scraped RT scores: at least 8 titles (The Bureau/The Bureau of
    Magical Things, Girls/The Sex Lives of College Girls, Power/The Lord
    of the Rings: The Rings of Power, Brotherhood/Fullmetal Alchemist:
    Brotherhood, Lost/Dan Brown's The Lost Symbol, FROM/How to Get to
    Heaven from Belfast, GLOW/Glow Up, Invasion/Secret Invasion) all
    passed the old containment-only check purely because a short,
    generic stored title happened to be a literal substring of a much
    longer, completely unrelated title — a real risk this session's
    RT_SEARCH_CANDIDATES multi-candidate search measurably increased
    exposure to, since a lower-ranked search result is more likely to be
    wrong AND more likely to coincidentally satisfy a loose substring
    check than RT's own top-ranked result ever was.

    Threshold derived from the real evidence on both sides, not guessed:
    every confirmed-bad ratio topped out at 0.38 ("brotherhood" vs.
    "fullmetalalchemistbrotherhood"); the one legitimate short/long pair
    found in the same audit ("thiscityisours" vs.
    "thiscityisoursacrimefamilysaga", a real subtitle) sits at 0.467 —
    0.45 sits between them. NOT sufficient on its own for every bad
    case found (GLOW/Glow Up at 0.667 and Invasion/Secret Invasion at
    0.571 both clear this bar) — see _prefix_extension_is_subtitle() for
    the second, complementary guard that catches those two."""
    if not a_norm or not b_norm:
        return False
    shorter, longer = sorted((len(a_norm), len(b_norm)))
    return (shorter / longer) >= threshold


def _raw_squash(s):
    """Lowercase + collapse whitespace, but keep punctuation intact —
    unlike the alnum-only norm() used everywhere else in this file for
    the containment/ratio checks, this preserves subtitle separators
    (colon, dash, parens) so _prefix_extension_is_subtitle() can inspect
    the actual boundary character where a shorter title stops and a
    longer one continues."""
    return re.sub(r'\s+', ' ', (s or '').strip().lower())


def _prefix_extension_is_subtitle(a_raw, b_raw):
    """Whichever of a_raw/b_raw is a case-insensitive, whitespace-
    collapsed PREFIX of the other: is the remainder a genuine subtitle
    continuation (starts with a real separator — colon, dash, or an
    open paren) rather than a bare extra word tacked on with nothing but
    a space?

    This is the guard that catches the two confirmed-bad RT matches
    _plausible_length_ratio() alone can't: GLOW matched to the unrelated
    "Glow Up" (a bare extra word, no separator — returns False here) and
    Invasion matched to the unrelated "Secret Invasion" (not a prefix
    relationship at all — "Invasion" is a SUFFIX, not a prefix, of
    "Secret Invasion" — returns None here). A real, genuine subtitle
    match ("This City Is Ours" / "This City Is Ours: A Crime Family
    Saga") returns True.

    Deliberately does NOT accept a suffix-position match on its own —
    "Brotherhood" is technically a suffix of "Fullmetal Alchemist:
    Brotherhood" in the exact same colon-subtitle shape as the
    legitimate case above, but is a real confirmed-wrong match (an
    unrelated anime) — there is no way to tell a genuine subtitle apart
    from an unrelated show's subtitle happening to equal a different
    real show's whole title, so only a PREFIX-position extension is
    ever trusted; a franchise title whose page name drops a
    possessive/colon PREFIX (e.g. "Marvel's Jessica Jones" -> a page
    named "Marvel - Jessica Jones") is handled entirely by the separate,
    narrower _strip_franchise_prefix() fallback in _title_plausibly_
    matches() below, not by this function.

    Returns True (confirmed subtitle-shaped extension), False (a bare
    extra word — reject), or None (neither is a prefix of the other at
    all — a suffix/middle-substring relationship, unconfirmed — caller
    should treat this as a reject too, not just "unverified")."""
    a, b = _raw_squash(a_raw), _raw_squash(b_raw)
    if not a or not b:
        return None
    if a == b:
        return True
    shorter, longer = (a, b) if len(a) <= len(b) else (b, a)
    if not longer.startswith(shorter):
        return None
    rest = longer[len(shorter):].lstrip()
    if not rest:
        return True
    if rest[0] not in ':-–—(':
        return False
    if rest[0] == '(':
        # A parenthetical is only a safe "subtitle" when it ISN'T a bare
        # year — a real, confirmed live gap found via extract_rt_scores()'s
        # own unit tests: RT disambiguates two same-named shows with a
        # parenthetical release year exactly the way "Lost in Space
        # (1965)" vs. the 2018 reboot already required a dedicated year
        # check elsewhere (page_title_matches()'s expected_year param) —
        # but that check isn't available here (this function never sees a
        # year), so a name like "The Bureau (2009)" must NOT be accepted
        # as a safe extension of "The Bureau" just because it starts with
        # an open paren; it's the disambiguator itself, not a subtitle.
        if re.match(r'\(\d{4}\)?(\s|$)', rest):
            return False
    return True


def _title_plausibly_matches(expected_title, candidate_text):
    """Shared identity-matching core for page_title_matches() and
    name_field_matches_title() — normalized-substring containment,
    gated by _plausible_length_ratio() + _prefix_extension_is_subtitle()
    when the two aren't an exact match, plus a narrower fallback that
    retries with expected_title's franchise/possessive prefix stripped
    (see _strip_franchise_prefix()) for the real, curated case where a
    review site's own title/name drops that prefix — that fallback
    keeps its own, looser ratio-only guard rather than the prefix/
    subtitle check, since it only ever fires on a specific, curated
    prefix pattern and only ever loosens toward a MORE specific, shorter
    string, never a generic one, so it can't turn a genuinely different
    show into a false match on its own the way raw containment can.

    Built as one shared function, not two copies, specifically so this
    real bug's fix can't drift out of sync between the per-block
    (name_field_matches_title) and whole-page (page_title_matches)
    guards the way the underlying bug itself went unnoticed in one of
    them for a while. Returns True/False; never None — callers that
    need an "unverified, couldn't check at all" state (no <title> tag
    found, no `name` field present) check for that before ever calling
    this."""
    norm = lambda s: re.sub(r'[^a-z0-9]+', '', s.lower())
    exp_norm, cand_norm = norm(expected_title), norm(candidate_text)
    if not exp_norm or not cand_norm:
        return False
    if exp_norm == cand_norm:
        return True
    if exp_norm in cand_norm or cand_norm in exp_norm:
        if (_plausible_length_ratio(exp_norm, cand_norm)
                and _prefix_extension_is_subtitle(expected_title, candidate_text) is True):
            return True
    stripped = _strip_franchise_prefix(expected_title)
    if stripped:
        stripped_norm = norm(stripped)
        if stripped_norm and (stripped_norm in cand_norm or cand_norm in stripped_norm):
            if _plausible_length_ratio(stripped_norm, cand_norm):
                return True
    return False


def name_field_matches_title(name, expected_title):
    """Does a JSON-LD block's own `name` field plausibly refer to the
    title being looked up? Same normalized-substring discipline as
    page_title_matches(), applied per-block instead of to the whole
    page — built for a real gap found while investigating RT's 3x
    Elsbeth failure (62% scraped vs. a real 92% Tomatometer, on a page
    that WAS the correct show — see extract_rt_scores()'s docstring for
    why this is a different bug than the wrong-page problem
    page_imdb_matches()/page_title_matches() already guard against).

    scrape_rt()'s original version accepted ANY aggregateRating block on
    the page with bestRating==100, last-one-wins — with no check that
    the block's own `name` actually names the show being looked up. A
    show page can legitimately embed more than one aggregateRating block
    (a "similar shows"/recommendations rail is common), so a wrong block
    can pass the scale check while belonging to a different title
    entirely. Returns True/False when `name` is present, None when it's
    absent (can't check — caller should treat as unverified, not
    rejected, since RT's own structured data doesn't always include a
    name on every block).

    The actual match logic lives in the shared _title_plausibly_
    matches() — see its own docstring for the length-ratio +
    subtitle-extension guard that closed a real false-positive hole
    found in an Aug 2026 audit (raw containment alone let short, generic
    titles like "The Bureau"/"GLOW"/"Invasion" match unrelated, much
    longer titles that merely happened to contain them)."""
    if not name:
        return None
    return _title_plausibly_matches(expected_title, name)


def extract_media_scorecard_json(html):
    """Round 7 of the audience-score investigation — a genuinely new lead,
    not another guess from training-data recollection. Per Bill's "keep
    trying to figure it out" after round 6's clean svg-unblock negative
    (the 5th distinct disproven hypothesis), real WebSearch research
    turned up a specific, current, cross-corroborated technical claim
    from two independent sources: RT's page embeds THREE stable JSON
    blobs — the JSON-LD schema block (already read by extract_rt_scores,
    critic-only in practice), a where-to-watch affiliate list, and a
    `<script id="media-scorecard-json" type="application/json">` block
    that is specifically described as carrying an `audienceScore` field.
    This is structurally different from every prior hypothesis: not the
    schema.org JSON-LD block (round 1), not a custom element's HTML
    attributes (round 2's <score-board>), not a Next.js __NEXT_DATA__
    props blob (round 2's other guess) — a third, independently-named
    embedded JSON script this scraper has never looked for before.

    Deliberately defensive rather than assuming an exact key path: if
    the script tag is found and parses as JSON, this recursively scans
    the whole structure for any key containing "audience" or
    "tomatometer" (case-insensitive) and returns every match found in
    the debug dict — so even if the exact nesting differs from what the
    research described, a real job log shows exactly what keys and
    values ARE there, the same "print enough to diagnose from the log
    alone" discipline used throughout this investigation. Only a
    plainly-numeric value under a key that unambiguously names one score
    or the other is trusted for the actual return value; anything
    ambiguous is logged but not accepted, never guessed.

    NOT YET VERIFIED against a real live page — this sandbox can't fetch
    rottentomatoes.com directly, same as every prior round. The next
    real scrape/verification run's job log is the actual test."""
    m = re.search(r'<script[^>]*id=["\']media-scorecard-json["\'][^>]*>(.*?)</script>', html, re.I | re.S)
    if not m:
        return None, None, {'mediaScorecardFound': False}

    raw = m.group(1)
    try:
        obj = json.loads(raw)
    except Exception as e:
        return None, None, {'mediaScorecardFound': True, 'parseError': str(e)[:200]}

    def _to_int(v):
        # ROUND 7 REAL FIX: the real shape puts the score as a NUMERIC
        # STRING ("score": "88"), not a bare int — confirmed via a real
        # verification run (round 7's own job log: 'root.audienceScore':
        # {'score': '88', 'scorePercent': '88%', ...}), not the bare-int
        # shape originally guessed. The first version of this function
        # only accepted int/float and silently discarded every real hit
        # as a result — this is the fix. 'scorePercent' ("88%") is
        # deliberately never read here; only the clean 'score' field is.
        if isinstance(v, bool):
            return None
        if isinstance(v, (int, float)):
            return round(float(v))
        if isinstance(v, str):
            try:
                return round(float(v.strip()))
            except ValueError:
                return None
        return None

    hits = []

    def walk(node, path):
        if len(hits) > 20:
            return
        if isinstance(node, dict):
            for k, v in node.items():
                lk = k.lower()
                if 'audience' in lk or 'tomatometer' in lk or 'critic' in lk:
                    # The real shape nests the number one level down under
                    # a "score" key (e.g. {"audienceScore": {"score": "88",
                    # "scorePercent": "88%", ...}}) rather than a bare
                    # value — unwrap that one hop so numeric_score() below
                    # can find it, while still recording the raw value
                    # (even a non-numeric one, e.g. a {"consensus": "mixed"}
                    # object with no usable "score" key) for diagnosis
                    # rather than silently dropping it.
                    score_num = _to_int(v.get('score')) if isinstance(v, dict) else None
                    if score_num is not None:
                        hits.append((f'{path}.{k}.score', score_num))
                    else:
                        hits.append((f'{path}.{k}', v))
                if isinstance(v, (dict, list)):
                    walk(v, f'{path}.{k}')
        elif isinstance(node, list):
            for i, v in enumerate(node[:5]):
                if isinstance(v, (dict, list)):
                    walk(v, f'{path}[{i}]')

    walk(obj, 'root')

    def numeric_score(key_fragment):
        for path, v in hits:
            if key_fragment in path.lower():
                n = _to_int(v)
                if n is not None:
                    return n
        return None

    critic = numeric_score('tomatometer')
    if critic is None:
        critic = numeric_score('critic')
    audience = numeric_score('audience')
    return critic, audience, {'mediaScorecardFound': True, 'keysMatched': hits[:20]}


def extract_score_board_scores(html):
    """RT's real site architecture (since its ~2023 redesign) renders the
    Tomatometer/Popcornmeter pair via a custom <score-board> web
    component with tomatometerscore/audiencescore attributes baked into
    the server-rendered static HTML — not the schema.org JSON-LD block
    extract_rt_scores() already reads. This is the real, specific
    explanation for a pattern the actual 494-title production backfill
    run surfaced: every single scraped page had exactly one JSON-LD
    aggregateRating block (the critic one, 463/494 = 93.8% hit rate) and
    NEVER a second 5-star audience block, despite Popcornmeter data
    genuinely being on the page for most shows — RT apparently doesn't
    duplicate the audience number into schema.org markup at all, only
    into this custom element. Returns (critic, audience) as ints from
    the FIRST <score-board> tag found, either None if that specific
    attribute is absent — never guessed, only a real numeric attribute
    value literally present in the tag.

    REAL RESULT (a 12-title verification run, see verify_rt_sample.py):
    disproven cleanly, not just still-empty — no <score-board> tag was
    found on ANY of the 12 real pages fetched (both tomatometerscore and
    audiencescore came back None every time), despite the critic score
    reliably being extractable from JSON-LD on those same pages. Either
    RT's markup doesn't use this element (name, structure, or redesign
    guessed wrong), or it genuinely isn't present until later
    client-side hydration this scraper's fetch strategy
    (domcontentloaded + a short settle wait) doesn't wait for. Left in
    place since it's a pure no-op when absent (never overrides a value
    found elsewhere), but NOT trusted for a bulk backfill — see
    extract_next_data_user_score()'s docstring for why a further,
    different technical attempt should get an explicit go-ahead rather
    than another autonomous guess."""
    m = re.search(r'<score-board\b[^>]*>', html, re.I)
    if not m:
        return None, None
    tag = m.group(0)

    def attr(name):
        am = re.search(name + r'="(\d+)"', tag, re.I)
        return int(am.group(1)) if am else None

    return attr('tomatometerscore'), attr('audiencescore')


def extract_rt_scores(html, title, year, imdb_id=None, require_imdb_match=False):
    """Parses a fetched RT page's raw HTML for a Tomatometer (critic) /
    Popcornmeter (audience) score. Pulled out of scrape_rt() into its
    own pure function (no Playwright dependency), mirroring
    extract_metascore()'s design exactly — directly unit-testable, and
    subject to the same guard discipline that fixed the Metacritic
    scraper after its own 5-round saga.

    require_imdb_match=True refuses to trust an UNCONFIRMED title/date
    check for a search-result candidate beyond the first — either a
    confirmed page_imdb_matches() == True or a confirmed per-block name
    match (see _title_plausibly_matches()) is required; the plain,
    unconfirmed page_title_matches() fallback alone is not enough. Used
    by scrape_rt() (see its own comment). Originally built stricter (an
    IMDb id was the ONLY thing accepted) after a confirmed-wrong "The
    Bureau" / "The Bureau of Magical Things" match; loosened after the
    first real re-scrape under the hardened name/title guards showed that
    version was itself too strict — it discarded 2 genuinely correct
    matches (Brotherhood, Invasion) purely because their real RT pages
    don't expose a scannable IMDb link, even though both had an exact,
    confirmed per-block name match backing them.

    Three independent problems, addressed separately:

    (1) WRONG BLOCK on the RIGHT page. Session 52's first live test
    found RT's page embeds MORE THAN ONE JSON-LD aggregateRating block
    (a 0-100 critic score and a 5-star audience score are both present,
    sometimes for MULTIPLE titles via a same-page "similar shows" rail)
    — a naive "value > 5 means it's already a percentage" heuristic
    grabbed the wrong one on Elsbeth (scraped 62%, real Tomatometer 92%
    — 62 = round(3.1 * 20), consistent with an audience block).
    Disambiguating by `bestRating` (100 vs. 5) fixed the scale confusion,
    but 3 real live test batches STILL scraped the same wrong 62% on the
    same title afterward, despite correctly landing on Elsbeth's own
    page — meaning scale alone isn't enough to pick the RIGHT
    aggregateRating block when a page embeds more than one. Fixed here
    by preferring a block whose own `name` field matches the expected
    title (name_field_matches_title()) over one that doesn't or has no
    name at all — the same "verify identity, not just shape" discipline
    extract_metascore() already uses at the whole-page level, applied
    here at the per-block level where the actual ambiguity lives.

    (2) WRONG PAGE entirely (the title-collision failure class that hit
    Metacritic — a bare-slug guess or search-result click landing on a
    different, same-named work). Guarded the same way as
    extract_metascore(): page_imdb_matches() first (exact IMDb id
    cross-check, authoritative when it can run), falling back to
    page_title_matches() only when no IMDb id reference is found on the
    page at all.

    (3) AUDIENCE SCORE NEVER FOUND AT ALL. A real production run (494
    titles) found the JSON-LD path never once carries a 5-star audience
    block, despite the critic block reliably being present (93.8% hit
    rate) — the audience number apparently isn't duplicated into
    schema.org markup by RT's current site. extract_score_board_scores()
    is a second, independent extraction path targeting RT's real
    <score-board> custom element instead, tried whenever the JSON-LD/
    regex paths above come up empty for either value — see its own
    docstring for the reasoning. Not yet verified against a real live
    page (this sandbox can't fetch rottentomatoes.com); the next real
    scrape run's job log (which now logs the score-board's own findings
    regardless of outcome) is the actual test.

    NOT YET VERIFIED against a real live page at the time this was
    written — this sandbox can't fetch rottentomatoes.com directly (like
    every other scraper fix in this project's history). A real small,
    curated verification batch cross-checked against outside sources is
    the actual test, not this function running without raising.

    Returns (critic, audience, debug, criticCount) — debug is a list of
    every aggregateRating block seen (value/scale/name/whether it
    name-matched) plus a raw-text Tomatometer mention scan and the
    score-board extraction's own result, so a job log shows exactly what
    was on the page even when nothing gets accepted. criticCount is the
    real rating/review count backing the JSON-LD critic block, captured
    only when THAT specific path is the one that won (already computed
    into `debug` below either way, just not previously kept as a usable
    value) — None whenever critic came from the score-board or
    media-scorecard-json fallback paths instead, or wasn't found at all.
    No equivalent count exists for `audience` — neither fallback path
    that can supply it exposes one, and this project's "no third blind
    attempt without a go-ahead" discipline (see extract_metascore()'s
    own module-docstring history) applies here too rather than guessing
    at a new extraction target."""
    critic = audience = None
    critic_count = None
    critic_name_matched = audience_name_matched = False
    debug = []
    ld_scripts = re.findall(r'<script[^>]*type="application/ld\+json"[^>]*>(.*?)</script>', html, re.S)
    for ld_raw in ld_scripts:
        try:
            obj = json.loads(ld_raw)
            objs = obj if isinstance(obj, list) else [obj]
            for o in objs:
                ar = o.get('aggregateRating') if isinstance(o, dict) else None
                if ar and ar.get('ratingValue'):
                    val = float(ar['ratingValue'])
                    best = ar.get('bestRating')
                    best_num = float(best) if best not in (None, '') else None
                    name = o.get('name')
                    name_match = name_field_matches_title(name, title)
                    block_rating_count = ar.get('ratingCount')
                    if block_rating_count is None:
                        block_rating_count = ar.get('reviewCount')
                    # Full diagnostic tuple, not just the number — @type/name
                    # tell us whether this aggregateRating block actually
                    # belongs to the show itself or to something else
                    # embedded on the same page (a "similar titles" rail,
                    # a review-count-only widget, etc.)
                    debug.append({
                        'ratingValue': val, 'bestRating': best,
                        'type': o.get('@type'), 'name': name, 'nameMatch': name_match,
                        'ratingCount': block_rating_count,
                    })
                    if best_num == 100:
                        # A name-matched block always wins over a not-yet-
                        # matched one; among equally-confident blocks
                        # (both matched, or both unverified), the first one
                        # found is kept rather than the last — no evidence
                        # either way which is more reliable, so don't
                        # introduce a new assumption beyond "prefer a
                        # confirmed identity."
                        #
                        # name_match is False (a CONFIRMED mismatch, not
                        # just unverified) must reject outright, never
                        # fall through to the `critic is None` fallback —
                        # a real bug found in the same Aug 2026 audit that
                        # motivated name_field_matches_title()'s length-
                        # ratio guard: a wrong page typically has only ONE
                        # aggregateRating block, so `critic is None` was
                        # ALWAYS true and accepted it regardless of what
                        # name_match said, making the per-block identity
                        # check a no-op in practice for exactly the single-
                        # wrong-page case it most needed to catch.
                        if name_match is not False and (critic is None or (name_match and not critic_name_matched)):
                            critic = round(val)
                            critic_name_matched = bool(name_match)
                            critic_count = int(block_rating_count) if block_rating_count is not None else None
                    elif best_num == 5:
                        if name_match is not False and (audience is None or (name_match and not audience_name_matched)):
                            audience = round(val * 20)
                            audience_name_matched = bool(name_match)
                    # bestRating missing/ambiguous -> skip rather than guess
        except Exception:
            pass
    debug.append({'ld_script_count': len(ld_scripts),
                   'criticNameMatched': critic_name_matched, 'audienceNameMatched': audience_name_matched})
    # Cross-check: does the raw page text mention a *different* Tomatometer
    # number near the literal word "Tomatometer" than what the JSON-LD gave
    # us? If so, the JSON-LD block above isn't the real headline score.
    text_matches = re.findall(r'.{0,20}[Tt]omatometer.{0,40}', html)
    if text_matches:
        debug.append({'tomatometer_text_context': text_matches[:3]})

    # Round 4b: does the word "audience"/"popcornmeter" appear ANYWHERE
    # in the real, full-size page HTML at all — not gated to a specific
    # regex shape like the extraction attempt below? A real production
    # run confirmed the page itself loads completely and correctly
    # (status 200, correct <title>, no bot-challenge markers, 380-450KB
    # of real content, critic score extracts fine) yet still never
    # surfaces a <score-board> tag or a JSON-LD audience block — so this
    # checks a strictly weaker, purely observational question: is the
    # *word* even present anywhere, in any form, before concluding the
    # widget is absent from this response entirely rather than just
    # shaped differently than every extraction attempt so far assumed.
    aud_word_matches = re.findall(r'.{0,25}(?:audience|popcornmeter).{0,40}', html, re.I)
    if aud_word_matches:
        debug.append({'audience_word_context': aud_word_matches[:5]})
    else:
        debug.append({'audience_word_context': 'NEITHER "audience" NOR "popcornmeter" APPEARS ANYWHERE ON THE PAGE'})

    if critic is None:
        cm = re.search(r'tomatometer["\s:]+(\d{1,3})\s*%', html, re.I)
        if cm:
            critic = int(cm.group(1))
    if audience is None:
        am = re.search(r'(?:popcornmeter|audience\s*score)["\s:]+(\d{1,3})\s*%', html, re.I)
        if am:
            audience = int(am.group(1))

    # Second, independent extraction path — always run and logged
    # regardless of whether the JSON-LD/regex paths above already found
    # something, so a real job log shows the real comparison (does
    # score-board's critic value agree with JSON-LD's?) even on a title
    # where both already succeeded, not just the gap-filling cases.
    sb_critic, sb_audience = extract_score_board_scores(html)
    debug.append({'scoreBoard': {'tomatometerscore': sb_critic, 'audiencescore': sb_audience}})
    if critic is None and sb_critic is not None:
        critic = sb_critic
    if audience is None and sb_audience is not None:
        audience = sb_audience

    # Third, independent extraction path — round 7, see
    # extract_media_scorecard_json()'s own docstring for why this is a
    # genuinely new, real-research-grounded lead rather than another
    # markup guess. Always run and logged regardless of outcome.
    ms_critic, ms_audience, ms_debug = extract_media_scorecard_json(html)
    debug.append({'mediaScorecard': ms_debug})
    if critic is None and ms_critic is not None:
        critic = ms_critic
    if audience is None and ms_audience is not None:
        audience = ms_audience

    # Same wrong-page guard extract_metascore() applies: an exact IMDb id
    # cross-check first (authoritative when it can run), falling back to
    # the softer title/date check only when no id reference is found on
    # the page at all. A confirmed mismatch discards BOTH scores — a
    # wrong page invalidates whatever it appeared to say either way.
    #
    # require_imdb_match (see scrape_rt()'s own comment) was originally
    # built to refuse the soft title/name fallback entirely for a 2nd/3rd-
    # ranked search candidate, back when name_field_matches_title()/
    # page_title_matches() were still naive substring-only checks a
    # coincidental short-title collision could fool. That's no longer
    # true — both now carry the _plausible_length_ratio()/_prefix_
    # extension_is_subtitle() guards (see _title_plausibly_matches()) that
    # were built specifically to close that exact hole. The first real
    # live re-scrape after those guards shipped proved the point both
    # ways: 5 of 8 previously-wrong candidates were correctly rejected via
    # a genuine name_match=False (Bureau/Girls/GLOW/FROM/Lost, each
    # landing on a different, real, unrelated show), but require_imdb_
    # match's unconditional demand for an explicit IMDb link ALSO threw
    # away 2 genuinely correct matches (Brotherhood and Invasion — both
    # an EXACT page-name match, ratingValue present and plausible, simply
    # rejected because RT's own page for an older TV catalog title didn't
    # happen to expose a scannable imdb.com link). A confirmed per-block
    # name match is now itself strong enough evidence to trust without
    # also demanding an IMDb id — so require_imdb_match only still blocks
    # the genuinely unverified case (no `name` field on the block at all,
    # or the value came from the regex/scoreboard/scorecard fallback
    # paths with no per-block check backing it).
    if critic is not None or audience is not None:
        imdb_check = page_imdb_matches(imdb_id, html)
        if imdb_check is False:
            return None, None, debug, None
        if imdb_check is True:
            return critic, audience, debug, critic_count
        name_confirmed = (critic is not None and critic_name_matched) or \
                          (audience is not None and audience_name_matched)
        if require_imdb_match and not name_confirmed:
            return None, None, debug, None
        if page_title_matches(title, year, html) is False:
            return None, None, debug, None

    return critic, audience, debug, critic_count


RT_SEARCH_CANDIDATES = 3   # how many /m//tv/ search-result links to try in order


def scrape_rt(page, title, year, kind, imdb_id=None):
    """kind: 'movie' or 'show'. Uses RT's own search page. A real,
    confirmed gap (Aug 2026 production run): the original version took
    ONLY the first result under the matching /m/ or /tv/ path — for a
    short or franchise-adjacent query, RT's own search ranking often
    puts a DIFFERENT show first (Andor's search landed on "Star Wars:
    The Bad Batch"; Manhunt (2024) landed on a 2017 miniseries of the
    same name; Knight Watchmen landed on the famous HBO Watchmen). Each
    of those got correctly REJECTED by extract_rt_scores()'s own
    identity guards rather than caching a wrong score — but the
    function just gave up there instead of trying the next result.

    Now tries up to RT_SEARCH_CANDIDATES results in the search page's
    own order, stopping at the first one that yields a real, verified
    score. A candidate that 404s, times out, or gets rejected by
    extract_rt_scores()'s imdb/title check just moves on to the next —
    it does NOT retry the search itself with a different query (see
    scrape_metacritic()'s stripped-slug retry for that different
    approach), it just stops trusting "the first link must be right."

    Returns {'critic': int|None, 'audience': int|None, 'url': str,
    'debug': [...]} — debug carries every aggregateRating block seen on
    the LAST candidate tried (whichever one the function stopped on, a
    genuine score or the final rejected attempt) so a job log can show
    exactly what was on the page even when nothing gets accepted, the
    same "print enough to diagnose it from the log alone" discipline
    this project used for the TMDB/OMDb dead-key incidents. A
    'candidatesTried' count is added to that debug list so a log line
    also shows whether this ever needed more than the first result."""
    from playwright.sync_api import TimeoutError as PWTimeout
    path_prefix = '/tv/' if kind == 'show' else '/m/'

    # Direct-slug guess FIRST, the same technique that made
    # scrape_metacritic() reliable (verified live: 21/24 apostrophe
    # titles, 2/2 initialism titles fixed in production this session) —
    # RT never had this at all, relying entirely on its own search
    # ranking, which real production data shows is genuinely unreliable
    # for a franchise-adjacent or short title: "Andor" searched under
    # "Star Wars: Andor" ranks "Star Wars: The Bad Batch" first (a real,
    # confirmed miss — Andor's actual RT score, 96% Tomatometer, sits at
    # the exact predictable slug rottentomatoes.com/tv/andor, verified
    # against a real outside source, not guessed). Uses the same
    # _slugify()/_strip_franchise_prefix() helpers Metacritic already
    # trusts, tried both with and without the franchise prefix (the plain
    # title first, since most titles have none to strip). Goes through
    # the identical extract_rt_scores() identity guards as every other
    # path — a coincidentally-live URL that isn't really the right title
    # still gets rejected, this only changes how a URL is found, not
    # whether a found page is trusted.
    # Year-suffixed variant added after a real, confirmed miss: "Secret
    # Service" (2026, ITV spy thriller) collides with the earlier "Gordon
    # Ramsay's Secret Service" — RT disambiguates with the exact same
    # year-suffix convention already fixed on the Metacritic side
    # (scrape_metacritic()) and already proven correct for Perry Mason
    # (perry_mason_2020, found via RT's own search fallback). The bare
    # "secret_service" guess either loads the wrong show or nothing at
    # all, and RT's 3-candidate search fallback wasn't reliably finding
    # "secret_service_2026" either — verified via WebSearch that
    # rottentomatoes.com/tv/secret_service_2026 is the real page. Mirrors
    # scrape_metacritic()'s candidate-list shape exactly so this
    # disambiguation pattern isn't fixed on only one of the two sites.
    direct_urls = []
    for candidate_title in (title, _strip_franchise_prefix(title)):
        if not candidate_title:
            continue
        slug = _slugify(candidate_title, sep='_')
        if not slug:
            continue
        suffixes = ('', f'_{year}') if year else ('',)
        for suffix in suffixes:
            u = f'https://www.rottentomatoes.com{path_prefix}{slug}{suffix}'
            if u not in direct_urls:
                direct_urls.append(u)

    # Season-1 sub-path tier, added after a second real confirmed case
    # beyond DAHMER's anthology page: "Hostage" (2025) loads a real,
    # correctly-named bare show page at hostage_2025, but RT's own
    # aggregateRating for a single-season limited series lives at the
    # /s01 sub-path, not the bare show URL itself — the bare page not
    # carrying a JSON-LD score is genuinely different from a wrong-page
    # rejection, so it needs its own extra try rather than being
    # indistinguishable from "nothing here." Only applies to shows
    # (movies have no seasons); appended after every already-queued show
    # URL rather than replacing it, so a title that DOES carry its score
    # on the bare page (the common case, unaffected) never pays for this.
    if kind == 'show':
        for base in list(direct_urls):
            s01 = f'{base}/s01'
            if s01 not in direct_urls:
                direct_urls.append(s01)

    for url in direct_urls:
        try:
            resp = page.goto(url, wait_until='domcontentloaded', timeout=20_000)
            page.wait_for_timeout(random.randint(1500, 2500))
            if not resp or resp.status >= 400 or 'Page Not Found' in page.content()[:3000]:
                continue
            _wait_for_hydration(page)
            html = page.content()
        except PWTimeout:
            continue
        critic, audience, debug, critic_count = extract_rt_scores(html, title, year, imdb_id, require_imdb_match=False)
        diag = _page_diagnostics(resp, html)
        debug.append({'pageDiagnostics': diag, 'source': 'direct-slug-guess', 'candidateUrl': url})
        if critic is not None or audience is not None:
            return {'critic': critic, 'audience': audience, 'url': url, 'debug': debug, 'criticCount': critic_count}
        time.sleep(random.uniform(MIN_DELAY, MAX_DELAY))

    # Fall back to RT's own search page only when neither direct guess
    # panned out — unlike Metacritic's search fallback (documented as
    # finding 0 result links across every real test batch), RT's search
    # page DOES reliably return real result links, just not always in
    # the right order, which is exactly what RT_SEARCH_CANDIDATES/
    # require_imdb_match below already guards against.
    try:
        page.goto(f'https://www.rottentomatoes.com/search?search={quote(title)}',
                   wait_until='domcontentloaded', timeout=20_000)
        page.wait_for_timeout(random.randint(2500, 4000))
        html = page.content()
    except PWTimeout:
        return None

    # RT's search results render as <a> tags to /m/<slug> or /tv/<slug>,
    # in the site's own ranked order — take up to RT_SEARCH_CANDIDATES of
    # them, deduplicated, preserving that order.
    urls = []
    for u in re.findall(r'href="(https://www\.rottentomatoes\.com' + re.escape(path_prefix) + r'[a-z0-9_-]+)"', html):
        if u not in urls:
            urls.append(u)
        if len(urls) >= RT_SEARCH_CANDIDATES:
            break
    if not urls:
        return None

    last_result = None
    for i, url in enumerate(urls):
        try:
            resp = page.goto(url, wait_until='domcontentloaded', timeout=20_000)
            _wait_for_hydration(page)
            html = page.content()
        except PWTimeout:
            continue

        # A 2nd/3rd-ranked candidate additionally requires a genuinely
        # confirmed identity (a per-block name match or an explicit IMDb
        # id match) rather than the soft, unconfirmed title/date fallback
        # alone — see extract_rt_scores()'s own comment for the real
        # evidence behind this (5 confirmed-wrong candidates correctly
        # rejected via name_match=False, 2 confirmed-CORRECT candidates
        # that would have been wrongly thrown out if this only accepted
        # an IMDb id, not a strong name match, as the fallback confirmed_
        # signal — Brotherhood and Invasion, both real live production
        # results).
        critic, audience, debug, critic_count = extract_rt_scores(html, title, year, imdb_id, require_imdb_match=(i > 0))
        diag = _page_diagnostics(resp, html)
        debug.append({'pageDiagnostics': diag, 'candidatesTried': i + 1, 'candidateUrl': url})
        last_result = {'critic': critic, 'audience': audience, 'url': url, 'debug': debug, 'criticCount': critic_count}

        if critic is not None or audience is not None:
            return last_result
        if i + 1 < len(urls):
            time.sleep(random.uniform(MIN_DELAY, MAX_DELAY))

    # Every candidate tried (direct guesses + up to RT_SEARCH_CANDIDATES
    # search results) came up empty — a real bug found while investigating
    # DAHMER: this used to return last_result AS-IS, which still carried
    # the last-tried candidate's `url` even though nothing was ever
    # confirmed there (DAHMER's cache ended up with rtUrl pointing at the
    # totally unrelated "Testament: The Story of Moses" — not a wrong
    # MATCH that was mistakenly accepted, just the last search result
    # tried before giving up, persisted into the cache as if it were the
    # resolved page). Null the url out on a genuine total miss so a
    # future read of the cache can't mistake "we tried this and it
    # wasn't it" for "this is the title's real RT page."
    if last_result:
        last_result['url'] = None
        return last_result
    return {'critic': None, 'audience': None, 'url': None, 'debug': []}


# ── Metacritic ────────────────────────────────────────────────────────────

def _slugify(text, sep='-'):
    """Metacritic's own slug convention drops apostrophes entirely rather
    than treating them as a word break — "Grey's Anatomy" -> "greys-
    anatomy", not "grey-s-anatomy". A plain [^a-z0-9]+ -> '-' substitution
    (the previous approach, still correct for every other punctuation
    mark) turns an apostrophe into a hyphen instead, guessing a URL that
    doesn't exist for any possessive-form title. Confirmed by code
    inspection against Metacritic's well-known slug convention (not a
    live fetch — this sandbox can't reach metacritic.com, see the module
    docstring) — verified live in production (Aug 2026 real batch): 21 of
    24 apostrophe titles fixed on the first re-scrape (Grey's Anatomy ->
    real Metascore 64, The Queen's Gambit -> 79, an exact match to its
    real, independently known score).

    Same "strip, don't hyphenate" principle applies to a second real
    punctuation shape found while checking the 3 apostrophe-fix leftovers
    (Aug 2026): an initialism like "S.H.I.E.L.D." or "L.A." collapses to
    "shield"/"la" on Metacritic, not "s-h-i-e-l-d"/"l-a" — the periods
    disappear along with the letter boundaries, not just the periods
    alone. Matched as 2+ consecutive single-letter-then-period tokens
    (so "11.22.63" and "A.P. Bio"'s trailing "Bio" are correctly left
    alone — neither is an all-single-letter run) and collapsed before the
    general substitution runs. Real impact: 2 of 106 real misses
    (L.A.'s Finest, Marvel's Agents of S.H.I.E.L.D. once its franchise
    prefix is stripped) — small on its own, but the same class of bug as
    the apostrophe fix and cheap to close alongside it.

    `sep` defaults to '-' (Metacritic's real convention, confirmed above)
    but RT's own real slugs use underscores instead — confirmed against
    15 already-scraped, real, verified-correct RT URLs in production
    data (the_westies, your_friends_and_neighbors, off_campus, etc.),
    every one underscore-separated, zero hyphenated. Guessing a
    hyphenated URL against RT would 404 every single time; scrape_rt()
    passes sep='_' for exactly this reason."""
    text = re.sub(r'\b(?:[A-Za-z]\.){2,}', lambda m: m.group(0).replace('.', ''), text)
    text = text.replace("'", '').replace('’', '')
    return re.sub(sep + r'+', sep, re.sub(r'[^a-z0-9]+', sep, text.lower())).strip(sep)


def scrape_metacritic(page, title, year, kind, imdb_id=None):
    """kind: 'movie' or 'show'. Same search-then-scrape shape as RT.

    Session 52's first live test found 0/5 matches here — the search-
    page href regex (scoped to a specific results-list shape) never
    matched anything. Widened to accept ANY /movie/<slug> or /tv/<slug>
    href found anywhere on the search page (Metacritic's search results
    render via client-side JS into whatever component shape is current,
    which this sandbox can't inspect directly — see the module
    docstring), plus a longer render wait. Returns a debug count of how
    many candidate links were found at all, so the next real run's job
    log shows whether the page rendered zero result links (a wait-time/
    selector problem) vs. rendered links that just don't match the
    regex (a pattern problem) — a different failure mode needs a
    different fix, and guessing which one happened from a bare "0/5
    found" isn't enough to fix it correctly."""
    from playwright.sync_api import TimeoutError as PWTimeout
    path_prefix = '/tv/' if kind == 'show' else '/movie/'
    debug_link_count = None

    # Verified reliable across 3 real live test batches (5/5 direct-slug
    # matches, all confirmed correct on spot-check) — Metacritic's own URL
    # convention is predictable (lowercase, non-alphanumeric runs -> single
    # hyphen), so try it FIRST rather than the search page. The search
    # page's href regex found 0 result links in all 3 test batches (its
    # results likely render via a JS mechanism this regex-on-static-HTML
    # approach can't see) — still kept as a fallback below for a title
    # whose real slug doesn't match the naive lowercase-hyphenate guess,
    # but trying it first on every title would waste a full page load on
    # something that has never once worked.
    #
    # A SECOND real, confirmed gap (Aug 2026, found while investigating
    # Bill's pushback that a title being "old" shouldn't mean uncovered):
    # a bare-slug guess can load a genuinely real page (200, no "Page Not
    # Found") that is nonetheless the WRONG show — a title collision with
    # an older, unrelated same-named work. House of Cards' bare
    # "house-of-cards" slug is the 1990 BBC miniseries; the 2013 Netflix
    # show being tracked here is at "house-of-cards-2013" (verified via
    # WebSearch against the real metacritic.com URL — Metacritic's own
    # year-suffix disambiguation convention, the same one this file's
    # page_title_matches()/_prefix_extension_is_subtitle() already knew
    # to check FOR when parsing a page's title text, just never generated
    # as a guess of its own). The identity guard inside extract_metascore()
    # correctly rejected the wrong bare-slug page (metascore stayed null,
    # exactly as it should) — but the old code committed to that one URL
    # the moment it merely LOADED, with no fallback to a year-suffixed
    # variant once the content guard rejected it, so a real, coverable
    # title looked like a permanent miss instead of "try the next guess."
    #
    # Restructured into one ordered list of candidates, each fully loaded
    # AND identity-checked (via extract_metascore(), same as every other
    # path in this file) before moving to the next — mirroring scrape_rt()'s
    # direct_urls loop. Order preserves the original two tiers (plain
    # title, then franchise-stripped) as the first attempt for each, with
    # a year-suffixed retry of each only after its own bare form is tried
    # and rejected, so the common non-colliding case costs nothing extra.
    candidates = []
    for candidate_title in (title, _strip_franchise_prefix(title)):
        if not candidate_title:
            continue
        slug = _slugify(candidate_title)
        if not slug:
            continue
        suffixes = ('', f'-{year}') if year else ('',)
        for suffix in suffixes:
            u = f'https://www.metacritic.com{path_prefix}{slug}{suffix}/'
            if u not in candidates:
                candidates.append(u)

    # Season-1 sub-path tier — the same real, confirmed gap as
    # scrape_rt()'s /s01 addition (see its own comment): "Hostage"
    # (2025)'s real Metascore (62/100, 14 critics) lives at
    # metacritic.com/tv/hostage/season-1/, not the bare
    # metacritic.com/tv/hostage/ page, which loads correctly (right
    # title) but carries no aggregateRating block of its own. Metacritic
    # uses "season-N" (word, hyphen, bare number), not RT's "sNN"
    # zero-padded form — a different convention on each site, so each
    # scraper needs its own suffix shape, not a shared helper. Only
    # applies to shows; appended after every already-queued bare/
    # year-suffixed candidate so a title whose score IS on the bare page
    # (the common case) is unaffected.
    if kind == 'show':
        for base in list(candidates):
            s1 = f'{base}season-1/'
            if s1 not in candidates:
                candidates.append(s1)

    result = None
    for guess_url in candidates:
        try:
            resp = page.goto(guess_url, wait_until='domcontentloaded', timeout=20_000)
            page.wait_for_timeout(random.randint(2000, 3000))
            if not resp or resp.status >= 400 or 'Page Not Found' in page.content()[:3000]:
                continue
            _wait_for_hydration(page)
            html = page.content()
        except PWTimeout:
            continue
        metascore, user_score, nd_debug, metascore_count = extract_metascore(html, title, year, imdb_id)
        nd_debug['pageDiagnostics'] = _page_diagnostics(resp, html)
        result = {'metascore': metascore, 'userScore': user_score, 'url': guess_url,
                  'debug_link_count': debug_link_count, 'nextData': nd_debug, 'metascoreCount': metascore_count}
        if metascore is not None or user_score is not None:
            return result
        time.sleep(random.uniform(MIN_DELAY, MAX_DELAY))

    try:
        page.goto(f'https://www.metacritic.com/search/{quote(title)}/',
                   wait_until='domcontentloaded', timeout=20_000)
        page.wait_for_timeout(random.randint(3500, 5000))
        html = page.content()
        all_links = re.findall(r'href="(https://www\.metacritic\.com(?:/tv/|/movie/)[a-z0-9_-]+/?)"', html)
        debug_link_count = len(all_links)
        matching = [u for u in all_links if path_prefix in u]
        url = matching[0] if matching else None
    except PWTimeout:
        url = None

    if url is None:
        # Every direct guess and the search fallback all came up empty or
        # rejected — same "don't persist a misleading last-tried URL"
        # fix as scrape_rt()'s equivalent case: a candidate that loaded
        # but was correctly rejected shouldn't be reported as if it were
        # the resolved page.
        if result:
            result['url'] = None
            return result
        return {'metascore': None, 'userScore': None, 'url': None, 'debug_link_count': debug_link_count}

    try:
        resp = page.goto(url, wait_until='domcontentloaded', timeout=20_000)
        _wait_for_hydration(page)
        html = page.content()
    except PWTimeout:
        return {'metascore': None, 'userScore': None, 'url': None, 'debug_link_count': debug_link_count}

    metascore, user_score, nd_debug, metascore_count = extract_metascore(html, title, year, imdb_id)
    nd_debug['pageDiagnostics'] = _page_diagnostics(resp, html)
    if metascore is None and user_score is None:
        return {'metascore': None, 'userScore': None, 'url': None, 'debug_link_count': debug_link_count, 'nextData': nd_debug}
    return {'metascore': metascore, 'userScore': user_score, 'url': url, 'debug_link_count': debug_link_count,
            'nextData': nd_debug, 'metascoreCount': metascore_count}


# ── Main ───────────────────────────────────────────────────────────────────

def main():
    cache = load_cache()
    pending = load_pending(cache)

    if not pending:
        print('Nothing pending — every OMDb-gap title has already been scraped, RT-backfilled, or is on cooldown.')
        return

    batch = pending[:BATCH_SIZE]
    rt_backfill_only = sum(1 for t in batch if t['needsRT'] and not t['needsMC'])
    print(f'Queue: {len(pending)} remaining (any OMDb-enriched title still missing a real critic or audience score) | '
          f'processing {len(batch)} this run ({rt_backfill_only} are RT-only backfills of an already-good MC entry)\n')

    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        print('ERROR: playwright not installed. Run: pip install playwright && playwright install chromium --with-deps')
        sys.exit(1)

    rt_attempted = mc_attempted = rt_found = mc_found = neither = 0

    with sync_playwright() as pw:
        browser = pw.chromium.launch(
            headless=True,
            args=['--no-sandbox', '--disable-dev-shm-usage', '--disable-gpu'],
        )
        ctx = browser.new_context(
            user_agent=('Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) '
                        'AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36'),
            viewport={'width': 1280, 'height': 900},
            locale='en-US',
        )
        ctx.set_default_timeout(30_000)
        ctx.set_default_navigation_timeout(30_000)
        page = ctx.new_page()
        # svg deliberately NOT blocked here (round 4c finding): RT's real
        # Popcornmeter/audience-score widget is hypothesized to be an
        # SVG-icon-dependent component that may fail to mount when its
        # icon asset is aborted, while the critic score (plain JSON-LD
        # text, no icon dependency) is unaffected — a real, testable
        # possibility that the earlier blanket abort list never
        # considered, distinct from guessing RT's own markup/architecture.
        page.route('**/*.{png,jpg,jpeg,gif,webp,woff,woff2,ttf}', lambda r: r.abort())

        run_start = time.time()
        signal.signal(signal.SIGALRM, _on_alarm)
        for i, t in enumerate(batch, 1):
            if time.time() - run_start > RUN_BUDGET_S:
                print(f'Run budget of {RUN_BUDGET_S // 60} min reached after {i - 1} titles; '
                      f'saving what is done and stopping cleanly.')
                break
            label = f"{t['title']} ({t['year']})" if t['year'] else t['title']
            print(f"[{i:3}/{len(batch)}] {label[:60]} [{t['type']}]")
            signal.alarm(PER_TITLE_LIMIT_S)

            rt = None
            if t['needsRT']:
                rt_attempted += 1
                try:
                    rt = scrape_rt(page, t['title'], t['year'], t['type'], t.get('imdbId'))
                except Exception as e:
                    print(f'         RT error: {e!r}', flush=True)
                    if isinstance(e, _TitleTimeout):
                        page = _fresh_page(ctx, page)
                time.sleep(random.uniform(MIN_DELAY, MAX_DELAY))

            mc = None
            if t['needsMC']:
                signal.alarm(PER_TITLE_LIMIT_S)  # fresh limit: RT may have used up the first
                mc_attempted += 1
                try:
                    mc = scrape_metacritic(page, t['title'], t['year'], t['type'], t.get('imdbId'))
                except Exception as e:
                    print(f'         MC error: {e!r}', flush=True)
                    if isinstance(e, _TitleTimeout):
                        page = _fresh_page(ctx, page)
                time.sleep(random.uniform(MIN_DELAY, MAX_DELAY))

            unreleased = is_unreleased(t.get('releaseDate'))
            if unreleased and (rt or mc) and ((rt and rt.get('critic') is not None) or (mc and mc.get('metascore') is not None)):
                print(f"         discarded — {t['title']} hasn't released yet ({t.get('releaseDate')}), a critic "
                      f"score for it is impossible on its face regardless of what the scrape found")

            # Merge onto whatever's already cached rather than replacing
            # wholesale — an RT-only backfill run (needsMC=False) must
            # never wipe out an already-good metacritic/metacriticUser/
            # mcUrl value just because mc is None here (it was never
            # attempted this run, not a real miss).
            entry = dict(cache.get(t['titleKey']) or {})
            if t['needsRT']:
                entry['rottenTomatoes'] = None if unreleased else (rt.get('critic') if rt else None)
                entry['rtAudience'] = None if unreleased else (rt.get('audience') if rt else None)
                entry['rtUrl'] = rt.get('url') if rt else None
                entry['rtAttempted'] = time.strftime('%Y-%m-%d')
                entry['rtAudienceAttempted'] = True
                entry['rtCountAttempted'] = True
                # Real review count backing the Tomatometer critic score,
                # threaded through from extract_rt_scores() (see its own
                # docstring) — same unreleased guard as the score itself,
                # since a count backing an impossible score is equally
                # meaningless. None whenever the critic score came from a
                # count-less fallback path or wasn't found at all — never
                # coerced to 0, which would read as "confirmed zero
                # reviews" rather than "unknown."
                entry['rtCriticCount'] = None if unreleased else (rt.get('criticCount') if rt else None)
                # Persisted (not just in the ephemeral debug list) so a
                # future audit can tell which cached RT values came from
                # RT's own top-ranked search result (candidate 1, the
                # confident case) vs. a lower-ranked candidate accepted
                # only under require_imdb_match=True's stricter guard —
                # see extract_rt_scores()'s own comment for the real
                # false-positive risk that distinction protects against.
                last_debug = (rt.get('debug') or [{}])[-1] if rt else {}
                entry['rtCandidatesTried'] = last_debug.get('candidatesTried')
            if t['needsMC']:
                entry['metacritic'] = None if unreleased else (mc.get('metascore') if mc else None)
                entry['metacriticUser'] = None if unreleased else (mc.get('userScore') if mc else None)
                entry['mcUrl'] = mc.get('url') if mc else None
                entry['mcUserAttempted'] = True
                entry['mcCountAttempted'] = True
                # Real review count backing the Metascore critic score —
                # same reasoning/unreleased guard as rtCriticCount above.
                entry['metacriticCount'] = None if unreleased else (mc.get('metascoreCount') if mc else None)
            entry['checkedAt'] = time.strftime('%Y-%m-%d')
            cache[t['titleKey']] = entry

            if t['needsRT'] and entry.get('rottenTomatoes') is not None:
                rt_found += 1
            if t['needsMC'] and entry.get('metacritic') is not None:
                mc_found += 1
            if entry.get('rottenTomatoes') is None and entry.get('metacritic') is None:
                neither += 1

            rt_str = f"RT {entry.get('rottenTomatoes')}%" if entry.get('rottenTomatoes') is not None else 'RT —'
            mc_str = f"MC {entry.get('metacritic')}" if entry.get('metacritic') is not None else 'MC —'
            aud_str = f"RTaud {entry.get('rtAudience')}" if entry.get('rtAudience') is not None else 'RTaud —'
            usr_str = f"MCuser {entry.get('metacriticUser')}" if entry.get('metacriticUser') is not None else 'MCuser —'
            print(f'         {rt_str}  |  {mc_str}  |  {aud_str}  |  {usr_str}')
            # New this session (Bill: "yes fix it" on audience-score-no-
            # sample-size-guard) — printed on every title, found or not,
            # so a real job log makes visible right away how often a
            # count is actually captured versus a real score with no
            # count attached, rather than waiting until the next
            # dashboard field-quality check to notice.
            rtc_str = f"RTcount {entry.get('rtCriticCount')}" if entry.get('rtCriticCount') is not None else 'RTcount —'
            mcc_str = f"MCcount {entry.get('metacriticCount')}" if entry.get('metacriticCount') is not None else 'MCcount —'
            print(f'         {rtc_str}  |  {mcc_str}')
            if rt and rt.get('url'):
                print(f"         RT url: {rt['url']}")
            if rt and rt.get('debug'):
                print(f"         RT JSON-LD/score-board blocks seen: {rt['debug']}")
            if mc and mc.get('url'):
                print(f"         MC url: {mc['url']}")
            if mc and mc.get('nextData'):
                print(f"         MC __NEXT_DATA__ scan: {mc['nextData']}")
            if mc and mc.get('debug_link_count') is not None and entry.get('metacritic') is None:
                print(f"         MC search page had {mc['debug_link_count']} /tv//movie/ links total")

            signal.alarm(0)
            save_cache(cache)

        signal.alarm(0)
        browser.close()

    save_cache(cache)
    print(f'\nBatch done: {rt_found}/{rt_attempted} found on RT ({rt_attempted} attempted), '
          f'{mc_found}/{mc_attempted} found on Metacritic ({mc_attempted} attempted), '
          f'{neither}/{len(batch)} found on neither.')
    # Only warn against an actually-attempted denominator — a pure RT
    # backfill batch legitimately has mc_attempted=0, and that's not a
    # failure signal for Metacritic.
    if rt_attempted >= 5 and rt_found == 0:
        print('WARNING: zero titles matched on Rotten Tomatoes this batch — likely a real scraping failure '
              '(search/slug pattern changed, bot detection) rather than a genuine data gap for every single '
              'title. Check the per-title debug output above before trusting this cache.', file=sys.stderr)
    if mc_attempted >= 5 and mc_found == 0:
        print('WARNING: zero titles matched on Metacritic this batch — likely a real scraping failure '
              '(search page structure changed, bot detection, or a wrong URL pattern), not a genuine '
              'data gap for every single title. Check the per-title output above before trusting this cache.',
              file=sys.stderr)


if __name__ == '__main__':
    main()
