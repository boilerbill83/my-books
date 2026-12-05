#!/usr/bin/env node
// Builds trakt/data/dashboard.json from a full Trakt data export (the zip
// Bill downloads from Trakt's own account-data-export feature — this
// project never calls the Trakt API, per CLAUDE.md's standing rule).
//
// Usage: unzip the export somewhere, then run:
//   node scripts/build_trakt_dashboard.js <path-to-extracted-export-dir>
//
// Reads the export's per-type JSON files (watched-movies.json,
// watched-shows-*.json, watched-history-*.json, ratings-*.json,
// lists-watchlist.json, lists-favorites.json, user-stats.json,
// user-profile.json) and reduces ~5.6MB / 89 files down to one compact,
// dashboard-ready JSON. Re-run this any time Bill uploads a fresh export
// to refresh the dashboard — see CLAUDE.md's "Trakt Dashboard" section.

import fs from 'fs';
import path from 'path';
import { loadTraktExport } from '../trakt/scripts/lib/traktExport.js';

const exportDir = process.argv[2];
if (!exportDir || !fs.existsSync(exportDir)) {
  console.error('Usage: node scripts/build_trakt_dashboard.js <path-to-extracted-export-dir>');
  process.exit(1);
}

// ── Load raw export files ───────────────────────────────────────────────

const {
  stats, profile, watchedMovies, ratingsMovies, watchlist, favorites,
  watchedShows, ratingsShows, history, historyFiles,
} = loadTraktExport(exportDir);

console.log(`Loaded: ${watchedMovies.length} watched movies, ${watchedShows.length} watched shows, ` +
  `${history.length} history events (${historyFiles.length} files), ${ratingsMovies.length} movie ratings, ` +
  `${ratingsShows.length} show ratings, ${watchlist.length} watchlist items, ${favorites.length} favorites.`);

// ── Summary stats (trust Trakt's own precomputed totals, don't re-derive) ──

// Trakt's own user-stats.json is trusted when it has real numbers, but the
// 2026-11-15 export onward shipped it with every total at 0 (rating
// distribution all zeros too) while the real lists were full — the dashboard
// then showed "0 movies watched". `??` only falls back on null/undefined, not
// 0, so a zero-filled stats file slipped straight through. Anything the
// stats file reports as 0/missing is now derived from the real lists instead.
const pos = v => (typeof v === 'number' && v > 0 ? v : null);
const epEvents = history.filter(e => e.type === 'episode').length;
const movieEvents = history.filter(e => e.type === 'movie').length;

// Minutes: stats value if real, else estimated from TMDB runtimes already cached
// in enrichedMetadata.json (movie runtime; show episode length, default 45 min).
let meta = {};
try { meta = JSON.parse(fs.readFileSync(path.join(path.dirname(new URL(import.meta.url).pathname), '..', 'trakt', 'data', 'enrichedMetadata.json'), 'utf8')); } catch {}
const estMovieMinutes = watchedMovies.reduce((a, m) => a + (m.plays || 1) * (meta[`movie:${m.movie?.ids?.tmdb}`]?.runtime || 110), 0);
const estEpisodeMinutes = watchedShows.reduce((a, s) => a + (s.plays || 0) * (meta[`show:${s.show?.ids?.tmdb}`]?.episodeRunTime || 45), 0);

const summary = {
  moviesWatched: pos(stats.movies?.watched) ?? watchedMovies.length,
  moviesPlays: pos(stats.movies?.plays) ?? (movieEvents || watchedMovies.reduce((a, m) => a + (m.plays || 1), 0)),
  moviesRatings: pos(stats.movies?.ratings) ?? ratingsMovies.length,
  moviesMinutes: pos(stats.movies?.minutes) ?? Math.round(estMovieMinutes),
  showsWatched: pos(stats.shows?.watched) ?? watchedShows.length,
  showsRatings: pos(stats.shows?.ratings) ?? ratingsShows.length,
  episodesWatched: pos(stats.episodes?.watched) ?? (epEvents || watchedShows.reduce((a, s) => a + (s.plays || 0), 0)),
  episodesPlays: pos(stats.episodes?.plays) ?? (epEvents || watchedShows.reduce((a, s) => a + (s.plays || 0), 0)),
  episodesMinutes: pos(stats.episodes?.minutes) ?? Math.round(estEpisodeMinutes),
  totalRatings: pos(stats.ratings?.total) ?? (ratingsMovies.length + ratingsShows.length),
};
summary.totalMinutes = (summary.moviesMinutes || 0) + (summary.episodesMinutes || 0);
summary.totalHours = Math.round(summary.totalMinutes / 60);

