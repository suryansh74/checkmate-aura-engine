# Analyzer Service (Full Docker)

Runs the complete WintrChess stack locally.

## Start
```bash
cd services/analyzer
docker compose up --build
```

Then open http://localhost:8080

## Stop
```bash
docker compose down
```

MongoDB data is kept in a volume. First start may take several minutes while it builds.
