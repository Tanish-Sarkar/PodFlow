
Open two PowerShell terminals.

**Backend:**

```
cd "E:\Personal Learning\Computer coding\PROjects\PodFlow\backend"
uv run uvicorn podflow.api.app:create_app --factory --reload
```

Backend: [http://localhost:8000](http://localhost:8000)

**Frontend:**

```
cd "E:\Personal Learning\Computer coding\PROjects\PodFlow\frontend"
bun run dev
```

Frontend: [http://localhost:3000](http://localhost:3000)
