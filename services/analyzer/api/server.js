const express = require('express');
const { Chess } = require('chess.js');
const app = express();
app.use(express.json({ limit: '2mb' }));

function classifyPGN(pgn) {
  const chess = new Chess();
  try {
    chess.loadPgn(pgn);   // chess.js v1+ uses camelCase
  } catch (e) {
    return { error: 'Invalid PGN' };
  }
  const history = chess.history({ verbose: true });
  const moves = history.map((m, i) => ({
    ply: i + 1,
    move_number: Math.floor(i / 2) + 1 + (i % 2 === 0 ? '.' : '...'),
    san: m.san,
    side: i % 2 === 0 ? 'white' : 'black',
    classification: 'best', // stub
    fen: m.after
  }));
  return { moves, total: moves.length };
}

app.post('/analyze', (req, res) => {
  const { pgn } = req.body;
  if (!pgn) return res.status(400).json({ error: 'Missing pgn field' });
  const result = classifyPGN(pgn);
  if (result.error) return res.status(400).json(result);
  res.json(result);
});

app.get('/health', (req, res) => res.json({ status: 'ok' }));

const PORT = process.env.PORT || 3001;
app.listen(PORT, () => console.log(`Analyzer API listening on ${PORT}`));