let ratingDistribution = stats.ratings?.distribution;
if (!ratingDistribution || Object.values(ratingDistribution).reduce((a, b) => a + b, 0) === 0) {
  ratingDistribution = Object.fromEntries([1,2,3,4,5,6,7,8,9,10].map(n => [n, 0]));
  for (const r of [...ratingsMovies, ...ratingsShows]) if (r.rating >= 1 && r.rating <= 10) ratingDistribution[r.rating]++;
}
{
  const total = Object.values(ratingDistribution).reduce((a, b) => a + b, 0);
  const weighted = Object.entries(ratingDistribution).reduce((a, [k, v]) => a + Number(k) * v, 0);
  summary.avgRating = total ? Math.round((weighted / total) * 100) / 100 : null;
}

// ── Activity over time — split into dated vs undated (bulk-import placeholder) ──
// A large share of episode history carries a 1970-01-01 epoch placeholder
// (bulk Plex-sync import with no real per-episode watch date) rather than
// a genuine date. Counting those as "watched in 1970" would badly distort
// any time-series chart, so they're tallied separately and surfaced as a
// caveat rather than silently included or silently dropped.

const yearCounts = {}; // { year: { movies, episodes } }
let undatedEpisodes = 0;
let datedEpisodes = 0;

for (const e of history) {
  const isEpoch = e.watched_at && e.watched_at.slice(0, 10) === '1970-01-01';
  if (e.type === 'episode' && isEpoch) { undatedEpisodes++; continue; }
  if (e.type === 'episode') datedEpisodes++;
  const year = e.watched_at ? e.watched_at.slice(0, 4) : null;
  if (!year) continue;
  yearCounts[year] ??= { movies: 0, episodes: 0 };
  if (e.type === 'movie') yearCounts[year].movies++;
  else if (e.type === 'episode') yearCounts[year].episodes++;
}

const activityByYear = Object.entries(yearCounts)
  .map(([year, v]) => ({ year: Number(year), movies: v.movies, episodes: v.episodes }))
  .sort((a, b) => a.year - b.year);

const dataCaveats = {
  undatedEpisodePlays: undatedEpisodes,
  datedEpisodePlays: datedEpisodes,
  undatedEpisodeSharePct: (datedEpisodes + undatedEpisodes)
    ? Math.round((undatedEpisodes / (datedEpisodes + undatedEpisodes)) * 1000) / 10
    : 0,
};

// ── Top shows by plays ───────────────────────────────────────────────────

const topShowsByPlays = watchedShows
  .map(s => ({ title: s.show.title, year: s.show.year, plays: s.plays, airedEpisodes: s.show.aired_episodes }))
  .sort((a, b) => b.plays - a.plays)
  .slice(0, 15);

// ── Top rated movies / shows ─────────────────────────────────────────────

const topRatedMovies = ratingsMovies
  .map(r => ({ title: r.movie.title, year: r.movie.year, rating: r.rating, ratedAt: r.rated_at }))
  .sort((a, b) => b.rating - a.rating || (b.ratedAt || '').localeCompare(a.ratedAt || ''))
  .slice(0, 20);

const topRatedShows = ratingsShows
  .map(r => ({ title: r.show.title, year: r.show.year, rating: r.rating, ratedAt: r.rated_at }))
  .sort((a, b) => b.rating - a.rating || (b.ratedAt || '').localeCompare(a.ratedAt || ''))
  .slice(0, 20);

// ── Watchlist / favorites ────────────────────────────────────────────────

const summarizeListItem = item => {
  const entity = item.movie || item.show;
  return { type: item.type, title: entity?.title, year: entity?.year, listedAt: item.listed_at };
};

const watchlistOut = watchlist.map(summarizeListItem)
  .sort((a, b) => (a.listedAt || '').localeCompare(b.listedAt || ''));
const favoritesOut = favorites.map(summarizeListItem)
  .sort((a, b) => (a.listedAt || '').localeCompare(b.listedAt || ''));

// ── Write output ─────────────────────────────────────────────────────────

const out = {
  generatedAt: new Date().toISOString(),
  profile: { username: profile.username, joinedAt: profile.joined_at },
  summary,
  ratingDistribution,
  activityByYear,
  dataCaveats,
  topShowsByPlays,
  topRatedMovies,
  topRatedShows,
  watchlist: { count: watchlistOut.length, items: watchlistOut },
  favorites: { count: favoritesOut.length, items: favoritesOut },
};

const outPath = path.resolve('trakt/data/dashboard.json');
fs.mkdirSync(path.dirname(outPath), { recursive: true });
fs.writeFileSync(outPath, JSON.stringify(out, null, 2) + '\n');
console.log(`\nWrote ${outPath}`);
console.log(`Summary: ${summary.moviesWatched} movies, ${summary.showsWatched} shows, ` +
  `${summary.episodesWatched} episodes, ${summary.totalHours} hours, ${summary.totalRatings} ratings ` +
  `(avg ${summary.avgRating}).`);
console.log(`${dataCaveats.undatedEpisodeSharePct}% of episode plays (${dataCaveats.undatedEpisodePlays}) ` +
  `have no recorded watch date (bulk import) and are excluded from the year-over-year chart.`);
