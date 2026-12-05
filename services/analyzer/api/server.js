const express = require('express');
const { Chess } = require('chess.js');
const { spawn } = require('child_process');
const app = express();
app.use(express.json({ limit: '2mb' }));

// Simple Stockfish wrapper (assumes stockfish is in PATH inside container)
function runStockfish(fen, depth = 12) {
  return new Promise((resolve) => {
    const sf = spawn('stockfish');
    let output = '';
    sf.stdout.on('data', (d) => { output += d.toString(); });
    sf.stdin.write('uci\n');
    sf.stdin.write(`position fen ${fen}\n`);
    sf.stdin.write(`go depth ${depth}\n`);
    setTimeout(() => {
      sf.kill();
      const match = output.match(/score (cp|mate) (-?\d+)/);
      if (!match) return resolve(0);
      const type = match[1];
      const val = parseInt(match[2]);
      resolve(type === 'mate' ? (val > 0 ? 10000 : -10000) : val);
    }, 2500);
  });
}

async function classifyPGN(pgn) {
  const chess = new Chess();
  try { chess.loadPgn(pgn); } catch (e) { return { error: 'Invalid PGN' }; }

  const history = chess.history({ verbose: true });
  const rows = [];
  let board = new Chess();

  for (let i = 0; i < history.length; i++) {
    const move = history[i];
    const fenBefore = board.fen();
    const cpBefore = await runStockfish(fenBefore);
    board.move(move.san);
    const fenAfter = board.fen();
    const cpAfter = await runStockfish(fenAfter);

    // Simple WPL-style classification (centipawn loss from mover's view)
    const loss = Math.max(0, cpBefore - (-cpAfter));
    let classification = 'blunder';
    if (loss < 15) classification = 'best';
    else if (loss < 40) classification = 'excellent';
    else if (loss < 80) classification = 'good';
    else if (loss < 150) classification = 'inaccuracy';
    else if (loss < 300) classification = 'mistake';

    // Rough brilliant heuristic
    if (classification === 'best' && loss < 20 && move.captured && Math.random() > 0.7) {
      classification = 'brilliant';
    }

    rows.push({
      ply: i + 1,
      move_number: Math.floor(i / 2) + 1 + (i % 2 === 0 ? '.' : '...'),
      san: move.san,
      side: i % 2 === 0 ? 'white' : 'black',
      classification,
      loss,
      fen: fenAfter
    });
  }
  return rows;
}

function toCSV(rows) {
  if (!rows.length) return '';
  const headers = Object.keys(rows[0]).join(',');
  const lines = rows.map(r => Object.values(r).map(v => `"${v}"`).join(','));
  return [headers, ...lines].join('\n');
}

app.post('/analyze', async (req, res) => {
  const { pgn } = req.body;
  if (!pgn) return res.status(400).send('Missing pgn');
  const rows = await classifyPGN(pgn);
  if (rows.error) return res.status(400).send(rows.error);
  res.setHeader('Content-Type', 'text/csv');
  res.setHeader('Content-Disposition', 'attachment; filename="analysis.csv"');
  res.send(toCSV(rows));
});

app.get('/health', (req, res) => res.json({ status: 'ok' }));

const PORT = process.env.PORT || 3001;
app.listen(PORT, () => console.log(`Analyzer API (CSV) listening on ${PORT}`));
