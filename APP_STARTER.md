Open two PowerShell terminals.

**VENV : `cd backend; .\.venv\Scripts\Activate.ps1`**

**Backend:**

```Shell
cd "E:\Personal Learning\Computer coding\PROjects\PodFlow\backend"
uv run uvicorn podflow.api.app:create_app --factory --reload
```

Backend: [http://localhost:8000](http://localhost:8000)

**Frontend:**

```Shell
cd "E:\Personal Learning\Computer coding\PROjects\PodFlow\frontend"
bun run dev
```

Frontend: [http://localhost:3000
](http://localhost:3000)

### Git Push CMD

:

`look at the git changes and use the @git-workflow-and-versioning/SKILL.md  and make a push to pre-pred`
