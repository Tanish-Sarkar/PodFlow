Yes. While SearXNG is running, Docker uses some RAM, so you can **stop its container when you’re not testing** and start it again when needed. You don’t need to delete the image.

From the PodFlow folder in PowerShell:

```PowerShell
# Stop SearXNG
cd "E:\Personal Learning\Computer coding\PROjects\PodFlow"
docker compose -f .\tmp\searxng\compose.yml stop

# Start it again later in the same folder
docker compose -f .\tmp\searxng\compose.yml up -d
```

To see how much memory it actually uses while running:

```powershell
docker stats searxng-searxng-1
```

Press **Ctrl+C** to exit the stats view; that won’t stop the container.

Your setup exposes SearXNG on **port 8088 on your computer**; port 8080 is inside the container. While SearXNG is stopped, its search-based title fallback won’t work, but you can start it again whenever you need to test that feature.
