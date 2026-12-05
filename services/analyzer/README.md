# Analyzer Service (Full Docker)

## One-time setup
```bash
cd services/analyzer
# Make sure the full source is present
rm -rf wintrchess
git clone --depth 1 https://github.com/WintrCat/wintrchess.git wintrchess
```

## Start
```bash
docker compose up --build
```

Open http://localhost:8080

## Stop
```bash
docker compose down
```

First build takes several minutes. MongoDB data persists in a volume.
