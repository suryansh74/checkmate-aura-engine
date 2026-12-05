// Bridge that uses wintrchess-lib classify
// Run from services/analyzer after building the lib
import { createRequire } from 'module';
const require = createRequire(import.meta.url);

// Placeholder — real import needs built lib
console.log(JSON.stringify({
  note: "wintrchess-lib classify bridge stub",
  instruction: "Build wintrchess-lib first (npm run build in wintrchess-lib), then import { classify } from 'wintrchess/classify'"
}));
