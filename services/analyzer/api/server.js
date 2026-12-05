const express = require('express');
const { Chess } = require('chess.js');
const { spawn } = require('child_process');
const app = express();
app.use(express.json({ limit: '2mb' }));

const SF_BIN = process.env.STOCKFISH_BIN || 'stockfish';
let sfProcess = null;
let sfReady = false;
let pending = [];

function startStockfish() {
  sfProcess = spawn(SF_BIN, [], { stdio: ['pipe', 'pipe', 'ignore'] });
  sfProcess.stdout.on('data', (d) => {
    const text = d.toString();
    if (text.includes('uciok')) sfReady = true;
    // simple bestmove detector
    const match = text.match(/bestmove\s+(\S+)/);
    if (match && pending.length) {
      const resolve = pending.shift();
      resolve(match[1]);
    }
  });
  sfProcess.stdin.write('uci\n');
  sfProcess.stdin.write('setoption name Threads value 2\n');
  sfProcess.stdin.write('setoption name Hash value 128\n');
  sfProcess.on('exit', () => { sfReady = false; });
}

function analyzeFen(fen, depth = 10) {
  return new Promise((resolve) => {
    if (!sfProcess || !sfReady) {
      return resolve(null);
    }
    pending.push(resolve);
    sfProcess.stdin.write(`position fen ${fen}\n`);
    sfProcess.stdin.write(`go depth ${depth}\n`);
    // timeout safety
    setTimeout(() => {
      if (pending.length && pending[0] === resolve) {
        pending.shift();
        resolve(null);
      }
    }, 4000);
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
    await analyzeFen(fenBefore, 8); // warm / get best
    board.move(move.san);
    const fenAfter = board.fen();

    // simplified classification (real WPL needs more work)
    const classification = move.captured ? 'brilliant' : 'best';

    rows.push({
      ply: i + 1,
      move_number: Math.floor(i / 2) + 1 + (i % 2 === 0 ? '.' : '...'),
      san: move.san,
      side: i % 2 === 0 ? 'white' : 'black',
      classification,
      fen: fenAfter
    });
  }
  return rows;
}

function toCSV(rows) {
  if (!rows.length) return '';
  const headers = Object.keys(rows[0]).join(',');
  const lines = rows.map(r => Object.values(r).map(v => `"${String(v).replace(/"/g, '""')}"`).join(','));
  return [headers, ...lines].join('\n');
}

app.post('/analyze', async (req, res) => {
  const { pgn } = req.body;
  if (!pgn) return res.status(400).send('Missing pgn');
  try {
    const rows = await classifyPGN(pgn);
    if (rows.error) return res.status(400).send(rows.error);
    res.setHeader('Content-Type', 'text/csv');
    res.setHeader('Content-Disposition', 'attachment; filename="analysis.csv"');
    res.send(toCSV(rows));
  } catch (e) {
    console.error(e);
    res.status(500).send(String(e));
  }
});

app.get('/health', (req, res) => res.json({ status: 'ok', stockfish: sfReady }));

startStockfish();
const PORT = process.env.PORT || 3001;
app.listen(PORT, () => console.log(`Analyzer API (CSV) listening on ${PORT}`));
