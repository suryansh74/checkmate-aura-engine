const express = require('express');
const { Chess } = require('chess.js');
const app = express();
app.use(express.json({ limit: '2mb' }));

// TODO: replace with real call into wintrchess-lib classify()
// The website builds ClassifyContext from Stockfish engine lines then calls classify().
// This stub still returns CSV so the endpoint shape is ready.

function classifyPGN(pgn) {
  const chess = new Chess();
  try { chess.loadPgn(pgn); } catch (e) { return { error: 'Invalid PGN' }; }
  const history = chess.history({ verbose: true });
  return history.map((m, i) => ({
    ply: i + 1,
    move_number: Math.floor(i / 2) + 1 + (i % 2 === 0 ? '.' : '...'),
    san: m.san,
    side: i % 2 === 0 ? 'white' : 'black',
    classification: 'pending-real-classify', // will be replaced by wintrchess-lib
    fen: m.after
  }));
}

function toCSV(rows) {
  if (!rows.length) return '';
  const headers = Object.keys(rows[0]).join(',');
  const lines = rows.map(r => Object.values(r).map(v => `"${String(v).replace(/"/g, '""')}"`).join(','));
  return [headers, ...lines].join('\n');
}

app.post('/analyze', (req, res) => {
  const { pgn } = req.body;
  if (!pgn) return res.status(400).send('Missing pgn');
  const rows = classifyPGN(pgn);
  if (rows.error) return res.status(400).send(rows.error);
  res.setHeader('Content-Type', 'text/csv');
  res.setHeader('Content-Disposition', 'attachment; filename="analysis.csv"');
  res.send(toCSV(rows));
});

app.get('/health', (req, res) => res.json({ status: 'ok', note: 'real classify() not wired yet' }));

const PORT = process.env.PORT || 3001;
app.listen(PORT, () => console.log(`Analyzer API listening on ${PORT}`));
